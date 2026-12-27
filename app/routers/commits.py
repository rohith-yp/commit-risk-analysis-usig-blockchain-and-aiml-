"""Commit listing, timeline, and single-commit diff/risk routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.schemas.git_analysis import CommitDetailResponse, CommitSummary, TimelinePoint
from app.services.commit_analysis_service import analyze_repository, get_commit_detail
from app.services.git_service import DEFAULT_MAX_DIFF_BYTES, GitServiceError

router = APIRouter(prefix="/api/commits", tags=["commits"])


@router.get("", response_model=list[CommitSummary])
def list_commits(
    request: Request,
    path: str = Query(..., min_length=1, max_length=1024),
    branch: str | None = Query(default=None, max_length=256),
    limit: int = Query(default=100, ge=1, le=2000),
    risk_level: str | None = Query(default=None, pattern="^(low|medium|high)$"),
) -> list[CommitSummary]:
    try:
        result = analyze_repository(
            path,
            request.app.state.model,
            request.app.state.metadata,
            branch=branch,
            max_commits=limit,
        )
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    if risk_level:
        return [c for c in result.commits if c.risk and c.risk.risk_level == risk_level]
    return result.commits


@router.get("/timeline", response_model=list[TimelinePoint])
def commits_timeline(
    request: Request,
    path: str = Query(..., min_length=1, max_length=1024),
    branch: str | None = Query(default=None, max_length=256),
    limit: int = Query(default=200, ge=1, le=2000),
) -> list[TimelinePoint]:
    try:
        result = analyze_repository(
            path,
            request.app.state.model,
            request.app.state.metadata,
            branch=branch,
            max_commits=limit,
        )
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return result.timeline


@router.get("/{sha}", response_model=CommitDetailResponse)
def commit_detail(
    sha: str,
    request: Request,
    path: str = Query(..., min_length=1, max_length=1024),
    branch: str | None = Query(default=None, max_length=256),
    max_diff_bytes: int = Query(default=DEFAULT_MAX_DIFF_BYTES, ge=1024, le=2_000_000),
) -> CommitDetailResponse:
    try:
        return get_commit_detail(
            path,
            sha,
            request.app.state.model,
            request.app.state.metadata,
            branch=branch,
            max_diff_bytes=max_diff_bytes,
        )
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
