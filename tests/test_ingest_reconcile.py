"""Ingest, offline extraction, EMI precision parser, reconciliation, and correction tests."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from asli_rate.config import DOCUMENTS_DIR, META_PATH
from asli_rate.domain.enums import (
    IngestCode,
    ReconCode,
    UnsupportedCode,
)
from asli_rate.domain.schemas import Offer
from asli_rate.extract.envelope import parse_envelope_json, sanitize_stated_dict
from asli_rate.extract.ingest import IngestError, ingest_file, ingest_text, normalize_text, text_sha256
from asli_rate.extract.prompt import build_extraction_offer_schema, build_extraction_prompt
from asli_rate.extract.reconcile import parse_emi_precision, reconcile_offer
from asli_rate.services import service

META = json.loads(META_PATH.read_text(encoding="utf-8"))


def test_ingest_rules_and_normalization() -> None:
    assert normalize_text("  Rs.\u00a05,00,000  ") == normalize_text("rs. 5,00,000")
    assert text_sha256("Loan ₹5,00,000") == text_sha256("  loan  ₹5,00,000 ")
    assert text_sha256("Loan ₹5,00,000") != text_sha256("Loan ₹5,00,001")

    with pytest.raises(IngestError) as exc_bad:
        ingest_file(b"\xff\xfe\x00", "bad.txt")
    assert exc_bad.value.code == IngestCode.UNSUPPORTED_FILE

    with pytest.raises(IngestError) as exc_ext:
        ingest_file(b"hello", "offer.docx")
    assert exc_ext.value.code == IngestCode.UNSUPPORTED_FILE

    with pytest.raises(IngestError) as exc_big:
        ingest_text("a" * 60001)
    assert exc_big.value.code == IngestCode.TOO_LARGE

    with pytest.raises(IngestError) as exc_pdf:
        ingest_file(b"not a pdf", "fake.pdf")
    assert exc_pdf.value.code == IngestCode.UNSUPPORTED_FILE


def test_emi_token_precision_parser_shapes() -> None:
    assert parse_emi_precision("EMI ₹970", Decimal("970.00")) == (0, "matched")
    assert parse_emi_precision("EMI of ₹970", Decimal("970.00")) == (0, "matched")
    assert parse_emi_precision("EMI amount: ₹970", Decimal("970.00")) == (0, "matched")
    assert parse_emi_precision("EMI amount is ₹970", Decimal("970.00")) == (0, "matched")
    assert parse_emi_precision("₹970 per month EMI", Decimal("970.00")) == (0, "matched")
    assert parse_emi_precision("EMI ₹1,23,456", Decimal("123456.00")) == (0, "matched")
    assert parse_emi_precision("EMI ₹970.500", Decimal("970.50")) == (2, "matched")
    assert parse_emi_precision("24 monthly EMIs of ₹970 (processing ₹0.00)", Decimal("970.00")) == (0, "matched")
    assert parse_emi_precision("EMI ₹12,34", Decimal("1234.00")) == (2, "invalid_grouping")
    assert parse_emi_precision(None, Decimal("970.00")) == (2, "no_quote")


@pytest.mark.parametrize("stem", sorted(META["fixtures"].keys()))
def test_offline_extraction_all_13_synthetic_docs(stem: str) -> None:
    doc_text = (DOCUMENTS_DIR / f"{stem}.txt").read_text(encoding="utf-8")
    fmeta = META["fixtures"][stem]
    resp = service.run_text(doc_text, mode="offline")
    assert resp.status == fmeta["expected_status"]
    if resp.status == "ok":
        assert resp.analysis is not None
        assert resp.analysis.asli_rate_apr_estimate_pct is not None
        assert resp.analysis.effective_annual_pct is not None
    else:
        assert resp.reason_code == ReconCode(fmeta["expected_reason"])


def test_extraction_prompt_excludes_owned_fields() -> None:
    schema = build_extraction_offer_schema()
    props = schema["properties"]
    for excluded in ("offer_id", "source", "stress"):
        assert excluded not in props
        assert excluded not in schema.get("required", [])
    assert "prepay_rate_status_at_event" not in schema["$defs"]["Rate"]["properties"]
    prompt = build_extraction_prompt("Sample loan text.")
    assert "<document>" in prompt
    assert "2.9.1" in prompt


def test_r0_malformed_stated_snapshot_is_total() -> None:
    sanitized, issues = sanitize_stated_dict(
        {
            "emi_rs": "1,234.50",
            "total_interest_rs": 100.5,
            "apr_pct": "1000.01",
            "net_disbursal_rs": "19600.00",
            "gst_rs": None,
        }
    )
    assert sanitized["net_disbursal_rs"] == "19600.00"
    assert sanitized["emi_rs"] is None
    assert sanitized["total_interest_rs"] is None
    assert sanitized["apr_pct"] is None
    assert sanitized["gst_rs"] is None
    assert len(issues) == 3

    # Non-mapping stated
    s2, i2 = sanitize_stated_dict("garbage")
    assert all(v is None for v in s2.values())
    assert len(i2) == 1


def test_r1_drops_pii_and_blocks_unknown_financial() -> None:
    env_raw = json.dumps(
        {
            "schema_version": "2.9.1",
            "offer": {
                "borrower_name": "Redacted Person",
                "principal_rs": "100000.00",
                "secret_balloon_fee": "5000.00",
            },
            "evidence": {},
            "model_confidence": {},
        }
    )
    res = parse_envelope_json(env_raw)
    assert res.envelope is not None
    assert res.dropped_pii_count == 1
    assert "borrower_name" not in (res.cleaned_offer or {})
    assert any(i.code == ReconCode.UNKNOWN_FIELD_DROPPED and i.severity.value == "blocking" for i in res.issues)


def test_manual_r6_precision_precedence_and_aud04() -> None:
    base = {
        "lender_category": "commercial_bank",
        "product_type": "personal_loan",
        "borrower_type": "individual",
        "loan_purpose": "non_business",
        "facility_type": "term_loan",
        "principal_rs": "20000.00",
        "tenure_months": 24,
        "sanction_date": "2026-01-01",
        "first_emi_date": "2026-02-01",
        "renewal_status": "not_renewed",
        "disbursement_mode": "single",
        "repayment_frequency": "monthly",
        "rate": {"headline_pct": "15.00", "basis": "reducing", "rate_type": "fixed"},
        "charges": [
            {"kind": "processing_fee", "timing": "upfront_deducted", "amount_rs": "240.00", "tax": {"status": "not_stated"}},
            {"kind": "other_charge", "timing": "upfront_deducted", "amount_rs": "160.00", "is_third_party": True, "tax": {"status": "not_stated"}},
        ],
    }

    # (d) raw "970.00" + explicit d=0 -> manual_explicit -> PASS
    b1 = {**base, "stated": {"emi_rs": "970.00"}}
    r_d = service.run_manual(b1, confirmed_manual_entry=True, stated_emi_precision_d=0)
    assert r_d.status == "ok"

    # (e) raw "970" + explicit d=2 -> manual_explicit -> EMI_TOTAL_MISMATCH
    b2 = {**base, "stated": {"emi_rs": "970"}}
    r_e = service.run_manual(b2, confirmed_manual_entry=True, stated_emi_precision_d=2)
    assert r_e.status == "needs_review"
    assert r_e.reason_code == ReconCode.EMI_TOTAL_MISMATCH

    # (f) raw "970" + no explicit -> manual_literal d=0 -> PASS
    r_f = service.run_manual(b2, confirmed_manual_entry=True, stated_emi_precision_d=None)
    assert r_f.status == "ok"

    # (g) raw "970.00" + no explicit -> manual_literal d=2 -> EMI_TOTAL_MISMATCH
    r_g = service.run_manual(b1, confirmed_manual_entry=True, stated_emi_precision_d=None)
    assert r_g.status == "needs_review"
    assert r_g.reason_code == ReconCode.EMI_TOTAL_MISMATCH

    # (h) raw "970.0" + no explicit -> manual_literal d=1 -> EMI_TOTAL_MISMATCH
    b3 = {**base, "stated": {"emi_rs": "970.0"}}
    r_h = service.run_manual(b3, confirmed_manual_entry=True, stated_emi_precision_d=None)
    assert r_h.status == "needs_review"
    assert r_h.reason_code == ReconCode.EMI_TOTAL_MISMATCH

    # AUD-04 direct validation inside run_manual
    class IntSub(int):
        pass

    for bad in (True, False, 2.0, 0.0, "2", "0", -1, 3, IntSub(1)):
        with pytest.raises(service.InvalidManualOffer):
            service.run_manual(base, confirmed_manual_entry=True, stated_emi_precision_d=bad)  # type: ignore[arg-type]


def test_r9_unresolved_charge_timing_and_amount() -> None:
    offer = Offer.model_validate(
        {
            "offer_id": "unresolved_chg",
            "facility_type": "term_loan",
            "disbursement_mode": "single",
            "repayment_frequency": "monthly",
            "principal_rs": "100000.00",
            "tenure_months": 12,
            "sanction_date": "2026-01-10",
            "first_emi_date": "2026-02-10",
            "rate": {"headline_pct": "12.00", "basis": "reducing", "rate_type": "fixed"},
            "charges": [{"kind": "processing_fee", "timing": None}],
        }
    )
    meta = reconcile_offer(offer)
    codes = [i.code for i in meta.reconciliation.issues]
    assert UnsupportedCode.UNSUPPORTED_CHARGE_TIMING in codes
    assert UnsupportedCode.UNSUPPORTED_CHARGE_AMOUNT in codes
    # No duplicate R2 for those null fields
    assert ReconCode.EVIDENCE_MISSING not in codes


def test_live_extraction_retry_and_consent() -> None:
    with pytest.raises(service.ConsentRequired):
        service.run_text("Synthetic live test text", mode="live", live_consent=False)

    calls = {"n": 0}

    def fake_caller(prompt: str) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            return "not json"
        return json.dumps({"schema_version": "2.9.1", "offer": {}, "evidence": {}, "model_confidence": {}})

    resp = service.run_text("Synthetic live test text", mode="live", live_consent=True, live_caller=fake_caller)
    assert calls["n"] == 2
    assert resp.status == "needs_review"
    assert resp.reason_code == ReconCode.SCHEMA_INVALID
