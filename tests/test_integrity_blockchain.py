"""Phase 6 & 7 tests: canonical SHA-256 integrity, tamper detection, and blockchain integration."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.services.git_service import clear_cache
from app.services.hashing_service import canonicalize_report, compute_report_sha256, sha256_hex


def _make_repo(repo: Path) -> str:
    repo.mkdir()
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Alice",
        "GIT_AUTHOR_EMAIL": "alice@example.org",
        "GIT_COMMITTER_NAME": "Alice",
        "GIT_COMMITTER_EMAIL": "alice@example.org",
    }
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True, env=env)
    (repo / "service.py").write_text("def hello():\n    return 'world'\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True, capture_output=True, env=env)
    subprocess.run(["git", "commit", "-q", "-m", "add service"], cwd=str(repo), check=True, capture_output=True, env=env)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), check=True, capture_output=True, env=env).stdout.decode().strip()


def test_canonical_sha256_is_deterministic_and_excludes_volatile_fields():
    a = {"z": 1, "a": 2.0, "nested": {"b": "x", "a": "y"}, "created_at": "2026-01-01T00:00:00Z"}
    b = {"nested": {"a": "y", "b": "x"}, "a": 2.0, "z": 1, "created_at": "2026-12-31T23:59:59Z", "cached": True}
    bytes_a = canonicalize_report(a)
    bytes_b = canonicalize_report(b)
    assert bytes_a == bytes_b
    digest_a = sha256_hex(bytes_a)
    assert len(digest_a) == 64
    assert digest_a == compute_report_sha256(b)

    tampered = dict(a, z=2)
    assert compute_report_sha256(tampered) != digest_a


def test_integrity_report_and_tamper_detection_when_chain_unavailable(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HARDHAT_RPC_URL", "http://127.0.0.1:18599")  # guaranteed unreachable port
    repo = tmp_path / "int_repo"
    sha = _make_repo(repo)
    clear_cache()

    with TestClient(create_app()) as client:
        st = client.get("/api/blockchain/status").json()
        assert st["connected"] is False
        assert st["status"] == "DISCONNECTED"

        # Missing report
        missing = client.post("/api/integrity/verify", json={"analysis_id": "does-not-exist"})
        assert missing.status_code == 200
        assert missing.json()["status"] == "NOT REGISTERED"

        # Create canonical SHA-256 report
        created_resp = client.post("/api/integrity/reports", json={"path": str(repo), "sha": sha})
        assert created_resp.status_code == 200
        created = created_resp.json()
        assert len(created["report_sha256"]) == 64
        assert created["commit_sha"] == sha

        # Verify unmodified report while chain offline -> BLOCKCHAIN UNAVAILABLE (db_matches=True)
        v_ok = client.post("/api/integrity/verify", json={"analysis_id": created["analysis_id"]}).json()
        assert v_ok["status"] == "BLOCKCHAIN UNAVAILABLE"
        assert v_ok["db_matches"] is True
        assert v_ok["commit_sha_matches"] is True

        # Tamper 1 field -> MISMATCH
        bad_report = dict(created["canonical_report"])
        bad_report["lines_added"] = int(bad_report["lines_added"]) + 1
        v_bad = client.post(
            "/api/integrity/verify",
            json={"analysis_id": created["analysis_id"], "report_override": bad_report},
        ).json()
        assert v_bad["status"] == "MISMATCH"
        assert v_bad["db_matches"] is False

        # Wrong commit SHA association -> MISMATCH
        v_sha = client.post(
            "/api/integrity/verify",
            json={"analysis_id": created["analysis_id"], "commit_sha": "0" * 40},
        ).json()
        assert v_sha["status"] == "MISMATCH"
        assert v_sha["commit_sha_matches"] is False

        # Decode & Inspect endpoint returns plain-English summary + decoded canonical report
        insp = client.get(f"/api/integrity/reports/{created['analysis_id']}/inspect")
        assert insp.status_code == 200
        insp_body = insp.json()
        assert insp_body["commit_sha"] == sha
        assert insp_body["db_matches"] is True
        assert "one-way" in insp_body["hash_algorithm"].lower()
        assert insp_body["decoded_report"]["commit_sha"] == sha
        assert "add service" in insp_body["plain_english_meaning"]

        # Downloadable Audit PDF returns a real %PDF binary
        pdf_resp = client.get("/api/reports/audit-pdf", params={"path": str(repo), "max_commits": 20})
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert pdf_resp.content.startswith(b"%PDF")
        assert len(pdf_resp.content) > 5000
