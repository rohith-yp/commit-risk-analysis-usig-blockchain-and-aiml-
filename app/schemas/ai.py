"""Pydantic schemas for consent-gated, secret-redacted Groq AI commit explanations."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class AiStatusResponse(BaseModel):
    configured: bool
    provider: str = "groq"
    model: str
    max_diff_bytes: int
    consent_required: bool = True


class AiConfigureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str = Field(min_length=10, max_length=256)
    model: str | None = Field(default=None, max_length=128)


class AiExplainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=1024)
    sha: str = Field(min_length=4, max_length=64)
    branch: str | None = Field(default=None, max_length=256)
    consent_external_processing: bool = Field(
        default=False,
        description="Explicit user consent required before sending a redacted diff to Groq.",
    )
    force_refresh: bool = Field(default=False)


class AiExplanationResponse(BaseModel):
    repo_root: str
    commit_sha: str
    model_name: str
    prompt_version: str
    cached: bool = False
    redacted_secrets_count: int = 0
    diff_truncated: bool = False
    diff_bytes_sent: int = 0
    commit_summary: str
    main_changes: list[str] = Field(default_factory=list)
    potential_impact: str
    risk_indicators: list[str] = Field(default_factory=list)
    files_requiring_review: list[str] = Field(default_factory=list)
    suggested_commit_message: str
    limitations_and_uncertainty: str
