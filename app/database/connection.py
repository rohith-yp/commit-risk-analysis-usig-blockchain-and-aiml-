"""SQLite connection management and idempotent schema migrations (stdlib sqlite3)."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB_PATH = Path("data/jit_intelligence.db")

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS repositories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repo_root TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            current_branch TEXT,
            head_sha TEXT,
            total_commits INTEGER NOT NULL DEFAULT 0,
            last_analyzed_at TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS branches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repository_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            is_current INTEGER NOT NULL DEFAULT 0,
            is_remote INTEGER NOT NULL DEFAULT 0,
            commit_sha TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(repository_id, name, is_remote),
            FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS analysis_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_id TEXT NOT NULL UNIQUE,
            repository_id INTEGER NOT NULL,
            branch_or_ref TEXT NOT NULL,
            head_sha TEXT,
            commits_analyzed INTEGER NOT NULL DEFAULT 0,
            high_risk_count INTEGER NOT NULL DEFAULT 0,
            medium_risk_count INTEGER NOT NULL DEFAULT 0,
            low_risk_count INTEGER NOT NULL DEFAULT 0,
            unscored_count INTEGER NOT NULL DEFAULT 0,
            risky_above_threshold_count INTEGER NOT NULL DEFAULT 0,
            avg_risk_score REAL,
            contributors_count INTEGER NOT NULL DEFAULT 0,
            large_commit_count INTEGER NOT NULL DEFAULT 0,
            broad_architectural_count INTEGER NOT NULL DEFAULT 0,
            model_version TEXT NOT NULL,
            threshold REAL NOT NULL,
            analyzed_at TEXT NOT NULL,
            FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS commit_analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_run_id INTEGER NOT NULL,
            repository_id INTEGER NOT NULL,
            commit_sha TEXT NOT NULL,
            short_sha TEXT NOT NULL,
            author_name TEXT NOT NULL,
            author_email TEXT NOT NULL,
            commit_date TEXT NOT NULL,
            commit_timestamp INTEGER NOT NULL,
            message_subject TEXT NOT NULL,
            lines_added INTEGER NOT NULL DEFAULT 0,
            lines_deleted INTEGER NOT NULL DEFAULT 0,
            commit_size INTEGER NOT NULL DEFAULT 0,
            files_changed_count INTEGER NOT NULL DEFAULT 0,
            is_merge INTEGER NOT NULL DEFAULT 0,
            is_large INTEGER NOT NULL DEFAULT 0,
            is_broad_architectural INTEGER NOT NULL DEFAULT 0,
            unusual_flags_json TEXT NOT NULL DEFAULT '[]',
            metrics_json TEXT,
            risk_score REAL,
            risk_level TEXT,
            is_risky INTEGER,
            threshold REAL,
            model_version TEXT,
            risk_indicators_json TEXT NOT NULL DEFAULT '[]',
            UNIQUE(analysis_run_id, commit_sha),
            FOREIGN KEY(analysis_run_id) REFERENCES analysis_runs(id) ON DELETE CASCADE,
            FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS file_analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_run_id INTEGER NOT NULL,
            repository_id INTEGER NOT NULL,
            path TEXT NOT NULL,
            directory TEXT NOT NULL,
            subsystem TEXT NOT NULL,
            change_frequency INTEGER NOT NULL DEFAULT 0,
            total_added INTEGER NOT NULL DEFAULT 0,
            total_deleted INTEGER NOT NULL DEFAULT 0,
            total_churn INTEGER NOT NULL DEFAULT 0,
            contributor_count INTEGER NOT NULL DEFAULT 0,
            high_risk_commit_count INTEGER NOT NULL DEFAULT 0,
            avg_risk_score REAL,
            max_risk_score REAL,
            hotspot_score REAL NOT NULL DEFAULT 0.0,
            risk_indicators_json TEXT NOT NULL DEFAULT '[]',
            co_changed_json TEXT NOT NULL DEFAULT '[]',
            FOREIGN KEY(analysis_run_id) REFERENCES analysis_runs(id) ON DELETE CASCADE,
            FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS contributor_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repository_id INTEGER NOT NULL,
            analysis_run_id INTEGER,
            canonical_email TEXT NOT NULL,
            display_name TEXT NOT NULL,
            aliases_json TEXT NOT NULL DEFAULT '[]',
            commit_count INTEGER NOT NULL DEFAULT 0,
            total_added INTEGER NOT NULL DEFAULT 0,
            total_deleted INTEGER NOT NULL DEFAULT 0,
            avg_commit_size REAL NOT NULL DEFAULT 0.0,
            subsystems_json TEXT NOT NULL DEFAULT '{}',
            active_span_days REAL NOT NULL DEFAULT 0.0,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS anomaly_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repository_id INTEGER NOT NULL,
            analysis_run_id INTEGER,
            contributor_email TEXT NOT NULL,
            commit_sha TEXT NOT NULL,
            anomaly_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            anomaly_score REAL NOT NULL,
            baseline_summary TEXT NOT NULL,
            deviation_summary TEXT NOT NULL,
            explanation TEXT NOT NULL,
            confidence_note TEXT NOT NULL,
            detected_at TEXT NOT NULL,
            FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS ai_explanations_cache (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repo_root TEXT NOT NULL,
            commit_sha TEXT NOT NULL,
            model_name TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            response_json TEXT NOT NULL,
            redacted_diff_bytes INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            UNIQUE(repo_root, commit_sha, model_name, prompt_version)
        );

        CREATE TABLE IF NOT EXISTS integrity_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_id TEXT NOT NULL UNIQUE,
            repository_id INTEGER,
            commit_sha TEXT NOT NULL,
            canonical_report_json TEXT NOT NULL,
            report_sha256 TEXT NOT NULL,
            model_version TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS blockchain_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            integrity_report_id INTEGER,
            analysis_id TEXT NOT NULL,
            commit_sha TEXT NOT NULL,
            report_sha256 TEXT NOT NULL,
            network_name TEXT NOT NULL,
            chain_id INTEGER,
            contract_address TEXT NOT NULL,
            tx_hash TEXT NOT NULL,
            block_number INTEGER,
            tx_status TEXT NOT NULL,
            registered_at TEXT NOT NULL,
            FOREIGN KEY(integrity_report_id) REFERENCES integrity_reports(id) ON DELETE SET NULL
        );

        CREATE INDEX IF NOT EXISTS idx_runs_repo ON analysis_runs(repository_id, analyzed_at DESC);
        CREATE INDEX IF NOT EXISTS idx_commits_sha ON commit_analyses(commit_sha);
        CREATE INDEX IF NOT EXISTS idx_commits_run ON commit_analyses(analysis_run_id);
        CREATE INDEX IF NOT EXISTS idx_files_run ON file_analyses(analysis_run_id);
        CREATE INDEX IF NOT EXISTS idx_integrity_sha ON integrity_reports(commit_sha);
        CREATE INDEX IF NOT EXISTS idx_chain_analysis ON blockchain_records(analysis_id);
        """,
    ),
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def resolve_db_path() -> Path:
    configured = os.environ.get("DATABASE_PATH")
    return Path(configured) if configured else DEFAULT_DB_PATH


def init_db(db_path: Path | None = None) -> Path:
    """Create database file, enable WAL + foreign keys, and run pending migrations."""
    target = db_path or resolve_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        applied = {
            row[0] for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        }
        for version, sql_script in MIGRATIONS:
            if version in applied:
                continue
            conn.executescript(sql_script)
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, utc_now_iso()),
            )
        conn.commit()
    finally:
        conn.close()
    return target


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    target = db_path or resolve_db_path()
    if not target.exists():
        init_db(target)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
