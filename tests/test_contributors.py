"""Phase 4 tests: .mailmap attribution, contributor baselines, and statistical anomaly detection."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.services.git_service import clear_cache

BASE = 1_700_000_000
DAY = 86400


def _git(repo: Path, args: list[str], name: str, email: str, ts: int) -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
        "GIT_AUTHOR_DATE": f"{ts} +0000",
        "GIT_COMMITTER_DATE": f"{ts} +0000",
    }
    subprocess.run(["git", *args], cwd=str(repo), check=True, capture_output=True, env=env)


def _write(repo: Path, rel: str, lines: int) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(f"x = {i}" for i in range(lines)) + "\n", encoding="utf-8")


def test_mailmap_profiles_and_anomalies(tmp_path: Path):
    repo = tmp_path / "contrib_repo"
    repo.mkdir()
    _git(repo, ["init", "-b", "main"], "Alice", "alice@example.org", BASE)

    # .mailmap unifies alice.alt@example.org -> Alice <alice@example.org>
    (repo / ".mailmap").write_text(
        "Alice <alice@example.org> <alice.alt@example.org>\n",
        encoding="utf-8",
    )
    _git(repo, ["add", "-A"], "Alice", "alice@example.org", BASE)
    _git(repo, ["commit", "-q", "-m", "add mailmap"], "Alice", "alice@example.org", BASE)

    # 5 small normal commits in core/ alternating Alice & alias email
    for i in range(1, 6):
        email = "alice@example.org" if i % 2 else "alice.alt@example.org"
        _write(repo, "core/mod.py", 10 + i * 2)
        _git(repo, ["add", "-A"], "Alice", email, BASE + i * DAY)
        _git(repo, ["commit", "-q", "-m", f"small core edit {i}"], "Alice", email, BASE + i * DAY)

    # Unusual large commit spanning 3 subsystems (outside core/)
    _write(repo, "core/mod.py", 400)
    _write(repo, "billing/charge.py", 200)
    _write(repo, "auth/login.py", 200)
    _git(repo, ["add", "-A"], "Alice", "alice@example.org", BASE + 10 * DAY)
    _git(repo, ["commit", "-q", "-m", "massive multi-subsystem change"], "Alice", "alice@example.org", BASE + 10 * DAY)

    # New contributor edits established hotspot core/mod.py
    _write(repo, "core/mod.py", 405)
    _git(repo, ["add", "-A"], "Newbie", "newbie@example.org", BASE + 12 * DAY)
    _git(repo, ["commit", "-q", "-m", "newbie tweak to core"], "Newbie", "newbie@example.org", BASE + 12 * DAY)

    clear_cache()
    with TestClient(create_app()) as client:
        resp = client.get("/api/contributors", params={"path": str(repo)})
        assert resp.status_code == 200
        body = resp.json()

        assert body["mailmap_applied"] is True
        assert "do not prove real-world identity" in body["identity_disclaimer"].lower()
        assert "malicious intent" in body["anomaly_disclaimer"].lower()

        by_email = {p["canonical_email"]: p for p in body["contributors"]}
        assert "alice.alt@example.org" not in by_email
        alice = by_email["alice@example.org"]
        assert alice["commit_count"] == 7
        assert len(alice["aliases"]) == 2
        assert "newbie@example.org" in alice["collaborators"]

        types = {a["anomaly_type"] for a in body["anomalies"]}
        assert "unusually_large_commit" in types
        assert "outside_historical_subsystem" in types
        assert "unexpected_cross_subsystem" in types
        assert "unfamiliar_hotspot_modification" in types

        anom_resp = client.get("/api/contributors/anomalies", params={"path": str(repo)})
        assert anom_resp.status_code == 200
        assert len(anom_resp.json()) == len(body["anomalies"])
