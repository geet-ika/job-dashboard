from app.models import Job, Profile
from app.services.db import get_session
from app.services import claude, job_aggregator
from app.schemas import JobIn, JobOut, JobUpdate
from app.schemas.job_search import JobSearchRequest, JobSearchResponse
from app.enums import Statuses
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

class JobImportRequest(BaseModel):
    jobs: list[dict]

class JobImportResponse(BaseModel):
    imported: int
    skipped: int
    failed: int

@router.post("/search", response_model=JobSearchResponse)
async def search_jobs_endpoint(
    body: JobSearchRequest,
    db: AsyncSession = Depends(get_session)
):
    '''
    Search for jobs across multiple APIs and return scored results.
    '''
    result = await job_aggregator.search_jobs(
        title=body.title,
        location=body.location,
        keywords=body.keywords,
        remote_only=body.remote_only,
        db=db,
        score_results=body.score_results,
        min_score=body.min_score
    )

    return result

@router.post("/import", response_model=JobImportResponse)
async def import_jobs_endpoint(
    body: JobImportRequest,
    db: AsyncSession = Depends(get_session)
):
    '''
    Bulk import selected jobs from search results.
    Skips duplicates based on URL or company+job_id.
    '''
    imported = 0
    skipped = 0
    failed = 0

    for job_data in body.jobs:
        try:
            # Check for duplicate
            is_dup = await job_aggregator.is_duplicate(
                db=db,
                company=job_data.get('company', ''),
                job_id=job_data.get('job_id'),
                url=job_data.get('link')
            )

            if is_dup:
                skipped += 1
                continue

            # Create new job
            job = Job(
                company=job_data.get('company', ''),
                title=job_data.get('title', ''),
                location=job_data.get('location'),
                salary=job_data.get('salary'),
                jd_text=job_data.get('jd_text'),
                link=job_data.get('link'),
                job_id=job_data.get('job_id'),
                source=job_data.get('source'),
                fit_score=job_data.get('fit_score'),
                status='sourced'
            )

            db.add(job)
            imported += 1

        except Exception as e:
            print(f"Failed to import job: {e}")
            failed += 1

    await db.commit()

    return JobImportResponse(
        imported=imported,
        skipped=skipped,
        failed=failed
    )

@router.post("", response_model=JobOut, status_code=201)
async def create_job(body: JobIn, db: AsyncSession = Depends(get_session)):
    '''
    Upserts a job to the database
    '''
    job = Job(**body.model_dump())

    db.add(job)

    await db.commit()
    await db.refresh(job)

    return job

@router.delete("/{job_id}", status_code=204)
async def delete_job(job_id: int, db: AsyncSession = Depends(get_session)):
    '''
    Deletes a job by ID
    '''
    job = await db.get(Job, job_id)
    
    if not job:
        raise HTTPException(404, "Job not found")
    
    await db.delete(job)
    await db.commit()

@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: int, db: AsyncSession = Depends(get_session)):
    '''
    Retrieves a single jobs
    '''
    job = await db.get(Job, job_id)

    if not job:
        raise HTTPException(404, "Job not found")

    return job

@router.get("", response_model=list[JobOut])
async def list_jobs(db: AsyncSession = Depends(get_session)):
    '''
    Retrieves all jobs in the database
    '''
    result = await db.execute(
        select(Job).order_by(
            Job.created_at.desc()
        )
    )

    return result.scalars().all()

def _apply_score(job: Job, scores: dict) -> None:
    '''
    Writes a Claude score_job() result onto a job and advances it to reviewed.
    Shared by the single-job and bulk scoring endpoints.
    '''
    job.fit_score = scores["overall"]
    job.fit_notes = {
        "skills":     {"score": scores["skills"],     "note": scores["skills_note"]},
        "experience": {"score": scores["experience"], "note": scores["experience_note"]},
        "location":   {"score": scores["location"],   "note": scores["location_note"]},
        "role_scope": {"score": scores["role_scope"], "note": scores["role_scope_note"]},
    }
    job.update_status(Statuses.REVIEWED)
    job.updated_at = datetime.now(timezone.utc)

@router.post("/{job_id}/score", response_model=JobOut)
async def score_job(job_id: int, db: AsyncSession = Depends(get_session)):
    '''
    Scores a job's fit using Claude and advances status from sourced to reviewed
    '''
    job = await db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if not job.jd_text or not job.jd_text.strip():
        raise HTTPException(400, "Job has no description to score")

    result = await db.execute(select(Profile).limit(1))
    profile = result.scalar_one_or_none()

    scores = await claude.score_job(job.jd_text, profile.to_string() if profile else "(no profile on file)")
    _apply_score(job, scores)

    await db.commit()
    await db.refresh(job)

    return job

class BulkScoreResponse(BaseModel):
    scored: int
    skipped: int
    failed: int

@router.post("/score-unscored", response_model=BulkScoreResponse)
async def score_unscored_jobs(db: AsyncSession = Depends(get_session)):
    '''
    Scores every job that has a description but no fit_score yet.
    Backfill for jobs imported before scoring was wired up on import.
    '''
    result = await db.execute(select(Profile).limit(1))
    profile = result.scalar_one_or_none()
    profile_text = profile.to_string() if profile else "(no profile on file)"

    result = await db.execute(select(Job).where(Job.fit_score.is_(None)))
    jobs = result.scalars().all()

    scored = 0
    skipped = 0
    failed = 0

    for job in jobs:
        if not job.jd_text or not job.jd_text.strip():
            skipped += 1
            continue
        try:
            scores = await claude.score_job(job.jd_text, profile_text)
            _apply_score(job, scores)
            scored += 1
        except Exception as e:
            print(f"Failed to score job {job.id}: {e}")
            failed += 1

    await db.commit()

    return BulkScoreResponse(scored=scored, skipped=skipped, failed=failed)

@router.patch("/{job_id}", response_model=JobOut)
async def update_job(job_id: int, body: JobUpdate, db: AsyncSession = Depends(get_session)):
    '''
    Updates an existing job
    '''
    job = await db.get(Job, job_id)

    if not job:
        raise HTTPException(404, "Job not found")

    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(job, k, v)

    job.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(job)

    return job
