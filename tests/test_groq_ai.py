"""Phase 5 tests: Groq consent gate, secret redaction, truncation, caching, and missing-key handling."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock 

from fastapi.testclient import TestClient

from app.main import create_app
from app.services.git_service import clear_cache
from app.services.groq_service import redact_secrets


def _make_repo_with_secret(repo: Path) -> str:
    repo.mkdir()
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Dev",
        "GIT_AUTHOR_EMAIL": "dev@example.org",
        "GIT_COMMITTER_NAME": "Dev",
        "GIT_COMMITTER_EMAIL": "dev@example.org",
    }
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True, env=env)
    (repo / "config.py").write_text(
        'API_KEY = "gsk_1234567890abcdefghijklmnop"\npassword = "supersecretvalue123"\n',
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True, capture_output=True, env=env)
    subprocess.run(["git", "commit", "-q", "-m", "add config"], cwd=str(repo), check=True, capture_output=True, env=env)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), check=True, capture_output=True, env=env)
    return sha.stdout.decode().strip()


def test_redact_secrets_scrubs_keys_and_tokens():
    sample = (
        'groq = "gsk_abcdefghijklmnopqrstuvwx"\n'
        'gh = "ghp_1234567890abcdefghij123456"\n'
        'Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9\n'
        'password = "mySecretPassword99"\n'
    )
    redacted, count = redact_secrets(sample)
    assert count >= 4
    assert "gsk_abcdefghijklmnopqrstuvwx" not in redacted
    assert "ghp_1234567890abcdefghij123456" not in redacted
    assert "mySecretPassword99" not in redacted

     
def test_ai_requires_consent_and_reports_missing_key(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("app.services.groq_service.load_dotenv_file", lambda *a, **kw: False)
    monkeypatch.setattr("app.main.load_dotenv_file", lambda *a, **kw: False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    repo = tmp_path / "ai_repo"
    sha = _make_repo_with_secret(repo)
    clear_cache()

    with TestClient(create_app()) as client:
        st = client.get("/api/ai/status").json()
        assert st["configured"] is False
        assert st["consent_required"] is True

        no_consent = client.post(
            "/api/ai/explain",
            json={"path": str(repo), "sha": sha, "consent_external_processing": False},
        )
        assert no_consent.status_code == 400

        no_key = client.post(
            "/api/ai/explain",
            json={"path": str(repo), "sha": sha, "consent_external_processing": True},
        )
        assert no_key.status_code == 503
        assert "GROQ_API_KEY" in no_key.json()["detail"]


def test_ai_mocked_groq_redacts_and_caches(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-mock-placeholder")
    repo = tmp_path / "ai_mock_repo"
    sha = _make_repo_with_secret(repo)
    clear_cache()

    captured_payloads: list[dict] = []
    fake_llm_json = {
        "commit_summary": "Adds a configuration file defining API key and password placeholders.",
        "main_changes": ["Added config.py with two configuration assignments."],
        "potential_impact": "Configuration changes affect authentication if hardcoded.",
        "risk_indicators": ["Hardcoded secrets detected and redacted prior to analysis."],
        "files_requiring_review": ["config.py"],
        "suggested_commit_message": "chore(config): add config template using environment variables",
        "limitations_and_uncertainty": "Secrets were redacted; runtime usage is not visible in this diff.",
    }

    def fake_post(url, headers=None, json=None, timeout=None):
        captured_payloads.append(json)
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "choices": [{"message": {"content": __import__("json").dumps(fake_llm_json)}}]
        }
        return mock_resp

    monkeypatch.setattr("app.services.groq_service.httpx.post", fake_post)

    with TestClient(create_app()) as client:
        first = client.post(
            "/api/ai/explain",
            json={"path": str(repo), "sha": sha, "consent_external_processing": True},
        )
        assert first.status_code == 200
        body = first.json()
        assert body["cached"] is False
        assert body["redacted_secrets_count"] >= 2
        assert "gsk_1234567890abcdefghijklmnop" not in json.dumps(captured_payloads[0])
        assert "supersecretvalue123" not in json.dumps(captured_payloads[0])

        # Second call hits SQLite cache without calling Groq again
        second = client.post(
            "/api/ai/explain",
            json={"path": str(repo), "sha": sha, "consent_external_processing": True},
        )
        assert second.status_code == 200
        assert second.json()["cached"] is True
        assert len(captured_payloads) == 1


def test_ai_configure_writes_env_without_echoing_key(tmp_path: Path, monkeypatch):
    fake_env = tmp_path / ".env"
    monkeypatch.setattr("app.routers.ai._ENV_FILE", fake_env)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with TestClient(create_app()) as client:
        resp = client.post(
            "/api/ai/configure",
            json={"api_key": "gsk_dummy_configure_test_123456", "model": "llama-3.3-70b-versatile"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["configured"] is True
        assert body["model"] == "llama-3.3-70b-versatile"
        # Key must NEVER be echoed in API response
        assert "gsk_dummy_configure_test_123456" not in json.dumps(body)
        assert fake_env.is_file()
        assert "GROQ_API_KEY=gsk_dummy_configure_test_123456" in fake_env.read_text(encoding="utf-8")

