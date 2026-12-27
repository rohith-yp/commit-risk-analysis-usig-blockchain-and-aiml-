"""Pydantic schemas for canonical SHA-256 report integrity and local Hardhat verification."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class IntegrityCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=1024)
    sha: str = Field(min_length=4, max_length=64)
    branch: str | None = Field(default=None, max_length=256)
    analysis_id: str | None = Field(default=None, max_length=64)


class IntegrityReportResponse(BaseModel):
    analysis_id: str
    commit_sha: str
    repo_root: str
    model_version: str
    report_sha256: str = Field(description="64-character hex SHA-256 digest of canonical report bytes")
    canonical_report: dict
    created_at: str
    blockchain_tx_hash: str | None = None
    block_number: int | None = None


class IntegrityVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analysis_id: str = Field(min_length=1, max_length=64)
    commit_sha: str | None = None
    report_override: dict | None = Field(
        default=None,
        description="Optional modified report dict to demonstrate tamper detection.",
    )


class IntegrityVerifyResponse(BaseModel):
    analysis_id: str
    commit_sha: str
    status: str = Field(
        description="VERIFIED | MISMATCH | NOT REGISTERED | BLOCKCHAIN UNAVAILABLE"
    )
    recalculated_sha256: str
    stored_sha256: str | None = None
    onchain_sha256: str | None = None
    commit_sha_matches: bool | None = None
    db_matches: bool | None = None
    onchain_matches: bool | None = None
    blockchain_tx_hash: str | None = None
    block_number: int | None = None
    explanation: str


class BlockchainStatusResponse(BaseModel):
    connected: bool
    status: str = Field(description="CONNECTED | DISCONNECTED")
    network_name: str = "Local Hardhat Network"
    rpc_url: str
    chain_id: int | None = None
    latest_block_number: int | None = None
    contract_address: str | None = None
    deploy_tx_hash: str | None = None
    record_count: int | None = None
    note: str = (
        "Local development blockchain only — records are NOT permanently or publicly immutable "
        "and may be cleared if the local node is restarted/reset."
    )


class BlockchainRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analysis_id: str = Field(min_length=1, max_length=64)


class BlockchainRecordItem(BaseModel):
    analysis_id: str
    commit_sha: str
    report_sha256: str
    timestamp: int | None = None
    registrar: str | None = None
    tx_hash: str | None = None
    block_number: int | None = None
    tx_status: str = "confirmed"
    network_name: str = "Local Hardhat Network"
    chain_id: int | None = None
    contract_address: str | None = None
    registered_at: str | None = None
