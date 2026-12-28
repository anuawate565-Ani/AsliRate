"""Headless AppTest UI smoke tests and pure UI helper tests (§14, §18.5)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from asli_rate.config import META_PATH
from asli_rate.domain.enums import CompareCode, ComparisonOutcome
from asli_rate.domain.schemas import Comparison, ComparisonRow
from asli_rate.services import service
from ui.helpers import (
    CARD_EMI_LABEL,
    CHECKLIST_DISCLAIMER,
    SAMPLE_02_TAGLINE,
    SYNTHETIC_BANNER,
    build_kfs_checklist,
    comparison_banner_text,
    cost_breakdown_components,
    describe_prepay_regime,
)

ROOT = Path(__file__).resolve().parent.parent
APP_PATH = ROOT / "ui" / "app.py"
META = json.loads(META_PATH.read_text(encoding="utf-8"))


def _all_rendered_text(at: AppTest) -> str:
    parts: list[str] = []
    for coll in (at.title, at.header, at.subheader, at.markdown, at.caption, at.info, at.warning, at.success, at.error, at.code):
        for el in coll:
            parts.append(str(el.value))
            proto_title = getattr(getattr(el, "proto", None), "title", None)
            if proto_title:
                parts.append(str(proto_title))
    for el in at.metric:
        parts.append(f"{el.label}: {el.value}")
    return "\n".join(parts)


def test_ui_loads_cleanly_offline_and_shows_footer() -> None:
    at = AppTest.from_file(str(APP_PATH), default_timeout=15).run()
    assert not at.exception
    text = _all_rendered_text(at)
    assert "Offline mode: bundled synthetic samples only." in text
    assert "asli_rate_nominal_monthly_irr_x12_v2" in text
    assert "Not a Key Facts Statement" in text
    assert "not financial advice" in text.casefold()


@pytest.mark.parametrize("stem", sorted(META["fixtures"].keys()))
def test_ui_all_13_synthetic_samples_render(stem: str) -> None:
    at = AppTest.from_file(str(APP_PATH), default_timeout=15).run()
    at.selectbox(key="sample_selector").select(stem).run()
    at.button(key="btn_analyze_sample").click().run()
    assert not at.exception

    text = _all_rendered_text(at)
    assert SYNTHETIC_BANNER in text

    expected_status = META["fixtures"][stem]["expected_status"]
    if expected_status == "ok":
        if stem == "02_nbfc_flat_insured":
            assert SAMPLE_02_TAGLINE in text
            assert "₹4,88,200.00" in text
            assert "26.6154%" in text
            assert "STATED_APR_DIFFERS" in text
            assert "Nominal vs effective" in text
        if stem == "05_card_emi_fee":
            assert CARD_EMI_LABEL in text
        if stem == "09_bounce_late_penalty":
            assert "Scenario stress results" in text
    else:
        assert "Needs review" in text
        assert "No APR" in text or "no APR" in text


def test_ui_all_navigation_pages_load_cleanly() -> None:
    at = AppTest.from_file(str(APP_PATH), default_timeout=15).run()
    assert not at.exception

    # Compare Loans page (defaults to 12a vs 12b)
    at.radio(key="sidebar_nav_radio").set_value("Compare Loans").run()
    assert not at.exception
    cmp_text = _all_rendered_text(at)
    assert "53,742.36" in cmp_text
    assert "Demo Lender A" in cmp_text

    # Compare with fixture 11 -> needs review warning (no crash)
    at.selectbox(key="cmp_offer_b").select("11_net_disbursal_mismatch").run()
    assert not at.exception
    assert at.warning

    # Sample Documents page
    at.radio(key="sidebar_nav_radio").set_value("Sample Documents").run()
    assert not at.exception
    assert SYNTHETIC_BANNER in _all_rendered_text(at)

    # My Analyses (history) page
    at.radio(key="sidebar_nav_radio").set_value("My Analyses").run()
    assert not at.exception
    assert "30 days" in _all_rendered_text(at)

    # How It Works page
    at.radio(key="sidebar_nav_radio").set_value("How It Works").run()
    assert not at.exception
    assert "financial calculations by deterministic engine" in _all_rendered_text(at).casefold()

    # Regulatory & Method References page
    at.radio(key="sidebar_nav_radio").set_value("Regulatory & Method References").run()
    assert not at.exception
    ref_text = _all_rendered_text(at)
    assert "RBI illustration benchmark reproduced" in ref_text
    assert len(at.dataframe) >= 2
    assert "AUD-05" in at.dataframe[1].value.to_string()


def test_ui_helpers_cost_breakdown_and_f01_comparison_banners() -> None:
    offer02 = service.load_fixture_offer("02_nbfc_flat_insured")
    resp02 = service.run_fixture("02_nbfc_flat_insured")
    assert resp02.analysis is not None
    parts = cost_breakdown_components(offer02, resp02.analysis)
    assert parts["reconciled_total_rs"] == parts["all_in_cost_rs"]

    chk = build_kfs_checklist(offer02)
    assert len(chk) >= 8
    assert CHECKLIST_DISCLAIMER == "Not a complete KFS compliance review."

    pinfo = describe_prepay_regime(offer02, resp02.analysis)
    assert pinfo["regime_code"] == resp02.analysis.prepay_regime.value

    # Test F-01 unequal principal banner skips saving
    row_a = ComparisonRow(
        offer_id="a",
        principal_rs=Decimal("500000.00"),
        tenure_months=24,
        basis="reducing",
        rate_type="fixed",
        asli_rate_apr_estimate_pct=Decimal("12.0000"),
        all_in_cost_rs=Decimal("60000.00"),
        extra_cost_vs_advertised_rs=Decimal("0.00"),
        net_disbursal_rs=Decimal("500000.00"),
        red_flag_count=0,
    )
    row_b = row_a.model_copy(
        update={
            "offer_id": "b",
            "principal_rs": Decimal("500500.00"),
            "asli_rate_apr_estimate_pct": Decimal("13.0000"),
        }
    )
    cmp_unequal = Comparison(
        comparable=True,
        outcome=ComparisonOutcome.WINNER,
        reasons=[CompareCode.NOTE_PRINCIPAL_DIFFERS_COST_SKIPPED],
        winner_offer_id="a",
        winner_basis="apr",
        saving_rs=None,
        apr_gap_pp=Decimal("1.0000"),
        rows=[row_a, row_b],
    )
    title, body = comparison_banner_text(cmp_unequal, {"a": "Offer A", "b": "Offer B"})
    assert "Offer A" in title
    assert "Principals differ" in body
    assert "no rupee saving" in body.casefold()


def test_ui_source_has_no_deprecated_width_or_confidence_pct() -> None:
    for py_file in sorted((ROOT / "ui").glob("*.py")):
        src = py_file.read_text(encoding="utf-8")
        assert "use_container_width" not in src, f"Deprecated use_container_width in {py_file.name}"
        assert "model_confidence" not in src, f"Confidence score exposed in {py_file.name}"
