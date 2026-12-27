"""File-level risk analysis and hotspot routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.schemas.git_analysis import FileHotspotsResponse
from app.services.commit_analysis_service import get_file_hotspots
from app.services.git_service import GitServiceError

router = APIRouter(prefix="/api/files", tags=["files"])


@router.get("/hotspots", response_model=FileHotspotsResponse)
def file_hotspots(
    request: Request,
    path: str = Query(..., min_length=1, max_length=1024),
    branch: str | None = Query(default=None, max_length=256),
    max_commits: int = Query(default=200, ge=1, le=2000),
    limit: int = Query(default=50, ge=1, le=500),
) -> FileHotspotsResponse:
    try:
        return get_file_hotspots(
            path,
            request.app.state.model,
            request.app.state.metadata,
            branch=branch,
            max_commits=max_commits,
            limit=limit,
        )
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
