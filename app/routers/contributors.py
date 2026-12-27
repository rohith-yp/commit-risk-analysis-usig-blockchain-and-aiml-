"""Contributor intelligence and behavioural anomaly detection routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.database.contributor_store import save_contributors_snapshot
from app.schemas.contributors import AnomalyRecord, ContributorsResponse
from app.services.contributor_service import analyze_contributors
from app.services.git_service import GitServiceError

router = APIRouter(prefix="/api/contributors", tags=["contributors"])


@router.get("", response_model=ContributorsResponse)
def get_contributors(
    path: str = Query(..., min_length=1, max_length=1024),
    branch: str | None = Query(default=None, max_length=256),
    max_commits: int = Query(default=500, ge=1, le=2000),
) -> ContributorsResponse:
    try:
        res = analyze_contributors(path, branch=branch, max_commits=max_commits)
        save_contributors_snapshot(res)
        return res
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/anomalies", response_model=list[AnomalyRecord])
def get_anomalies(
    path: str = Query(..., min_length=1, max_length=1024),
    branch: str | None = Query(default=None, max_length=256),
    max_commits: int = Query(default=500, ge=1, le=2000),
) -> list[AnomalyRecord]:
    try:
        res = analyze_contributors(path, branch=branch, max_commits=max_commits)
        return res.anomalies
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
