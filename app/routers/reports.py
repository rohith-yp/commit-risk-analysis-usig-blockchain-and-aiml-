"""CommitHub downloadable Audit PDF report endpoint."""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from app.services.commit_analysis_service import analyze_repository
from app.services.contributor_service import analyze_contributors
from app.services.git_service import GitServiceError
from app.services.report_service import ReportGenerationError, render_audit_pdf

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/audit-pdf")
def download_audit_pdf(
    request: Request,
    path: str = Query(..., min_length=1, max_length=1024),
    branch: str | None = Query(default=None, max_length=256),
    max_commits: int = Query(default=100, ge=1, le=500),
) -> Response:
    try:
        analysis = analyze_repository(
            path,
            request.app.state.model,
            request.app.state.metadata,
            branch=branch,
            max_commits=max_commits,
        )
        contributors = analyze_contributors(path, branch=branch, max_commits=max_commits)
        pdf_bytes = render_audit_pdf(analysis, contributors)
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ReportGenerationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", analysis.repo_name).strip("_") or "repository"
    filename = f"commithub-audit-{safe_name}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
