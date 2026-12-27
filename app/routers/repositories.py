"""Repository validation, branch inspection, and full analysis routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.database.repository_store import save_analysis_run
from app.schemas.git_analysis import (
    BranchInfo,
    ClonedRepoItem,
    RepoAnalyzeRequest,
    RepoAnalysisResponse,
    RepoCloneRequest,
    RepoCloneResponse,
    RepoPathRequest,
    RepoValidationResponse,
)
from app.services.commit_analysis_service import analyze_repository, validate_repository
from app.services.git_service import (
    GitServiceError,
    clone_remote_repository,
    list_branches,
    list_cloned_repositories,
    validate_repo_path,
)

router = APIRouter(prefix="/api/repositories", tags=["repositories"])


@router.post("/validate", response_model=RepoValidationResponse)
def validate_repo(payload: RepoPathRequest) -> RepoValidationResponse:
    try:
        return validate_repository(payload.path)
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/cloned", response_model=list[ClonedRepoItem])
def get_cloned_repos() -> list[ClonedRepoItem]:
    return [
        ClonedRepoItem(name=name, local_path=path, current_branch=branch)
        for name, path, branch in list_cloned_repositories()
    ]


@router.post("/clone", response_model=RepoCloneResponse)
def clone_repo(payload: RepoCloneRequest) -> RepoCloneResponse:
    try:
        local_path, normalized_url, already_existed, updated = clone_remote_repository(
            payload.url,
            update_if_exists=payload.update_if_exists,
            depth=payload.depth,
        )
        return RepoCloneResponse(
            url=normalized_url,
            local_path=str(local_path),
            name=local_path.name,
            already_existed=already_existed,
            updated=updated,
            clone_depth=payload.depth,
        )
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/branches", response_model=list[BranchInfo])
def repo_branches(path: str = Query(..., min_length=1, max_length=1024)) -> list[BranchInfo]:
    try:
        root = validate_repo_path(path)
        return list_branches(root)
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/analyze", response_model=RepoAnalysisResponse)
def analyze_repo(payload: RepoAnalyzeRequest, request: Request) -> RepoAnalysisResponse:
    try:
        result = analyze_repository(
            payload.path,
            request.app.state.model,
            request.app.state.metadata,
            branch=payload.branch,
            max_commits=payload.max_commits,
            refresh=payload.refresh,
        )
        if not result.is_empty:
            result.analysis_id = save_analysis_run(result)
        return result
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
