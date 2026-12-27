"""SQLite persistence helpers for contributor profiles and anomaly records."""

from __future__ import annotations

import json
from pathlib import Path

from app.database.connection import get_connection, utc_now_iso
from app.schemas.contributors import ContributorsResponse


def save_contributors_snapshot(result: ContributorsResponse, db_path: Path | None = None) -> None:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        repo = conn.execute(
            "SELECT id FROM repositories WHERE repo_root = ?",
            (result.repo_root,),
        ).fetchone()
        if not repo:
            cur = conn.execute(
                """
                INSERT INTO repositories (repo_root, name, current_branch, total_commits, last_analyzed_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (result.repo_root, Path(result.repo_root).name, result.branch_or_ref, result.commits_analyzed, now, now),
            )
            repo_id = int(cur.lastrowid)
        else:
            repo_id = int(repo["id"])

        # Replace latest snapshot for this repo to avoid unbounded duplicate rows on repeated views
        conn.execute("DELETE FROM contributor_profiles WHERE repository_id = ? AND analysis_run_id IS NULL", (repo_id,))
        conn.execute("DELETE FROM anomaly_records WHERE repository_id = ? AND analysis_run_id IS NULL", (repo_id,))

        for p in result.contributors:
            conn.execute(
                """
                INSERT INTO contributor_profiles (
                    repository_id, analysis_run_id, canonical_email, display_name, aliases_json,
                    commit_count, total_added, total_deleted, avg_commit_size, subsystems_json,
                    active_span_days, updated_at
                ) VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    repo_id, p.canonical_email, p.display_name, json.dumps(p.aliases),
                    p.commit_count, p.total_added, p.total_deleted, p.avg_commit_size,
                    json.dumps(p.frequent_subsystems), p.active_span_days, now,
                ),
            )

        for a in result.anomalies:
            conn.execute(
                """
                INSERT INTO anomaly_records (
                    repository_id, analysis_run_id, contributor_email, commit_sha, anomaly_type,
                    severity, anomaly_score, baseline_summary, deviation_summary, explanation,
                    confidence_note, detected_at
                ) VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    repo_id, a.contributor_email, a.commit_sha, a.anomaly_type, a.severity,
                    a.anomaly_score, a.baseline_summary, a.deviation_summary, a.explanation,
                    a.confidence_note, now,
                ),
            )
