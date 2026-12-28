"""Shared pytest fixtures: offline mode and isolated temp SQLite audit DB."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ASLIRATE_OFFLINE", "1")
    monkeypatch.setenv("ASLIRATE_DB", str(tmp_path / "test_asli_rate.db"))
    monkeypatch.setenv("ASLIRATE_AUDIT_RETENTION_DAYS", "30")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    try:
        from api.main import rate_limiter

        rate_limiter.reset()
    except Exception:
        pass
    yield
