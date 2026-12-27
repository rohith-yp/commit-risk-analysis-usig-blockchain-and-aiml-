"""Deterministic canonical JSON serialization and SHA-256 integrity verification."""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any

from app.database.connection import get_connection, utc_now_iso
from app.schemas.git_analysis import CommitDetailResponse
from app.schemas.integrity import IntegrityReportResponse

# Volatile / display-only fields excluded from canonical integrity bytes
VOLATILE_KEYS = {
    "analyzed_at",
    "created_at",
    "display_timestamp",
    "cached",
    "analysis_cached",
    "ui_label",
}


def _normalize_value(value: Any) -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, (str, int)):
        return value
    if isinstance(value, float):
        rounded = round(value, 6)
        return 0.0 if rounded == 0.0 else rounded
    if isinstance(value, dict):
        return {
            str(k): _normalize_value(value[k])
            for k in sorted(value.keys(), key=lambda x: str(x))
            if str(k) not in VOLATILE_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [_normalize_value(item) for item in value]
    return str(value)


def canonicalize_report(report: dict[str, Any]) -> bytes:
    """Return deterministic UTF-8 canonical JSON bytes for any analysis report dict."""
    normalized = _normalize_value(report)
    return json.dumps(
        normalized,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    """Return 64-character lowercase hexadecimal SHA-256 digest."""
    return hashlib.sha256(data).hexdigest()


def compute_report_sha256(report: dict[str, Any]) -> str:
    return sha256_hex(canonicalize_report(report))


def build_commit_integrity_payload(
    detail: CommitDetailResponse,
    analysis_id: str,
) -> dict[str, Any]:
    """Build the protected canonical report payload (no full raw diff / secrets)."""
    return {
        "schema_version": "1.0",
        "analysis_id": analysis_id,
        "commit_sha": detail.sha,
        "author_name": detail.author_name,
        "author_email": detail.author_email,
        "commit_timestamp": detail.commit_timestamp,
        "message_subject": detail.message_subject,
        "parents": sorted(detail.parents),
        "lines_added": detail.lines_added,
        "lines_deleted": detail.lines_deleted,
        "files_changed": sorted(
            [
                {
                    "path": f.path,
                    "old_path": f.old_path,
                    "status": f.status,
                    "added": f.added,
                    "deleted": f.deleted,
                    "is_binary": f.is_binary,
                }
                for f in detail.files_changed
            ],
            key=lambda item: item["path"],
        ),
        "metrics": detail.metrics.model_dump() if detail.metrics else None,
        "risk": (
            {
                "risk_score": detail.risk.risk_score,
                "is_risky": detail.risk.is_risky,
                "risk_level": detail.risk.risk_level,
                "threshold": detail.risk.threshold,
                "model_version": detail.risk.model_version,
            }
            if detail.risk
            else None
        ),
    }


def create_and_store_integrity_report(
    detail: CommitDetailResponse,
    *,
    analysis_id: str | None = None,
    db_path: Path | None = None,
) -> IntegrityReportResponse:
    aid = (analysis_id or f"ir-{uuid.uuid4().hex[:12]}").strip()
    payload = build_commit_integrity_payload(detail, aid)
    canonical_bytes = canonicalize_report(payload)
    digest = sha256_hex(canonical_bytes)
    model_version = detail.risk.model_version if detail.risk else "unscored"
    now = utc_now_iso()

    with get_connection(db_path) as conn:
        repo_row = conn.execute(
            "SELECT id FROM repositories WHERE repo_root = ?",
            (detail.repo_root,),
        ).fetchone()
        repo_id = int(repo_row["id"]) if repo_row else None

        existing = conn.execute(
            "SELECT analysis_id FROM integrity_reports WHERE analysis_id = ?",
            (aid,),
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE integrity_reports
                SET commit_sha = ?, canonical_report_json = ?, report_sha256 = ?, model_version = ?, created_at = ?
                WHERE analysis_id = ?
                """,
                (detail.sha, canonical_bytes.decode("utf-8"), digest, model_version, now, aid),
            )
        else:
            conn.execute(
                """
                INSERT INTO integrity_reports
                    (analysis_id, repository_id, commit_sha, canonical_report_json, report_sha256, model_version, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (aid, repo_id, detail.sha, canonical_bytes.decode("utf-8"), digest, model_version, now),
            )

        chain = conn.execute(
            """
            SELECT tx_hash, block_number FROM blockchain_records
            WHERE analysis_id = ? ORDER BY id DESC LIMIT 1
            """,
            (aid,),
        ).fetchone()

    return IntegrityReportResponse(
        analysis_id=aid,
        commit_sha=detail.sha,
        repo_root=detail.repo_root,
        model_version=model_version,
        report_sha256=digest,
        canonical_report=json.loads(canonical_bytes.decode("utf-8")),
        created_at=now,
        blockchain_tx_hash=chain["tx_hash"] if chain else None,
        block_number=chain["block_number"] if chain else None,
    )


def get_integrity_report(analysis_id: str, db_path: Path | None = None) -> dict | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT ir.*, r.repo_root,
                (SELECT br.tx_hash FROM blockchain_records br WHERE br.analysis_id = ir.analysis_id ORDER BY br.id DESC LIMIT 1) AS tx_hash,
                (SELECT br.block_number FROM blockchain_records br WHERE br.analysis_id = ir.analysis_id ORDER BY br.id DESC LIMIT 1) AS block_number
            FROM integrity_reports ir
            LEFT JOIN repositories r ON r.id = ir.repository_id
            WHERE ir.analysis_id = ?
            """,
            (analysis_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "analysis_id": row["analysis_id"],
        "commit_sha": row["commit_sha"],
        "repo_root": row["repo_root"] or "",
        "canonical_report": json.loads(row["canonical_report_json"]),
        "canonical_report_json": row["canonical_report_json"],
        "report_sha256": row["report_sha256"],
        "model_version": row["model_version"],
        "created_at": row["created_at"],
        "tx_hash": row["tx_hash"],
        "block_number": row["block_number"],
    }


def list_integrity_reports(limit: int = 50, db_path: Path | None = None) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT ir.*, r.repo_root,
                (SELECT br.tx_hash FROM blockchain_records br WHERE br.analysis_id = ir.analysis_id ORDER BY br.id DESC LIMIT 1) AS tx_hash,
                (SELECT br.block_number FROM blockchain_records br WHERE br.analysis_id = ir.analysis_id ORDER BY br.id DESC LIMIT 1) AS block_number
            FROM integrity_reports ir
            LEFT JOIN repositories r ON r.id = ir.repository_id
            ORDER BY ir.id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [
        {
            "analysis_id": row["analysis_id"],
            "commit_sha": row["commit_sha"],
            "repo_root": row["repo_root"] or "",
            "canonical_report": json.loads(row["canonical_report_json"]),
            "report_sha256": row["report_sha256"],
            "model_version": row["model_version"],
            "created_at": row["created_at"],
            "blockchain_tx_hash": row["tx_hash"],
            "block_number": row["block_number"],
        }
        for row in rows
    ]
