"""End-to-end integration tests covering upload, paste, manual, compare, correction, and API flows."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from api.main import app, rate_limiter
from asli_rate.config import DOCUMENTS_DIR, MAX_TEXT_CHARS, MAX_UPLOAD_BYTES
from asli_rate.domain.enums import ComparisonOutcome, ReconCode, SourceKind
from asli_rate.domain.schemas import Offer, Stress
from asli_rate.services import service, storage

client = TestClient(app)


def _minimal_pdf_bytes(text: str) -> bytes:
    """Create a minimal valid single-page text PDF in pure Python (no external deps)."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    lines = escaped.splitlines()
    content_parts = ["BT", "/F1 10 Tf", "40 760 Td", "12 TL"]
    for i, ln in enumerate(lines):
        if i == 0:
            content_parts.append(f"({ln}) Tj")
        else:
            content_parts.append(f"T* ({ln}) Tj")
    content_parts.append("ET")
    stream = "\n".join(content_parts).encode("cp1252", errors="replace")

    objs: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream\nendobj\n"
        ),
    ]
    header = b"%PDF-1.4\n"
    buf = bytearray(header)
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(buf)


def test_e2e_file_upload_txt_hit_and_rejections() -> None:
    doc02 = (DOCUMENTS_DIR / "02_nbfc_flat_insured.txt").read_text(encoding="utf-8")
    resp = service.run_file(doc02.encode("utf-8"), "02_nbfc_flat_insured.txt", mode="offline")
    assert resp.status == "ok"
    assert resp.analysis is not None
    assert resp.analysis.asli_rate_apr_estimate_pct == Decimal("26.6154")
    assert resp.analysis.verdict.value == "RED"

    # Transient evidence rows are available without persisting quotes in SQLite
    ev_rows = service.get_transient_evidence_rows(resp.reconciliation.offer, source_text=doc02)
    assert any(r["path"] == "principal_rs" and r["status"] == "verified" and r["quote"] for r in ev_rows)

    # Unsupported extension
    with pytest.raises(service.UnsupportedFile):
        service.run_file(b"hello", "offer.docx", mode="offline")

    # Oversized upload
    with pytest.raises(service.TooLarge):
        service.run_file(b"x" * (MAX_UPLOAD_BYTES + 1), "big.txt", mode="offline")

    # Scanned (empty-text) PDF rejected cleanly
    blank_pdf = _minimal_pdf_bytes("")
    with pytest.raises(service.UnsupportedFile):
        service.run_file(blank_pdf, "scan.pdf", mode="offline")


def test_e2e_text_pdf_upload_cache_hit() -> None:
    doc01 = (DOCUMENTS_DIR / "01_bank_pl_reducing_fee.txt").read_text(encoding="utf-8")
    pdf_bytes = _minimal_pdf_bytes(doc01)
    # Verify pdfplumber extracts the text and hits the offline cache cleanly
    resp = service.run_file(pdf_bytes, "01_bank_pl_reducing_fee.pdf", mode="offline")
    assert resp.status == "ok"
    assert resp.reconciliation.offer is not None
    assert resp.reconciliation.offer.source is not None
    assert resp.reconciliation.offer.source.kind == SourceKind.PDF
    assert resp.analysis is not None


def test_e2e_paste_cache_miss_to_manual_and_history_export() -> None:
    with pytest.raises(service.NotCached):
        service.run_text("Arbitrary lender text not in synthetic cache.", mode="offline")

    manual_payload = {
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
        "stated": {"emi_rs": "970"},
    }
    resp = service.run_manual(manual_payload, confirmed_manual_entry=True)
    assert resp.status == "ok"
    assert resp.reconciliation.offer is not None
    assert resp.reconciliation.offer.offer_id.startswith("manual_")

    # Check history list + unexpired single-row export + delete
    rows = storage.recent(limit=10)
    assert len(rows) >= 1
    latest = storage.get_unexpired_row(rows[0]["id"])
    assert latest is not None
    parsed_result = json.loads(latest["result_json"])
    assert parsed_result["status"] == "ok"
    assert storage.delete_row(rows[0]["id"]) is True
    assert storage.get_unexpired_row(rows[0]["id"]) is None


def test_e2e_api_compare_respects_printed_overrides_fixture11() -> None:
    rate_limiter.reset()
    # Fixture 11 has printed_overrides net_disbursal_rs=490000.00 (mismatch vs 488200.00)
    r = client.post(
        "/api/compare",
        json={"fixture_ids": ["01_bank_pl_reducing_fee", "11_net_disbursal_mismatch"]},
    )
    assert r.status_code == 422
    assert r.json()["error"] == "NEEDS_REVIEW"

    # Fixture 12a vs 12b succeeds with exact saving
    r_ok = client.post(
        "/api/compare",
        json={"fixture_ids": ["12a_lender_reducing_fee", "12b_lender_flat_low_headline"]},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["outcome"] == ComparisonOutcome.WINNER.value
    assert body["winner_offer_id"] == "12a_lender_reducing_fee"
    assert body["saving_rs"] == "53742.36"


def test_e2e_text_over_limit_returns_413() -> None:
    rate_limiter.reset()
    huge_text = "a" * (MAX_TEXT_CHARS + 5)
    r = client.post("/api/analyze", json={"mode": "text", "text": huge_text})
    assert r.status_code == 413
    assert r.json()["error"] == "TOO_LARGE"


def test_e2e_live_consent_required_and_fixture_scenario_injection() -> None:
    with pytest.raises(service.ConsentRequired):
        service.run_text("Sample loan quote text", mode="live", live_consent=False)

    # Injecting scenario stress onto fixture 01 keeps base APR identical
    base = service.run_fixture("01_bank_pl_reducing_fee")
    stressed = service.run_fixture(
        "01_bank_pl_reducing_fee",
        scenario=Stress(bounces=2, late_months=1),
    )
    assert base.analysis is not None and stressed.analysis is not None
    assert base.analysis.asli_rate_apr_estimate_pct == stressed.analysis.asli_rate_apr_estimate_pct
    assert stressed.analysis.scenario_status == "needs_inputs"
    assert "penalties.bounce_charge_rs" in stressed.analysis.scenario_missing_inputs


def test_e2e_fixture11_reconcile_needs_review_and_correction_conflict() -> None:
    resp = service.run_fixture("11_net_disbursal_mismatch")
    assert resp.status == "needs_review"
    assert resp.reason_code == ReconCode.NET_DISBURSAL_MISMATCH
    assert resp.analysis is None
    assert resp.reconciliation.offer is not None

    # Confirming an immutable stated field still raises CorrectionConflict
    tampered = resp.reconciliation.offer.model_dump(mode="python")
    tampered["stated"]["net_disbursal_rs"] = Decimal("488200.00")
    with pytest.raises(service.CorrectionConflict):
        service.run_corrected(Offer.model_validate(tampered), confirmed_paths=["stated.net_disbursal_rs"])
