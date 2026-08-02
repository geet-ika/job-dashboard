from pydantic import BaseModel
from datetime import datetime

class JobSearchRequest(BaseModel):
    title: str
    location: str
    keywords: str | None = None
    remote_only: bool = False
    score_results: bool = True
    min_score: int = 0

class JobSearchResult(BaseModel):
    company: str
    title: str
    location: str | None
    salary: str | None
    jd_text: str
    link: str | None
    job_id: str | None
    source: str
    posted_date: datetime | str | None
    fit_score: int | None = None

class JobSearchResponse(BaseModel):
    results: list[JobSearchResult]
    total: int
    errors: list[str]
