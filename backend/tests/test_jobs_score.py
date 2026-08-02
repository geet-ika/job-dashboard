import pytest
from unittest.mock import AsyncMock

from app.models.job import Job


MOCK_SCORE = {
    "overall": 75,
    "skills": 80,
    "skills_note": "Strong Python match.",
    "experience": 65,
    "experience_note": "Slightly junior.",
    "location": 90,
    "location_note": "Remote, fits well.",
    "role_scope": 70,
    "role_scope_note": "Good scope fit.",
}


@pytest.mark.asyncio
async def test_score_endpoint_writes_fit_score(client, db, monkeypatch):
    job = Job(company="Acme", title="Engineer", jd_text="We need Python skills.")
    db.add(job)
    await db.commit()
    await db.refresh(job)

    monkeypatch.setattr("app.services.claude.score_job", AsyncMock(return_value=MOCK_SCORE))

    resp = await client.post(f"/api/jobs/{job.id}/score")
    assert resp.status_code == 200
    data = resp.json()
    assert data["fit_score"] == 75
    assert data["fit_notes"]["skills"]["score"] == 80
    assert data["fit_notes"]["skills"]["note"] == "Strong Python match."
    assert data["fit_notes"]["experience"]["score"] == 65
    assert data["fit_notes"]["location"]["score"] == 90
    assert data["fit_notes"]["role_scope"]["score"] == 70


@pytest.mark.asyncio
async def test_score_endpoint_advances_status_from_sourced(client, db, monkeypatch):
    job = Job(company="Acme", title="Engineer", jd_text="Python role.", status="sourced")
    db.add(job)
    await db.commit()
    await db.refresh(job)

    monkeypatch.setattr("app.services.claude.score_job", AsyncMock(return_value=MOCK_SCORE))

    resp = await client.post(f"/api/jobs/{job.id}/score")
    assert resp.status_code == 200
    assert resp.json()["status"] == "reviewed"


@pytest.mark.asyncio
async def test_score_endpoint_404_on_missing_job(client, db):
    resp = await client.post("/api/jobs/9999/score")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_score_endpoint_400_on_missing_jd(client, db):
    job = Job(company="Acme", title="Engineer")
    db.add(job)
    await db.commit()
    await db.refresh(job)

    resp = await client.post(f"/api/jobs/{job.id}/score")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_bulk_score_scores_only_unscored_jobs(client, db, monkeypatch):
    already_scored = Job(company="Acme", title="Engineer", jd_text="Python role.", fit_score=90)
    unscored_with_jd = Job(company="Beta", title="Developer", jd_text="React role.")
    unscored_without_jd = Job(company="Gamma", title="Manager")
    db.add_all([already_scored, unscored_with_jd, unscored_without_jd])
    await db.commit()

    mock_score = AsyncMock(return_value=MOCK_SCORE)
    monkeypatch.setattr("app.services.claude.score_job", mock_score)

    resp = await client.post("/api/jobs/score-unscored")
    assert resp.status_code == 200
    data = resp.json()
    assert data["scored"] == 1
    assert data["skipped"] == 1
    assert data["failed"] == 0

    # Only the unscored job with a description was sent to Claude
    mock_score.assert_awaited_once()

    await db.refresh(already_scored)
    await db.refresh(unscored_with_jd)
    await db.refresh(unscored_without_jd)
    assert already_scored.fit_score == 90  # untouched
    assert unscored_with_jd.fit_score == 75
    assert unscored_with_jd.status == "reviewed"
    assert unscored_without_jd.fit_score is None  # still has no jd_text to score


@pytest.mark.asyncio
async def test_bulk_score_handles_claude_failures_without_aborting(client, db, monkeypatch):
    job_a = Job(company="Acme", title="Engineer", jd_text="Python role.")
    job_b = Job(company="Beta", title="Developer", jd_text="React role.")
    db.add_all([job_a, job_b])
    await db.commit()

    mock_score = AsyncMock(side_effect=[Exception("Claude error"), MOCK_SCORE])
    monkeypatch.setattr("app.services.claude.score_job", mock_score)

    resp = await client.post("/api/jobs/score-unscored")
    assert resp.status_code == 200
    data = resp.json()
    assert data["scored"] == 1
    assert data["failed"] == 1


@pytest.mark.asyncio
async def test_bulk_score_empty_when_nothing_unscored(client, db):
    resp = await client.post("/api/jobs/score-unscored")
    assert resp.status_code == 200
    assert resp.json() == {"scored": 0, "skipped": 0, "failed": 0}
