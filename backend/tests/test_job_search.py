import httpx
import pytest
from unittest.mock import AsyncMock, patch
from app.services.job_aggregator import extract_job_id

def test_extract_job_id_from_adzuna_land_ad_url():
    """Adzuna's real redirect_url format is /land/ad/<id>?... - this is what the API actually returns"""
    url = "https://www.adzuna.com/land/ad/5822073177?se=Ykn5_1KN8RGGgO_n0rmdiQ&utm_medium=api&utm_source=18ddbdc6"
    assert extract_job_id(url, 'adzuna') == '5822073177'

def test_extract_job_id_from_adzuna_details_url():
    """Older/alternate Adzuna redirect_url format is /details/<id>?..."""
    url = "https://www.adzuna.com/details/5822073177?utm_medium=api&utm_source=18ddbdc6"
    assert extract_job_id(url, 'adzuna') == '5822073177'

def test_extract_job_id_returns_none_for_invalid_url():
    """Return None when URL doesn't match pattern"""
    assert extract_job_id("https://example.com", 'adzuna') is None

from app.services.job_aggregator import normalize_result

def test_normalize_adzuna_result():
    """Normalize Adzuna API response"""
    raw = {
        'company': {'display_name': 'Beta Inc'},
        'title': 'Full Stack Engineer',
        'location': {'display_name': 'Remote'},
        'redirect_url': 'https://www.adzuna.com/land/ad/456789?se=abc123&utm_medium=api',
        'description': 'Job description...',
        'salary_min': 120000,
        'salary_max': 160000
    }

    normalized = normalize_result(raw, 'adzuna')

    assert normalized['company'] == 'Beta Inc'
    assert normalized['title'] == 'Full Stack Engineer'
    assert normalized['location'] == 'Remote'
    assert normalized['job_id'] == '456789'
    assert normalized['salary'] == '$120k - $160k'

from app.services.job_aggregator import fetch_adzuna

@pytest.mark.asyncio
async def test_fetch_adzuna_success():
    """Fetch jobs from Adzuna API"""
    import inspect

    assert callable(fetch_adzuna)
    assert inspect.iscoroutinefunction(fetch_adzuna)

@pytest.mark.asyncio
async def test_fetch_adzuna_uses_remote_as_where_when_remote_only(monkeypatch):
    """remote_only=True should search where='remote' instead of the given location"""
    captured_params = {}

    class FakeResponse:
        def raise_for_status(self): pass
        def json(self): return {'results': []}

    async def fake_get(self, url, params=None, timeout=None):
        captured_params.update(params)
        return FakeResponse()

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    await fetch_adzuna('engineer', 'Seattle', None, remote_only=True)
    assert captured_params['where'] == 'remote'

@pytest.mark.asyncio
async def test_fetch_adzuna_uses_location_when_not_remote_only(monkeypatch):
    captured_params = {}

    class FakeResponse:
        def raise_for_status(self): pass
        def json(self): return {'results': []}

    async def fake_get(self, url, params=None, timeout=None):
        captured_params.update(params)
        return FakeResponse()

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    await fetch_adzuna('engineer', 'Seattle', None, remote_only=False)
    assert captured_params['where'] == 'Seattle'

@pytest.mark.asyncio
async def test_fetch_adzuna_sends_keywords_as_what_or(monkeypatch):
    """Title must fully match (AND) but keywords should be an OR match, not concatenated into 'what'"""
    captured_params = {}

    class FakeResponse:
        def raise_for_status(self): pass
        def json(self): return {'results': []}

    async def fake_get(self, url, params=None, timeout=None):
        captured_params.update(params)
        return FakeResponse()

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    await fetch_adzuna('Senior software engineer', 'Seattle', 'python, react', remote_only=False)
    assert captured_params['what'] == 'Senior software engineer'
    assert captured_params['what_or'] == 'python, react'

@pytest.mark.asyncio
async def test_fetch_adzuna_omits_what_or_when_no_keywords(monkeypatch):
    captured_params = {}

    class FakeResponse:
        def raise_for_status(self): pass
        def json(self): return {'results': []}

    async def fake_get(self, url, params=None, timeout=None):
        captured_params.update(params)
        return FakeResponse()

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    await fetch_adzuna('Senior software engineer', 'Seattle', None, remote_only=False)
    assert captured_params['what'] == 'Senior software engineer'
    assert 'what_or' not in captured_params

from app.services.job_aggregator import fetch_all_apis

@pytest.mark.asyncio
async def test_fetch_all_apis_success():
    """Aggregate results from Adzuna"""
    with patch('app.services.job_aggregator.fetch_adzuna', new_callable=AsyncMock) as mock_ad:
        mock_ad.return_value = [{'company': 'AD', 'source': 'adzuna'}]

        results = await fetch_all_apis('engineer', 'remote', None, False)

        assert len(results) == 1
        assert results[0]['source'] == 'adzuna'

@pytest.mark.asyncio
async def test_fetch_all_apis_handles_failures():
    """Return an empty list rather than raising when the API errors"""
    with patch('app.services.job_aggregator.fetch_adzuna', new_callable=AsyncMock) as mock_ad:
        mock_ad.side_effect = Exception("API down")

        results = await fetch_all_apis('engineer', 'remote', None, False)

        assert results == []

from datetime import datetime as dt
from app.services.job_aggregator import score_search_results
from app.models import Profile

@pytest.mark.asyncio
async def test_score_search_results_with_profile():
    """Score jobs and sort by fit score"""
    jobs = [
        {'company': 'A', 'jd_text': 'Python developer'},
        {'company': 'B', 'jd_text': 'Java developer'},
    ]
    profile = Profile(base_resume="5 years Python", skills=["Python", "Django"])

    with patch('app.services.claude.score_job_simple', new_callable=AsyncMock) as mock_score:
        # First job scores 85, second scores 60
        mock_score.side_effect = [85, 60]

        scored = await score_search_results(jobs, profile)

        assert scored[0]['fit_score'] == 85
        assert scored[1]['fit_score'] == 60
        assert scored[0]['company'] == 'A'  # Higher score first

@pytest.mark.asyncio
async def test_score_search_results_without_profile():
    """Fall back to date sorting when no profile"""
    jobs = [
        {'company': 'A', 'posted_date': dt(2026, 6, 1)},
        {'company': 'B', 'posted_date': dt(2026, 6, 28)},
    ]

    scored = await score_search_results(jobs, None)

    # Sorted by date, newest first
    assert scored[0]['company'] == 'B'

@pytest.mark.asyncio
async def test_score_search_results_skips_scoring_when_disabled():
    """score_results=False falls back to date sorting even with a profile present"""
    jobs = [
        {'company': 'A', 'jd_text': 'Python developer', 'posted_date': dt(2026, 6, 1)},
        {'company': 'B', 'jd_text': 'Java developer', 'posted_date': dt(2026, 6, 28)},
    ]
    profile = Profile(base_resume="5 years Python", skills=["Python", "Django"])

    with patch('app.services.claude.score_job_simple', new_callable=AsyncMock) as mock_score:
        scored = await score_search_results(jobs, profile, score_results=False)

        mock_score.assert_not_awaited()
        assert scored[0]['company'] == 'B'  # sorted by date, not score
        assert 'fit_score' not in scored[0]

from app.services.job_aggregator import search_jobs, MAX_RESULTS

@pytest.mark.asyncio
async def test_search_jobs_full_flow(db):
    """Test full search orchestration caps results at MAX_RESULTS"""
    with patch('app.services.job_aggregator.fetch_all_apis', new_callable=AsyncMock) as mock_fetch, \
         patch('app.services.job_aggregator.score_search_results', new_callable=AsyncMock) as mock_score:

        # Mock more jobs than the cap, to verify truncation
        mock_jobs = [{'company': f'Co{i}', 'fit_score': 200 - i} for i in range(150)]
        mock_fetch.return_value = mock_jobs
        mock_score.return_value = sorted(mock_jobs, key=lambda j: j['fit_score'], reverse=True)

        result = await search_jobs('engineer', 'remote', None, False, db)

        assert len(result['results']) == MAX_RESULTS
        assert result['total'] == MAX_RESULTS
        assert result['errors'] == []
        assert result['results'][0]['fit_score'] > result['results'][-1]['fit_score']

@pytest.mark.asyncio
async def test_search_jobs_excludes_results_below_min_score(db):
    """min_score should drop jobs scoring below the threshold from results and total"""
    with patch('app.services.job_aggregator.fetch_all_apis', new_callable=AsyncMock) as mock_fetch, \
         patch('app.services.job_aggregator.score_search_results', new_callable=AsyncMock) as mock_score:

        mock_jobs = [
            {'company': 'High', 'fit_score': 90},
            {'company': 'Mid', 'fit_score': 60},
            {'company': 'Low', 'fit_score': 30},
        ]
        mock_fetch.return_value = mock_jobs
        mock_score.return_value = mock_jobs

        result = await search_jobs('engineer', 'remote', None, False, db, min_score=50)

        assert result['total'] == 2
        assert {j['company'] for j in result['results']} == {'High', 'Mid'}

@pytest.mark.asyncio
async def test_search_jobs_min_score_zero_returns_everything(db):
    """min_score=0 (default) should not filter anything"""
    with patch('app.services.job_aggregator.fetch_all_apis', new_callable=AsyncMock) as mock_fetch, \
         patch('app.services.job_aggregator.score_search_results', new_callable=AsyncMock) as mock_score:

        mock_jobs = [
            {'company': 'High', 'fit_score': 90},
            {'company': 'Low', 'fit_score': 10},
        ]
        mock_fetch.return_value = mock_jobs
        mock_score.return_value = mock_jobs

        result = await search_jobs('engineer', 'remote', None, False, db, min_score=0)

        assert result['total'] == 2

@pytest.mark.asyncio
async def test_search_jobs_min_score_ignored_when_score_results_false(db):
    """min_score has no effect without fit scores"""
    with patch('app.services.job_aggregator.fetch_all_apis', new_callable=AsyncMock) as mock_fetch, \
         patch('app.services.job_aggregator.score_search_results', new_callable=AsyncMock) as mock_score:

        mock_jobs = [{'company': 'A', 'posted_date': None}, {'company': 'B', 'posted_date': None}]
        mock_fetch.return_value = mock_jobs
        mock_score.return_value = mock_jobs

        result = await search_jobs('engineer', 'remote', None, False, db, score_results=False, min_score=80)

        assert result['total'] == 2

@pytest.mark.asyncio
async def test_search_jobs_score_results_false_skips_profile_lookup(db):
    """When score_results is False, scoring is skipped and no profile lookup is needed"""
    with patch('app.services.job_aggregator.fetch_all_apis', new_callable=AsyncMock) as mock_fetch, \
         patch('app.services.job_aggregator.score_search_results', new_callable=AsyncMock) as mock_score:

        mock_jobs = [{'company': 'A', 'posted_date': None}, {'company': 'B', 'posted_date': None}]
        mock_fetch.return_value = mock_jobs
        mock_score.return_value = mock_jobs

        result = await search_jobs('engineer', 'remote', None, False, db, score_results=False)

        mock_score.assert_awaited_once_with(mock_jobs, None, False)
        assert result['total'] == 2

from app.services.job_aggregator import is_duplicate
from app.models import Job

@pytest.mark.asyncio
async def test_is_duplicate_by_url(db):
    """Detect duplicate by URL"""
    job = Job(
        company="Acme",
        title="Engineer",
        link="https://example.com/job/123"
    )
    db.add(job)
    await db.commit()

    # Same URL should be detected
    assert await is_duplicate(db, "Acme", None, "https://example.com/job/123") is True

    # Different URL should not be detected
    assert await is_duplicate(db, "Acme", None, "https://example.com/job/456") is False

@pytest.mark.asyncio
async def test_is_duplicate_by_company_jobid(db):
    """Detect duplicate by company + job_id"""
    job = Job(
        company="Acme",
        title="Engineer",
        job_id="abc123",
        link="https://example.com/job/123"
    )
    db.add(job)
    await db.commit()

    # Same company + job_id should be detected
    assert await is_duplicate(db, "Acme", "abc123", "https://different.com") is True

    # Different job_id should not be detected
    assert await is_duplicate(db, "Acme", "xyz789", None) is False
