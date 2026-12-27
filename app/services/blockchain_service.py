"""Python bridge to the real local Hardhat blockchain via ethers.js CLI (no web3 bloat)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from app.database.connection import get_connection, utc_now_iso
from app.schemas.integrity import BlockchainRecordItem, BlockchainStatusResponse

DEFAULT_RPC_URL = "http://127.0.0.1:8545"
CLI_SCRIPT = Path("blockchain/scripts/chain_cli.mjs")


class BlockchainError(Exception):
    def __init__(self, message: str, status_code: int = 503) -> None:
        super().__init__(message)
        self.status_code = status_code


def _rpc_url() -> str:
    return (os.environ.get("HARDHAT_RPC_URL") or DEFAULT_RPC_URL).strip()


def _run_chain_cli(args: list[str], timeout: int = 20) -> dict:
    script = CLI_SCRIPT.resolve()
    if not script.is_file():
        raise BlockchainError(f"Blockchain bridge script missing: {script}", status_code=500)
    env = dict(os.environ)
    env["HARDHAT_RPC_URL"] = _rpc_url()
    try:
        res = subprocess.run(
            ["node", str(script), *args],
            cwd=str(script.parent.parent),
            capture_output=True,
            timeout=timeout,
            shell=False,
            env=env,
        )
    except FileNotFoundError as exc:
        raise BlockchainError("Node.js executable not found on PATH.", status_code=500) from exc
    except subprocess.TimeoutExpired as exc:
        raise BlockchainError("Local blockchain node request timed out.", status_code=504) from exc

    stdout = res.stdout.decode("utf-8", errors="replace").strip()
    stderr = res.stderr.decode("utf-8", errors="replace").strip()
    if res.returncode != 0:
        msg = stderr or stdout or "Blockchain command failed."
        try:
            parsed_err = json.loads(msg)
            msg = parsed_err.get("error", msg)
        except json.JSONDecodeError:
            pass
        lowered = msg.lower()
        status = 409 if ("already exists" in lowered or "recordalreadyexists" in lowered) else 503
        raise BlockchainError(msg, status_code=status)

    try:
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise BlockchainError(f"Invalid response from blockchain CLI: {stdout[:200]}", status_code=502) from exc


def get_blockchain_status() -> BlockchainStatusResponse:
    rpc = _rpc_url()
    try:
        data = _run_chain_cli(["status"], timeout=10)
        return BlockchainStatusResponse(
            connected=True,
            status="CONNECTED",
            rpc_url=data.get("rpcUrl", rpc),
            chain_id=data.get("chainId"),
            latest_block_number=data.get("latestBlockNumber"),
            contract_address=data.get("contractAddress"),
            deploy_tx_hash=data.get("deployTxHash"),
            record_count=data.get("recordCount"),
        )
    except BlockchainError:
        return BlockchainStatusResponse(
            connected=False,
            status="DISCONNECTED",
            rpc_url=rpc,
        )


def register_digest_onchain(
    *,
    integrity_report_id: int | None,
    analysis_id: str,
    commit_sha: str,
    report_sha256: str,
    db_path: Path | None = None,
) -> BlockchainRecordItem:
    data = _run_chain_cli(["register", analysis_id, commit_sha, report_sha256], timeout=25)
    now = utc_now_iso()

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO blockchain_records (
                integrity_report_id, analysis_id, commit_sha, report_sha256,
                network_name, chain_id, contract_address, tx_hash, block_number, tx_status, registered_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                integrity_report_id,
                analysis_id,
                commit_sha,
                data["reportSha256"],
                "Local Hardhat Network",
                data.get("chainId"),
                data["contractAddress"],
                data["txHash"],
                data.get("blockNumber"),
                data.get("txStatus", "confirmed"),
                now,
            ),
        )

    return BlockchainRecordItem(
        analysis_id=analysis_id,
        commit_sha=commit_sha,
        report_sha256=data["reportSha256"],
        tx_hash=data["txHash"],
        block_number=data.get("blockNumber"),
        tx_status=data.get("txStatus", "confirmed"),
        chain_id=data.get("chainId"),
        contract_address=data["contractAddress"],
        registered_at=now,
    )


def verify_digest_onchain(analysis_id: str, commit_sha: str, report_sha256: str) -> dict:
    return _run_chain_cli(["verify", analysis_id, commit_sha, report_sha256], timeout=12)


def list_onchain_records(db_path: Path | None = None) -> list[BlockchainRecordItem]:
    data = _run_chain_cli(["list"], timeout=12)
    onchain = data.get("records", [])

    # Enrich with tx_hash / block_number from local SQLite when available
    tx_map: dict[str, dict] = {}
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT analysis_id, tx_hash, block_number, tx_status, registered_at FROM blockchain_records ORDER BY id ASC"
        ).fetchall()
        for r in rows:
            tx_map[r["analysis_id"]] = dict(r)

    items: list[BlockchainRecordItem] = []
    for rec in onchain:
        meta = tx_map.get(rec["analysisId"], {})
        items.append(
            BlockchainRecordItem(
                analysis_id=rec["analysisId"],
                commit_sha=rec["commitSha"],
                report_sha256=rec["reportSha256"],
                timestamp=rec.get("timestamp"),
                registrar=rec.get("registrar"),
                tx_hash=meta.get("tx_hash"),
                block_number=meta.get("block_number"),
                tx_status=meta.get("tx_status", "confirmed"),
                chain_id=rec.get("chainId"),
                contract_address=rec.get("contractAddress"),
                registered_at=meta.get("registered_at"),
            )
        )
    return items
