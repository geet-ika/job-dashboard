import asyncio
import httpx
import re
from datetime import datetime
from app.config import settings
from app.models import Job, Profile
from app.models.settings import Settings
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
        # Adzuna's redirect_url is /land/ad/<id>?... or /details/<id>?...
        'adzuna': r'/(\d+)(?:\?|$)',
    }
    pattern = patterns.get(source, r'/(\d+)')
    match = re.search(pattern, url)
    return match.group(1) if match else None

def normalize_result(raw: dict, source: str) -> dict:
    """
    Convert API-specific format to common Job schema.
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
    return raw.get('company', {}).get('display_name', 'Unknown')

def _extract_title(raw: dict, source: str) -> str:
    return raw.get('title', 'Unknown Position')

def _extract_location(raw: dict, source: str) -> str:
    return raw.get('location', {}).get('display_name', 'Remote')

def _extract_description(raw: dict, source: str) -> str:
    return raw.get('description', '')

def _extract_url(raw: dict, source: str) -> str:
    return raw.get('redirect_url', '')

def _extract_salary(raw: dict, source: str) -> str | None:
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

async def fetch_adzuna(title: str, location: str, keywords: str | None, remote_only: bool = False) -> list[dict]:
    """
    Fetch from Adzuna API, return normalized results.
    Only source used - RemoteOK and Remotive were dropped because their
    `search`/query params are no-ops: both return their latest jobs
    unfiltered regardless of what's sent, which surfaced irrelevant
    results (wrong title, wrong country) with no way to fix via query params.
    """
    try:
        where = "remote" if remote_only else location

        params = {
            "app_id": settings.adzuna_app_id,
            "app_key": settings.adzuna_api_key,
            "what": title,
            "where": where,
            "results_per_page": MAX_RESULTS,
            "content-type": "application/json"
        }
        if keywords:
            # what_and (default `what`) requires every word to match, so keywords
            # go in what_or instead - otherwise combining a multi-word title with
            # keywords ANDs everything together and returns zero results.
            params["what_or"] = keywords

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://api.adzuna.com/v1/api/jobs/us/search/1",
                params=params,
                timeout=10.0
            )
            response.raise_for_status()
            data = response.json()

            jobs = data.get('results', [])
            return [normalize_result(job, 'adzuna') for job in jobs]

    except (httpx.HTTPError, Exception) as e:
        print(f"Adzuna API error: {e}")
        return []

async def fetch_all_apis(title: str, location: str, keywords: str | None, remote_only: bool) -> list[dict]:
    """
    Fetch results from all supported job APIs (currently just Adzuna).
    Kept as a fan-out point so additional sources can be added later
    without changing callers.
    """
    results = await asyncio.gather(
        fetch_adzuna(title, location, keywords, remote_only),
        return_exceptions=True
    )

    all_jobs = []
    for result in results:
        if isinstance(result, Exception):
            print(f"API error: {result}")
            continue
        all_jobs.extend(result)

    return all_jobs

async def score_search_results(
    jobs: list[dict],
    profile: Profile | None,
    score_results: bool = True,
    api_key: str = "",
    model: str = "",
) -> list[dict]:
    """
    Score all jobs in parallel batches using Claude.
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
            claude.score_job_simple(job['jd_text'], profile_text, api_key, model)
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
    score_results: bool = True,
    min_score: int = 0
) -> dict:
    """
    Main entry point - orchestrates fetching, scoring, and ranking.
    Returns up to MAX_RESULTS results, scored and ranked when score_results is True.
    """
    # 1. Fetch from all APIs in parallel
    raw_results = await fetch_all_apis(title, location, keywords, remote_only)

    # 2. Load user profile and Claude credentials (only needed if scoring)
    profile = None
    api_key = ""
    model = ""
    if score_results:
        result = await db.execute(select(Profile).limit(1))
        profile = result.scalar_one_or_none()
        cfg = await Settings.get_or_create(db)
        api_key = cfg.api_key
        model = cfg.model_score

    # 3. Score results with Claude (or just sort by date if scoring is off)
    scored_results = await score_search_results(raw_results, profile, score_results, api_key=api_key, model=model)

    # 4. Drop anything below the threshold (only meaningful once scored)
    if min_score > 0 and score_results:
        scored_results = [j for j in scored_results if (j.get('fit_score') or 0) >= min_score]

    # 5. Return up to MAX_RESULTS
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
