"""Server-side Groq API commit explanation service with redaction, consent gate, and caching."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

import httpx

from app.config import load_dotenv_file
from app.database.connection import get_connection, utc_now_iso
from app.schemas.ai import AiExplanationResponse, AiStatusResponse
from app.schemas.git_analysis import CommitDetailResponse

logger = logging.getLogger("jit.ai")

GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_MAX_DIFF_BYTES = 24_000
PROMPT_VERSION = "v1"

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b"), "[REDACTED_GROQ_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{16,}"), r"\1[REDACTED_TOKEN]"),
    (
        re.compile(r"""(?i)((?:api[_-]?key|secret|password|passwd|access[_-]?token|auth[_-]?token)\s*[:=]\s*['"]?)([^\s'"`]{8,})"""),
        r"\1[REDACTED]",
    ),
]


class GroqServiceError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _current_model() -> str:
    load_dotenv_file()
    return (os.environ.get("GROQ_MODEL") or DEFAULT_GROQ_MODEL).strip()


def _max_diff_bytes() -> int:
    load_dotenv_file()
    raw = os.environ.get("GROQ_MAX_DIFF_BYTES", str(DEFAULT_MAX_DIFF_BYTES))
    try:
        return max(1024, min(100_000, int(raw)))
    except ValueError:
        return DEFAULT_MAX_DIFF_BYTES


def get_groq_status() -> AiStatusResponse:
    load_dotenv_file()
    configured = bool((os.environ.get("GROQ_API_KEY") or "").strip())
    return AiStatusResponse(
        configured=configured,
        provider="groq",
        model=_current_model(),
        max_diff_bytes=_max_diff_bytes(),
        consent_required=True,
    )


def redact_secrets(text: str) -> tuple[str, int]:
    """Redact common API keys, tokens, credentials, and private keys before leaving localhost."""
    total = 0
    out = text
    for pattern, repl in _SECRET_PATTERNS:
        out, count = pattern.subn(repl, out)
        total += count
    return out, total


def _lookup_cache(repo_root: str, sha: str, model_name: str, db_path: Path | None = None) -> dict | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT response_json FROM ai_explanations_cache
            WHERE repo_root = ? AND commit_sha = ? AND model_name = ? AND prompt_version = ?
            """,
            (repo_root, sha, model_name, PROMPT_VERSION),
        ).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["response_json"])
    except json.JSONDecodeError:
        return None


def _store_cache(
    repo_root: str,
    sha: str,
    model_name: str,
    payload: dict,
    sent_bytes: int,
    db_path: Path | None = None,
) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO ai_explanations_cache
                (repo_root, commit_sha, model_name, prompt_version, response_json, redacted_diff_bytes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(repo_root, commit_sha, model_name, prompt_version) DO UPDATE SET
                response_json = excluded.response_json,
                redacted_diff_bytes = excluded.redacted_diff_bytes,
                created_at = excluded.created_at
            """,
            (repo_root, sha, model_name, PROMPT_VERSION, json.dumps(payload), sent_bytes, utc_now_iso()),
        )


def _build_prompt(detail: CommitDetailResponse, redacted_diff: str, diff_truncated: bool) -> str:
    files_list = [f"{f.status} {f.path} (+{f.added}/-{f.deleted})" for f in detail.files_changed[:40]]
    risk_summary = (
        f"score={detail.risk.risk_score:.4f}, level={detail.risk.risk_level}, "
        f"threshold={detail.risk.threshold}, indicators={[i.message for i in detail.risk.risk_indicators]}"
        if detail.risk
        else "unscored (no changed files)"
    )
    return (
        "Analyze ONLY the actual Git metadata, model output, and diff below. "
        "Do NOT invent changes absent from the diff. Respond with a valid JSON object containing "
        "EXACTLY these keys:\n"
        "- commit_summary (string)\n"
        "- main_changes (array of strings)\n"
        "- potential_impact (string)\n"
        "- risk_indicators (array of strings)\n"
        "- files_requiring_review (array of strings)\n"
        "- suggested_commit_message (string, clear conventional commit format)\n"
        "- limitations_and_uncertainty (string)\n\n"
        f"Commit SHA: {detail.sha}\n"
        f"Author: {detail.author_name} <{detail.author_email}>\n"
        f"Date: {detail.commit_date}\n"
        f"Original message: {detail.message_subject}\n"
        f"Files changed:\n{chr(10).join(files_list)}\n"
        f"Model risk assessment: {risk_summary}\n"
        f"Diff truncated: {diff_truncated}\n"
        f"Diff:\n```diff\n{redacted_diff}\n```"
    )


def _parse_json_object(raw_content: str) -> dict:
    cleaned = raw_content.strip()
    # Strip reasoning tags if a thinking model emits them before JSON
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", cleaned).strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if not isinstance(parsed, dict):
            raise ValueError("Expected JSON object")
        return parsed
    except Exception:
        # Fallback: extract the outermost JSON object if prose wrapped it
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(cleaned[start : end + 1])
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
        raise GroqServiceError("Groq returned non-JSON response.", status_code=502)


def explain_commit(
    detail: CommitDetailResponse,
    *,
    consent_external_processing: bool,
    force_refresh: bool = False,
    db_path: Path | None = None,
) -> AiExplanationResponse:
    if not consent_external_processing:
        raise GroqServiceError(
            "Explicit user consent (consent_external_processing=true) is required before sending "
            "a redacted commit diff to the external Groq API.",
            status_code=400,
        )

    model_name = _current_model()
    if not force_refresh:
        cached = _lookup_cache(detail.repo_root, detail.sha, model_name, db_path=db_path)
        if cached is not None:
            return AiExplanationResponse(**cached, cached=True)

    load_dotenv_file()
    api_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    if not api_key:
        raise GroqServiceError(
            "GROQ_API_KEY was not found in the server .env file or environment.",
            status_code=503,
        )

    redacted_diff, redaction_count = redact_secrets(detail.diff)
    max_bytes = _max_diff_bytes()
    diff_bytes = redacted_diff.encode("utf-8", errors="replace")
    diff_truncated = detail.diff_truncated or len(diff_bytes) > max_bytes
    if len(diff_bytes) > max_bytes:
        redacted_diff = diff_bytes[:max_bytes].decode("utf-8", errors="replace")
    sent_bytes = len(redacted_diff.encode("utf-8", errors="replace"))

    prompt = _build_prompt(detail, redacted_diff, diff_truncated)

    request_body = {
        "model": model_name,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a careful senior software engineer explaining Git diffs accurately. "
                    "Never invent changes absent from the diff and never describe risk scores as confirmed bugs."
                ),
            },
            {"role": "user", "content": prompt},
        ],
    }

    try:
        resp = httpx.post(
            GROQ_ENDPOINT,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=request_body,
            timeout=30.0,
        )
    except httpx.HTTPError as exc:
        logger.warning("Groq API request failed: %s", type(exc).__name__)
        raise GroqServiceError(f"Could not reach Groq API: {type(exc).__name__}", status_code=502) from exc

    if resp.status_code != 200:
        raise GroqServiceError(
            f"Groq API returned HTTP {resp.status_code}. Check GROQ_API_KEY and model '{model_name}'.",
            status_code=502,
        )

    try:
        content = resp.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise GroqServiceError("Unexpected response structure from Groq API.", status_code=502) from exc

    parsed = _parse_json_object(content)

    result_payload = {
        "repo_root": detail.repo_root,
        "commit_sha": detail.sha,
        "model_name": model_name,
        "prompt_version": PROMPT_VERSION,
        "redacted_secrets_count": redaction_count,
        "diff_truncated": diff_truncated,
        "diff_bytes_sent": sent_bytes,
        "commit_summary": str(parsed.get("commit_summary", "")),
        "main_changes": [str(x) for x in parsed.get("main_changes", [])] if isinstance(parsed.get("main_changes"), list) else [],
        "potential_impact": str(parsed.get("potential_impact", "")),
        "risk_indicators": [str(x) for x in parsed.get("risk_indicators", [])] if isinstance(parsed.get("risk_indicators"), list) else [],
        "files_requiring_review": [str(x) for x in parsed.get("files_requiring_review", [])] if isinstance(parsed.get("files_requiring_review"), list) else [],
        "suggested_commit_message": str(parsed.get("suggested_commit_message", "")),
        "limitations_and_uncertainty": str(parsed.get("limitations_and_uncertainty", "")),
    }

    _store_cache(detail.repo_root, detail.sha, model_name, result_payload, sent_bytes, db_path=db_path)
    return AiExplanationResponse(**result_payload, cached=False)
