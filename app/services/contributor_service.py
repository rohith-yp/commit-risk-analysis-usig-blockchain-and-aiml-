"""Contributor attribution (.mailmap-aware) and statistical behavioural anomaly detection."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.schemas.contributors import AnomalyRecord, ContributorProfile, ContributorsResponse
from app.services.git_service import (
    RawCommitRecord,
    get_history_index,
    run_git,
    validate_ref,
    validate_repo_path,
)

IDENTITY_DISCLAIMER = (
    "Git author names and email addresses are self-reported metadata and do not prove real-world identity."
)
ANOMALY_DISCLAIMER = (
    "Statistical deviations highlight unusual commit patterns for human review only; "
    "they do not indicate malicious intent or misconduct."
)


def _iso_utc(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def _day_key(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def _robust_z(value: float, samples: list[float]) -> float:
    """Modified Z-score using median and MAD (falls back to 0 when MAD is zero)."""
    if len(samples) < 4:
        return 0.0
    arr = np.asarray(samples, dtype=np.float64)
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    if mad == 0.0:
        return 0.0
    return 0.6745 * (value - med) / mad


def _iqr_upper_fence(samples: list[float], factor: float = 1.5) -> float | None:
    if len(samples) < 4:
        return None
    arr = np.asarray(samples, dtype=np.float64)
    q1 = float(np.percentile(arr, 25))
    q3 = float(np.percentile(arr, 75))
    iqr = q3 - q1
    return q3 + factor * iqr


def _resolve_mailmap(
    repo_root: Path,
    identities: set[tuple[str, str]],
) -> tuple[dict[tuple[str, str], tuple[str, str]], bool]:
    """Map (author_name, author_email) -> canonical (name, email) via git check-mailmap."""
    mailmap_file = repo_root / ".mailmap"
    has_head_mailmap = (
        run_git(repo_root, ["cat-file", "-e", "HEAD:.mailmap"], check=False).returncode == 0
    )
    if (not mailmap_file.is_file() and not has_head_mailmap) or not identities:
        return {ident: ident for ident in identities}, False

    mapping: dict[tuple[str, str], tuple[str, str]] = {}
    for name, email in identities:
        res = run_git(repo_root, ["check-mailmap", f"{name} <{email}>"], check=False)
        if res.returncode == 0:
            line = res.stdout.decode("utf-8", errors="replace").strip()
            if "<" in line and line.endswith(">"):
                c_name = line[: line.rfind("<")].strip() or name
                c_email = line[line.rfind("<") + 1 : -1].strip().lower() or email
                mapping[(name, email)] = (c_name, c_email)
                continue
        mapping[(name, email)] = (name, email)
    return mapping, True


def analyze_contributors(
    raw_path: str,
    *,
    branch: str | None = None,
    max_commits: int = 500,
) -> ContributorsResponse:
    repo_root = validate_repo_path(raw_path)
    safe_ref = validate_ref(branch)
    index, _ = get_history_index(repo_root, safe_ref)
    records: list[RawCommitRecord] = index.commits_chrono[-max_commits:] if index.commits_chrono else []

    if not records:
        return ContributorsResponse(
            repo_root=str(repo_root),
            branch_or_ref=safe_ref,
            commits_analyzed=0,
            mailmap_applied=(repo_root / ".mailmap").is_file(),
            contributors=[],
            anomalies=[],
            identity_disclaimer=IDENTITY_DISCLAIMER,
            anomaly_disclaimer=ANOMALY_DISCLAIMER,
        )

    identities = {(r.author_name, r.author_email) for r in records}
    mailmap, mailmap_applied = _resolve_mailmap(repo_root, identities)

    # Repo-wide fallback baselines
    repo_sizes = [float(sum(f.added + f.deleted for f in r.files)) for r in records if r.files]
    repo_file_counts = [float(len(r.files)) for r in records if r.files]
    repo_size_fence = _iqr_upper_fence(repo_sizes)
    repo_nf_fence = _iqr_upper_fence(repo_file_counts)

    # Group records chronologically per canonical contributor
    by_contrib: dict[str, list[RawCommitRecord]] = defaultdict(list)
    display_names: dict[str, Counter[str]] = defaultdict(Counter)
    aliases: dict[str, set[str]] = defaultdict(set)
    file_to_contribs: dict[str, set[str]] = defaultdict(set)
    file_touch_history: dict[str, list[str]] = defaultdict(list)

    for r in records:
        c_name, c_email = mailmap.get((r.author_name, r.author_email), (r.author_name, r.author_email))
        by_contrib[c_email].append(r)
        display_names[c_email][c_name] += 1
        aliases[c_email].add(f"{r.author_name} <{r.author_email}>")
        for f in r.files:
            file_to_contribs[f.path].add(c_email)

    anomalies: list[AnomalyRecord] = []
    seen_prior_commits: dict[str, int] = defaultdict(int)
    seen_prior_sizes: dict[str, list[float]] = defaultdict(list)
    seen_prior_nf: dict[str, list[float]] = defaultdict(list)
    seen_prior_subsystems: dict[str, set[str]] = defaultdict(set)
    seen_prior_ns: dict[str, list[int]] = defaultdict(list)
    daily_commits: dict[str, Counter[str]] = defaultdict(Counter)

    for r in records:
        c_name, c_email = mailmap.get((r.author_name, r.author_email), (r.author_name, r.author_email))
        ts = r.author_timestamp or r.commit_timestamp
        commit_size = float(sum(f.added + f.deleted for f in r.files))
        nf = float(len(r.files))
        subsystems = {f.subsystem for f in r.files}
        prior_n = seen_prior_commits[c_email]
        prior_sizes = seen_prior_sizes[c_email]
        prior_nf = seen_prior_nf[c_email]
        prior_subs = seen_prior_subsystems[c_email]
        prior_ns = seen_prior_ns[c_email]
        day = _day_key(ts)
        daily_commits[c_email][day] += 1

        # 1. Unusually large commit (robust Z-score + IQR fence)
        if r.files and commit_size >= 50:
            use_personal = len(prior_sizes) >= 4
            ref_samples = prior_sizes if use_personal else repo_sizes
            fence = _iqr_upper_fence(ref_samples)
            rz = _robust_z(commit_size, ref_samples)
            med_val = float(np.median(ref_samples)) if ref_samples else 0.0
            if (rz > 3.5) or (fence is not None and commit_size > max(fence, 100.0)):
                score = min(100.0, max(45.0, 40.0 + abs(rz) * 10.0))
                severity = "high" if (rz > 6.0 or commit_size >= 1000) else "medium"
                anomalies.append(
                    AnomalyRecord(
                        contributor_email=c_email,
                        contributor_name=c_name,
                        commit_sha=r.sha,
                        short_sha=r.sha[:7],
                        commit_date=_iso_utc(ts),
                        message_subject=r.subject,
                        anomaly_type="unusually_large_commit",
                        severity=severity,
                        anomaly_score=round(score, 1),
                        method="robust_zscore" if rz > 3.5 else "iqr",
                        baseline_summary=(
                            f"Author median {med_val:.0f} lines ({len(prior_sizes)} prior commits)"
                            if use_personal
                            else f"Repo median {med_val:.0f} lines (author has <4 prior commits)"
                        ),
                        deviation_summary=f"Commit changed {int(commit_size)} lines (robust z={rz:.2f})",
                        explanation=(
                            f"This commit is significantly larger than the {'contributor' if use_personal else 'repository'} "
                            "historical baseline."
                        ),
                        confidence_note=(
                            "Based on contributor's own history."
                            if use_personal
                            else "Low personal sample size (<4 prior commits); compared against repo-wide baseline."
                        ),
                    )
                )

        # 2. Unusual file modification spread
        if r.files and nf >= 4:
            use_personal_nf = len(prior_nf) >= 4
            nf_fence = _iqr_upper_fence(prior_nf) if use_personal_nf else repo_nf_fence
            if nf_fence is not None and nf > max(nf_fence, 5.0):
                rz_nf = _robust_z(nf, prior_nf if use_personal_nf else repo_file_counts)
                med_nf = float(np.median(prior_nf if use_personal_nf else repo_file_counts))
                anomalies.append(
                    AnomalyRecord(
                        contributor_email=c_email,
                        contributor_name=c_name,
                        commit_sha=r.sha,
                        short_sha=r.sha[:7],
                        commit_date=_iso_utc(ts),
                        message_subject=r.subject,
                        anomaly_type="unusual_file_spread",
                        severity="medium" if nf < 15 else "high",
                        anomaly_score=round(min(95.0, 50.0 + (nf - nf_fence) * 3.0), 1),
                        method="iqr",
                        baseline_summary=f"Median {med_nf:.1f} files/commit (upper fence {nf_fence:.1f})",
                        deviation_summary=f"Modified {int(nf)} files in one commit (robust z={rz_nf:.2f})",
                        explanation="Touches unusually many files compared to historical commit breadth.",
                        confidence_note=(
                            "Personal baseline." if use_personal_nf else "Repo-wide fallback (<4 personal commits)."
                        ),
                    )
                )

        # 3. Outside historical subsystem
        new_subs = sorted(subsystems - prior_subs) if prior_n >= 4 else []
        if new_subs and len(prior_subs) >= 1:
            anomalies.append(
                AnomalyRecord(
                    contributor_email=c_email,
                    contributor_name=c_name,
                    commit_sha=r.sha,
                    short_sha=r.sha[:7],
                    commit_date=_iso_utc(ts),
                    message_subject=r.subject,
                    anomaly_type="outside_historical_subsystem",
                    severity="info" if len(new_subs) == 1 else "medium",
                    anomaly_score=round(min(85.0, 35.0 + len(new_subs) * 15.0), 1),
                    method="subsystem_baseline",
                    baseline_summary=f"Previously active in: {', '.join(sorted(prior_subs)[:6])}",
                    deviation_summary=f"First time modifying: {', '.join(new_subs[:5])}",
                    explanation="Contributor modified top-level subsystem(s) outside their prior commit history.",
                    confidence_note=f"Evaluated after {prior_n} prior commits in this window.",
                )
            )

        # 4. Unexpected cross-subsystem change
        if len(subsystems) >= 3 and prior_ns and float(np.median(prior_ns)) <= 1.5 and prior_n >= 3:
            anomalies.append(
                AnomalyRecord(
                    contributor_email=c_email,
                    contributor_name=c_name,
                    commit_sha=r.sha,
                    short_sha=r.sha[:7],
                    commit_date=_iso_utc(ts),
                    message_subject=r.subject,
                    anomaly_type="unexpected_cross_subsystem",
                    severity="medium" if len(subsystems) == 3 else "high",
                    anomaly_score=round(min(92.0, 45.0 + len(subsystems) * 10.0), 1),
                    method="subsystem_baseline",
                    baseline_summary=f"Median subsystems/commit: {float(np.median(prior_ns)):.1f}",
                    deviation_summary=f"Spanned {len(subsystems)} subsystems: {', '.join(sorted(subsystems)[:5])}",
                    explanation="Unusually broad architectural change compared with the author's normal scope.",
                    confidence_note=f"Evaluated over {prior_n} prior commits.",
                )
            )

        # 5. Unfamiliar contributor modifying established hotspot files
        if prior_n < 3 and r.files:
            hot_touched = [
                f.path for f in r.files
                if len([e for e in file_touch_history.get(f.path, []) if e != c_email]) >= 3
            ]
            if hot_touched:
                anomalies.append(
                    AnomalyRecord(
                        contributor_email=c_email,
                        contributor_name=c_name,
                        commit_sha=r.sha,
                        short_sha=r.sha[:7],
                        commit_date=_iso_utc(ts),
                        message_subject=r.subject,
                        anomaly_type="unfamiliar_hotspot_modification",
                        severity="medium",
                        anomaly_score=58.0,
                        method="hotspot_ownership",
                        baseline_summary=f"Contributor had {prior_n} prior commits; files had >=3 prior edits by others",
                        deviation_summary=f"Touched established file(s): {', '.join(hot_touched[:4])}",
                        explanation="A contributor new to this repository window edited frequently modified files.",
                        confidence_note="Review hint only — onboarding or pair-authored changes trigger this too.",
                    )
                )

        # Update cumulative history
        seen_prior_commits[c_email] += 1
        if r.files:
            seen_prior_sizes[c_email].append(commit_size)
            seen_prior_nf[c_email].append(nf)
            seen_prior_ns[c_email].append(len(subsystems))
            seen_prior_subsystems[c_email].update(subsystems)
            for f in r.files:
                file_touch_history[f.path].append(c_email)

    # 6. Unusual commit frequency spike (post-pass per author day counts)
    for c_email, day_counts in daily_commits.items():
        if len(day_counts) < 3:
            continue
        counts = [float(v) for v in day_counts.values()]
        med_day = float(np.median(counts))
        for day, cnt in day_counts.items():
            if cnt >= 5 and cnt > max(med_day * 3.0, 4.0):
                day_recs = [r for r in by_contrib[c_email] if _day_key(r.author_timestamp or r.commit_timestamp) == day]
                last_rec = day_recs[-1]
                c_name = display_names[c_email].most_common(1)[0][0]
                anomalies.append(
                    AnomalyRecord(
                        contributor_email=c_email,
                        contributor_name=c_name,
                        commit_sha=last_rec.sha,
                        short_sha=last_rec.sha[:7],
                        commit_date=_iso_utc(last_rec.author_timestamp or last_rec.commit_timestamp),
                        message_subject=last_rec.subject,
                        anomaly_type="unusual_commit_frequency",
                        severity="info",
                        anomaly_score=round(min(85.0, 40.0 + (cnt / max(med_day, 1.0)) * 8.0), 1),
                        method="cadence",
                        baseline_summary=f"Median {med_day:.1f} commits/active day ({len(day_counts)} active days)",
                        deviation_summary=f"{cnt} commits on {day}",
                        explanation="Commit cadence on this day was markedly higher than the contributor's median.",
                        confidence_note="Often caused by legitimate batch commits, sprints, or rebases.",
                    )
                )

    anomaly_counts = Counter(a.contributor_email for a in anomalies)

    # Build contributor profiles
    profiles: list[ContributorProfile] = []
    for c_email, recs in by_contrib.items():
        sizes = [float(sum(f.added + f.deleted for f in r.files)) for r in recs]
        nfs = [len(r.files) for r in recs]
        total_added = sum(f.added for r in recs for f in r.files)
        total_deleted = sum(f.deleted for r in recs for f in r.files)
        unique_files = {f.path for r in recs for f in r.files}
        sub_counter: Counter[str] = Counter()
        collab_counter: Counter[str] = Counter()
        for r in recs:
            for s in {f.subsystem for f in r.files}:
                sub_counter[s] += 1
        for fp in unique_files:
            for other in file_to_contribs.get(fp, set()):
                if other != c_email:
                    collab_counter[other] += 1

        timestamps = [r.author_timestamp or r.commit_timestamp for r in recs]
        first_ts, last_ts = min(timestamps), max(timestamps)
        span_days = round(max(0, last_ts - first_ts) / 86400.0, 2)
        weeks = max(span_days / 7.0, 1.0)
        c_name = display_names[c_email].most_common(1)[0][0]

        profiles.append(
            ContributorProfile(
                canonical_email=c_email,
                display_name=c_name,
                aliases=sorted(aliases[c_email]),
                commit_count=len(recs),
                files_modified=len(unique_files),
                total_added=total_added,
                total_deleted=total_deleted,
                avg_commit_size=round(float(np.mean(sizes)), 2) if sizes else 0.0,
                median_commit_size=round(float(np.median(sizes)), 2) if sizes else 0.0,
                avg_files_per_commit=round(float(np.mean(nfs)), 2) if nfs else 0.0,
                frequent_subsystems=dict(sub_counter.most_common(8)),
                active_span_days=span_days,
                commits_per_week=round(len(recs) / weeks, 2),
                first_commit_date=_iso_utc(first_ts),
                last_commit_date=_iso_utc(last_ts),
                collaborators=[e for e, _ in collab_counter.most_common(8)],
                anomaly_count=anomaly_counts.get(c_email, 0),
                baseline_note=(
                    "Sufficient history for personal statistical baselines."
                    if len(recs) >= 4
                    else "Limited history (<4 commits); repo-wide fallback baselines used for size anomalies."
                ),
            )
        )

    profiles.sort(key=lambda p: (-p.commit_count, p.canonical_email))
    anomalies.sort(key=lambda a: (-a.anomaly_score, a.commit_date))

    return ContributorsResponse(
        repo_root=str(repo_root),
        branch_or_ref=safe_ref,
        commits_analyzed=len(records),
        mailmap_applied=mailmap_applied,
        contributors=profiles,
        anomalies=anomalies,
        identity_disclaimer=IDENTITY_DISCLAIMER,
        anomaly_disclaimer=ANOMALY_DISCLAIMER,
    )
