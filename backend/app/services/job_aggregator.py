import asyncio
import httpx
import re
from datetime import datetime
from app.config import settings
from app.models import Job, Profile
from app.services import claude
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

MAX_RESULTS = 100

def extract_job_id(url: str, source: str) -> str | None:
    """
    Extract unique job ID from URL based on source.
    Used for duplicate detection.
    """
    patterns = {
        'remoteok': r'/jobs/(\w+)',
        'adzuna': r'/jobs/(\d+)',
        'remotive': r'/remote-jobs/[^/]+/(\d+)'
    }
    pattern = patterns.get(source, r'/(\d+)')
    match = re.search(pattern, url)
    return match.group(1) if match else None

def normalize_result(raw: dict, source: str) -> dict:
    """
    Convert API-specific format to common Job schema.
    Handles different field names across APIs.
    """
    url = _extract_url(raw, source)
    return {
        "company": _extract_company(raw, source),
        "title": _extract_title(raw, source),
        "location": _extract_location(raw, source),
        "salary": _normalize_salary(_extract_salary(raw, source)),
        "jd_text": _extract_description(raw, source),
        "link": url,
        "job_id": extract_job_id(url, source) if url else None,
        "source": source,
        "posted_date": _extract_date(raw, source) or datetime.now()
    }

def _extract_company(raw: dict, source: str) -> str:
    if source == 'remoteok':
        return raw.get('company', 'Unknown')
    elif source == 'adzuna':
        return raw.get('company', {}).get('display_name', 'Unknown')
    elif source == 'remotive':
        return raw.get('company_name', 'Unknown')
    return 'Unknown'

def _extract_title(raw: dict, source: str) -> str:
    if source == 'remoteok':
        return raw.get('position', 'Unknown Position')
    return raw.get('title', 'Unknown Position')

def _extract_location(raw: dict, source: str) -> str:
    if source == 'remoteok' or source == 'remotive':
        return raw.get('location') or raw.get('candidate_required_location', 'Remote')
    elif source == 'adzuna':
        return raw.get('location', {}).get('display_name', 'Remote')
    return 'Remote'

def _extract_description(raw: dict, source: str) -> str:
    return raw.get('description', '')

def _extract_url(raw: dict, source: str) -> str:
    if source == 'remoteok':
        return raw.get('url', '')
    elif source == 'adzuna':
        return raw.get('redirect_url', '')
    return raw.get('url', '')

def _extract_salary(raw: dict, source: str) -> str | None:
    if source == 'remoteok' or source == 'remotive':
        return raw.get('salary')
    elif source == 'adzuna':
        min_sal = raw.get('salary_min')
        max_sal = raw.get('salary_max')
        if min_sal and max_sal:
            return f"{min_sal}-{max_sal}"
    return None

def _normalize_salary(salary_raw: str | None) -> str | None:
    """Convert salary to $XXXk - $XXXk format"""
    if not salary_raw:
        return None

    # Handle "$140k-$170k" or "140k-170k" format
    salary_str = str(salary_raw).replace('$', '').replace(',', '')

    # Extract numbers: "140000-170000" or "140k-170k"
    if '-' in salary_str:
        parts = salary_str.split('-')
        if len(parts) == 2:
            low = _format_salary_number(parts[0].strip())
            high = _format_salary_number(parts[1].strip())
            if low and high:
                return f"${low} - ${high}"
    else:
        formatted = _format_salary_number(salary_str.strip())
        if formatted:
            return f"${formatted}"

    return salary_raw

def _format_salary_number(num_str: str) -> str | None:
    """Convert '140000' to '140k' or keep '140k' as is"""
    if 'k' in num_str.lower():
        return num_str.lower()
    try:
        num = int(num_str)
        if num >= 1000:
            return f"{num // 1000}k"
        return str(num)
    except ValueError:
        return None

def _extract_date(raw: dict, source: str) -> datetime | None:
    """Extract posted date (most APIs don't provide this)"""
    # Most free APIs don't include posted_date, return None
    return None

async def fetch_remoteok(title: str, location: str, keywords: str | None) -> list[dict]:
    """
    Fetch from RemoteOK API, return normalized results.
    Returns ~20 results.
    """
    try:
        search_term = f"{title} {location}"
        if keywords:
            search_term += f" {keywords}"

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://remoteok.com/api",
                params={"search": search_term},
                timeout=10.0
            )
            response.raise_for_status()
            data = response.json()

            # RemoteOK returns array, first item is metadata, rest are jobs
            jobs = data[1:] if isinstance(data, list) and len(data) > 1 else []

            # Normalize and return
            return [normalize_result(job, 'remoteok') for job in jobs[:40]]

    except (httpx.HTTPError, Exception) as e:
        # Log error, return empty list (don't fail entire search)
        print(f"RemoteOK API error: {e}")
        return []

async def fetch_adzuna(title: str, location: str, keywords: str | None) -> list[dict]:
    """
    Fetch from Adzuna API, return normalized results.
    Returns up to 25 results.
    """
    try:
        what = f"{title} {keywords}" if keywords else title
        where = location

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://api.adzuna.com/v1/api/jobs/us/search/1",
                params={
                    "app_id": settings.adzuna_app_id,
                    "app_key": settings.adzuna_api_key,
                    "what": what,
                    "where": where,
                    "results_per_page": 50,
                    "content-type": "application/json"
                },
                timeout=10.0
            )
            response.raise_for_status()
            data = response.json()

            jobs = data.get('results', [])
            return [normalize_result(job, 'adzuna') for job in jobs]

    except (httpx.HTTPError, Exception) as e:
        print(f"Adzuna API error: {e}")
        return []

async def fetch_remotive(title: str, location: str, keywords: str | None) -> list[dict]:
    """
    Fetch from Remotive API, return normalized results.
    Returns ~20 results.
    """
    try:
        search_term = f"{title} {keywords}" if keywords else title

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://remotive.com/api/remote-jobs",
                params={
                    "search": search_term,
                    "category": "software-dev"
                },
                timeout=10.0
            )
            response.raise_for_status()
            data = response.json()

            jobs = data.get('jobs', [])
            return [normalize_result(job, 'remotive') for job in jobs[:40]]

    except (httpx.HTTPError, Exception) as e:
        print(f"Remotive API error: {e}")
        return []

async def fetch_all_apis(title: str, location: str, keywords: str | None, remote_only: bool) -> list[dict]:
    """
    Query all job APIs in parallel, handle failures gracefully.
    Returns combined results from all successful APIs.
    """
    results = await asyncio.gather(
        fetch_remoteok(title, location, keywords),
        fetch_adzuna(title, location, keywords),
        fetch_remotive(title, location, keywords),
        return_exceptions=True
    )

    all_jobs = []
    for result in results:
        if isinstance(result, Exception):
            # Log error but continue with other results
            print(f"API error: {result}")
            continue
        all_jobs.extend(result)

    return all_jobs

async def score_search_results(jobs: list[dict], profile: Profile | None, score_results: bool = True) -> list[dict]:
    """
    Score all jobs in parallel batches using Claude Haiku.
    Falls back to date sorting if no profile, or if scoring is disabled.
    """
    if not score_results or not profile:
        # Scoring disabled or no profile → sort by posted date (newest first)
        return sorted(jobs, key=lambda j: j.get('posted_date') or datetime.min, reverse=True)

    profile_text = profile.to_string()

    # Batch into groups of 10 for parallel scoring
    batches = [jobs[i:i+10] for i in range(0, len(jobs), 10)]

    scored_jobs = []
    for batch in batches:
        scores = await asyncio.gather(*[
            claude.score_job_simple(job['jd_text'], profile_text)
            for job in batch
        ])
        for job, score in zip(batch, scores):
            job['fit_score'] = score
        scored_jobs.extend(batch)

    # Sort by score descending
    scored_jobs.sort(key=lambda j: j.get('fit_score', 0), reverse=True)

    return scored_jobs

async def search_jobs(
    title: str,
    location: str,
    keywords: str | None,
    remote_only: bool,
    db: AsyncSession,
    score_results: bool = True
) -> dict:
    """
    Main entry point - orchestrates fetching, scoring, and ranking.
    Returns up to MAX_RESULTS results, scored and ranked when score_results is True.
    """
    # 1. Fetch from all APIs in parallel
    raw_results = await fetch_all_apis(title, location, keywords, remote_only)

    # 2. Load user profile (only needed if scoring)
    profile = None
    if score_results:
        result = await db.execute(select(Profile).limit(1))
        profile = result.scalar_one_or_none()

    # 3. Score results with Claude (or just sort by date if scoring is off)
    scored_results = await score_search_results(raw_results, profile, score_results)

    # 4. Return up to MAX_RESULTS
    return {
        "results": scored_results[:MAX_RESULTS],
        "total": len(scored_results[:MAX_RESULTS]),
        "errors": []
    }

async def is_duplicate(
    db: AsyncSession,
    company: str,
    job_id: str | None,
    url: str | None
) -> bool:
    """
    Check if job already exists in database.
    Primary: URL match
    Fallback: Company + job_id match
    """
    # Check URL (most reliable)
    if url:
        result = await db.execute(
            select(Job).where(Job.link == url)
        )
        if result.scalar_one_or_none():
            return True

    # Fallback: Check company + job_id
    if company and job_id:
        result = await db.execute(
            select(Job).where(
                Job.company == company,
                Job.job_id == job_id
            )
        )
        if result.scalar_one_or_none():
            return True

    return False
