from app.models import Job, Profile
from app.models.settings import Settings
from app.services.db import get_session
from app.services import claude, job_aggregator
from app.schemas import JobIn, JobOut, JobUpdate
from app.schemas.job_search import JobSearchRequest, JobSearchResponse
from app.enums.statuses import Statuses
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.utils.http_utils import httpUtils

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
    if body.score_results:
        cfg = await Settings.get_or_create(db)
        if not cfg.api_key:
            raise httpUtils.create_exception_result("Anthropic API key not configured. Add it in Settings.")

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
    try:
        job = Job(**body.model_dump())

        db.add(job)

        await db.commit()
        await db.refresh(job)

        return job
    except Exception as error:
        raise httpUtils.create_exception_result(error)

@router.delete("/{job_id}", status_code=204)
async def delete_job(job_id: int, db: AsyncSession = Depends(get_session)):
    '''
    Deletes a job by ID
    '''
    job = await db.get(Job, job_id)

    if not job:
        raise httpUtils.create_not_found_result("Job not found")

    try:
        await db.delete(job)
        await db.commit()

    except Exception as error:
        raise httpUtils.create_exception_result(error)

@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: int, db: AsyncSession = Depends(get_session)):
    '''
    Retrieves a single jobs
    '''
    job = await db.get(Job, job_id)

    if not job:
        raise httpUtils.create_not_found_result("Job not found")

    return job

@router.get("", response_model=list[JobOut])
async def list_jobs(db: AsyncSession = Depends(get_session)):
    '''
    Retrieves all jobs in the database
    '''
    try:
        result = await db.execute(
            select(Job).order_by(
                Job.created_at.desc()
            )
        )

        return result.scalars().all()
    except Exception as error:
        raise httpUtils.create_exception_result(error)

@router.post("/{job_id}/score", response_model=JobOut)
async def score_job(job_id: int, db: AsyncSession = Depends(get_session)):
    '''
    Scores a job's fit using Claude and advances status from sourced to reviewed
    '''
    job = await db.get(Job, job_id)
    if not job:
        raise httpUtils.create_not_found_result("Job not found")
    if not job.jd_text or not job.jd_text.strip():
        raise httpUtils.create_exception_result("Job missing description to score with")

    cfg = await Settings.get_or_create(db)
    if not cfg.api_key:
        raise httpUtils.create_exception_result("Anthropic API key not configured. Add it in Settings.")

    try:
        result = await db.execute(select(Profile).limit(1))
        profile = result.scalar_one_or_none()

        score = await claude.score_job(
            job.jd_text,
            profile.to_string() if profile else "(no profile on file)",
            api_key=cfg.api_key,
            model=cfg.model_score,
        )

        job.save_score(score)

        await db.commit()
        await db.refresh(job)

        return job
    except Exception as error:
        raise httpUtils.create_exception_result(error)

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
    cfg = await Settings.get_or_create(db)
    if not cfg.api_key:
        raise httpUtils.create_exception_result("Anthropic API key not configured. Add it in Settings.")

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
            score = await claude.score_job(
                job.jd_text,
                profile_text,
                api_key=cfg.api_key,
                model=cfg.model_score,
            )
            job.save_score(score)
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
        raise httpUtils.create_not_found_result("Job not found")

    if body.status is not None:
        order = [s.value for s in Statuses]
        # < (not <=) allows same-status PATCH, which is a no-op update
        if order.index(body.status) < order.index(job.status):
            raise httpUtils.create_unprocessable_result("Cannot move job backward in pipeline")

    try:
        job.update_all(body)

        await db.commit()
        await db.refresh(job)

        return job
    except Exception as error:
        raise httpUtils.create_exception_result(error)
