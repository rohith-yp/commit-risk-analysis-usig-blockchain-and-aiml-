"""Canonical SHA-256 integrity report creation, listing, and verification routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.schemas.integrity import (
    IntegrityCreateRequest,
    IntegrityReportResponse,
    IntegrityVerifyRequest,
    IntegrityVerifyResponse,
)
from app.services.blockchain_service import BlockchainError, verify_digest_onchain
from app.services.commit_analysis_service import get_commit_detail
from app.services.git_service import GitServiceError
from app.services.hashing_service import (
    compute_report_sha256,
    create_and_store_integrity_report,
    get_integrity_report,
    list_integrity_reports,
)

router = APIRouter(prefix="/api/integrity", tags=["integrity"])


@router.get("/reports", response_model=list[IntegrityReportResponse])
def integrity_reports(limit: int = Query(default=50, ge=1, le=200)) -> list[IntegrityReportResponse]:
    return [IntegrityReportResponse(**r) for r in list_integrity_reports(limit=limit)]


@router.get("/reports/{analysis_id}/inspect")
def inspect_integrity_report(analysis_id: str) -> dict:
    """Decode and inspect a SHA-256 integrity record with plain-English explanations.

    Note: SHA-256 is a one-way cryptographic digest (it cannot be reversed/decrypted).
    This endpoint retrieves the stored canonical report that produced the digest and
    live-verifies it against the local Hardhat smart contract.
    """
    stored = get_integrity_report(analysis_id)
    if stored is None:
        raise HTTPException(status_code=404, detail=f"Integrity report not found: {analysis_id}")

    recalculated = compute_report_sha256(stored["canonical_report"])
    db_matches = recalculated == stored["report_sha256"]

    onchain = {
        "connected": False,
        "exists": False,
        "commit_matches": None,
        "digest_matches": None,
        "stored_sha256": None,
        "timestamp": None,
        "contract_address": None,
    }
    try:
        chain_res = verify_digest_onchain(analysis_id, stored["commit_sha"], recalculated)
        onchain = {
            "connected": True,
            "exists": bool(chain_res.get("exists")),
            "commit_matches": bool(chain_res.get("commitMatches")) if chain_res.get("exists") else None,
            "digest_matches": bool(chain_res.get("digestMatches")) if chain_res.get("exists") else None,
            "stored_sha256": chain_res.get("storedSha256"),
            "timestamp": chain_res.get("timestamp"),
            "contract_address": chain_res.get("contractAddress"),
        }
    except BlockchainError:
        pass

    if onchain["connected"] and onchain["exists"]:
        status = "VERIFIED" if (db_matches and onchain["commit_matches"] and onchain["digest_matches"]) else "MISMATCH"
    elif onchain["connected"] and not onchain["exists"]:
        status = "NOT REGISTERED" if db_matches else "MISMATCH"
    else:
        status = "BLOCKCHAIN UNAVAILABLE" if db_matches else "MISMATCH"

    cr = stored["canonical_report"]
    risk = cr.get("risk") or {}
    files = cr.get("files_changed") or []
    risk_pct = f"{round(float(risk['risk_score']) * 100, 1)}%" if "risk_score" in risk else "N/A"
    plain_summary = (
        f"This record represents commit {stored['commit_sha'][:10]} "
        f"(\"{cr.get('message_subject', '')}\") by {cr.get('author_name', 'Unknown')}. "
        f"It modified {len(files)} file(s) (+{cr.get('lines_added', 0)} / -{cr.get('lines_deleted', 0)} lines). "
        f"The DeepMLP model ({stored['model_version']}) scored it at {risk_pct} defect risk "
        f"({risk.get('risk_level', 'unscored')}). "
        + (
            "Re-hashing this canonical report produces the exact same SHA-256 digest stored on-chain, proving it has not been altered since registration."
            if status == "VERIFIED"
            else "Current verification status: " + status + "."
        )
    )

    return {
        "analysis_id": stored["analysis_id"],
        "commit_sha": stored["commit_sha"],
        "status": status,
        "hash_algorithm": "SHA-256 (one-way digest — verified by re-hashing, not decryption)",
        "report_sha256": stored["report_sha256"],
        "recalculated_sha256": recalculated,
        "db_matches": db_matches,
        "blockchain_tx_hash": stored["tx_hash"],
        "block_number": stored["block_number"],
        "onchain": onchain,
        "plain_english_meaning": plain_summary,
        "field_explanations": {
            "report_sha256": "64-hex-char fingerprint of the canonical JSON report. Changing even 1 character alters this completely.",
            "commit_sha": "Actual Git commit object ID identifying the code snapshot inside the repository.",
            "tx_hash": "Unique Ethereum transaction receipt ID on the Local Hardhat Network confirming registration.",
            "block_number": "Block height on the local chain where the registration transaction was mined.",
            "contract_address": "Address of the CommitIntegrityRegistry smart contract holding only hashes and IDs (no raw code).",
        },
        "decoded_report": cr,
        "created_at": stored["created_at"],
    }


@router.post("/reports", response_model=IntegrityReportResponse)
def create_integrity_report(payload: IntegrityCreateRequest, request: Request) -> IntegrityReportResponse:
    try:
        detail = get_commit_detail(
            payload.path,
            payload.sha,
            request.app.state.model,
            request.app.state.metadata,
            branch=payload.branch,
        )
        return create_and_store_integrity_report(detail, analysis_id=payload.analysis_id)
    except GitServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/verify", response_model=IntegrityVerifyResponse)
def verify_integrity(payload: IntegrityVerifyRequest) -> IntegrityVerifyResponse:
    stored = get_integrity_report(payload.analysis_id)
    if stored is None:
        return IntegrityVerifyResponse(
            analysis_id=payload.analysis_id,
            commit_sha=payload.commit_sha or "",
            status="NOT REGISTERED",
            recalculated_sha256="",
            explanation="No integrity report exists in the local database for this analysis_id.",
        )

    report_to_check = payload.report_override if payload.report_override is not None else stored["canonical_report"]
    expected_commit = payload.commit_sha or stored["commit_sha"]
    recalculated = compute_report_sha256(report_to_check)
    db_matches = recalculated == stored["report_sha256"]
    commit_matches_db = expected_commit == stored["commit_sha"]

    try:
        chain_res = verify_digest_onchain(payload.analysis_id, expected_commit, recalculated)
    except BlockchainError as exc:
        return IntegrityVerifyResponse(
            analysis_id=payload.analysis_id,
            commit_sha=expected_commit,
            status="BLOCKCHAIN UNAVAILABLE" if (db_matches and commit_matches_db) else "MISMATCH",
            recalculated_sha256=recalculated,
            stored_sha256=stored["report_sha256"],
            onchain_sha256=None,
            commit_sha_matches=commit_matches_db,
            db_matches=db_matches,
            onchain_matches=None,
            blockchain_tx_hash=stored["tx_hash"],
            block_number=stored["block_number"],
            explanation=(
                f"Local blockchain unavailable ({exc}). "
                + (
                    "Local database SHA-256 matched."
                    if (db_matches and commit_matches_db)
                    else "Local report digest or commit SHA MISMATCH detected!"
                )
            ),
        )

    if not chain_res.get("exists"):
        return IntegrityVerifyResponse(
            analysis_id=payload.analysis_id,
            commit_sha=expected_commit,
            status="NOT REGISTERED" if (db_matches and commit_matches_db) else "MISMATCH",
            recalculated_sha256=recalculated,
            stored_sha256=stored["report_sha256"],
            onchain_sha256=None,
            commit_sha_matches=commit_matches_db,
            db_matches=db_matches,
            onchain_matches=None,
            blockchain_tx_hash=stored["tx_hash"],
            block_number=stored["block_number"],
            explanation="Analysis report exists in SQLite but has not been registered on the local Hardhat contract yet.",
        )

    onchain_sha = chain_res.get("storedSha256")
    onchain_ok = bool(chain_res.get("digestMatches")) and bool(chain_res.get("commitMatches"))
    verified = db_matches and commit_matches_db and onchain_ok

    return IntegrityVerifyResponse(
        analysis_id=payload.analysis_id,
        commit_sha=expected_commit,
        status="VERIFIED" if verified else "MISMATCH",
        recalculated_sha256=recalculated,
        stored_sha256=stored["report_sha256"],
        onchain_sha256=onchain_sha,
        commit_sha_matches=bool(chain_res.get("commitMatches")) and commit_matches_db,
        db_matches=db_matches,
        onchain_matches=bool(chain_res.get("digestMatches")),
        blockchain_tx_hash=stored["tx_hash"],
        block_number=stored["block_number"],
        explanation=(
            "Report SHA-256 digest and commit SHA match both SQLite and the local Hardhat contract. "
            "Note: matching digest proves content integrity relative to the registered hash, not model accuracy."
            if verified
            else "Integrity MISMATCH detected: report content or commit SHA differs from the stored/on-chain record."
        ),
    )
