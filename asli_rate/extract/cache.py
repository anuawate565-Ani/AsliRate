"""Offline synthetic document cache lookup (§9.12)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from asli_rate.config import CACHE_PATH


@dataclass(frozen=True)
class CacheHit:
    fixture: str
    envelope: dict[str, Any]
    generated_by: str


def lookup_cache(text_sha256: str, *, cache_path: Path | None = None) -> CacheHit | None:
    """Look up a normalized text SHA-256 hash in the offline synthetic cache."""
    path = cache_path or CACHE_PATH
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    entry = data.get(text_sha256)
    if entry is None:
        return None
    return CacheHit(
        fixture=entry["fixture"],
        envelope=entry["envelope"],
        generated_by=entry.get("generated_by", "unknown"),
    )
