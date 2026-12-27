"""Minimal stdlib .env loader (no extra dependency, never overwrites existing OS env vars)."""

from __future__ import annotations

import os
from pathlib import Path


DEFAULT_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def load_dotenv_file(env_path: Path | None = None) -> bool:
    """Load key=value pairs from .env if present; returns True if file was read."""
    target = env_path or DEFAULT_ENV_PATH
    if not target.is_file():
        return False
    for raw_line in target.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val
    return True
