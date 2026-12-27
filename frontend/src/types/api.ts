export type PageId =
  | 'overview'
  | 'repository'
  | 'commits'
  | 'hotspots'
  | 'contributors'
  | 'ai'
  | 'timeline'
  | 'blockchain'
  | 'history'
  | 'settings';

export interface HealthResponse {
  status: string;
  model_version: string;
}

export interface BranchInfo {
  name: string;
  is_current: boolean;
  commit_sha: string | null;
  is_remote: boolean;
}

export interface RepoValidationResponse {
  valid: boolean;
  path: string;
  repo_root: string;
  name: string;
  is_empty: boolean;
  current_branch: string | null;
  head_sha: string | null;
  branch_count: number;
  branches: BranchInfo[];
  total_commit_count: number;
}

export interface FileChangeDetail {
  path: string;
  old_path: string | null;
  status: string;
  added: number;
  deleted: number;
  is_binary: boolean;
  directory: string;
  subsystem: string;
}

export interface CommitMetricValues {
  la: number;
  ld: number;
  nf: number;
  nd: number;
  ns: number;
  ent: number;
  ndev: number;
  age: number;
  nuc: number;
  aexp: number;
  arexp: number;
  asexp: number;
}

export interface RiskIndicator {
  code: string;
  severity: 'info' | 'medium' | 'high' | string;
  message: string;
  metric: string | null;
  value: number | string | null;
}

export interface RiskAssessment {
  risk_score: number;
  is_risky: boolean;
  risk_level: 'low' | 'medium' | 'high' | string;
  threshold: number;
  model_version: string;
  explanation_method: string;
  risk_indicators: RiskIndicator[];
  model_limitations: string[];
}

export interface CommitSummary {
  sha: string;
  short_sha: string;
  author_name: string;
  author_email: string;
  committer_name: string;
  committer_email: string;
  commit_date: string;
  commit_timestamp: number;
  message_subject: string;
  message_body: string;
  parents: string[];
  refs: string[];
  is_merge: boolean;
  files_changed: FileChangeDetail[];
  lines_added: number;
  lines_deleted: number;
  commit_size: number;
  directories_affected: string[];
  subsystems_affected: string[];
  is_large: boolean;
  is_broad_architectural: boolean;
  unusual_flags: string[];
  metrics: CommitMetricValues | null;
  metrics_note: string | null;
  risk: RiskAssessment | null;
}

export interface CommitDetailResponse extends CommitSummary {
  repo_root: string;
  parent_compared: string | null;
  diff: string;
  diff_truncated: boolean;
  diff_total_bytes: number;
}

export interface TimelinePoint {
  sha: string;
  short_sha: string;
  commit_date: string;
  commit_timestamp: number;
  author_name: string;
  author_email: string;
  message_subject: string;
  commit_size: number;
  files_changed_count: number;
  risk_score: number | null;
  risk_level: string | null;
  is_risky: boolean | null;
}

export interface CoChangedFile {
  path: string;
  co_change_count: number;
}

export interface FileHotspot {
  path: string;
  directory: string;
  subsystem: string;
  change_frequency: number;
  total_added: number;
  total_deleted: number;
  total_churn: number;
  contributor_count: number;
  contributors: string[];
  last_modified: string | null;
  days_since_last_change: number | null;
  high_risk_commit_count: number;
  risky_commit_count: number;
  avg_risk_score: number | null;
  max_risk_score: number | null;
  hotspot_score: number;
  risk_indicators: string[];
  co_changed_files: CoChangedFile[];
  note: string;
}

export interface RepoAnalysisResponse {
  repo_root: string;
  repo_name: string;
  branch_or_ref: string;
  head_sha: string | null;
  is_empty: boolean;
  total_commits_in_history: number;
  commits_analyzed: number;
  high_risk_count: number;
  medium_risk_count: number;
  low_risk_count: number;
  unscored_count: number;
  risky_above_threshold_count: number;
  avg_risk_score: number | null;
  contributors_count: number;
  large_commit_count: number;
  broad_architectural_count: number;
  branches: BranchInfo[];
  commits: CommitSummary[];
  file_hotspots: FileHotspot[];
  timeline: TimelinePoint[];
  model_version: string;
  threshold: number;
  model_limitations: string[];
  analysis_cached: boolean;
  analysis_id: string | null;
  scan_time_ms?: number | null;
}

export interface AnalysisRunSummary {
  analysis_id: string;
  repo_root: string;
  repo_name: string;
  branch_or_ref: string;
  head_sha: string | null;
  commits_analyzed: number;
  high_risk_count: number;
  medium_risk_count: number;
  low_risk_count: number;
  avg_risk_score: number | null;
  contributors_count: number;
  model_version: string;
  threshold: number;
  analyzed_at: string;
  report_sha256: string | null;
  blockchain_tx_hash: string | null;
}

export interface AnalysisRunDetail extends AnalysisRunSummary {
  commits: Array<{
    commit_sha: string;
    short_sha: string;
    author_name: string;
    author_email: string;
    commit_date: string;
    message_subject: string;
    lines_added: number;
    lines_deleted: number;
    commit_size: number;
    files_changed_count: number;
    risk_score: number | null;
    risk_level: string | null;
    is_risky: boolean | null;
    unusual_flags: string[];
  }>;
  file_hotspots: Array<{
    path: string;
    directory: string;
    subsystem: string;
    change_frequency: number;
    total_churn: number;
    contributor_count: number;
    hotspot_score: number;
    avg_risk_score: number | null;
    risk_indicators: string[];
  }>;
}
