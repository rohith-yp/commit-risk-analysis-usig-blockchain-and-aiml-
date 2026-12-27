"""Phase 2 tests: SQLite initialization, migrations, persistence, and history API."""

from __future__ import annotations

import os
import sqlite3
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database.connection import init_db
from app.main import create_app
from app.services.git_service import clear_cache


def _init_repo(repo: Path) -> None:
    repo.mkdir()
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Dev",
        "GIT_AUTHOR_EMAIL": "dev@example.org",
        "GIT_COMMITTER_NAME": "Dev",
        "GIT_COMMITTER_EMAIL": "dev@example.org",
    }
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True, env=env)
    (repo / "app.py").write_text("print('hello')\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True, capture_output=True, env=env)
    subprocess.run(["git", "commit", "-q", "-m", "initial commit"], cwd=str(repo), check=True, capture_output=True, env=env)


def test_init_db_is_idempotent_and_creates_all_tables(tmp_path: Path):
    db_file = tmp_path / "idempotent.db"
    init_db(db_file)
    init_db(db_file)

    conn = sqlite3.connect(str(db_file))
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        migrations = conn.execute("SELECT version FROM schema_migrations").fetchall()
    finally:
        conn.close()

    expected = {
        "repositories", "branches", "analysis_runs", "commit_analyses",
        "file_analyses", "contributor_profiles", "anomaly_records",
        "ai_explanations_cache", "integrity_reports", "blockchain_records",
    }
    assert expected.issubset(tables)
    assert migrations == [(1,)]


def test_analyze_persists_history_and_delete_works(tmp_path: Path):
    repo = tmp_path / "persisted_repo"
    _init_repo(repo)
    clear_cache()

    with TestClient(create_app()) as client:
        resp = client.post("/api/repositories/analyze", json={"path": str(repo)})
        assert resp.status_code == 200
        body = resp.json()
        analysis_id = body["analysis_id"]
        assert analysis_id and analysis_id.startswith("an-")

        repos = client.get("/api/history/repositories").json()
        assert len(repos) == 1
        assert repos[0]["name"] == "persisted_repo"
        assert repos[0]["analysis_run_count"] == 1

        runs = client.get("/api/history/runs").json()
        assert len(runs) == 1
        assert runs[0]["analysis_id"] == analysis_id

        detail_resp = client.get(f"/api/history/runs/{analysis_id}")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert len(detail["commits"]) == 1
        assert len(detail["file_hotspots"]) == 1

        # Existing prediction endpoint remains unaffected
        health = client.get("/health").json()
        assert health["model_version"] == "0d356bcb083e"

        del_resp = client.delete(f"/api/history/runs/{analysis_id}")
        assert del_resp.status_code == 200
        assert client.get(f"/api/history/runs/{analysis_id}").status_code == 404


def test_history_auth_enforced_when_api_key_set(monkeypatch):
    monkeypatch.setenv("API_KEY", "secret-history")
    with TestClient(create_app()) as client:
        assert client.get("/api/history/runs").status_code == 401
        assert client.get("/api/history/runs", headers={"X-API-Key": "secret-history"}).status_code == 200
