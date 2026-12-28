"""Regression tests for final hardening: zero-charge, rate ambiguity, FX, correction metadata, R0 Decimal, CLI, and parser perf."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app, rate_limiter
from asli_rate.config import DOCUMENTS_DIR, OFFERS_DIR, get_db_path
from asli_rate.domain.enums import ReconCode, ReconSeverity, ReconStatus
from asli_rate.domain.schemas import EvidenceItem, Offer
from asli_rate.extract.ingest import text_sha256
from asli_rate.extract.reconcile import (
    _detect_ambiguous_rate_candidates,
    _detect_foreign_currency_obligations,
    _detect_zero_charge_contradictions,
    parse_emi_precision,
    reconcile_offer,
)
from asli_rate.services import service, storage

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def _clean_offer_dict(**overrides) -> dict:
    data = {
        "offer_id": "final_test_01",
        "lender_name": "Demo Bank",
        "lender_category": "commercial_bank",
        "product_type": "personal_loan",
        "borrower_type": "individual",
        "loan_purpose": "non_business",
        "facility_type": "term_loan",
        "principal_rs": "100000.00",
        "tenure_months": 12,
        "sanction_date": "2026-01-10",
        "first_emi_date": "2026-02-10",
        "renewal_status": "not_renewed",
        "disbursement_mode": "single",
        "repayment_frequency": "monthly",
        "rate": {"headline_pct": "12.00", "basis": "reducing", "rate_type": "fixed"},
        "charges": [],
    }
    data.update(overrides)
    return data


def _full_evidence() -> dict[str, EvidenceItem]:
    return {
        "principal_rs": EvidenceItem(quote="Sanctioned loan principal: Rs 100000.00", page=None),
        "tenure_months": EvidenceItem(quote="Loan tenure: 12 months.", page=None),
        "sanction_date": EvidenceItem(quote="Sanction date: 2026-01-10", page=None),
        "first_emi_date": EvidenceItem(quote="First EMI due date: 2026-02-10", page=None),
        "facility_type": EvidenceItem(quote="This facility is a term loan.", page=None),
        "disbursement_mode": EvidenceItem(quote="The amount is disbursed in one disbursement.", page=None),
        "repayment_frequency": EvidenceItem(quote="Repayments are monthly instalments.", page=None),
        "rate.headline_pct": EvidenceItem(quote="Advertised interest rate: 12.00% p.a.", page=None),
        "rate.basis": EvidenceItem(quote="Interest is calculated on a reducing balance.", page=None),
        "lender_category": EvidenceItem(quote="Lender category: commercial bank.", page=None),
        "product_type": EvidenceItem(quote="Product type: personal loan.", page=None),
        "borrower_type": EvidenceItem(quote="The borrower is an individual.", page=None),
        "loan_purpose": EvidenceItem(quote="The loan purpose is non-business (personal).", page=None),
        "rate.rate_type": EvidenceItem(quote="The interest rate is fixed.", page=None),
        "renewal_status": EvidenceItem(quote="The facility is not renewed after sanction.", page=None),
    }


def _base_doc_text(extra_lines: list[str] | None = None) -> str:
    lines = [
        "Lender category: commercial bank.",
        "Product type: personal loan.",
        "This facility is a term loan.",
        "The borrower is an individual.",
        "The loan purpose is non-business (personal).",
        "The amount is disbursed in one disbursement.",
        "Repayments are monthly instalments.",
        "The facility is not renewed after sanction.",
        "Sanctioned loan principal: Rs 100000.00",
        "Loan tenure: 12 months.",
        "Sanction date: 2026-01-10",
        "First EMI due date: 2026-02-10",
        "Advertised interest rate: 12.00% p.a.",
        "Interest is calculated on a reducing balance.",
        "The interest rate is fixed.",
    ]
    if extra_lines:
        lines.extend(extra_lines)
    return "\n".join(lines)


# --- 1. Zero-charge & penalty contradictions ---
def test_zero_charge_contradiction_blocks_missing_and_zeroed_fees() -> None:
    offer = Offer.model_validate(_clean_offer_dict(charges=[]))
    doc = _base_doc_text(["Processing fee: Rs 2,500.00 deducted upfront."])
    meta = reconcile_offer(offer, source_text=doc, evidence=_full_evidence())
    assert meta.reconciliation.status == ReconStatus.NEEDS_REVIEW
    assert any(
        i.code == ReconCode.EVIDENCE_VALUE_MISMATCH and i.path == "charges"
        for i in meta.reconciliation.issues
    )

    # Zeroed-out fee contradicting positive source clause
    zero_fee_offer = Offer.model_validate(
        _clean_offer_dict(
            charges=[
                {
                    "kind": "processing_fee",
                    "timing": "upfront_deducted",
                    "amount_rs": "0.00",
                    "tax": {"status": "not_applicable"},
                }
            ]
        )
    )
    ev = _full_evidence()
    ev["charges.0.timing"] = EvidenceItem(quote="deducted upfront", page=None)
    ev["charges.0.amount_rs"] = EvidenceItem(quote="Processing fee: Rs 0.00", page=None)
    doc_contra = _base_doc_text(
        [
            "Processing fee: Rs 0.00",
            "However, processing fee: Rs 1,500.00 deducted upfront.",
        ]
    )
    meta2 = reconcile_offer(zero_fee_offer, source_text=doc_contra, evidence=ev)
    assert meta2.reconciliation.status == ReconStatus.NEEDS_REVIEW
    assert any(i.code == ReconCode.EVIDENCE_VALUE_MISMATCH for i in meta2.reconciliation.issues)


def test_zero_penalty_contradiction_and_fixture09_no_false_positive() -> None:
    offer = Offer.model_validate(
        _clean_offer_dict(penalties={"bounce_charge_rs": "0.00", "prepayment_charge_pct": "0.00"})
    )
    doc = _base_doc_text(
        [
            "Bounce charge: Rs 750.00 per event.",
            "Prepayment charge: 2.00% of amount prepaid.",
        ]
    )
    issues = _detect_zero_charge_contradictions(doc, offer)
    paths = {i.path for i in issues}
    assert "penalties.bounce_charge_rs" in paths
    assert "penalties.prepayment_charge_pct" in paths

    # Fixture 09 wording must not trigger a false contradiction
    doc09 = (DOCUMENTS_DIR / "09_bounce_late_penalty.txt").read_text(encoding="utf-8")
    offer09 = Offer.model_validate(
        json.loads((OFFERS_DIR / "09_bounce_late_penalty.json").read_text(encoding="utf-8"), parse_float=Decimal)
    )
    assert _detect_zero_charge_contradictions(doc09, offer09) == []


# --- 2. Contractual interest-rate candidates (R3d AMBIGUOUS_RATE) ---
def test_ambiguous_rate_detection_and_filtering() -> None:
    offer = Offer.model_validate(_clean_offer_dict())

    for extra in (
        ["Revised contractual interest rate: 15.50% p.a."],
        ["Alternative rate quoted: 1.50% per month."],
        ["Interest rate: 12.00% to 16.00% p.a."],
    ):
        issues = _detect_ambiguous_rate_candidates(_base_doc_text(extra), offer)
        assert any(i.code == ReconCode.AMBIGUOUS_RATE for i in issues), extra

    # Equivalent annual/monthly representation is NOT ambiguous
    eq_issues = _detect_ambiguous_rate_candidates(
        _base_doc_text(["Monthly equivalent rate: 1.00% per month."]),
        offer,
    )
    assert eq_issues == []

    # Non-contractual rates (APR, GST, late penalty %, processing fee %) are NOT ambiguous
    non_contract = _detect_ambiguous_rate_candidates(
        _base_doc_text(
            [
                "Printed APR: 18.00%",
                "GST on processing fee: 18.00%",
                "Late payment charge: 3.00% per month",
                "Processing fee: 2.00% of principal",
            ]
        ),
        offer,
    )
    assert non_contract == []

    # Single source rate disagreeing with extracted headline_pct triggers AMBIGUOUS_RATE
    mismatch_offer = Offer.model_validate(
        _clean_offer_dict(rate={"headline_pct": "10.00", "basis": "reducing", "rate_type": "fixed"})
    )
    issues_mm = _detect_ambiguous_rate_candidates(_base_doc_text(), mismatch_offer)
    assert any(i.code == ReconCode.AMBIGUOUS_RATE for i in issues_mm)


# --- 3. Foreign-currency payment obligations ---
@pytest.mark.parametrize(
    "line",
    [
        "Processing fee: USD 500 payable at disbursal.",
        "Instalment amount: $1,200 per month.",
        "Fee of EUR 250 applies.",
        "Repayment obligation: £500.",
        "Additional charge: 500 AED.",
        "Loan is payable in US dollars.",
        "Processing fee of 1000 euros applies.",
    ],
)
def test_foreign_currency_obligations_blocked(line: str) -> None:
    issues = _detect_foreign_currency_obligations(_base_doc_text([line]))
    assert len(issues) == 1
    assert issues[0].code == ReconCode.UNSUPPORTED_STRUCTURE
    assert issues[0].severity == ReconSeverity.BLOCKING


def test_foreign_currency_no_false_positive_on_inr_text() -> None:
    text = _base_doc_text(
        [
            "Audit reference: AUD-2026-01; no fraud reported.",
            "Cadence is monthly instalments in INR Rs 9,000.00.",
        ]
    )
    assert _detect_foreign_currency_obligations(text) == []


# --- 4. Malformed correction metadata, ambiguity preservation, and R0 Decimal ---
def test_r0_decimal_draft_serializes_without_crash() -> None:
    env_payload = json.dumps(
        {
            "schema_version": "2.9.1",
            "offer": {
                "principal_rs": 100000.5,
                "tenure_months": "not_an_int",
                "stated": {"emi_rs": 970.5},
            },
            "evidence": {},
            "model_confidence": {},
        }
    )

    def fake_caller(_prompt: str) -> str:
        return env_payload

    resp = service.run_text(
        "Synthetic R0 decimal test text.",
        mode="live",
        live_consent=True,
        live_caller=fake_caller,
    )
    assert resp.status == "needs_review"
    assert resp.reason_code == ReconCode.SCHEMA_INVALID
    assert resp.reconciliation.draft is not None
    assert resp.reconciliation.draft["principal_rs"] == "100000.5"
    assert resp.reconciliation.draft["stated"]["emi_rs"] is None


def test_ambiguous_rate_preserved_until_rate_explicitly_confirmed() -> None:
    doc = _base_doc_text(["Alternative contractual interest rate: 15.50% p.a."])
    sha = text_sha256(doc)
    raw_offer = _clean_offer_dict(offer_id="ambig_rate_01")
    raw_offer["source"] = {"kind": "paste", "text_sha256": sha}
    offer = Offer.model_validate(raw_offer)
    meta = reconcile_offer(offer, source_text=doc, evidence=_full_evidence())
    assert meta.reconciliation.status == ReconStatus.NEEDS_REVIEW
    assert any(i.code == ReconCode.AMBIGUOUS_RATE for i in meta.reconciliation.issues)

    resp_dict = {
        "status": "needs_review",
        "reason_code": ReconCode.AMBIGUOUS_RATE.value,
        "reconciliation": meta.reconciliation.model_dump(mode="json"),
        "analysis": None,
    }
    storage.log_analysis(
        request_id="req_ambig",
        offer_id=offer.offer_id,
        is_synthetic=True,
        text_sha256=sha,
        source_kind="paste",
        extraction_mode="offline",
        status="needs_review",
        reason_code=ReconCode.AMBIGUOUS_RATE.value,
        verdict=None,
        asli_rate_apr_estimate_pct=None,
        all_in_cost_rs=None,
        changed_paths=None,
        confirmed_paths=None,
        field_evidence_status={k: v.value for k, v in meta.field_evidence_status.items()},
        r6_emi_precision_d=meta.r6_emi_precision_d,
        input_obj=offer.model_dump(mode="json"),
        result_obj=resp_dict,
    )

    # Confirming an unrelated field (principal_rs) MUST NOT clear AMBIGUOUS_RATE
    r_unrelated = service.run_corrected(offer, confirmed_paths=["principal_rs"])
    assert r_unrelated.status == "needs_review"
    assert r_unrelated.reason_code == ReconCode.AMBIGUOUS_RATE

    # Explicitly confirming rate.headline_pct clears AMBIGUOUS_RATE
    r_rate = service.run_corrected(offer, confirmed_paths=["rate.headline_pct"])
    assert r_rate.status == "ok"
    assert r_rate.analysis is not None


def test_corrupted_stored_baseline_returns_409_not_500() -> None:
    rate_limiter.reset()
    doc11 = (DOCUMENTS_DIR / "11_net_disbursal_mismatch.txt").read_text(encoding="utf-8")
    resp = service.run_text(doc11, mode="offline")
    orig_offer = resp.reconciliation.offer
    assert orig_offer is not None

    cases = [
        ("input_json", "{not-json"),
        (
            "input_json",
            json.dumps(
                {
                    "offer_id": orig_offer.offer_id,
                    "text_sha256": orig_offer.source.text_sha256,
                    "source_kind": "paste",
                    "raw_draft": {},
                    "stated_snapshot": {
                        "emi_rs": None,
                        "total_interest_rs": None,
                        "total_repayable_rs": None,
                        "net_disbursal_rs": None,
                        "gst_rs": None,
                        "apr_pct": None,
                    },
                    "reset_clause_present": "false",  # invalid non-bool
                    "field_evidence_status": {},
                    "r6_emi_precision_d": 2,
                }
            ),
        ),
        (
            "input_json",
            json.dumps(
                {
                    "offer_id": orig_offer.offer_id,
                    "text_sha256": orig_offer.source.text_sha256,
                    "source_kind": "paste",
                    "raw_draft": {},
                    "stated_snapshot": {
                        "emi_rs": None,
                        "total_interest_rs": None,
                        "total_repayable_rs": None,
                        "net_disbursal_rs": None,
                        "gst_rs": None,
                        "apr_pct": None,
                    },
                    "reset_clause_present": False,
                    "field_evidence_status": [],  # invalid non-dict
                    "r6_emi_precision_d": 2,
                }
            ),
        ),
        ("result_json", "{corrupted"),
    ]

    for col, bad_val in cases:
        conn = sqlite3.connect(get_db_path())
        conn.execute(
            f"UPDATE audit_log SET {col} = ? WHERE offer_id = ?",
            (bad_val, orig_offer.offer_id),
        )
        conn.commit()
        conn.close()

        with pytest.raises(service.CorrectionConflict):
            service.run_corrected(orig_offer, confirmed_paths=[])

        api_resp = client.post(
            "/api/analyze",
            json={
                "mode": "corrected",
                "offer": orig_offer.model_dump(mode="json"),
                "confirmed_paths": [],
            },
        )
        assert api_resp.status_code == 409
        assert api_resp.json()["error"] == "CORRECTION_CONFLICT"


def test_confirmed_paths_validation() -> None:
    doc11 = (DOCUMENTS_DIR / "11_net_disbursal_mismatch.txt").read_text(encoding="utf-8")
    resp = service.run_text(doc11, mode="offline")
    orig_offer = resp.reconciliation.offer
    assert orig_offer is not None

    for bad_paths in ([""], [" principal_rs"], ["principal_rs", "principal_rs"], ["nonexistent.leaf"]):
        with pytest.raises(ValueError):
            service.run_corrected(orig_offer, confirmed_paths=bad_paths)


# --- 5. CLI consistency & non-polluting check ---
def test_cli_analyze_json_matches_analyze_response_and_reconciles(tmp_path: Path) -> None:
    proc_ok = subprocess.run(
        [sys.executable, "-m", "asli_rate.cli", "analyze", "fixtures/offers/01_bank_pl_reducing_fee.json"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_ok.returncode == 0, proc_ok.stderr
    body_ok = json.loads(proc_ok.stdout)
    assert set(body_ok.keys()) == {"status", "reason_code", "reconciliation", "analysis"}
    assert body_ok["status"] == "ok"
    assert body_ok["analysis"] is not None

    # Fixture 11 with printed override MUST return needs_review via CLI (no reconciliation bypass)
    f11_raw = json.loads((OFFERS_DIR / "11_net_disbursal_mismatch.json").read_text(encoding="utf-8"))
    f11_raw["stated"] = {"net_disbursal_rs": "490000.00"}
    tmp_file = tmp_path / "f11_override.json"
    tmp_file.write_text(json.dumps(f11_raw), encoding="utf-8")
    proc_11 = subprocess.run(
        [sys.executable, "-m", "asli_rate.cli", "analyze", str(tmp_file)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_11.returncode == 0, proc_11.stderr
    body_11 = json.loads(proc_11.stdout)
    assert body_11["status"] == "needs_review"
    assert body_11["reason_code"] == "NET_DISBURSAL_MISMATCH"
    assert body_11["analysis"] is None


def test_cli_missing_file_returns_nonzero_without_traceback() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "asli_rate.cli", "analyze", "does_not_exist_12345.json"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2
    assert "Traceback" not in proc.stderr


# --- 6. Parser performance under 60k-char adversarial inputs ---
def test_parsers_bounded_time_on_large_inputs() -> None:
    offer = Offer.model_validate(_clean_offer_dict())
    samples = [
        "EMI" + " " * 59990 + "x",
        "EMI " + "12," * 19000 + "4",
        "interest rate " * 4000,
        "processing fee " * 3800 + "Rs 0.00",
        "INR 100 " * 7000,
    ]
    t0 = time.perf_counter()
    for s in samples:
        parse_emi_precision(s, Decimal("970.00"))
        _detect_foreign_currency_obligations(s)
        _detect_ambiguous_rate_candidates(s, offer)
        _detect_zero_charge_contradictions(s, offer)
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 2000, f"Parser adversarial benchmark too slow: {elapsed_ms:.1f} ms"
