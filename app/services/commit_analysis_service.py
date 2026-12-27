"""High-level orchestration for repository analysis, commit details, and file hotspots."""

from __future__ import annotations

import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from app.schemas.git_analysis import (
    CoChangedFile,
    CommitDetailResponse,
    CommitSummary,
    FileHotspot,
    FileHotspotsResponse,
    RepoAnalysisResponse,
    RepoValidationResponse,
    RiskAssessment,
    TimelinePoint,
)
from app.services.git_service import (
    DEFAULT_MAX_DIFF_BYTES,
    GitServiceError,
    HistoryIndex,
    RawCommitRecord,
    count_commits,
    directory_of,
    get_commit_diff,
    get_commit_files_with_statuses,
    get_head_info,
    get_history_index,
    list_branches,
    subsystem_of,
    validate_ref,
    validate_repo_path,
    validate_sha,
)
from app.services.risk_service import MODEL_LIMITATIONS, score_metrics, score_metrics_batch
from jit.artifacts import Scorer

LARGE_COMMIT_CHURN = 500
LARGE_COMMIT_FILES = 15
BROAD_ARCH_SUBSYSTEMS = 3
BROAD_ARCH_DIRS = 5


def _iso_utc(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def _build_unusual_flags(rec: RawCommitRecord, risk: RiskAssessment | None) -> tuple[bool, bool, list[str]]:
    churn = sum(f.added + f.deleted for f in rec.files)
    nf = len(rec.files)
    dirs = {f.directory for f in rec.files}
    subsystems = {f.subsystem for f in rec.files}

    is_large = churn >= LARGE_COMMIT_CHURN or nf >= LARGE_COMMIT_FILES
    is_broad = len(subsystems) >= BROAD_ARCH_SUBSYSTEMS or len(dirs) >= BROAD_ARCH_DIRS
    flags: list[str] = []
    if is_large:
        flags.append("large_commit")
    if is_broad:
        flags.append("broad_architectural_change")
    if rec.is_merge:
        flags.append("merge_commit")
    if rec.metrics and rec.metrics.aexp < 5 and is_large:
        flags.append("large_commit_by_new_contributor")
    if rec.metrics and rec.metrics.ent >= 2.5:
        flags.append("high_entropy_change")
    if risk and risk.risk_level == "high":
        flags.append("high_model_risk_score")
    return is_large, is_broad, flags


def _to_commit_summary(rec: RawCommitRecord, risk: RiskAssessment | None) -> CommitSummary:
    added = sum(f.added for f in rec.files)
    deleted = sum(f.deleted for f in rec.files)
    is_large, is_broad, flags = _build_unusual_flags(rec, risk)
    return CommitSummary(
        sha=rec.sha,
        short_sha=rec.sha[:7],
        author_name=rec.author_name,
        author_email=rec.author_email,
        committer_name=rec.committer_name,
        committer_email=rec.committer_email,
        commit_date=_iso_utc(rec.commit_timestamp or rec.author_timestamp),
        commit_timestamp=rec.commit_timestamp or rec.author_timestamp,
        message_subject=rec.subject,
        message_body=rec.body,
        parents=list(rec.parents),
        refs=list(rec.refs),
        is_merge=rec.is_merge,
        files_changed=list(rec.files),
        lines_added=added,
        lines_deleted=deleted,
        commit_size=added + deleted,
        directories_affected=sorted({f.directory for f in rec.files}),
        subsystems_affected=sorted({f.subsystem for f in rec.files}),
        is_large=is_large,
        is_broad_architectural=is_broad,
        unusual_flags=flags,
        metrics=rec.metrics,
        metrics_note=rec.metrics_note,
        risk=risk,
    )


def _score_records(
    records: list[RawCommitRecord],
    scorer: Scorer,
    metadata: dict,
) -> dict[str, RiskAssessment]:
    to_score = [r for r in records if r.metrics is not None]
    if not to_score:
        return {}
    assessments = score_metrics_batch([r.metrics for r in to_score if r.metrics is not None], scorer, metadata)
    return {r.sha: a for r, a in zip(to_score, assessments)}


def _compute_file_hotspots(
    commits: list[CommitSummary],
    limit: int = 50,
) -> list[FileHotspot]:
    """Compute ranked file-level hotspots from analyzed commits (historical correlation)."""
    if not commits:
        return []
    now_ts = max(c.commit_timestamp for c in commits)
    stats: dict[str, dict] = {}
    co_change: dict[str, Counter[str]] = {}

    for c in commits:
        paths = [f.path for f in c.files_changed]
        path_set = set(paths)
        for f in c.files_changed:
            entry = stats.setdefault(
                f.path,
                {
                    "change_frequency": 0,
                    "total_added": 0,
                    "total_deleted": 0,
                    "contributors": set(),
                    "last_ts": 0,
                    "risk_scores": [],
                    "high_risk": 0,
                    "risky": 0,
                    "unfamiliar_touches": 0,
                },
            )
            entry["change_frequency"] += 1
            entry["total_added"] += f.added
            entry["total_deleted"] += f.deleted
            entry["contributors"].add(c.author_email)
            entry["last_ts"] = max(entry["last_ts"], c.commit_timestamp)
            if c.risk is not None:
                entry["risk_scores"].append(c.risk.risk_score)
                if c.risk.risk_level == "high":
                    entry["high_risk"] += 1
                if c.risk.is_risky:
                    entry["risky"] += 1
            if c.metrics is not None and (c.metrics.aexp < 5 or (c.metrics.ns == 1 and c.metrics.asexp < 2)):
                entry["unfamiliar_touches"] += 1

        if 2 <= len(path_set) <= 40:
            for p in path_set:
                ctr = co_change.setdefault(p, Counter())
                for other in path_set:
                    if other != p:
                        ctr[other] += 1

    max_freq = max(s["change_frequency"] for s in stats.values()) or 1
    max_churn = max((s["total_added"] + s["total_deleted"]) for s in stats.values()) or 1
    max_contribs = max(len(s["contributors"]) for s in stats.values()) or 1

    hotspots: list[FileHotspot] = []
    for path, s in stats.items():
        churn = s["total_added"] + s["total_deleted"]
        scores = s["risk_scores"]
        avg_risk = round(sum(scores) / len(scores), 4) if scores else None
        max_risk = round(max(scores), 4) if scores else None
        days_since = round(max(0, now_ts - s["last_ts"]) / 86400.0, 2) if s["last_ts"] else None

        norm_freq = s["change_frequency"] / max_freq
        norm_churn = churn / max_churn
        norm_contribs = len(s["contributors"]) / max_contribs
        norm_risk = avg_risk if avg_risk is not None else 0.0
        hotspot_score = round(
            100.0 * (0.35 * norm_freq + 0.25 * norm_churn + 0.15 * norm_contribs + 0.25 * norm_risk),
            2,
        )

        indicators: list[str] = []
        if s["change_frequency"] >= max(3, int(max_freq * 0.6)):
            indicators.append("high_change_frequency")
        if churn >= 500:
            indicators.append("large_cumulative_churn")
        if len(s["contributors"]) >= 3:
            indicators.append("multiple_contributors")
        if s["high_risk"] > 0:
            indicators.append("associated_with_high_risk_commits")
        if s["unfamiliar_touches"] > 0:
            indicators.append("modified_by_unfamiliar_contributors")

        top_co = [
            CoChangedFile(path=p, co_change_count=cnt)
            for p, cnt in co_change.get(path, Counter()).most_common(5)
        ]

        hotspots.append(
            FileHotspot(
                path=path,
                directory=directory_of(path),
                subsystem=subsystem_of(path),
                change_frequency=s["change_frequency"],
                total_added=s["total_added"],
                total_deleted=s["total_deleted"],
                total_churn=churn,
                contributor_count=len(s["contributors"]),
                contributors=sorted(s["contributors"]),
                last_modified=_iso_utc(s["last_ts"]) if s["last_ts"] else None,
                days_since_last_change=days_since,
                high_risk_commit_count=s["high_risk"],
                risky_commit_count=s["risky"],
                avg_risk_score=avg_risk,
                max_risk_score=max_risk,
                hotspot_score=hotspot_score,
                risk_indicators=indicators,
                co_changed_files=top_co,
            )
        )

    hotspots.sort(key=lambda h: (-h.hotspot_score, -h.change_frequency, -h.total_churn, h.path))
    return hotspots[:limit]


def validate_repository(raw_path: str) -> RepoValidationResponse:
    repo_root = validate_repo_path(raw_path)
    head_sha, branch, is_empty = get_head_info(repo_root, "HEAD")
    branches = list_branches(repo_root)
    total_commits = count_commits(repo_root, "HEAD") if not is_empty else 0
    return RepoValidationResponse(
        valid=True,
        path=raw_path.strip(),
        repo_root=str(repo_root),
        name=repo_root.name,
        is_empty=is_empty,
        current_branch=branch,
        head_sha=head_sha,
        branch_count=len(branches),
        branches=branches,
        total_commit_count=total_commits,
    )


def analyze_repository(
    raw_path: str,
    scorer: Scorer,
    metadata: dict,
    *,
    branch: str | None = None,
    max_commits: int = 200,
    refresh: bool = False,
) -> RepoAnalysisResponse:
    t0 = time.perf_counter()
    repo_root = validate_repo_path(raw_path)
    safe_ref = validate_ref(branch)
    branches = list_branches(repo_root)
    index, cache_hit = get_history_index(repo_root, safe_ref, refresh=refresh)

    total_history = len(index.commits_chrono)
    recent_records = list(reversed(index.commits_chrono[-max_commits:])) if total_history else []
    risk_map = _score_records(recent_records, scorer, metadata)
    summaries = [_to_commit_summary(r, risk_map.get(r.sha)) for r in recent_records]

    scores = [c.risk.risk_score for c in summaries if c.risk is not None]
    high = sum(1 for c in summaries if c.risk and c.risk.risk_level == "high")
    med = sum(1 for c in summaries if c.risk and c.risk.risk_level == "medium")
    low = sum(1 for c in summaries if c.risk and c.risk.risk_level == "low")
    unscored = sum(1 for c in summaries if c.risk is None)
    above_thresh = sum(1 for c in summaries if c.risk and c.risk.is_risky)
    contributors = {c.author_email for c in summaries}

    timeline = [
        TimelinePoint(
            sha=c.sha,
            short_sha=c.short_sha,
            commit_date=c.commit_date,
            commit_timestamp=c.commit_timestamp,
            author_name=c.author_name,
            author_email=c.author_email,
            message_subject=c.message_subject,
            commit_size=c.commit_size,
            files_changed_count=len(c.files_changed),
            risk_score=c.risk.risk_score if c.risk else None,
            risk_level=c.risk.risk_level if c.risk else None,
            is_risky=c.risk.is_risky if c.risk else None,
        )
        for c in reversed(summaries)
    ]

    hotspots = _compute_file_hotspots(summaries, limit=50)

    return RepoAnalysisResponse(
        repo_root=str(repo_root),
        repo_name=repo_root.name,
        branch_or_ref=safe_ref,
        head_sha=index.head_sha,
        is_empty=index.head_sha is None,
        total_commits_in_history=total_history,
        commits_analyzed=len(summaries),
        high_risk_count=high,
        medium_risk_count=med,
        low_risk_count=low,
        unscored_count=unscored,
        risky_above_threshold_count=above_thresh,
        avg_risk_score=round(sum(scores) / len(scores), 4) if scores else None,
        contributors_count=len(contributors),
        large_commit_count=sum(1 for c in summaries if c.is_large),
        broad_architectural_count=sum(1 for c in summaries if c.is_broad_architectural),
        branches=branches,
        commits=summaries,
        file_hotspots=hotspots,
        timeline=timeline,
        model_version=str(metadata["model_version"]),
        threshold=float(metadata["threshold"]),
        model_limitations=list(MODEL_LIMITATIONS),
        analysis_cached=cache_hit,
        scan_time_ms=int((time.perf_counter() - t0) * 1000),
    )


def get_commit_detail(
    raw_path: str,
    sha: str,
    scorer: Scorer,
    metadata: dict,
    *,
    branch: str | None = None,
    max_diff_bytes: int = DEFAULT_MAX_DIFF_BYTES,
) -> CommitDetailResponse:
    repo_root = validate_repo_path(raw_path)
    safe_ref = validate_ref(branch)
    safe_sha = validate_sha(sha)
    index, _ = get_history_index(repo_root, safe_ref)

    rec = index.by_sha.get(safe_sha)
    if rec is None:
        matches = [r for k, r in index.by_sha.items() if k.startswith(safe_sha.lower())]
        if len(matches) == 1:
            rec = matches[0]
        elif len(matches) > 1:
            raise GitServiceError(f"Ambiguous short SHA: {safe_sha}", status_code=400)
        else:
            raise GitServiceError(f"Commit not found in {safe_ref}: {safe_sha}", status_code=404)

    detailed_files = get_commit_files_with_statuses(repo_root, rec.sha, rec.is_merge)
    risk = score_metrics(rec.metrics, scorer, metadata) if rec.metrics is not None else None
    summary = _to_commit_summary(rec, risk)
    summary.files_changed = detailed_files

    diff_text, truncated, total_bytes = get_commit_diff(
        repo_root, rec.sha, is_merge=rec.is_merge, max_bytes=max_diff_bytes
    )

    return CommitDetailResponse(
        **summary.model_dump(),
        repo_root=str(repo_root),
        parent_compared=rec.parents[0] if rec.parents else None,
        diff=diff_text,
        diff_truncated=truncated,
        diff_total_bytes=total_bytes,
    )


def get_file_hotspots(
    raw_path: str,
    scorer: Scorer,
    metadata: dict,
    *,
    branch: str | None = None,
    max_commits: int = 200,
    limit: int = 50,
) -> FileHotspotsResponse:
    repo_root = validate_repo_path(raw_path)
    safe_ref = validate_ref(branch)
    index, _ = get_history_index(repo_root, safe_ref)
    recent_records = list(reversed(index.commits_chrono[-max_commits:])) if index.commits_chrono else []
    risk_map = _score_records(recent_records, scorer, metadata)
    summaries = [_to_commit_summary(r, risk_map.get(r.sha)) for r in recent_records]
    hotspots = _compute_file_hotspots(summaries, limit=limit)
    return FileHotspotsResponse(
        repo_root=str(repo_root),
        branch_or_ref=safe_ref,
        commits_considered=len(summaries),
        hotspots=hotspots,
    )
