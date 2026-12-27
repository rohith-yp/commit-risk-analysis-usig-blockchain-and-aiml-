"""CommitHub Audit PDF generator (clean HTML -> headless Chrome/Edge PDF, zero extra Python deps)."""

from __future__ import annotations

import html
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app.schemas.contributors import ContributorsResponse
from app.schemas.git_analysis import RepoAnalysisResponse
from app.services.blockchain_service import get_blockchain_status
from app.services.hashing_service import list_integrity_reports

_BROWSER_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    Path("/usr/bin/chromium"),
    Path("/usr/bin/chromium-browser"),
    Path("/usr/bin/google-chrome"),
]


class ReportGenerationError(Exception):
    pass


def _find_browser() -> Path | None:
    env_path = (os.environ.get("CHROMIUM_PATH") or "").strip()
    if env_path and Path(env_path).is_file():
        return Path(env_path)
    for p in _BROWSER_CANDIDATES:
        if p.is_file():
            return p
    for name in ("chromium", "chromium-browser", "google-chrome", "chrome"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def _esc(val: object) -> str:
    return html.escape(str(val if val is not None else "—"))


def _build_recommendations(
    analysis: RepoAnalysisResponse,
    contributors: ContributorsResponse,
) -> list[tuple[str, str, str]]:
    """Derive concrete, evidence-backed audit recommendations strictly from real repo data."""
    recs: list[tuple[str, str, str]] = []

    if analysis.high_risk_count > 0:
        top_shas = ", ".join(
            c.short_sha
            for c in sorted(
                [c for c in analysis.commits if c.risk and c.risk.risk_level == "high"],
                key=lambda x: -(x.risk.risk_score if x.risk else 0),
            )[:5]
        )
        recs.append((
            "HIGH",
            f"Prioritize peer review of {analysis.high_risk_count} high-risk commit(s)",
            f"Focus code review and targeted regression tests on commits scoring >= 70% (top: {top_shas}). "
            "Recall that high risk scores indicate structural complexity/churn hints, not confirmed bugs.",
        ))

    if analysis.large_commit_count > 0:
        recs.append((
            "MEDIUM",
            f"Break down large commits ({analysis.large_commit_count} detected)",
            "Commits modifying >= 500 lines or >= 15 files increase review fatigue and defect likelihood. "
            "Enforce smaller, atomic pull requests with focused commit scopes.",
        ))

    if analysis.broad_architectural_count > 0:
        recs.append((
            "MEDIUM",
            f"Add integration tests for broad cross-subsystem changes ({analysis.broad_architectural_count} detected)",
            "Changes touching >= 3 top-level subsystems or >= 5 directories carry higher coupling risk. "
            "Require architectural review and automated integration checks before merge.",
        ))

    if analysis.file_hotspots:
        top_hs = analysis.file_hotspots[:3]
        names = ", ".join(f"{h.path} ({h.change_frequency} changes)" for h in top_hs)
        recs.append((
            "MEDIUM",
            "Refactor & stabilize top file hotspots",
            f"Files with repeated churn attract defects over time: {names}. "
            "Consider splitting oversized modules and raising unit-test coverage on these paths.",
        ))

    high_anoms = [a for a in contributors.anomalies if a.severity == "high"]
    if high_anoms:
        recs.append((
            "MEDIUM",
            f"Verify {len(high_anoms)} high-severity behavioural deviation(s)",
            "Statistical outliers (unusual commit size/spread/cross-subsystem scope) were detected against "
            "historical baselines. Confirm reviewer sign-off — deviations do not imply malicious intent.",
        ))

    if not contributors.mailmap_applied:
        recs.append((
            "LOW",
            "Add a .mailmap file for accurate contributor attribution",
            "No .mailmap was found in this repository. Adding one merges alternate developer emails/names "
            "so contributor experience metrics (aexp/arexp/asexp) remain consistent.",
        ))

    if not recs:
        recs.append((
            "LOW",
            "Maintain current commit hygiene",
            "No high-risk commits, large-churn spikes, or high-severity anomalies were found in the analyzed window. "
            "Continue keeping commits small, well-scoped, and peer-reviewed.",
        ))
    return recs


def build_audit_html(
    analysis: RepoAnalysisResponse,
    contributors: ContributorsResponse,
) -> str:
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    chain_status = get_blockchain_status()
    repo_reports = [
        r for r in list_integrity_reports(limit=100)
        if not r.get("repo_root") or r.get("repo_root") == analysis.repo_root
    ][:20]

    total = max(1, analysis.commits_analyzed)
    high_pct = (analysis.high_risk_count / total) * 100
    med_pct = (analysis.medium_risk_count / total) * 100
    low_pct = (analysis.low_risk_count / total) * 100

    recs = _build_recommendations(analysis, contributors)

    top_commits = sorted(
        analysis.commits,
        key=lambda c: -(c.risk.risk_score if c.risk else -1),
    )[:25]
    commit_rows = "".join(
        f"""<tr>
            <td class="mono">{_esc(c.short_sha)}</td>
            <td>{_esc(c.message_subject[:72])}</td>
            <td>{_esc(c.author_name)}</td>
            <td class="mono">{_esc(c.commit_date[:10])}</td>
            <td class="mono">+{c.lines_added}/-{c.lines_deleted} ({len(c.files_changed)}f)</td>
            <td><span class="pill pill-{_esc(c.risk.risk_level if c.risk else 'info')}">{_esc((f'{c.risk.risk_score*100:.1f}% {c.risk.risk_level.upper()}') if c.risk else 'UNSCORED')}</span></td>
            <td class="small">{_esc(', '.join(i.code.replace('_',' ') for i in c.risk.risk_indicators[:3]) if c.risk and c.risk.risk_indicators else '—')}</td>
        </tr>"""
        for c in top_commits
    )

    hotspot_rows = "".join(
        f"""<tr>
            <td class="mono">{_esc(h.path)}</td>
            <td>{_esc(h.subsystem)}</td>
            <td>{h.change_frequency}</td>
            <td class="mono">+{h.total_added}/-{h.total_deleted}</td>
            <td>{h.contributor_count}</td>
            <td>{f'{h.avg_risk_score*100:.1f}%' if h.avg_risk_score is not None else '—'}</td>
            <td><strong>{h.hotspot_score:.1f}</strong></td>
        </tr>"""
        for h in analysis.file_hotspots[:20]
    )

    contrib_rows = "".join(
        f"""<tr>
            <td><strong>{_esc(p.display_name)}</strong><br><span class="mono muted">{_esc(p.canonical_email)}</span></td>
            <td>{p.commit_count}</td>
            <td>{p.files_modified}</td>
            <td class="mono">+{p.total_added}/-{p.total_deleted}</td>
            <td class="mono">{p.median_commit_size:.0f} / {p.avg_commit_size:.0f}</td>
            <td>{p.anomaly_count}</td>
        </tr>"""
        for p in contributors.contributors[:20]
    )

    anomaly_rows = "".join(
        f"""<tr>
            <td class="mono">{_esc(a.short_sha)}</td>
            <td>{_esc(a.contributor_name)}</td>
            <td><span class="pill pill-{_esc(a.severity)}">{_esc(a.anomaly_type.replace('_',' '))}</span></td>
            <td>{a.anomaly_score:.0f}/100</td>
            <td class="small"><strong>Base:</strong> {_esc(a.baseline_summary)}<br><strong>Obs:</strong> {_esc(a.deviation_summary)}</td>
        </tr>"""
        for a in contributors.anomalies[:20]
    ) or '<tr><td colspan="5" class="muted">No notable statistical anomalies detected in this commit window.</td></tr>'

    rec_items = "".join(
        f"""<div class="rec rec-{lvl.lower()}">
            <div class="rec-head"><span class="pill pill-{ 'high' if lvl=='HIGH' else ('medium' if lvl=='MEDIUM' else 'low') }">{lvl}</span> <strong>{_esc(title)}</strong></div>
            <div class="small">{_esc(desc)}</div>
        </div>"""
        for lvl, title, desc in recs
    )

    integrity_rows = "".join(
        f"""<tr>
            <td class="mono">{_esc(r['analysis_id'])}</td>
            <td class="mono">{_esc(r['commit_sha'][:10])}</td>
            <td class="mono">{_esc(r['report_sha256'][:20])}...</td>
            <td class="mono">{_esc((r['blockchain_tx_hash'][:14] + '...') if r.get('blockchain_tx_hash') else 'Not registered')}</td>
            <td>{_esc(r['block_number'] if r.get('block_number') is not None else '—')}</td>
        </tr>"""
        for r in repo_reports
    ) or '<tr><td colspan="5" class="muted">No canonical SHA-256 integrity reports generated for this repository yet.</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>CommitHub Audit Report - {_esc(analysis.repo_name)}</title>
<style>
  @page {{ size: A4; margin: 12mm 12mm 13mm 12mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; font-size: 8.4pt; line-height: 1.4; color: #0f172a; margin: 0; }}
  .header {{ border-left: 5px solid #1d4ed8; background: #f8fafc; border: 1px solid #cbd5e1; border-left-width: 5px; padding: 14px 18px; margin-bottom: 14px; }}
  .brand {{ font-size: 9pt; font-weight: 700; color: #1d4ed8; text-transform: uppercase; letter-spacing: 0.6px; }}
  h1 {{ margin: 3px 0 4px; font-size: 17pt; color: #0f172a; }}
  h2 {{ font-size: 11pt; color: #0f172a; border-bottom: 1.5px solid #1d4ed8; padding-bottom: 3px; margin: 14px 0 7px; page-break-after: avoid; }}
  .meta {{ font-size: 8pt; color: #475569; }}
  .kpi-row {{ display: table; width: 100%; border-collapse: separate; border-spacing: 6px 0; margin: 8px -6px 10px; }}
  .kpi {{ display: table-cell; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 4px; padding: 8px 10px; width: 16.6%; }}
  .kpi-l {{ font-size: 6.8pt; text-transform: uppercase; color: #64748b; font-weight: 700; }}
  .kpi-v {{ font-size: 14pt; font-weight: 700; color: #0f172a; margin-top: 2px; }}
  .bar {{ display: flex; height: 12px; width: 100%; border-radius: 4px; overflow: hidden; border: 1px solid #cbd5e1; margin: 6px 0 4px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 6px 0 10px; font-size: 7.4pt; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 4px 5px; text-align: left; vertical-align: top; word-break: break-word; }}
  th {{ background: #e2e8f0; font-weight: 700; text-transform: uppercase; font-size: 6.8pt; color: #334155; }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  tr {{ page-break-inside: avoid; }}
  .mono {{ font-family: Consolas, monospace; font-size: 7.2pt; }}
  .muted {{ color: #64748b; }}
  .small {{ font-size: 7.2pt; }}
  .pill {{ display: inline-block; padding: 1px 5px; border-radius: 3px; font-size: 6.6pt; font-weight: 700; white-space: nowrap; }}
  .pill-high {{ background: #fee2e2; color: #991b1b; }}
  .pill-medium {{ background: #fef3c7; color: #92400e; }}
  .pill-low {{ background: #dcfce7; color: #166534; }}
  .pill-info {{ background: #e2e8f0; color: #334155; }}
  .rec {{ border: 1px solid #cbd5e1; border-left: 4px solid #1d4ed8; padding: 7px 9px; margin-bottom: 6px; border-radius: 3px; background: #fff; page-break-inside: avoid; }}
  .rec-high {{ border-left-color: #b91c1c; }}
  .rec-medium {{ border-left-color: #d97706; }}
  .rec-low {{ border-left-color: #047857; }}
  .rec-head {{ margin-bottom: 2px; font-size: 8.2pt; }}
  .note {{ background: #f8fafc; border: 1px solid #cbd5e1; border-left: 4px solid #475569; padding: 7px 10px; font-size: 7.6pt; color: #334155; margin-top: 10px; }}
</style>
</head>
<body>
  <div class="header">
    <div class="brand">CommitHub — Repository Risk, Attribution &amp; Integrity Audit</div>
    <h1>{_esc(analysis.repo_name)}</h1>
    <div class="meta">
      <strong>Branch / Ref:</strong> <code>{_esc(analysis.branch_or_ref)}</code> &nbsp;|&nbsp;
      <strong>HEAD:</strong> <code>{_esc((analysis.head_sha or '')[:12] or 'Empty')}</code> &nbsp;|&nbsp;
      <strong>Model:</strong> <code>{_esc(analysis.model_version)}</code> (threshold {analysis.threshold*100:.0f}%) &nbsp;|&nbsp;
      <strong>Generated:</strong> {_esc(generated_at)}
    </div>
  </div>

  <h2>1. Executive Summary &amp; Risk Distribution</h2>
  <div class="kpi-row">
    <div class="kpi"><div class="kpi-l">Analyzed</div><div class="kpi-v">{analysis.commits_analyzed}</div></div>
    <div class="kpi"><div class="kpi-l">High Risk</div><div class="kpi-v" style="color:#b91c1c">{analysis.high_risk_count}</div></div>
    <div class="kpi"><div class="kpi-l">Medium Risk</div><div class="kpi-v" style="color:#b45309">{analysis.medium_risk_count}</div></div>
    <div class="kpi"><div class="kpi-l">Low Risk</div><div class="kpi-v" style="color:#047857">{analysis.low_risk_count}</div></div>
    <div class="kpi"><div class="kpi-l">Avg Score</div><div class="kpi-v">{f'{analysis.avg_risk_score*100:.1f}%' if analysis.avg_risk_score is not None else '—'}</div></div>
    <div class="kpi"><div class="kpi-l">Contributors</div><div class="kpi-v">{analysis.contributors_count}</div></div>
  </div>
  <div class="bar">
    <div style="width:{high_pct:.1f}%;background:#dc2626"></div>
    <div style="width:{med_pct:.1f}%;background:#f59e0b"></div>
    <div style="width:{low_pct:.1f}%;background:#10b981"></div>
  </div>
  <div class="small muted">
    High: {analysis.high_risk_count} ({high_pct:.1f}%) · Medium: {analysis.medium_risk_count} ({med_pct:.1f}%) · Low: {analysis.low_risk_count} ({low_pct:.1f}%) ·
    Large commits: {analysis.large_commit_count} · Broad cross-subsystem commits: {analysis.broad_architectural_count} ·
    Total commits in history: {analysis.total_commits_in_history}
  </div>

  <h2>2. What Needs to Change — Actionable Audit Recommendations</h2>
  {rec_items}

  <h2>3. Top Commits by Defect-Risk Score (Up to 25)</h2>
  <table>
    <thead><tr><th>SHA</th><th>Message</th><th>Author</th><th>Date</th><th>Churn</th><th>Risk</th><th>Key Indicators</th></tr></thead>
    <tbody>{commit_rows}</tbody>
  </table>

  <h2>4. File Hotspots &amp; Churn Analysis (Top 20)</h2>
  <table>
    <thead><tr><th>File</th><th>Subsystem</th><th>Changes</th><th>Churn (+/-)</th><th>Authors</th><th>Avg Risk</th><th>Score</th></tr></thead>
    <tbody>{hotspot_rows}</tbody>
  </table>

  <h2>5. Contributor Attribution Summary (.mailmap: {'Applied' if contributors.mailmap_applied else 'Not present'})</h2>
  <table>
    <thead><tr><th>Contributor</th><th>Commits</th><th>Files</th><th>Total Churn</th><th>Med / Avg Size</th><th>Anomalies</th></tr></thead>
    <tbody>{contrib_rows}</tbody>
  </table>

  <h2>6. Behavioural Anomaly Detections</h2>
  <table>
    <thead><tr><th>SHA</th><th>Contributor</th><th>Anomaly Type</th><th>Score</th><th>Baseline vs Observed</th></tr></thead>
    <tbody>{anomaly_rows}</tbody>
  </table>

  <h2>7. SHA-256 Integrity &amp; Local Blockchain Audit</h2>
  <p class="small">
    <strong>Blockchain Status:</strong> {_esc(chain_status.status)} &nbsp;|&nbsp;
    <strong>Network:</strong> {_esc(chain_status.network_name)} &nbsp;|&nbsp;
    <strong>Chain ID:</strong> {_esc(chain_status.chain_id)} &nbsp;|&nbsp;
    <strong>Contract:</strong> <span class="mono">{_esc(chain_status.contract_address)}</span>
  </p>
  <table>
    <thead><tr><th>Analysis ID</th><th>Commit SHA</th><th>Report SHA-256</th><th>On-Chain Tx</th><th>Block</th></tr></thead>
    <tbody>{integrity_rows}</tbody>
  </table>

  <div class="note">
    <strong>Methodology &amp; Disclaimers:</strong>
    Commit risk scores come from the local ONNX DeepMLP model (<code>{_esc(analysis.model_version)}</code>) trained on ApacheJIT Java commits (2003–2014).
    Precision at threshold 0.50 is ~0.34 on test data: scores are review hints, <strong>not</strong> confirmed defects or security vulnerabilities.
    Contributor identities are self-reported Git metadata; statistical anomalies highlight unusual patterns for human review and do not imply malicious intent.
    SHA-256 digests are one-way fingerprints verifying report integrity relative to the registered hash; local Hardhat records are for development/demo use only.
  </div>
</body>
</html>"""


def render_audit_pdf(
    analysis: RepoAnalysisResponse,
    contributors: ContributorsResponse,
) -> bytes:
    browser = _find_browser()
    if browser is None:
        raise ReportGenerationError(
            "No headless Chromium browser (Chrome/Edge) found on the server to render PDF."
        )
    html_content = build_audit_html(analysis, contributors)
    with tempfile.TemporaryDirectory() as td:
        html_path = Path(td) / "audit.html"
        pdf_path = Path(td) / "audit.pdf"
        html_path.write_text(html_content, encoding="utf-8")
        url = html_path.as_uri()
        res = subprocess.run(
            [
                str(browser),
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                url,
            ],
            capture_output=True,
            timeout=30,
            shell=False,
        )
        if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            raise ReportGenerationError(f"PDF rendering failed: {stderr or 'empty output'}")
        return pdf_path.read_bytes()
