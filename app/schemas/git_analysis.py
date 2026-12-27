"""Pydantic schemas for Git repository intelligence, risk analysis, and file hotspots."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RepoPathRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=1024, description="Local filesystem path to a Git repository")


class RepoAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=1024, description="Local filesystem path to a Git repository")
    branch: str | None = Field(default=None, max_length=256, description="Optional branch or ref (defaults to HEAD)")
    max_commits: int = Field(default=200, ge=1, le=2000, description="Maximum recent commits to score and return")
    refresh: bool = Field(default=False, description="Bypass cached history index and re-read from Git")


class RepoCloneRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=1024, description="HTTPS Git repository URL (GitHub/GitLab/Bitbucket)")
    update_if_exists: bool = Field(default=False, description="Run git fetch/pull --ff-only if already cloned")
    depth: int | None = Field(
        default=500,
        ge=50,
        le=5000,
        description="Shallow clone depth for fast scanning (None clones full history).",
    )


class RepoCloneResponse(BaseModel):
    url: str
    local_path: str
    name: str
    already_existed: bool
    updated: bool = False
    clone_depth: int | None = None


class ClonedRepoItem(BaseModel):
    name: str
    local_path: str
    current_branch: str | None = None


class BranchInfo(BaseModel):
    name: str
    is_current: bool = False
    commit_sha: str | None = None
    is_remote: bool = False


class RepoValidationResponse(BaseModel):
    valid: bool
    path: str
    repo_root: str
    name: str
    is_empty: bool
    current_branch: str | None = None
    head_sha: str | None = None
    branch_count: int = 0
    branches: list[BranchInfo] = Field(default_factory=list)
    total_commit_count: int = 0


class FileChangeDetail(BaseModel):
    path: str
    old_path: str | None = None
    status: str = Field(description="Git status code: A, M, D, R, C, T, U, or unknown")
    added: int = 0
    deleted: int = 0
    is_binary: bool = False
    directory: str
    subsystem: str


class CommitMetricValues(BaseModel):
    la: int
    ld: int
    nf: int
    nd: int
    ns: int
    ent: float
    ndev: float
    age: float
    nuc: float
    aexp: float
    arexp: float
    asexp: float


class RiskIndicator(BaseModel):
    code: str
    severity: str = Field(description="info, medium, or high")
    message: str
    metric: str | None = None
    value: float | int | str | None = None


class RiskAssessment(BaseModel):
    risk_score: float = Field(ge=0.0, le=1.0)
    is_risky: bool
    risk_level: str = Field(description="low (<0.40), medium (0.40-0.69), or high (>=0.70)")
    threshold: float
    model_version: str
    explanation_method: str = "metric_heuristics_and_historical_evidence"
    risk_indicators: list[RiskIndicator] = Field(default_factory=list)
    model_limitations: list[str] = Field(default_factory=list)


class CommitSummary(BaseModel):
    sha: str
    short_sha: str
    author_name: str
    author_email: str
    committer_name: str
    committer_email: str
    commit_date: str
    commit_timestamp: int
    message_subject: str
    message_body: str = ""
    parents: list[str] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)
    is_merge: bool = False
    files_changed: list[FileChangeDetail] = Field(default_factory=list)
    lines_added: int = 0
    lines_deleted: int = 0
    commit_size: int = 0
    directories_affected: list[str] = Field(default_factory=list)
    subsystems_affected: list[str] = Field(default_factory=list)
    is_large: bool = False
    is_broad_architectural: bool = False
    unusual_flags: list[str] = Field(default_factory=list)
    metrics: CommitMetricValues | None = None
    metrics_note: str | None = None
    risk: RiskAssessment | None = None


class CommitDetailResponse(CommitSummary):
    repo_root: str
    parent_compared: str | None = None
    diff: str = ""
    diff_truncated: bool = False
    diff_total_bytes: int = 0


class TimelinePoint(BaseModel):
    sha: str
    short_sha: str
    commit_date: str
    commit_timestamp: int
    author_name: str
    author_email: str
    message_subject: str
    commit_size: int
    files_changed_count: int
    risk_score: float | None = None
    risk_level: str | None = None
    is_risky: bool | None = None


class CoChangedFile(BaseModel):
    path: str
    co_change_count: int


class FileHotspot(BaseModel):
    path: str
    directory: str
    subsystem: str
    change_frequency: int
    total_added: int
    total_deleted: int
    total_churn: int
    contributor_count: int
    contributors: list[str] = Field(default_factory=list)
    last_modified: str | None = None
    days_since_last_change: float | None = None
    high_risk_commit_count: int = 0
    risky_commit_count: int = 0
    avg_risk_score: float | None = None
    max_risk_score: float | None = None
    hotspot_score: float = 0.0
    risk_indicators: list[str] = Field(default_factory=list)
    co_changed_files: list[CoChangedFile] = Field(default_factory=list)
    note: str = (
        "Historical correlation only: frequent changes or high model scores do "
        "not confirm defects in this file."
    )


class FileHotspotsResponse(BaseModel):
    repo_root: str
    branch_or_ref: str
    commits_considered: int
    hotspots: list[FileHotspot] = Field(default_factory=list)


class RepoAnalysisResponse(BaseModel):
    repo_root: str
    repo_name: str
    branch_or_ref: str
    head_sha: str | None = None
    is_empty: bool = False
    total_commits_in_history: int = 0
    commits_analyzed: int = 0
    high_risk_count: int = 0
    medium_risk_count: int = 0
    low_risk_count: int = 0
    unscored_count: int = 0
    risky_above_threshold_count: int = 0
    avg_risk_score: float | None = None
    contributors_count: int = 0
    large_commit_count: int = 0
    broad_architectural_count: int = 0
    branches: list[BranchInfo] = Field(default_factory=list)
    commits: list[CommitSummary] = Field(default_factory=list)
    file_hotspots: list[FileHotspot] = Field(default_factory=list)
    timeline: list[TimelinePoint] = Field(default_factory=list)
    model_version: str
    threshold: float
    model_limitations: list[str] = Field(default_factory=list)
    analysis_cached: bool = False
    analysis_id: str | None = None
    scan_time_ms: int | None = None
