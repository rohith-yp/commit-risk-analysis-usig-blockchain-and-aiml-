"""Phase 1 tests: API regression, safe Git analysis, metrics parity, risk integration, and hotspots."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.git_service import clear_cache, directory_of, subsystem_of

DAY = 86400
BASE_CLOCK = 1_700_000_000
SAFE_COMMIT = dict(
    la=5, ld=2, nf=1, nd=1, ns=1, ent=0.2,
    ndev=2, age=30, nuc=5, aexp=1500, arexp=300, asexp=800,
)


def _git(repo: Path, args: list[str], author: str = "alice", ts: int = BASE_CLOCK) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": author.title(),
        "GIT_AUTHOR_EMAIL": f"{author}@example.org",
        "GIT_COMMITTER_NAME": author.title(),
        "GIT_COMMITTER_EMAIL": f"{author}@example.org",
        "GIT_AUTHOR_DATE": f"{ts} +0000",
        "GIT_COMMITTER_DATE": f"{ts} +0000",
    }
    res = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        check=True,
        env=env,
    )
    return res.stdout.decode("utf-8").strip()


def _write(repo: Path, rel: str, lines: int, prefix: str = "line") -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(f"{prefix} {i}" for i in range(lines)) + "\n", encoding="utf-8")


@pytest.fixture
def sample_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    _git(repo, ["init", "-b", "main"])
    _git(repo, ["config", "user.name", "Alice"])
    _git(repo, ["config", "user.email", "alice@example.org"])

    # Commit 1 (root): 1 file, 10 lines added, alice
    _write(repo, "core/a.py", 10)
    _git(repo, ["add", "-A"], author="alice", ts=BASE_CLOCK)
    _git(repo, ["commit", "-q", "-m", "init core/a.py"], author="alice", ts=BASE_CLOCK)

    # Commit 2: bob modifies core/a.py (+2) and adds web/b.py (+5), multi-subsystem (ns=2)
    _write(repo, "core/a.py", 12)
    _write(repo, "web/b.py", 5)
    _git(repo, ["add", "-A"], author="bob", ts=BASE_CLOCK + 2 * DAY)
    _git(repo, ["commit", "-q", "-m", "touch core and web"], author="bob", ts=BASE_CLOCK + 2 * DAY)

    # Commit 3: alice modifies core/a.py (+2) and adds core/c.py (+2), single subsystem
    _write(repo, "core/a.py", 14)
    _write(repo, "core/c.py", 2)
    _git(repo, ["add", "-A"], author="alice", ts=BASE_CLOCK + 6 * DAY)
    _git(repo, ["commit", "-q", "-m", "expand core module"], author="alice", ts=BASE_CLOCK + 6 * DAY)

    # Commit 4: rename core/c.py -> core/c_renamed.py + binary file
    _git(repo, ["mv", "core/c.py", "core/c_renamed.py"], author="alice", ts=BASE_CLOCK + 8 * DAY)
    (repo / "assets").mkdir(exist_ok=True)
    (repo / "assets" / "logo.bin").write_bytes(b"\x00\x01\x02\xff\xfe\x80")
    _git(repo, ["add", "-A"], author="alice", ts=BASE_CLOCK + 8 * DAY)
    _git(repo, ["commit", "-q", "-m", "rename c and add binary"], author="alice", ts=BASE_CLOCK + 8 * DAY)

    # Commit 5 & 6: feature branch + merge commit (--no-ff)
    _git(repo, ["checkout", "-q", "-b", "feature/ui"], author="bob", ts=BASE_CLOCK + 9 * DAY)
    _write(repo, "web/b.py", 12)
    _git(repo, ["add", "-A"], author="bob", ts=BASE_CLOCK + 9 * DAY)
    _git(repo, ["commit", "-q", "-m", "update web ui"], author="bob", ts=BASE_CLOCK + 9 * DAY)
    _git(repo, ["checkout", "-q", "main"], author="alice", ts=BASE_CLOCK + 10 * DAY)
    _git(repo, ["merge", "-q", "--no-ff", "feature/ui", "-m", "merge feature/ui"], author="alice", ts=BASE_CLOCK + 10 * DAY)

    return repo


@pytest.fixture
def empty_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "empty_repo"
    repo.mkdir()
    _git(repo, ["init", "-b", "main"])
    return repo


@pytest.fixture
def client():
    clear_cache()
    with TestClient(create_app()) as c:
        yield c


# ------------------------------------------- original contract regressions

def test_existing_health_contract_unchanged(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"status", "model_version"}
    assert body["status"] == "ok"
    assert body["model_version"] == "0d356bcb083e"


def test_existing_predict_contract_unchanged(client):
    resp = client.post("/predict", json=SAFE_COMMIT)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"risk_score", "is_risky", "threshold", "model_version"}
    assert body["model_version"] == "0d356bcb083e"
    assert body["threshold"] == 0.5
    assert body["risk_score"] == pytest.approx(0.2912, abs=1e-4)
    assert body["is_risky"] is False


def test_cors_header_for_localhost_vite(client):
    resp = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"


# ------------------------------------------- helper & validation tests

def test_directory_and_subsystem_match_apachejit():
    assert directory_of("src/main/server/quorum/Peer.java") == "quorum"
    assert directory_of("README.md") == "README.md"
    assert subsystem_of("src/main/server/quorum/Peer.java") == "src"
    assert subsystem_of("README.md") == "README.md"


def test_validate_rejects_invalid_and_remote_paths(client, tmp_path):
    not_a_repo = tmp_path / "plain"
    not_a_repo.mkdir()
    assert client.post("/api/repositories/validate", json={"path": str(not_a_repo)}).status_code == 400
    assert client.post("/api/repositories/validate", json={"path": str(tmp_path / "missing")}).status_code == 404
    remote = client.post("/api/repositories/validate", json={"path": "https://github.com/org/repo.git"})
    assert remote.status_code == 400
    assert "not automatically cloned" in remote.json()["detail"].lower()


def test_validate_and_analyze_empty_repo(client, empty_repo):
    val = client.post("/api/repositories/validate", json={"path": str(empty_repo)})
    assert val.status_code == 200
    assert val.json()["valid"] is True
    assert val.json()["is_empty"] is True
    assert val.json()["total_commit_count"] == 0

    analysis = client.post("/api/repositories/analyze", json={"path": str(empty_repo)})
    assert analysis.status_code == 200
    assert analysis.json()["is_empty"] is True
    assert analysis.json()["commits"] == []


# ------------------------------------------- full Git intelligence & metrics

def test_analyze_repo_metrics_scoring_and_cache(client, sample_repo):
    val = client.post("/api/repositories/validate", json={"path": str(sample_repo)})
    assert val.status_code == 200
    assert val.json()["current_branch"] == "main"
    assert any(b["name"] == "feature/ui" for b in val.json()["branches"])

    first = client.post("/api/repositories/analyze", json={"path": str(sample_repo), "max_commits": 50})
    assert first.status_code == 200
    data = first.json()
    assert data["analysis_cached"] is False
    assert data["commits_analyzed"] == 5
    assert data["model_version"] == "0d356bcb083e"
    assert data["high_risk_count"] + data["medium_risk_count"] + data["low_risk_count"] + data["unscored_count"] == 5
    assert len(data["timeline"]) == 5
    assert len(data["file_hotspots"]) >= 3

    by_msg = {c["message_subject"]: c for c in data["commits"]}

    # Root commit: zero prior history
    root_m = by_msg["init core/a.py"]["metrics"]
    assert root_m == {
        "la": 10, "ld": 0, "nf": 1, "nd": 1, "ns": 1, "ent": 0.0,
        "ndev": 0.0, "age": 0.0, "nuc": 0.0, "aexp": 0.0, "arexp": 0.0, "asexp": 0.0,
    }

    # Commit 2: multi-subsystem -> asexp uses ApacheJIT median 0.5
    c2_m = by_msg["touch core and web"]["metrics"]
    assert c2_m["ns"] == 2
    assert c2_m["asexp"] == 0.5
    assert c2_m["ndev"] == pytest.approx(0.5)  # alice touched core/a.py, web/b.py is new

    # Commit 3: alice expands core -> aexp=1 (root commit), asexp=1, ent=1.0
    c3_m = by_msg["expand core module"]["metrics"]
    assert c3_m["la"] == 4 and c3_m["nf"] == 2 and c3_m["ns"] == 1
    assert c3_m["ent"] == pytest.approx(1.0)
    assert c3_m["ndev"] == pytest.approx(1.0)  # alice + bob on core/a.py = 2 / 2
    assert c3_m["nuc"] == pytest.approx(1.0)   # 2 + 0 / 2
    assert c3_m["age"] == pytest.approx(2.0)   # 4 days + 0 / 2
    assert c3_m["aexp"] == pytest.approx(1.0)
    assert c3_m["asexp"] == pytest.approx(1.0)

    # Merge commit detected
    merge = by_msg["merge feature/ui"]
    assert merge["is_merge"] is True
    assert len(merge["parents"]) == 2

    # Second call hits cache
    second = client.post("/api/repositories/analyze", json={"path": str(sample_repo), "max_commits": 50})
    assert second.status_code == 200
    assert second.json()["analysis_cached"] is True


def test_commit_detail_rename_binary_and_diff(client, sample_repo):
    commits = client.get("/api/commits", params={"path": str(sample_repo), "limit": 20}).json()
    rename_commit = next(c for c in commits if c["message_subject"] == "rename c and add binary")

    detail_resp = client.get(
        f"/api/commits/{rename_commit['sha']}",
        params={"path": str(sample_repo)},
    )
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["diff"]
    statuses = {f["path"]: f for f in detail["files_changed"]}
    assert statuses["core/c_renamed.py"]["status"] == "R"
    assert statuses["core/c_renamed.py"]["old_path"] == "core/c.py"
    assert statuses["assets/logo.bin"]["is_binary"] is True
    assert statuses["assets/logo.bin"]["status"] == "A"
    assert detail["risk"] is not None
    assert "not confirmed defects" in " ".join(detail["risk"]["model_limitations"]).lower()


def test_file_hotspots_and_api_key_enforcement(client, sample_repo, monkeypatch):
    resp = client.get("/api/files/hotspots", params={"path": str(sample_repo)})
    assert resp.status_code == 200
    hotspots = resp.json()["hotspots"]
    assert len(hotspots) > 0
    scores = [h["hotspot_score"] for h in hotspots]
    assert scores == sorted(scores, reverse=True)
    by_path = {h["path"]: h for h in hotspots}
    assert by_path["core/a.py"]["change_frequency"] == 3
    assert by_path["core/a.py"]["contributor_count"] == 2
    assert "historical correlation" in by_path["core/a.py"]["note"].lower()

    # Auth enforced on new endpoints when API_KEY is set
    monkeypatch.setenv("API_KEY", "test-key-123")
    assert client.get("/api/files/hotspots", params={"path": str(sample_repo)}).status_code == 401
    assert client.get(
        "/api/files/hotspots",
        params={"path": str(sample_repo)},
        headers={"X-API-Key": "test-key-123"},
    ).status_code == 200


def test_invalid_sha_and_ref_rejected(client, sample_repo):
    assert client.get("/api/commits/not-a-sha!", params={"path": str(sample_repo)}).status_code == 400
    assert client.get("/api/commits", params={"path": str(sample_repo), "branch": "--exec=bad"}).status_code == 400


def test_clone_endpoint_security_rules(client, monkeypatch, tmp_path):
    monkeypatch.setenv("CLONED_REPOS_DIR", str(tmp_path / "clones"))

    # Disallowed schemes, credentials, and untrusted hosts must be rejected
    assert client.post("/api/repositories/clone", json={"url": "file:///etc/passwd"}).status_code == 400
    assert client.post("/api/repositories/clone", json={"url": "ssh://git@github.com/org/repo.git"}).status_code == 400
    assert client.post("/api/repositories/clone", json={"url": "http://github.com/org/repo.git"}).status_code == 400
    assert client.post("/api/repositories/clone", json={"url": "https://user:pass@github.com/org/repo.git"}).status_code == 400
    assert client.post("/api/repositories/clone", json={"url": "https://evil.example.com/org/repo.git"}).status_code == 400

    # Valid GitHub URL invokes git clone with hooks/fsmonitor/file/ext protocols disabled
    captured = {}

    def fake_run(cmd, cwd=None, capture_output=True, timeout=120, shell=False, env=None):
        if "clone" in cmd:
            captured["cmd"] = cmd
            captured["shell"] = shell
            dest = Path(cmd[-1])
            (dest / ".git").mkdir(parents=True, exist_ok=True)
        return subprocess.CompletedProcess(cmd, 0, stdout=b"abc123\n", stderr=b"")

    monkeypatch.setattr("app.services.git_service.subprocess.run", fake_run)
    resp = client.post("/api/repositories/clone", json={"url": "https://github.com/org/sample-repo"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["url"] == "https://github.com/org/sample-repo.git"
    assert body["already_existed"] is False
    assert captured["shell"] is False
    assert "core.hooksPath=" in captured["cmd"]
    assert "core.fsmonitor=false" in captured["cmd"]
    assert "protocol.file.allow=never" in captured["cmd"]
    assert "protocol.ext.allow=never" in captured["cmd"]

    # Calling again reuses the existing clone
    again = client.post("/api/repositories/clone", json={"url": "https://github.com/org/sample-repo.git"})
    assert again.status_code == 200
    assert again.json()["already_existed"] is True

