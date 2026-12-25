"""Storage privacy/retention, narration, service, and FastAPI endpoint tests."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.main import ManualEntryRequest, app, rate_limiter
from asli_rate.config import DOCUMENTS_DIR, MAX_API_BODY_BYTES, get_db_path
from asli_rate.domain.enums import FlagCode, ReconCode, Severity
from asli_rate.domain.schemas import Flag, Offer
from asli_rate.narrate.templates import (
    FLAG_TEMPLATES,
    footer_text,
    render_flag_explanation,
    retention_disclosure,
    select_questions,
)
from asli_rate.services import service, storage

client = TestClient(app)


def test_storage_excludes_reset_clause_and_filters_expired_rows() -> None:
    sentinel = "SUPER_UNIQUE_RESET_CLAUSE_XYZ_9876"
    storage.log_analysis(
        request_id="req1",
        offer_id="offer_abc",
        is_synthetic=False,
        text_sha256="a" * 64,
        source_kind="paste",
        extraction_mode="live",
        status="needs_review",
        reason_code="UNSUPPORTED_STRUCTURE",
        verdict=None,
        asli_rate_apr_estimate_pct=None,
        all_in_cost_rs=None,
        changed_paths=None,
        confirmed_paths=None,
        field_evidence_status={},
        r6_emi_precision_d=None,
        input_obj={"rate": {"reset_clause_text": sentinel}, "stated": {"apr_pct": "15.00"}},
        result_obj={"note": f"contains {sentinel}"},
    )
    conn = sqlite3.connect(get_db_path())
    row = conn.execute("SELECT input_json, result_json FROM audit_log LIMIT 1").fetchone()
    conn.close()
    assert sentinel not in row[0]
    assert sentinel not in row[1]
    assert '"reset_clause_present":true' in row[0]

    # Insert an already-expired row directly and ensure recent() excludes it at read time
    past = datetime.now(UTC) - timedelta(days=5)
    storage.log_analysis(
        request_id="req_exp",
        offer_id="offer_exp",
        is_synthetic=False,
        text_sha256="b" * 64,
        source_kind="manual",
        extraction_mode="none",
        status="ok",
        reason_code=None,
        verdict="GREEN",
        asli_rate_apr_estimate_pct="12.0000",
        all_in_cost_rs="1000.00",
        changed_paths=None,
        confirmed_paths=None,
        field_evidence_status={},
        r6_emi_precision_d=2,
        input_obj={"stated": {}},
        result_obj={},
        now=past - timedelta(days=40),
    )
    # Manually backdate retain_until without calling purge
    conn = sqlite3.connect(get_db_path())
    conn.execute("UPDATE audit_log SET retain_until = ? WHERE offer_id = 'offer_exp'", (past.isoformat(),))
    conn.commit()
    conn.close()

    rows = storage.recent(limit=20)
    assert all(r["offer_id"] != "offer_exp" for r in rows)


def test_stated_snapshot_apr_pct_max_1000() -> None:
    base = {
        "emi_rs": None,
        "total_interest_rs": None,
        "total_repayable_rs": None,
        "net_disbursal_rs": None,
        "gst_rs": None,
    }
    for ok in ("0.00", "150.00", "999.99", "1000.00", None):
        snap = storage.StatedSnapshot.model_validate({**base, "apr_pct": ok})
        assert snap.apr_pct == ok
    for bad in ("1000.01", "9999.99", "-0.01", "150.0", 150.00):
        with pytest.raises(ValidationError):
            storage.StatedSnapshot.model_validate({**base, "apr_pct": bad})


def test_narration_templates_and_retention_copy() -> None:
    assert set(FLAG_TEMPLATES.keys()) == set(FlagCode)
    f = Flag(
        code=FlagCode.BUNDLED_INSURANCE,
        severity=Severity.RED,
        rupee_impact_rs=Decimal("-11.46"),
        apr_impact_pp=Decimal("0.0001"),
        params={"count": "1", "amount_rs": "₹0.50", "optional_status": "false"},
    )
    txt = render_flag_explanation(f)
    assert "paise-rounding" in txt
    assert "saving" not in txt.casefold()
    assert "discount" not in txt.casefold()

    qs = select_questions([f])
    assert len(qs) == 2
    assert "asli_rate_nominal_monthly_irr_x12_v2" in footer_text()
    for d in (1, 30, 365):
        assert f"for {d} days" in retention_disclosure(d)


def test_api_health_fixtures_analyze_compare_and_errors() -> None:
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"
    assert r_health.json()["mode"] == "offline"
    assert "X-Request-ID" in r_health.headers

    r_fix = client.get("/api/fixtures")
    assert r_fix.status_code == 200
    assert len(r_fix.json()) == 13

    # Fixture 01 ok, Fixture 04 needs_review (HTTP 200), Fixture 11 needs_review (HTTP 200)
    r01 = client.post("/api/analyze", json={"mode": "fixture", "fixture_id": "01_bank_pl_reducing_fee"})
    assert r01.status_code == 200
    assert r01.json()["status"] == "ok"

    r04 = client.post("/api/analyze", json={"mode": "fixture", "fixture_id": "04_bnpl_zero_cliff"})
    assert r04.status_code == 200
    assert r04.json()["status"] == "needs_review"
    assert r04.json()["reason_code"] == "UNSUPPORTED_STRUCTURE"

    # Offline cache miss -> 404 NOT_CACHED
    r_miss = client.post("/api/analyze", json={"mode": "text", "text": "Not a bundled sample document."})
    assert r_miss.status_code == 404
    assert r_miss.json()["error"] == "NOT_CACHED"

    # Offline cache hit for fixture 12a text -> 200 ok
    doc12a = (DOCUMENTS_DIR / "12a_lender_reducing_fee.txt").read_text(encoding="utf-8")
    r_hit = client.post("/api/analyze", json={"mode": "text", "text": doc12a, "extraction": "offline"})
    assert r_hit.status_code == 200
    assert r_hit.json()["status"] == "ok"

    # Compare 12a vs 12b -> 200 WINNER
    r_cmp = client.post(
        "/api/compare",
        json={"fixture_ids": ["12a_lender_reducing_fee", "12b_lender_flat_low_headline"]},
    )
    assert r_cmp.status_code == 200
    assert r_cmp.json()["winner_offer_id"] == "12a_lender_reducing_fee"

    # Compare with fixture 04 -> 422 NEEDS_REVIEW
    r_cmp_fail = client.post(
        "/api/compare",
        json={"fixture_ids": ["01_bank_pl_reducing_fee", "04_bnpl_zero_cliff"]},
    )
    assert r_cmp_fail.status_code == 422
    assert r_cmp_fail.json()["error"] == "NEEDS_REVIEW"

    # Body > 1 MB -> 413 TOO_LARGE
    huge = b"{" + b" " * (MAX_API_BODY_BYTES + 10) + b"}"
    r_413 = client.post("/api/manual", content=huge, headers={"content-type": "application/json"})
    assert r_413.status_code == 413
    assert r_413.json()["error"] == "TOO_LARGE"


def test_api_manual_strict_int_and_invalid_body() -> None:
    valid_offer = {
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
        "stated": {"emi_rs": "970.00"},
    }
    for ok_d in (0, 1, 2, None):
        req = ManualEntryRequest(mode="manual", offer=valid_offer, confirmed_manual_entry=True, stated_emi_precision_d=ok_d)
        assert req.stated_emi_precision_d == ok_d
    for bad_d in (2.0, 0.0, "2", "0", True, False, -1, 3):
        with pytest.raises(ValidationError):
            ManualEntryRequest(mode="manual", offer=valid_offer, confirmed_manual_entry=True, stated_emi_precision_d=bad_d)  # type: ignore[arg-type]
        resp = client.post(
            "/api/manual",
            json={"mode": "manual", "offer": valid_offer, "confirmed_manual_entry": True, "stated_emi_precision_d": bad_d},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "BAD_REQUEST"

    # Client supplying offer_id -> 400 BAD_REQUEST
    bad_offer = {**valid_offer, "offer_id": "client_evil"}
    r_id = client.post("/api/manual", json={"mode": "manual", "offer": bad_offer, "confirmed_manual_entry": True})
    assert r_id.status_code == 400
    assert r_id.json()["error"] == "BAD_REQUEST"

    # Valid manual entry gets server identity manual_<32 hex>
    r_ok = client.post(
        "/api/manual",
        json={"mode": "manual", "offer": {**valid_offer, "stated": {"emi_rs": "970"}}, "confirmed_manual_entry": True},
    )
    assert r_ok.status_code == 200
    oid = r_ok.json()["reconciliation"]["offer"]["offer_id"]
    assert oid.startswith("manual_") and len(oid) == 39


def test_correction_baseline_and_immutable_stated() -> None:
    doc11 = (DOCUMENTS_DIR / "11_net_disbursal_mismatch.txt").read_text(encoding="utf-8")
    resp = service.run_text(doc11, mode="offline")
    assert resp.status == "needs_review"
    assert resp.reason_code == ReconCode.NET_DISBURSAL_MISMATCH
    orig_offer = resp.reconciliation.offer
    assert orig_offer is not None

    # Attempting to edit stated.net_disbursal_rs -> CorrectionConflict (409)
    tampered = orig_offer.model_dump(mode="python")
    tampered["stated"]["net_disbursal_rs"] = Decimal("488200.00")
    with pytest.raises(service.CorrectionConflict):
        service.run_corrected(Offer.model_validate(tampered), confirmed_paths=["stated.net_disbursal_rs"])

    # Missing baseline -> CorrectionConflict
    ghost = orig_offer.model_dump(mode="python")
    ghost["offer_id"] = "ghost_offer_99"
    with pytest.raises(service.CorrectionConflict):
        service.run_corrected(Offer.model_validate(ghost), confirmed_paths=[])


def test_api_rate_limit_429() -> None:
    rate_limiter.reset()
    for _ in range(30):
        r = client.post("/api/analyze", json={"mode": "fixture", "fixture_id": "01_bank_pl_reducing_fee"})
        assert r.status_code == 200
    r_lim = client.post("/api/analyze", json={"mode": "fixture", "fixture_id": "01_bank_pl_reducing_fee"})
    assert r_lim.status_code == 429
    assert r_lim.json()["error"] == "RATE_LIMITED"
    assert "Retry-After" in r_lim.headers
