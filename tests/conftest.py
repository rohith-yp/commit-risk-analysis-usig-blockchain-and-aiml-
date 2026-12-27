"""Shared pytest fixtures: isolate SQLite DB per test session so repo data/ stays clean."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_database(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test_jit_intelligence.db"))
