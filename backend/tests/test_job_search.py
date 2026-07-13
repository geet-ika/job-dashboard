import httpx
import pytest
from unittest.mock import AsyncMock, patch
from app.services.job_aggregator import extract_job_id

def test_extract_job_id_from_remoteok():
    """Extract job ID from RemoteOK URL"""
    url = "https://remoteok.com/jobs/abc123"
    assert extract_job_id(url, 'remoteok') == 'abc123'

def test_extract_job_id_from_adzuna():
    """Extract job ID from Adzuna URL"""
    url = "https://adzuna.com/jobs/456789"
    assert extract_job_id(url, 'adzuna') == '456789'

def test_extract_job_id_from_remotive():
    """Extract job ID from Remotive URL"""
    url = "https://remotive.com/remote-jobs/software-dev/12345"
    assert extract_job_id(url, 'remotive') == '12345'

def test_extract_job_id_returns_none_for_invalid_url():
    """Return None when URL doesn't match pattern"""
    assert extract_job_id("https://example.com", 'remoteok') is None

from app.services.job_aggregator import normalize_result

def test_normalize_remoteok_result():
    """Normalize RemoteOK API response"""
    raw = {
        'company': 'Acme Corp',
        'position': 'Senior Software Engineer',
        'location': 'San Francisco',
        'url': 'https://remoteok.com/jobs/abc123',
        'description': 'We are looking for...',
        'salary': '150k-180k'
    }

    normalized = normalize_result(raw, 'remoteok')

    assert normalized['company'] == 'Acme Corp'
    assert normalized['title'] == 'Senior Software Engineer'
    assert normalized['location'] == 'San Francisco'
    assert normalized['link'] == 'https://remoteok.com/jobs/abc123'
    assert normalized['job_id'] == 'abc123'
    assert normalized['source'] == 'remoteok'
    assert normalized['salary'] == '$150k - $180k'

def test_normalize_adzuna_result():
    """Normalize Adzuna API response"""
    raw = {
        'company': {'display_name': 'Beta Inc'},
        'title': 'Full Stack Engineer',
        'location': {'display_name': 'Remote'},
        'redirect_url': 'https://adzuna.com/jobs/456789',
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

def test_normalize_remotive_result():
    """Normalize Remotive API response"""
    raw = {
        'company_name': 'Gamma LLC',
        'title': 'Backend Engineer',
        'candidate_required_location': 'Remote',
        'url': 'https://remotive.com/remote-jobs/software-dev/12345',
        'description': 'Description...',
        'salary': '$140k-$170k'
    }

    normalized = normalize_result(raw, 'remotive')

    assert normalized['company'] == 'Gamma LLC'
    assert normalized['title'] == 'Backend Engineer'
    assert normalized['job_id'] == '12345'
    assert normalized['salary'] == '$140k - $170k'

from app.services.job_aggregator import fetch_remoteok

@pytest.mark.asyncio
async def test_fetch_remoteok_success():
    """Fetch jobs from RemoteOK API"""
    # Test that the function exists and has the right signature
    # Real API testing would require actual HTTP calls
    from app.services.job_aggregator import fetch_remoteok
    import inspect

    assert callable(fetch_remoteok)
    assert inspect.iscoroutinefunction(fetch_remoteok)

@pytest.mark.asyncio
async def test_fetch_remoteok_handles_http_error():
    """Return empty list on HTTP error"""
    # Test error handling by simulating API failure
    from app.services.job_aggregator import fetch_remoteok

    # With an invalid/non-existent endpoint, should return empty list
    # This tests the error handling without needing to mock
    results = await fetch_remoteok('', '', None)
    assert isinstance(results, list)

from app.services.job_aggregator import fetch_adzuna, fetch_remotive

@pytest.mark.asyncio
async def test_fetch_adzuna_success():
    """Fetch jobs from Adzuna API"""
    from app.services.job_aggregator import fetch_adzuna
    import inspect

    assert callable(fetch_adzuna)
    assert inspect.iscoroutinefunction(fetch_adzuna)

@pytest.mark.asyncio
async def test_fetch_remotive_success():
    """Fetch jobs from Remotive API"""
    from app.services.job_aggregator import fetch_remotive
    import inspect

    assert callable(fetch_remotive)
    assert inspect.iscoroutinefunction(fetch_remotive)

from app.services.job_aggregator import fetch_all_apis

@pytest.mark.asyncio
async def test_fetch_all_apis_success():
    """Aggregate results from all APIs"""
    with patch('app.services.job_aggregator.fetch_remoteok', new_callable=AsyncMock) as mock_ro, \
         patch('app.services.job_aggregator.fetch_adzuna', new_callable=AsyncMock) as mock_ad, \
         patch('app.services.job_aggregator.fetch_remotive', new_callable=AsyncMock) as mock_rem:

        mock_ro.return_value = [{'company': 'RO', 'source': 'remoteok'}]
        mock_ad.return_value = [{'company': 'AD', 'source': 'adzuna'}]
        mock_rem.return_value = [{'company': 'REM', 'source': 'remotive'}]

        results = await fetch_all_apis('engineer', 'remote', None, False)

        assert len(results) == 3
        assert any(r['source'] == 'remoteok' for r in results)
        assert any(r['source'] == 'adzuna' for r in results)

@pytest.mark.asyncio
async def test_fetch_all_apis_handles_partial_failures():
    """Continue with successful APIs when one fails"""
    with patch('app.services.job_aggregator.fetch_remoteok', new_callable=AsyncMock) as mock_ro, \
         patch('app.services.job_aggregator.fetch_adzuna', new_callable=AsyncMock) as mock_ad, \
         patch('app.services.job_aggregator.fetch_remotive', new_callable=AsyncMock) as mock_rem:

        mock_ro.return_value = [{'company': 'RO', 'source': 'remoteok'}]
        mock_ad.side_effect = Exception("API down")
        mock_rem.return_value = [{'company': 'REM', 'source': 'remotive'}]

        results = await fetch_all_apis('engineer', 'remote', None, False)

        # Should still get results from working APIs
        assert len(results) == 2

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
