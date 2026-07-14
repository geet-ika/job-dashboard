import pytest
from app.models import Job
from sqlalchemy import select

@pytest.mark.asyncio
async def test_import_endpoint_success(client, db):
    """Test POST /api/jobs/import endpoint"""
    jobs_data = [
        {
            'company': 'Acme',
            'title': 'Engineer',
            'location': 'Remote',
            'salary': '$120k - $150k',
            'jd_text': 'Description',
            'link': 'https://example.com/123',
            'job_id': '123',
            'source': 'remoteok'
        },
        {
            'company': 'Beta',
            'title': 'Developer',
            'location': 'SF',
            'salary': '$100k - $130k',
            'jd_text': 'Another description',
            'link': 'https://example.com/456',
            'job_id': '456',
            'source': 'adzuna'
        }
    ]

    response = await client.post('/api/jobs/import', json={'jobs': jobs_data})

    assert response.status_code == 200
    data = response.json()
    assert data['imported'] == 2
    assert data['skipped'] == 0

    # Verify jobs in DB
    result = await db.execute(select(Job))
    jobs = result.scalars().all()
    assert len(jobs) == 2
    assert jobs[0].status == 'sourced'

@pytest.mark.asyncio
async def test_import_endpoint_saves_fit_score(client, db):
    """fit_score from search results carries over onto the created Job"""
    jobs_data = [
        {
            'company': 'Acme',
            'title': 'Engineer',
            'link': 'https://example.com/123',
            'job_id': '123',
            'source': 'remoteok',
            'jd_text': 'Desc',
            'fit_score': 87
        },
        {
            'company': 'Beta',
            'title': 'Developer',
            'link': 'https://example.com/456',
            'job_id': '456',
            'source': 'adzuna',
            'jd_text': 'Desc'
            # no fit_score - e.g. AI scoring was toggled off during search
        }
    ]

    response = await client.post('/api/jobs/import', json={'jobs': jobs_data})

    assert response.status_code == 200
    assert response.json()['imported'] == 2

    result = await db.execute(select(Job).order_by(Job.company))
    jobs = result.scalars().all()
    scored, unscored = jobs
    assert scored.company == 'Acme'
    assert scored.fit_score == 87
    assert unscored.company == 'Beta'
    assert unscored.fit_score is None

@pytest.mark.asyncio
async def test_import_endpoint_skips_duplicates(client, db):
    """Test duplicate detection during import"""
    # Create existing job
    existing_job = Job(
        company="Acme",
        title="Engineer",
        link="https://example.com/123",
        job_id="123"
    )
    db.add(existing_job)
    await db.commit()

    # Try to import same job + new job
    jobs_data = [
        {
            'company': 'Acme',
            'title': 'Engineer',
            'link': 'https://example.com/123',
            'job_id': '123',
            'source': 'remoteok',
            'jd_text': 'Desc'
        },
        {
            'company': 'Beta',
            'title': 'Developer',
            'link': 'https://example.com/456',
            'job_id': '456',
            'source': 'adzuna',
            'jd_text': 'Desc'
        }
    ]

    response = await client.post('/api/jobs/import', json={'jobs': jobs_data})

    assert response.status_code == 200
    data = response.json()
    assert data['imported'] == 1  # Only new job
    assert data['skipped'] == 1  # Duplicate skipped

    # Verify only 2 jobs total in DB (1 existing + 1 new)
    result = await db.execute(select(Job))
    jobs = result.scalars().all()
    assert len(jobs) == 2
