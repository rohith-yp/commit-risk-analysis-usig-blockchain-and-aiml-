"""Safe Git repository inspection, single-pass history indexing, and metric extraction.

Metric definitions deliberately mirror ApacheJIT (as calibrated in
``vscode-extension/src/metrics.ts``) so the existing ONNX DeepMLP receives
inputs on the exact distribution it was trained on.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from app.schemas.git_analysis import BranchInfo, CommitMetricValues, FileChangeDetail

SECONDS_PER_DAY = 86400
SECONDS_PER_YEAR = 365.25 * SECONDS_PER_DAY
MULTI_SUBSYSTEM_ASEXP = 0.5
DEFAULT_MAX_DIFF_BYTES = 200_000
MAX_CACHED_REPOS = 4
GIT_TIMEOUT_SECONDS = 60
CLONE_TIMEOUT_SECONDS = 120
DEFAULT_CLONE_ROOT = Path("data/cloned_repos")
DEFAULT_ALLOWED_GIT_HOSTS = ("github.com", "gitlab.com", "bitbucket.org")

_REMOTE_URL_RE = re.compile(r"^(https?|git|ssh|ftp|ext)://|^git@[^:]+:|^file://", re.IGNORECASE)
_SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")
_SAFE_REF_RE = re.compile(r"^[A-Za-z0-9._/\-^~@{}]+$")
_SHA_RE = re.compile(r"^[0-9a-fA-F]{4,64}$")

_RECORD_SEP = "\x1e"
_FIELD_SEP = "\x1f"
_LOG_FORMAT = (
    f"{_RECORD_SEP}%H{_FIELD_SEP}%P{_FIELD_SEP}%an{_FIELD_SEP}%ae"
    f"{_FIELD_SEP}%cn{_FIELD_SEP}%ce{_FIELD_SEP}%at{_FIELD_SEP}%ct"
    f"{_FIELD_SEP}%D{_FIELD_SEP}%s{_FIELD_SEP}%b{_FIELD_SEP}"
)


class GitServiceError(Exception):
    """Raised when a repository path, ref, or Git command fails safely."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class RawCommitRecord:
    sha: str
    parents: list[str]
    author_name: str
    author_email: str
    committer_name: str
    committer_email: str
    author_timestamp: int
    commit_timestamp: int
    refs: list[str]
    subject: str
    body: str
    files: list[FileChangeDetail] = field(default_factory=list)
    metrics: CommitMetricValues | None = None
    metrics_note: str | None = None

    @property
    def is_merge(self) -> bool:
        return len(self.parents) > 1


@dataclass
class HistoryIndex:
    repo_root: str
    branch_or_ref: str
    head_sha: str | None
    commits_chrono: list[RawCommitRecord]
    by_sha: dict[str, RawCommitRecord]


_cache_lock = threading.Lock()
_history_cache: OrderedDict[tuple[str, str, str], HistoryIndex] = OrderedDict()


def directory_of(path: str) -> str:
    """Parent directory name (not full path), matching ApacheJIT / metrics.ts."""
    parts = path.split("/")
    return parts[0] if len(parts) == 1 else parts[-2]


def subsystem_of(path: str) -> str:
    """First path component; root-level files act as their own subsystem."""
    return path.split("/")[0]


def _iso_utc(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def _safe_git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_LITERAL_PATHSPECS"] = "1"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["LC_ALL"] = "C"
    return env


def run_git(
    repo_root: Path,
    args: list[str],
    *,
    timeout: int = GIT_TIMEOUT_SECONDS,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    """Execute git with an explicit argument array and hooks/fsmonitor disabled."""
    cmd = [
        "git",
        "-c", "core.quotepath=off",
        "-c", "core.hooksPath=",
        "-c", "core.fsmonitor=false",
        "-c", "protocol.file.allow=never",
        *args,
    ]
    try:
        result = subprocess.run(
            cmd,
            cwd=str(repo_root),
            capture_output=True,
            timeout=timeout,
            shell=False,
            env=_safe_git_env(),
        )
    except FileNotFoundError as exc:
        raise GitServiceError("Git executable was not found on PATH.", status_code=500) from exc
    except subprocess.TimeoutExpired as exc:
        raise GitServiceError(f"Git command timed out after {timeout}s.", status_code=504) from exc

    if check and result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise GitServiceError(stderr or f"Git command failed with exit code {result.returncode}.")
    return result


def validate_ref(ref: str | None) -> str:
    if ref is None or ref.strip() == "":
        return "HEAD"
    cleaned = ref.strip()
    if cleaned.startswith("-") or ".." in cleaned or not _SAFE_REF_RE.match(cleaned):
        raise GitServiceError("Invalid Git branch or reference name.")
    return cleaned


def validate_sha(sha: str) -> str:
    cleaned = sha.strip()
    if not _SHA_RE.match(cleaned):
        raise GitServiceError("Invalid commit SHA format.")
    return cleaned


def is_remote_url(raw_path: str) -> bool:
    return bool(_REMOTE_URL_RE.match((raw_path or "").strip()))


def _clone_root_dir() -> Path:
    configured = os.environ.get("CLONED_REPOS_DIR")
    return (Path(configured) if configured else DEFAULT_CLONE_ROOT).resolve()


def _allowed_git_hosts() -> set[str]:
    raw = os.environ.get("ALLOWED_GIT_HOSTS")
    if raw:
        return {h.strip().lower() for h in raw.split(",") if h.strip()}
    return set(DEFAULT_ALLOWED_GIT_HOSTS)


def validate_remote_url(raw_url: str) -> tuple[str, str]:
    """Validate an explicit HTTPS Git URL and return (normalized_url, safe_folder_slug)."""
    cleaned = (raw_url or "").strip()
    if not cleaned or "\x00" in cleaned or cleaned.startswith("-"):
        raise GitServiceError("Invalid repository URL.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise GitServiceError(
            "Only HTTPS repository URLs are allowed for explicit cloning (no ssh/file/http/ext URLs)."
        )
    if parsed.username or parsed.password:
        raise GitServiceError("Repository URLs containing embedded credentials are not allowed.")

    host = (parsed.hostname or "").lower()
    if host not in _allowed_git_hosts():
        allowed = ", ".join(sorted(_allowed_git_hosts()))
        raise GitServiceError(f"Host '{host}' is not in ALLOWED_GIT_HOSTS ({allowed}).")

    path_parts = [p for p in parsed.path.strip("/").split("/") if p]
    if len(path_parts) < 2 or any(p in (".", "..") for p in path_parts):
        raise GitServiceError("Expected a repository URL like https://github.com/owner/repo.git")

    repo_part = path_parts[-1]
    if not repo_part.endswith(".git"):
        normalized = f"https://{host}/{'/'.join(path_parts)}.git"
        repo_name = repo_part
    else:
        normalized = f"https://{host}/{'/'.join(path_parts)}"
        repo_name = repo_part[:-4]

    owner = path_parts[-2]
    slug = _SAFE_SLUG_RE.sub("_", f"{host}_{owner}_{repo_name}").strip("._")
    if not slug:
        raise GitServiceError("Could not build a safe local folder name for repository URL.")
    return normalized, slug


def clone_remote_repository(
    raw_url: str,
    *,
    update_if_exists: bool = False,
    depth: int | None = 500,
) -> tuple[Path, str, bool, bool]:
    """Explicitly clone an HTTPS Git repo into data/cloned_repos/ with hooks/scripts disabled.

    Uses ``--single-branch --no-checkout`` (plus optional ``--depth``) so even large
    repositories download a single compressed packfile quickly without writing working-tree
    files to disk or OneDrive, and without lazy per-blob fetches during ``git log --numstat``.
    Returns (local_path, normalized_url, already_existed, updated).
    """
    normalized_url, slug = validate_remote_url(raw_url)
    clone_root = _clone_root_dir()
    clone_root.mkdir(parents=True, exist_ok=True)

    dest = (clone_root / slug).resolve()
    if clone_root not in dest.parents:
        raise GitServiceError("Resolved clone destination escaped the clone directory.")

    if dest.exists():
        head_ok = (dest / ".git").exists() and (
            run_git(dest, ["rev-parse", "--verify", "--quiet", "HEAD^{commit}"], check=False).returncode == 0
        )
        if head_ok:
            updated = False
            if update_if_exists:
                res = run_git(dest, ["fetch", "--prune", "origin"], timeout=CLONE_TIMEOUT_SECONDS, check=False)
                if res.returncode != 0:
                    stderr = res.stderr.decode("utf-8", errors="replace").strip()
                    raise GitServiceError(f"Repository exists locally, but fetch failed: {stderr}")
                updated = True
            return dest, normalized_url, True, updated
        # Remove incomplete/aborted clone inside our managed clone root before retrying
        shutil.rmtree(dest, ignore_errors=True)

    cmd = [
        "git",
        "-c", "core.hooksPath=",
        "-c", "core.fsmonitor=false",
        "-c", "protocol.file.allow=never",
        "-c", "protocol.ext.allow=never",
        "clone",
        "--single-branch",
        "--no-checkout",
        "--no-hardlinks",
    ]
    if depth is not None:
        cmd.extend(["--depth", str(depth)])
    cmd.extend(["--", normalized_url, str(dest)])

    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            timeout=CLONE_TIMEOUT_SECONDS,
            shell=False,
            env=_safe_git_env(),
        )
    except FileNotFoundError as exc:
        raise GitServiceError("Git executable was not found on PATH.", status_code=500) from exc
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise GitServiceError(
            f"Cloning timed out after {CLONE_TIMEOUT_SECONDS}s. Try a smaller clone depth (e.g. 200) or clone locally.",
            status_code=504,
        ) from exc

    if res.returncode != 0:
        shutil.rmtree(dest, ignore_errors=True)
        stderr = res.stderr.decode("utf-8", errors="replace").strip()
        if "not found" in stderr.lower() or "could not read username" in stderr.lower() or "404" in stderr.lower():
            raise GitServiceError(
                f"Could not clone '{normalized_url}'. Check that the repository exists, spelling is exact, and it is public. ({stderr})",
                status_code=404,
            )
        raise GitServiceError(f"Git clone failed: {stderr}")

    return dest.resolve(), normalized_url, False, False


def list_cloned_repositories() -> list[tuple[str, str, str | None]]:
    """Return local (name, path, current_branch) entries under data/cloned_repos/."""
    clone_root = _clone_root_dir()
    if not clone_root.exists():
        return []
    items: list[tuple[str, str, str | None]] = []
    for child in sorted(clone_root.iterdir()):
        if child.is_dir() and (child / ".git").exists():
            _sha, branch, _empty = get_head_info(child, "HEAD")
            items.append((child.name, str(child.resolve()), branch))
    return items


def validate_repo_path(raw_path: str) -> Path:
    """Validate that raw_path points to a local existing Git repository."""
    if not raw_path or "\x00" in raw_path:
        raise GitServiceError("Repository path must be a non-empty local path.")
    cleaned = raw_path.strip()
    if _REMOTE_URL_RE.match(cleaned):
        raise GitServiceError(
            "Remote repository URLs are not automatically cloned. Provide a local repository path."
        )
    candidate = Path(cleaned).expanduser()
    if not candidate.exists():
        raise GitServiceError(f"Path does not exist: {cleaned}", status_code=404)
    if not candidate.is_dir():
        raise GitServiceError(f"Path is not a directory: {cleaned}")

    resolved = candidate.resolve(strict=True)
    # Require an explicit .git entry (dir or worktree/submodule pointer file) at the
    # selected path so a non-repo folder under a home-dir repo cannot silently resolve
    # up to an unrelated parent repository (e.g. C:\Users\<user>\.git).
    if not (resolved / ".git").exists():
        raise GitServiceError(f"Not a Git repository: {cleaned}")

    probe = run_git(resolved, ["rev-parse", "--show-toplevel"], check=False)
    if probe.returncode != 0:
        raise GitServiceError(f"Not a Git repository: {cleaned}")

    top = probe.stdout.decode("utf-8", errors="replace").strip()
    if not top:
        raise GitServiceError(f"Could not determine Git repository root for: {cleaned}")
    return Path(top).resolve(strict=True)


def count_commits(repo_root: Path, ref: str = "HEAD") -> int:
    """Fast commit count without building the full history index."""
    safe_ref = validate_ref(ref)
    res = run_git(repo_root, ["rev-list", "--count", safe_ref], check=False)
    if res.returncode != 0:
        return 0
    try:
        return int(res.stdout.decode("utf-8", errors="replace").strip())
    except ValueError:
        return 0


def list_branches(repo_root: Path) -> list[BranchInfo]:
    """List local and remote-tracking branches with current-branch detection."""
    head_branch_res = run_git(repo_root, ["symbolic-ref", "--short", "HEAD"], check=False)
    current = (
        head_branch_res.stdout.decode("utf-8", errors="replace").strip()
        if head_branch_res.returncode == 0
        else None
    )

    fmt = "%(refname)\x1f%(refname:short)\x1f%(objectname)"
    res = run_git(repo_root, ["for-each-ref", f"--format={fmt}", "refs/heads", "refs/remotes"], check=False)
    if res.returncode != 0:
        return []

    branches: list[BranchInfo] = []
    for line in res.stdout.decode("utf-8", errors="replace").splitlines():
        parts = line.split("\x1f")
        if len(parts) != 3:
            continue
        full_ref, short_name, obj_sha = parts
        if short_name.endswith("/HEAD"):
            continue
        is_remote = full_ref.startswith("refs/remotes/")
        branches.append(
            BranchInfo(
                name=short_name,
                is_current=(not is_remote and short_name == current),
                commit_sha=obj_sha or None,
                is_remote=is_remote,
            )
        )
    branches.sort(key=lambda b: (b.is_remote, not b.is_current, b.name))
    return branches


def get_head_info(repo_root: Path, ref: str = "HEAD") -> tuple[str | None, str | None, bool]:
    """Return (head_sha, current_branch_name, is_empty)."""
    head_res = run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], check=False)
    head_sha = (
        head_res.stdout.decode("utf-8", errors="replace").strip()
        if head_res.returncode == 0
        else None
    )
    if ref == "HEAD":
        sym_res = run_git(repo_root, ["symbolic-ref", "--short", "HEAD"], check=False)
        branch = (
            sym_res.stdout.decode("utf-8", errors="replace").strip()
            if sym_res.returncode == 0
            else ("DETACHED" if head_sha else None)
        )
    else:
        branch = ref
    return head_sha, branch, head_sha is None


def _parse_numstat_z(section: str) -> list[tuple[int, int, bool, str, str | None]]:
    """Parse ``--numstat -z -M -C`` output entries into (added, deleted, is_binary, path, old_path)."""
    tokens = section.split("\x00")
    entries: list[tuple[int, int, bool, str, str | None]] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if not tok:
            continue
        tok = tok.lstrip("\r\n")
        if not tok:
            continue
        parts = tok.split("\t", 2)
        if len(parts) < 3:
            continue
        added_s, deleted_s, path_field = parts
        is_binary = added_s == "-" or deleted_s == "-"
        added = 0 if is_binary else int(added_s)
        deleted = 0 if is_binary else int(deleted_s)

        if path_field == "" and i + 1 < len(tokens):
            old_path = tokens[i]
            new_path = tokens[i + 1]
            i += 2
            entries.append((added, deleted, is_binary, new_path, old_path))
        else:
            entries.append((added, deleted, is_binary, path_field, None))
    return entries


def _parse_commit_files_for_sha(repo_root: Path, sha: str, is_merge: bool) -> list[FileChangeDetail]:
    """Extract file statuses (A/M/D/R/C/T/U) and line counts for a single commit."""
    common = ["--no-commit-id", "-M", "-C", "-z"]
    if is_merge:
        status_args = ["diff-tree", "--root", "-r", "-m", "--first-parent", *common, "--name-status", sha]
        num_args = ["diff-tree", "--root", "-r", "-m", "--first-parent", *common, "--numstat", sha]
    else:
        status_args = ["diff-tree", "--root", "-r", *common, "--name-status", sha]
        num_args = ["diff-tree", "--root", "-r", *common, "--numstat", sha]

    status_res = run_git(repo_root, status_args, check=False)
    num_res = run_git(repo_root, num_args, check=False)

    status_map: dict[str, tuple[str, str | None]] = {}
    if status_res.returncode == 0:
        tokens = status_res.stdout.decode("utf-8", errors="replace").split("\x00")
        i = 0
        while i < len(tokens):
            code = tokens[i].lstrip("\r\n")
            i += 1
            if not code:
                continue
            status_char = code[0]
            if status_char in ("R", "C") and i + 1 < len(tokens):
                old_p, new_p = tokens[i], tokens[i + 1]
                i += 2
                status_map[new_p] = (status_char, old_p)
            elif i < len(tokens):
                p = tokens[i]
                i += 1
                status_map[p] = (status_char, None)

    num_entries: list[tuple[int, int, bool, str, str | None]] = []
    if num_res.returncode == 0:
        num_entries = _parse_numstat_z(num_res.stdout.decode("utf-8", errors="replace"))

    files: list[FileChangeDetail] = []
    seen: set[str] = set()
    for added, deleted, is_binary, path, old_path in num_entries:
        status_char, mapped_old = status_map.get(path, ("M", old_path))
        if mapped_old is not None and old_path is None:
            old_path = mapped_old
        if status_char == "R" and old_path is None:
            old_path = mapped_old
        files.append(
            FileChangeDetail(
                path=path,
                old_path=old_path,
                status=status_char,
                added=added,
                deleted=deleted,
                is_binary=is_binary,
                directory=directory_of(path),
                subsystem=subsystem_of(path),
            )
        )
        seen.add(path)

    for path, (status_char, old_path) in status_map.items():
        if path not in seen:
            files.append(
                FileChangeDetail(
                    path=path,
                    old_path=old_path,
                    status=status_char,
                    added=0,
                    deleted=0,
                    is_binary=False,
                    directory=directory_of(path),
                    subsystem=subsystem_of(path),
                )
            )
    return files


def _build_history_index(repo_root: Path, ref: str, head_sha: str | None) -> HistoryIndex:
    """Single-pass chronological history read computing ApacheJIT-calibrated 12 metrics."""
    if head_sha is None:
        return HistoryIndex(
            repo_root=str(repo_root),
            branch_or_ref=ref,
            head_sha=None,
            commits_chrono=[],
            by_sha={},
        )

    # Single-pass chronological history read (no -M/-C copy scan, no per-merge subprocesses).
    # Exact rename/copy/status detection (-M -C) runs on demand when opening a single commit.
    args = [
        "log",
        "--reverse",
        "--date-order",
        "-m",
        "--first-parent",
        "--no-renames",
        "-z",
        "--numstat",
        f"--format={_LOG_FORMAT}",
        ref,
    ]
    res = run_git(repo_root, args)
    raw_text = res.stdout.decode("utf-8", errors="replace")

    commits: list[RawCommitRecord] = []
    for chunk in raw_text.split(_RECORD_SEP):
        if not chunk:
            continue
        parts = chunk.split(_FIELD_SEP)
        if len(parts) < 12:
            continue
        sha = parts[0].strip().split()[0]
        if not sha:
            continue
        parents = [p for p in parts[1].strip().split() if p]
        author_name = parts[2]
        author_email = parts[3].strip().lower()
        committer_name = parts[4]
        committer_email = parts[5].strip().lower()
        author_ts = int(parts[6] or 0)
        commit_ts = int(parts[7] or 0)
        refs = [r.strip() for r in parts[8].split(",") if r.strip()]
        subject = parts[9].strip()
        body = parts[10].strip()
        numstat_part = parts[11]

        parsed_nums = _parse_numstat_z(numstat_part)
        record = RawCommitRecord(
            sha=sha,
            parents=parents,
            author_name=author_name,
            author_email=author_email,
            committer_name=committer_name,
            committer_email=committer_email,
            author_timestamp=author_ts,
            commit_timestamp=commit_ts,
            refs=refs,
            subject=subject,
            body=body,
            files=[
                FileChangeDetail(
                    path=path,
                    old_path=old_path,
                    status="R" if old_path else "M",
                    added=added,
                    deleted=deleted,
                    is_binary=is_binary,
                    directory=directory_of(path),
                    subsystem=subsystem_of(path),
                )
                for added, deleted, is_binary, path, old_path in parsed_nums
            ],
        )
        commits.append(record)

    # Incremental single-pass calculation of the 12 ApacheJIT metrics
    file_history_devs: dict[str, set[str]] = {}
    file_history_count: dict[str, int] = {}
    file_history_last_ts: dict[str, int] = {}

    author_commit_times: dict[str, list[int]] = {}
    author_subsys_counts: dict[str, dict[str, int]] = {}

    by_sha: dict[str, RawCommitRecord] = {}
    for rec in commits:
        by_sha[rec.sha] = rec
        now_ts = rec.author_timestamp or rec.commit_timestamp
        files = rec.files

        if not files:
            rec.metrics = None
            rec.metrics_note = "No changed files detected (e.g., empty commit or identical merge tree)."
        else:
            la = sum(f.added for f in files)
            ld = sum(f.deleted for f in files)
            total = la + ld
            ent = 0.0
            if total > 0:
                for f in files:
                    share = (f.added + f.deleted) / total
                    if share > 0:
                        ent -= share * math.log2(share)

            nf = len(files)
            dirs = {f.directory for f in files}
            subsystems = {f.subsystem for f in files}
            nd = max(1, len(dirs))
            ns = max(1, len(subsystems))

            prior_devs: set[str] = set()
            total_nuc = 0
            total_age_days = 0
            for f in files:
                # Follow rename chain back only when old_path already exists in history
                lookup_path = f.old_path if (f.old_path and f.old_path in file_history_count and f.path not in file_history_count) else f.path
                if lookup_path in file_history_count:
                    prior_devs.update(file_history_devs[lookup_path])
                    total_nuc += file_history_count[lookup_path]
                    last_t = file_history_last_ts[lookup_path]
                    total_age_days += int(max(0, now_ts - last_t) // SECONDS_PER_DAY)

            ndev = len(prior_devs) / nf
            nuc = total_nuc / nf
            age = total_age_days / nf

            prev_times = author_commit_times.get(rec.author_email, [])
            aexp = float(len(prev_times))
            arexp = sum(1.0 / (int(max(0, now_ts - t) // SECONDS_PER_YEAR) + 1) for t in prev_times)

            if ns > 1:
                asexp = MULTI_SUBSYSTEM_ASEXP
            else:
                only_subsys = next(iter(subsystems))
                asexp = float(author_subsys_counts.get(rec.author_email, {}).get(only_subsys, 0))

            rec.metrics = CommitMetricValues(
                la=la,
                ld=ld,
                nf=nf,
                nd=nd,
                ns=ns,
                ent=round(ent, 6),
                ndev=round(ndev, 6),
                age=round(age, 6),
                nuc=round(nuc, 6),
                aexp=aexp,
                arexp=round(arexp, 6),
                asexp=asexp,
            )
            if ns > 1:
                rec.metrics_note = (
                    "Multi-subsystem commit: asexp uses the ApacheJIT multi-subsystem "
                    f"median ({MULTI_SUBSYSTEM_ASEXP}) to stay in the model's training distribution."
                )

        # Update cumulative history AFTER scoring current commit (no leakage)
        touched_subsystems: set[str] = set()
        for f in files:
            key = f.path
            file_history_devs.setdefault(key, set()).add(rec.author_email)
            file_history_count[key] = file_history_count.get(key, 0) + 1
            file_history_last_ts[key] = max(file_history_last_ts.get(key, 0), now_ts)
            touched_subsystems.add(f.subsystem)

        author_commit_times.setdefault(rec.author_email, []).append(now_ts)
        sub_map = author_subsys_counts.setdefault(rec.author_email, {})
        for s in touched_subsystems:
            sub_map[s] = sub_map.get(s, 0) + 1

    return HistoryIndex(
        repo_root=str(repo_root),
        branch_or_ref=ref,
        head_sha=head_sha,
        commits_chrono=commits,
        by_sha=by_sha,
    )


def get_history_index(
    repo_root: Path,
    ref: str = "HEAD",
    *,
    refresh: bool = False,
) -> tuple[HistoryIndex, bool]:
    """Return ``(HistoryIndex, cache_hit)`` cached by ``(repo_root, ref, head_sha)``."""
    safe_ref = validate_ref(ref)
    head_sha, _branch, _is_empty = get_head_info(repo_root, safe_ref)
    key = (str(repo_root), safe_ref, head_sha or "")

    with _cache_lock:
        if not refresh and key in _history_cache:
            _history_cache.move_to_end(key)
            return _history_cache[key], True

    index = _build_history_index(repo_root, safe_ref, head_sha)

    with _cache_lock:
        _history_cache[key] = index
        _history_cache.move_to_end(key)
        while len(_history_cache) > MAX_CACHED_REPOS:
            _history_cache.popitem(last=False)
    return index, False


def get_commit_files_with_statuses(repo_root: Path, sha: str, is_merge: bool) -> list[FileChangeDetail]:
    """Fetch exact A/M/D/R/C/T/U statuses + numstat for a single inspected commit."""
    safe_sha = validate_sha(sha)
    return _parse_commit_files_for_sha(repo_root, safe_sha, is_merge=is_merge)


def get_commit_diff(
    repo_root: Path,
    sha: str,
    *,
    is_merge: bool = False,
    max_bytes: int = DEFAULT_MAX_DIFF_BYTES,
) -> tuple[str, bool, int]:
    """Return ``(diff_text, truncated, total_bytes)`` for one commit vs its first parent."""
    safe_sha = validate_sha(sha)
    args = ["show", "--format=", "-M", "-C", "--no-ext-diff", "--no-textconv"]
    if is_merge:
        args.extend(["-m", "--first-parent"])
    args.append(safe_sha)

    res = run_git(repo_root, args)
    raw = res.stdout
    total_bytes = len(raw)
    truncated = total_bytes > max_bytes
    sliced = raw[:max_bytes] if truncated else raw
    return sliced.decode("utf-8", errors="replace"), truncated, total_bytes


def clear_cache() -> None:
    """Clear the in-memory history cache (used in tests)."""
    with _cache_lock:
        _history_cache.clear()
