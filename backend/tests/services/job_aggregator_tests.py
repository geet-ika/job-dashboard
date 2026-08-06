import pytest
from datetime import datetime as dt
from unittest.mock import AsyncMock, patch

from app.models import Profile
from app.services.job_aggregator import score_search_results, search_jobs

@pytest.mark.asyncio
async def test_score_search_results_passes_api_key_and_model_to_claude():
    # Arrange
    jobs = [{'company': 'A', 'jd_text': 'Python developer'}]
    profile = Profile(base_resume="5 years Python", skills=["Python"])

    with patch('app.services.claude.score_job_simple', new_callable=AsyncMock) as mock_score:
        mock_score.return_value = 85

        # Act
        await score_search_results(jobs, profile, api_key="test-key", model="claude-haiku-4-5")

        # Assert
        mock_score.assert_awaited_once_with('Python developer', profile.to_string(), "test-key", "claude-haiku-4-5")

@pytest.mark.asyncio
async def test_score_search_results_without_profile_skips_claude():
    # Arrange
    jobs = [
        {'company': 'A', 'posted_date': dt(2026, 6, 1)},
        {'company': 'B', 'posted_date': dt(2026, 6, 28)},
    ]

    # Act
    scored = await score_search_results(jobs, None, api_key="test-key", model="claude-haiku-4-5")

    # Assert
    assert scored[0]['company'] == 'B'  # sorted by date, newest first

@pytest.mark.asyncio
async def test_search_jobs_uses_settings_api_key_and_model_for_scoring(db, settings):
    # Arrange
    with patch('app.services.job_aggregator.fetch_all_apis', new_callable=AsyncMock) as mock_fetch, \
         patch('app.services.job_aggregator.score_search_results', new_callable=AsyncMock) as mock_score:

        mock_jobs = [{'company': 'A', 'fit_score': 90}]
        mock_fetch.return_value = mock_jobs
        mock_score.return_value = mock_jobs

        # Act
        await search_jobs('engineer', 'remote', None, False, db)

        # Assert
        mock_score.assert_awaited_once()
        _, kwargs = mock_score.call_args
        assert kwargs['api_key'] == settings.api_key
        assert kwargs['model'] == settings.model_score

@pytest.mark.asyncio
async def test_search_jobs_skips_settings_lookup_when_score_results_false(db):
    # Arrange
    with patch('app.services.job_aggregator.fetch_all_apis', new_callable=AsyncMock) as mock_fetch, \
         patch('app.services.job_aggregator.score_search_results', new_callable=AsyncMock) as mock_score:

        mock_jobs = [{'company': 'A', 'posted_date': None}]
        mock_fetch.return_value = mock_jobs
        mock_score.return_value = mock_jobs

        # Act
        result = await search_jobs('engineer', 'remote', None, False, db, score_results=False)

        # Assert
        assert result['total'] == 1
