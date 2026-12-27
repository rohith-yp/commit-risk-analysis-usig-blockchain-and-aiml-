"""Local Hardhat blockchain status, registration, and on-chain record listing routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.schemas.integrity import (
    BlockchainRecordItem,
    BlockchainRegisterRequest,
    BlockchainStatusResponse,
)
from app.services.blockchain_service import (
    BlockchainError,
    get_blockchain_status,
    list_onchain_records,
    register_digest_onchain,
)
from app.services.hashing_service import get_integrity_report

router = APIRouter(prefix="/api/blockchain", tags=["blockchain"])


@router.get("/status", response_model=BlockchainStatusResponse)
def blockchain_status() -> BlockchainStatusResponse:
    return get_blockchain_status()


@router.post("/register", response_model=BlockchainRecordItem)
def blockchain_register(payload: BlockchainRegisterRequest) -> BlockchainRecordItem:
    stored = get_integrity_report(payload.analysis_id)
    if stored is None:
        raise HTTPException(
            status_code=404,
            detail=f"Integrity report not found for analysis_id: {payload.analysis_id}",
        )
    try:
        return register_digest_onchain(
            integrity_report_id=stored["id"],
            analysis_id=stored["analysis_id"],
            commit_sha=stored["commit_sha"],
            report_sha256=stored["report_sha256"],
        )
    except BlockchainError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/records", response_model=list[BlockchainRecordItem])
def blockchain_records() -> list[BlockchainRecordItem]:
    try:
        return list_onchain_records()
    except BlockchainError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
