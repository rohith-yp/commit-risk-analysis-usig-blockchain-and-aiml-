"""AI commit explanation routes (consent-gated server-side Groq integration)."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from app.schemas.ai import (
    AiConfigureRequest,
    AiExplainRequest,
    AiExplanationResponse,
    AiStatusResponse,
)
from app.services.commit_analysis_service import get_commit_detail
from app.services.git_service import GitServiceError
from app.services.groq_service import (
    DEFAULT_GROQ_MODEL,
    GroqServiceError,
    explain_commit,
    get_groq_status,
)

router = APIRouter(prefix="/api/ai", tags=["ai"])

_ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"


def _upsert_env_file(updates: dict[str, str], env_path: Path | None = None) -> None:
    target = env_path or _ENV_FILE
    lines: list[str] = []
    if target.is_file():
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    remaining = dict(updates)
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if "=" in stripped and not stripped.startswith("#"):
            k = stripped.split("=", 1)[0].strip()
            if k in remaining:
                new_lines.append(f"{k}={remaining.pop(k)}")
                continue
        new_lines.append(line)
    for k, v in remaining.items():
        new_lines.append(f"{k}={v}")
    target.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


@router.get("/status", response_model=AiStatusResponse)
def ai_status() -> AiStatusResponse:
    return get_groq_status()


@router.post("/configure", response_model=AiStatusResponse)
def ai_configure(payload: AiConfigureRequest, request: Request) -> AiStatusResponse:
    """Save GROQ_API_KEY into local gitignored .env (loopback clients only; never echoed back)."""
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(
            status_code=403,
            detail="Groq key configuration via API is restricted to localhost.",
        )
    key = payload.api_key.strip()
    if any(ch in key for ch in ("\r", "\n")):
        raise HTTPException(status_code=400, detail="Invalid API key format.")
    updates = {"GROQ_API_KEY": key}
    os.environ["GROQ_API_KEY"] = key
    if payload.model and payload.model.strip():
        model = payload.model.strip()
        if any(ch in model for ch in ("\r", "\n")):
            raise HTTPException(status_code=400, detail="Invalid model name.")
        updates["GROQ_MODEL"] = model
        os.environ["GROQ_MODEL"] = model
    elif "GROQ_MODEL" not in os.environ:
        os.environ["GROQ_MODEL"] = DEFAULT_GROQ_MODEL
    _upsert_env_file(updates)
    return get_groq_status()


@router.post("/explain", response_model=AiExplanationResponse)
def ai_explain(payload: AiExplainRequest, request: Request) -> AiExplanationResponse:
    try:
        detail = get_commit_detail(
            payload.path,
            payload.sha,
            request.app.state.model,
            request.app.state.metadata,
            branch=payload.branch,
        )
        return explain_commit(
            detail,
            consent_external_processing=payload.consent_external_processing,
            force_refresh=payload.force_refresh,
        )
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except GroqServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
