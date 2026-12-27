"""History routes for persisted repositories and analysis runs."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.database.repository_store import (
    delete_analysis_run,
    get_analysis_run_detail,
    list_analysis_runs,
    list_repositories,
)
from app.schemas.history import AnalysisRunDetail, AnalysisRunSummary, RepositoryRecord

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("/repositories", response_model=list[RepositoryRecord])
def history_repositories() -> list[RepositoryRecord]:
    return list_repositories()


@router.get("/runs", response_model=list[AnalysisRunSummary])
def history_runs(
    repo_root: str | None = Query(default=None, max_length=1024),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[AnalysisRunSummary]:
    return list_analysis_runs(repo_root=repo_root, limit=limit)


@router.get("/runs/{analysis_id}", response_model=AnalysisRunDetail)
def history_run_detail(analysis_id: str) -> AnalysisRunDetail:
    detail = get_analysis_run_detail(analysis_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Analysis run not found: {analysis_id}")
    return detail


@router.delete("/runs/{analysis_id}")
def history_delete_run(analysis_id: str) -> dict:
    deleted = delete_analysis_run(analysis_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Analysis run not found: {analysis_id}")
    return {"deleted": True, "analysis_id": analysis_id}
