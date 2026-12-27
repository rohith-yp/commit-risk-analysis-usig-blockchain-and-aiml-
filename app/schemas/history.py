"""Pydantic schemas for persisted SQLite analysis history."""

from __future__ import annotations

from pydantic import BaseModel, Field


class RepositoryRecord(BaseModel):
    id: int
    repo_root: str
    name: str
    current_branch: str | None = None
    head_sha: str | None = None
    total_commits: int = 0
    last_analyzed_at: str | None = None
    analysis_run_count: int = 0


class AnalysisRunSummary(BaseModel):
    analysis_id: str
    repo_root: str
    repo_name: str
    branch_or_ref: str
    head_sha: str | None = None
    commits_analyzed: int
    high_risk_count: int
    medium_risk_count: int
    low_risk_count: int
    avg_risk_score: float | None = None
    contributors_count: int
    model_version: str
    threshold: float
    analyzed_at: str
    report_sha256: str | None = None
    blockchain_tx_hash: str | None = None


class CommitHistoryItem(BaseModel):
    commit_sha: str
    short_sha: str
    author_name: str
    author_email: str
    commit_date: str
    message_subject: str
    lines_added: int
    lines_deleted: int
    commit_size: int
    files_changed_count: int
    risk_score: float | None = None
    risk_level: str | None = None
    is_risky: bool | None = None
    unusual_flags: list[str] = Field(default_factory=list)


class FileHistoryItem(BaseModel):
    path: str
    directory: str
    subsystem: str
    change_frequency: int
    total_churn: int
    contributor_count: int
    hotspot_score: float
    avg_risk_score: float | None = None
    risk_indicators: list[str] = Field(default_factory=list)


class AnalysisRunDetail(AnalysisRunSummary):
    commits: list[CommitHistoryItem] = Field(default_factory=list)
    file_hotspots: list[FileHistoryItem] = Field(default_factory=list)
