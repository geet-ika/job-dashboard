import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.services import claude

@pytest.mark.asyncio
async def test_score_job_simple_returns_integer():
    """Verify score_job_simple returns 0-100 integer"""
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="75")]

    with patch('app.services.claude.AsyncAnthropic') as mock_anthropic:
        mock_client = AsyncMock()
        mock_client.messages.create.return_value = mock_response
        mock_anthropic.return_value = mock_client

        score = await claude.score_job_simple(
            jd_text="Looking for Python developer",
            profile_text="5 years Python experience"
        )

        assert isinstance(score, int)
        assert score == 75
        assert 0 <= score <= 100

@pytest.mark.asyncio
async def test_score_job_simple_handles_invalid_response():
    """Verify fallback to 50 when parsing fails"""
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="not a number")]

    with patch('app.services.claude.AsyncAnthropic') as mock_anthropic:
        mock_client = AsyncMock()
        mock_client.messages.create.return_value = mock_response
        mock_anthropic.return_value = mock_client

        score = await claude.score_job_simple(
            jd_text="Job description",
            profile_text="Profile"
        )

        assert score == 50
