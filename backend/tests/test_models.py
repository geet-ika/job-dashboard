import pytest
from app.models import Job

async def test_job_model_has_job_id_field(db):
    """Verify Job model includes job_id field"""
    job = Job(
        company="Test Corp",
        title="Software Engineer",
        job_id="abc123",
        source="remoteok"
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    assert job.job_id == "abc123"
    assert job.source == "remoteok"
