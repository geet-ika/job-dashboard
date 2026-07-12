import pytest
from unittest.mock import AsyncMock, patch

@pytest.mark.asyncio
async def test_search_endpoint_success(client):
    """Test POST /api/jobs/search endpoint"""
    with patch('app.services.job_aggregator.search_jobs', new_callable=AsyncMock) as mock_search:
        mock_search.return_value = {
            'results': [
                {
                    'company': 'Acme',
                    'title': 'Engineer',
                    'location': 'Remote',
                    'salary': '$120k - $150k',
                    'jd_text': 'Description',
                    'link': 'https://example.com/123',
                    'job_id': '123',
                    'source': 'remoteok',
                    'posted_date': '2026-06-28',
                    'fit_score': 85
                }
            ],
            'total': 1,
            'errors': []
        }

        response = await client.post('/api/jobs/search', json={
            'title': 'software engineer',
            'location': 'remote'
        })

        assert response.status_code == 200
        data = response.json()
        assert data['total'] == 1
        assert len(data['results']) == 1
        assert data['results'][0]['fit_score'] == 85

@pytest.mark.asyncio
async def test_search_endpoint_validation_error(client):
    """Test validation when title is missing"""
    response = await client.post('/api/jobs/search', json={
        'location': 'remote'
    })

    assert response.status_code == 422  # Validation error
