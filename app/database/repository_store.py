"""Persistence operations for repositories, analysis runs, commits, hotspots, and history."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from app.database.connection import get_connection, utc_now_iso
from app.schemas.git_analysis import RepoAnalysisResponse
from app.schemas.history import (
    AnalysisRunDetail,
    AnalysisRunSummary,
    CommitHistoryItem,
    FileHistoryItem,
    RepositoryRecord,
)


def save_analysis_run(analysis: RepoAnalysisResponse, db_path: Path | None = None) -> str:
    """Persist a completed RepoAnalysisResponse and return its generated analysis_id."""
    analysis_id = f"an-{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM repositories WHERE repo_root = ?",
            (analysis.repo_root,),
        ).fetchone()
        if existing:
            repo_id = int(existing["id"])
            conn.execute(
                """
                UPDATE repositories
                SET name = ?, current_branch = ?, head_sha = ?, total_commits = ?, last_analyzed_at = ?
                WHERE id = ?
                """,
                (
                    analysis.repo_name,
                    analysis.branch_or_ref,
                    analysis.head_sha,
                    analysis.total_commits_in_history,
                    now,
                    repo_id,
                ),
            )
        else:
            cur = conn.execute(
                """
                INSERT INTO repositories
                    (repo_root, name, current_branch, head_sha, total_commits, last_analyzed_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    analysis.repo_root,
                    analysis.repo_name,
                    analysis.branch_or_ref,
                    analysis.head_sha,
                    analysis.total_commits_in_history,
                    now,
                    now,
                ),
            )
            repo_id = int(cur.lastrowid)

        for b in analysis.branches:
            conn.execute(
                """
                INSERT INTO branches (repository_id, name, is_current, is_remote, commit_sha, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(repository_id, name, is_remote) DO UPDATE SET
                    is_current = excluded.is_current,
                    commit_sha = excluded.commit_sha,
                    updated_at = excluded.updated_at
                """,
                (repo_id, b.name, int(b.is_current), int(b.is_remote), b.commit_sha, now),
            )

        run_cur = conn.execute(
            """
            INSERT INTO analysis_runs (
                analysis_id, repository_id, branch_or_ref, head_sha, commits_analyzed,
                high_risk_count, medium_risk_count, low_risk_count, unscored_count,
                risky_above_threshold_count, avg_risk_score, contributors_count,
                large_commit_count, broad_architectural_count, model_version, threshold, analyzed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                analysis_id,
                repo_id,
                analysis.branch_or_ref,
                analysis.head_sha,
                analysis.commits_analyzed,
                analysis.high_risk_count,
                analysis.medium_risk_count,
                analysis.low_risk_count,
                analysis.unscored_count,
                analysis.risky_above_threshold_count,
                analysis.avg_risk_score,
                analysis.contributors_count,
                analysis.large_commit_count,
                analysis.broad_architectural_count,
                analysis.model_version,
                analysis.threshold,
                now,
            ),
        )
        run_id = int(run_cur.lastrowid)

        for c in analysis.commits:
            conn.execute(
                """
                INSERT INTO commit_analyses (
                    analysis_run_id, repository_id, commit_sha, short_sha, author_name, author_email,
                    commit_date, commit_timestamp, message_subject, lines_added, lines_deleted,
                    commit_size, files_changed_count, is_merge, is_large, is_broad_architectural,
                    unusual_flags_json, metrics_json, risk_score, risk_level, is_risky,
                    threshold, model_version, risk_indicators_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    repo_id,
                    c.sha,
                    c.short_sha,
                    c.author_name,
                    c.author_email,
                    c.commit_date,
                    c.commit_timestamp,
                    c.message_subject,
                    c.lines_added,
                    c.lines_deleted,
                    c.commit_size,
                    len(c.files_changed),
                    int(c.is_merge),
                    int(c.is_large),
                    int(c.is_broad_architectural),
                    json.dumps(c.unusual_flags),
                    json.dumps(c.metrics.model_dump()) if c.metrics else None,
                    c.risk.risk_score if c.risk else None,
                    c.risk.risk_level if c.risk else None,
                    int(c.risk.is_risky) if c.risk else None,
                    c.risk.threshold if c.risk else None,
                    c.risk.model_version if c.risk else None,
                    json.dumps([i.model_dump() for i in c.risk.risk_indicators]) if c.risk else "[]",
                ),
            )

        for h in analysis.file_hotspots:
            conn.execute(
                """
                INSERT INTO file_analyses (
                    analysis_run_id, repository_id, path, directory, subsystem,
                    change_frequency, total_added, total_deleted, total_churn,
                    contributor_count, high_risk_commit_count, avg_risk_score,
                    max_risk_score, hotspot_score, risk_indicators_json, co_changed_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    repo_id,
                    h.path,
                    h.directory,
                    h.subsystem,
                    h.change_frequency,
                    h.total_added,
                    h.total_deleted,
                    h.total_churn,
                    h.contributor_count,
                    h.high_risk_commit_count,
                    h.avg_risk_score,
                    h.max_risk_score,
                    h.hotspot_score,
                    json.dumps(h.risk_indicators),
                    json.dumps([cf.model_dump() for cf in h.co_changed_files]),
                ),
            )

    return analysis_id


def list_repositories(db_path: Path | None = None) -> list[RepositoryRecord]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT r.*, (SELECT COUNT(*) FROM analysis_runs ar WHERE ar.repository_id = r.id) AS run_count
            FROM repositories r
            ORDER BY COALESCE(r.last_analyzed_at, r.created_at) DESC
            """
        ).fetchall()
    return [
        RepositoryRecord(
            id=r["id"],
            repo_root=r["repo_root"],
            name=r["name"],
            current_branch=r["current_branch"],
            head_sha=r["head_sha"],
            total_commits=r["total_commits"],
            last_analyzed_at=r["last_analyzed_at"],
            analysis_run_count=r["run_count"],
        )
        for r in rows
    ]


def list_analysis_runs(
    *,
    repo_root: str | None = None,
    limit: int = 50,
    db_path: Path | None = None,
) -> list[AnalysisRunSummary]:
    query = """
        SELECT
            ar.*,
            r.repo_root,
            r.name AS repo_name,
            (SELECT ir.report_sha256 FROM integrity_reports ir
              WHERE ir.analysis_id = ar.analysis_id LIMIT 1) AS report_sha256,
            (SELECT br.tx_hash FROM blockchain_records br
              WHERE br.analysis_id = ar.analysis_id ORDER BY br.id DESC LIMIT 1) AS blockchain_tx_hash
        FROM analysis_runs ar
        JOIN repositories r ON r.id = ar.repository_id
    """
    params: list = []
    if repo_root:
        query += " WHERE r.repo_root = ?"
        params.append(repo_root)
    query += " ORDER BY ar.id DESC LIMIT ?"
    params.append(limit)

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()

    return [
        AnalysisRunSummary(
            analysis_id=row["analysis_id"],
            repo_root=row["repo_root"],
            repo_name=row["repo_name"],
            branch_or_ref=row["branch_or_ref"],
            head_sha=row["head_sha"],
            commits_analyzed=row["commits_analyzed"],
            high_risk_count=row["high_risk_count"],
            medium_risk_count=row["medium_risk_count"],
            low_risk_count=row["low_risk_count"],
            avg_risk_score=row["avg_risk_score"],
            contributors_count=row["contributors_count"],
            model_version=row["model_version"],
            threshold=row["threshold"],
            analyzed_at=row["analyzed_at"],
            report_sha256=row["report_sha256"],
            blockchain_tx_hash=row["blockchain_tx_hash"],
        )
        for row in rows
    ]


def get_analysis_run_detail(
    analysis_id: str,
    db_path: Path | None = None,
) -> AnalysisRunDetail | None:
    with get_connection(db_path) as conn:
        run = conn.execute(
            """
            SELECT ar.*, r.repo_root, r.name AS repo_name,
                (SELECT ir.report_sha256 FROM integrity_reports ir
                  WHERE ir.analysis_id = ar.analysis_id LIMIT 1) AS report_sha256,
                (SELECT br.tx_hash FROM blockchain_records br
                  WHERE br.analysis_id = ar.analysis_id ORDER BY br.id DESC LIMIT 1) AS blockchain_tx_hash
            FROM analysis_runs ar
            JOIN repositories r ON r.id = ar.repository_id
            WHERE ar.analysis_id = ?
            """,
            (analysis_id,),
        ).fetchone()
        if not run:
            return None

        commit_rows = conn.execute(
            "SELECT * FROM commit_analyses WHERE analysis_run_id = ? ORDER BY commit_timestamp DESC",
            (run["id"],),
        ).fetchall()
        file_rows = conn.execute(
            "SELECT * FROM file_analyses WHERE analysis_run_id = ? ORDER BY hotspot_score DESC",
            (run["id"],),
        ).fetchall()

    return AnalysisRunDetail(
        analysis_id=run["analysis_id"],
        repo_root=run["repo_root"],
        repo_name=run["repo_name"],
        branch_or_ref=run["branch_or_ref"],
        head_sha=run["head_sha"],
        commits_analyzed=run["commits_analyzed"],
        high_risk_count=run["high_risk_count"],
        medium_risk_count=run["medium_risk_count"],
        low_risk_count=run["low_risk_count"],
        avg_risk_score=run["avg_risk_score"],
        contributors_count=run["contributors_count"],
        model_version=run["model_version"],
        threshold=run["threshold"],
        analyzed_at=run["analyzed_at"],
        report_sha256=run["report_sha256"],
        blockchain_tx_hash=run["blockchain_tx_hash"],
        commits=[
            CommitHistoryItem(
                commit_sha=c["commit_sha"],
                short_sha=c["short_sha"],
                author_name=c["author_name"],
                author_email=c["author_email"],
                commit_date=c["commit_date"],
                message_subject=c["message_subject"],
                lines_added=c["lines_added"],
                lines_deleted=c["lines_deleted"],
                commit_size=c["commit_size"],
                files_changed_count=c["files_changed_count"],
                risk_score=c["risk_score"],
                risk_level=c["risk_level"],
                is_risky=bool(c["is_risky"]) if c["is_risky"] is not None else None,
                unusual_flags=json.loads(c["unusual_flags_json"] or "[]"),
            )
            for c in commit_rows
        ],
        file_hotspots=[
            FileHistoryItem(
                path=f["path"],
                directory=f["directory"],
                subsystem=f["subsystem"],
                change_frequency=f["change_frequency"],
                total_churn=f["total_churn"],
                contributor_count=f["contributor_count"],
                hotspot_score=f["hotspot_score"],
                avg_risk_score=f["avg_risk_score"],
                risk_indicators=json.loads(f["risk_indicators_json"] or "[]"),
            )
            for f in file_rows
        ],
    )


def delete_analysis_run(analysis_id: str, db_path: Path | None = None) -> bool:
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM analysis_runs WHERE analysis_id = ?", (analysis_id,))
        return cur.rowcount > 0
