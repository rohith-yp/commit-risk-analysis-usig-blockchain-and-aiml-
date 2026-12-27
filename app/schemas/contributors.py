"""Pydantic schemas for contributor attribution and statistical behavioural anomaly detection."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ContributorProfile(BaseModel):
    canonical_email: str
    display_name: str
    aliases: list[str] = Field(default_factory=list)
    commit_count: int
    files_modified: int
    total_added: int
    total_deleted: int
    avg_commit_size: float
    median_commit_size: float
    avg_files_per_commit: float
    frequent_subsystems: dict[str, int] = Field(default_factory=dict)
    active_span_days: float
    commits_per_week: float
    first_commit_date: str
    last_commit_date: str
    collaborators: list[str] = Field(default_factory=list)
    anomaly_count: int = 0
    baseline_note: str


class AnomalyRecord(BaseModel):
    contributor_email: str
    contributor_name: str
    commit_sha: str
    short_sha: str
    commit_date: str
    message_subject: str
    anomaly_type: str
    severity: str = Field(description="info, medium, or high")
    anomaly_score: float = Field(ge=0.0, le=100.0)
    method: str = Field(description="robust_zscore, iqr, subsystem_baseline, cadence, or hotspot_ownership")
    baseline_summary: str
    deviation_summary: str
    explanation: str
    confidence_note: str


class ContributorsResponse(BaseModel):
    repo_root: str
    branch_or_ref: str
    commits_analyzed: int
    mailmap_applied: bool
    contributors: list[ContributorProfile] = Field(default_factory=list)
    anomalies: list[AnomalyRecord] = Field(default_factory=list)
    identity_disclaimer: str
    anomaly_disclaimer: str
