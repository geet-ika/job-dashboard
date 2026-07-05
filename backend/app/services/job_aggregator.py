import httpx
import re
from datetime import datetime
from app.config import settings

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
            return [normalize_result(job, 'remoteok') for job in jobs[:20]]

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
                    "results_per_page": 25,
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
            return [normalize_result(job, 'remotive') for job in jobs[:20]]

    except (httpx.HTTPError, Exception) as e:
        print(f"Remotive API error: {e}")
        return []
