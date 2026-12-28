"""Normative version, schema, and copy consistency checks (§16.1, §18.5)."""

from __future__ import annotations

import json
from pathlib import Path

from asli_rate.config import (
    APR_CONVENTION,
    CACHE_PATH,
    ENGINE_VERSION,
    META_PATH,
    SCHEMA_VERSION,
)
from asli_rate.domain.schemas import ExtractionEnvelope
from asli_rate.extract.prompt import build_extraction_prompt

ROOT = Path(__file__).resolve().parent.parent


def test_version_and_convention_alignment() -> None:
    assert SCHEMA_VERSION == "2.9.1"
    assert ENGINE_VERSION == "2.9.1"
    assert APR_CONVENTION == "asli_rate_nominal_monthly_irr_x12_v2"

    # ExtractionEnvelope schema_version Literal matches SCHEMA_VERSION
    field_info = ExtractionEnvelope.model_fields["schema_version"]
    assert "2.9.1" in str(field_info.annotation)

    # meta.json matches SCHEMA_VERSION and has 13 fixtures
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert meta["meta_version"] == SCHEMA_VERSION
    assert len(meta["fixtures"]) == 13

    # Prompt mentions SCHEMA_VERSION and excludes server/user-owned fields
    prompt = build_extraction_prompt("Sample offer text")
    assert f'"{SCHEMA_VERSION}"' in prompt or SCHEMA_VERSION in prompt
    for forbidden in ("offer_id", "prepay_rate_status_at_event"):
        assert f'"{forbidden}"' not in prompt or "do not" in prompt.lower() or "never" in prompt.lower()

    # Offline cache envelopes match SCHEMA_VERSION
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    assert len(cache) >= 13
    for entry in cache.values():
        assert entry["envelope"]["schema_version"] == SCHEMA_VERSION


def test_no_banned_compliance_claims_in_ui_or_narration() -> None:
    banned = (
        "rbi compliant",
        "gst compliant",
        "rbi kfs aligned",
        "regulatory approved",
        "no ai for financial calculations",
    )
    targets = [ROOT / "asli_rate" / "narrate" / "templates.py"]
    ui_dir = ROOT / "ui"
    if ui_dir.exists():
        targets.extend(sorted(ui_dir.glob("*.py")))
    for path in targets:
        text = path.read_text(encoding="utf-8").casefold()
        for phrase in banned:
            assert phrase not in text, f"Banned phrase {phrase!r} found in {path.name}"
