import pytest
from app.schemas.job_search import JobSearchRequest, JobSearchResult, JobSearchResponse

def test_job_search_request_valid():
    """Validate JobSearchRequest schema"""
    req = JobSearchRequest(
        title="software engineer",
        location="remote",
        keywords="python",
        remote_only=True
    )
    assert req.title == "software engineer"
    assert req.remote_only is True

def test_job_search_request_minimal():
    """Allow optional fields"""
    req = JobSearchRequest(title="engineer", location="SF")
    assert req.keywords is None
    assert req.remote_only is False

def test_job_search_result_schema():
    """Validate JobSearchResult schema"""
    result = JobSearchResult(
        company="Acme",
        title="Engineer",
        location="Remote",
        salary="$120k - $150k",
        jd_text="Description",
        link="https://example.com/job/123",
        job_id="123",
        source="remoteok",
        posted_date="2026-06-28",
        fit_score=85
    )
    assert result.fit_score == 85
    assert result.source == "remoteok"

def test_job_search_response_schema():
    """Validate JobSearchResponse schema"""
    response = JobSearchResponse(
        results=[],
        total=0,
        errors=[]
    )
    assert response.total == 0
