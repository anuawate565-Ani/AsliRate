"""Engine, regulatory, scenario, comparison, and schema regression tests (§10.11, §12.3.2, §12.7)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from asli_rate.domain.enums import (
    Basis,
    BorrowerType,
    ChargeKind,
    ChargeTiming,
    CompareCode,
    ComparisonOutcome,
    FlagCode,
    LenderCategory,
    LoanPurpose,
    PrepaymentChargeBasis,
    PrepayRegime,
    ProductType,
    RateStatusAtPrepayment,
    RateType,
    RenewalStatus,
    TaxStatus,
    UnsupportedCode,
)
from asli_rate.domain.schemas import CurvePoint, Offer, ScenarioResult, StatedFigures
from asli_rate.engine import analyze_offer, compare
from asli_rate.engine.apr import monthly_irr
from asli_rate.engine.errors import IrrError, UnsupportedStructure
from asli_rate.engine.regulatory import prepay_regime
from asli_rate.engine.schedules import equivalent_monthly_rate


def _base_offer(**overrides) -> dict:
    data = {
        "offer_id": "test_offer_01",
        "lender_name": "Test Lender",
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
    }
    data.update(overrides)
    return data


# --- Schedules & APR solver ---
def test_flat_conversion_vectors() -> None:
    eq_24 = equivalent_monthly_rate(Decimal("12.00"), 24) * Decimal("1200")
    assert abs(eq_24 - Decimal("21.5712")) <= Decimal("0.0005")
    assert equivalent_monthly_rate(Decimal("0.00"), 24) == Decimal("0")
    # n = 1 exact solution i* = E - 1
    assert equivalent_monthly_rate(Decimal("12.00"), 1) == Decimal("0.01")
    # Canonical extreme brackets converge without float
    assert equivalent_monthly_rate(Decimal("100.00"), 360) > Decimal("0")
    assert equivalent_monthly_rate(Decimal("0.01"), 1) > Decimal("0")


def test_reducing_small_loan_360m_and_non_amortising() -> None:
    small = Offer.model_validate(_base_offer(principal_rs="1000.00", tenure_months=360, rate={"headline_pct": "10.00", "basis": "reducing", "rate_type": "fixed"}))
    an = analyze_offer(small)
    assert all(r.closing_rs >= Decimal("0.00") for r in an.schedule)
    assert an.schedule[-1].closing_rs == Decimal("0.00")

    # 100k, 50% reducing, 360m -> non-amortising at paise level
    non_am_red = Offer.model_validate(_base_offer(principal_rs="100000.00", tenure_months=360, rate={"headline_pct": "50.00", "basis": "reducing", "rate_type": "fixed"}))
    with pytest.raises(UnsupportedStructure) as exc_red:
        analyze_offer(non_am_red)
    assert exc_red.value.reason_code == UnsupportedCode.UNSUPPORTED_NON_AMORTISING_SCHEDULE

    # 100k, 100% flat, 360m -> non-amortising at paise level
    non_am_flat = Offer.model_validate(_base_offer(principal_rs="100000.00", tenure_months=360, rate={"headline_pct": "100.00", "basis": "flat", "rate_type": "fixed"}))
    with pytest.raises(UnsupportedStructure) as exc_flat:
        analyze_offer(non_am_flat)
    assert exc_flat.value.reason_code == UnsupportedCode.UNSUPPORTED_NON_AMORTISING_SCHEDULE


def test_irr_exact_upper_endpoint_and_scale_invariance() -> None:
    r_exact = monthly_irr(Decimal("600.00"), [Decimal("1100.00")])
    assert (r_exact * Decimal("1200")).quantize(Decimal("0.0001")) == Decimal("1000.0000")
    with pytest.raises(IrrError) as exc:
        monthly_irr(Decimal("600.00"), [Decimal("1100.01")])
    assert exc.value.code == "OUT_OF_SUPPORTED_RANGE"

    # Scale invariance: ₹1k, ₹1L, ₹10Cr at 12% nominal
    roots = [
        (monthly_irr(p, [p * Decimal("1.01")]) * Decimal("1200")).quantize(Decimal("0.0001"))
        for p in (Decimal("1000.00"), Decimal("100000.00"), Decimal("100000000.00"))
    ]
    assert roots == [Decimal("12.0000")] * 3

    # Exact zero IRR
    assert monthly_irr(Decimal("1000.00"), [Decimal("500.00"), Decimal("500.00")]) == Decimal("0")


def test_clean_reference_is_nominal_not_solver() -> None:
    offer = Offer.model_validate(_base_offer(principal_rs="1000.00", tenure_months=2))
    an = analyze_offer(offer)
    assert an.clean_loan_rate_reference_pct == Decimal("12.0000")
    assert an.asli_rate_apr_estimate_pct == Decimal("11.9961")


def test_bullet_with_financed_charge() -> None:
    offer = Offer.model_validate(
        _base_offer(
            principal_rs="10000.00",
            tenure_months=12,
            rate={"headline_pct": "18.00", "basis": "bullet", "rate_type": "fixed"},
            charges=[{"kind": "other_charge", "timing": "financed", "amount_rs": "1000.00", "tax": {"status": "not_applicable"}}],
        )
    )
    an = analyze_offer(offer)
    assert an.total_repayable_rs == Decimal("12980.00")
    assert an.interest_rs == Decimal("1980.00")
    assert an.all_in_cost_rs == Decimal("2980.00")
    assert an.cost_advertised_rs == Decimal("1800.00")
    assert an.structure_effect_rs == Decimal("0.00")


def test_negative_signed_cost_delta() -> None:
    offer = Offer.model_validate(
        _base_offer(
            principal_rs="100000.00",
            tenure_months=360,
            charges=[
                {
                    "kind": "insurance",
                    "timing": "financed",
                    "amount_rs": "0.50",
                    "tax": {"status": "not_applicable"},
                    "optional": False,
                }
            ],
        )
    )
    an = analyze_offer(offer)
    flag = next(f for f in an.flags if f.code == FlagCode.BUNDLED_INSURANCE)
    assert flag.rupee_impact_rs == Decimal("-11.46")
    assert flag.apr_impact_pp == Decimal("0.0001")


# --- Disbursement date C-02 ---
def test_disbursement_date_preserves_periodic_apr_and_stub_gate() -> None:
    o1 = Offer.model_validate(_base_offer(sanction_date="2026-01-01", disbursement_date="2026-01-05", first_emi_date="2026-02-09"))
    o2 = Offer.model_validate(_base_offer(sanction_date="2026-01-01", disbursement_date="2026-01-15", first_emi_date="2026-02-09"))
    a1, a2 = analyze_offer(o1), analyze_offer(o2)
    assert a1.t0_date == date(2026, 1, 5)
    assert a2.t0_date == date(2026, 1, 15)
    assert a1.t0_date_source == "disbursement_date"
    assert a2.t0_date_source == "disbursement_date"
    assert a1.asli_rate_apr_estimate_pct == a2.asli_rate_apr_estimate_pct

    stub = Offer.model_validate(_base_offer(sanction_date="2026-01-01", disbursement_date="2026-01-10", first_emi_date="2026-02-01"))
    with pytest.raises(UnsupportedStructure) as exc:
        analyze_offer(stub)
    assert exc.value.reason_code == UnsupportedCode.UNSUPPORTED_FIRST_PERIOD


# --- Prepayment regime §12.7 ---
@pytest.mark.parametrize(
    "cat",
    ["commercial_bank", "ucb_tier4", "nbfc_ul", "aifi"],
)
def test_prepay_group_a_business_not_permitted(cat: str) -> None:
    o = Offer.model_validate(
        _base_offer(
            lender_category=cat,
            borrower_type="mse",
            loan_purpose="business",
            rate={"headline_pct": "12.00", "basis": "reducing", "rate_type": "floating"},
        )
    )
    assert prepay_regime(o) == PrepayRegime.NOT_PERMITTED_BUSINESS_LISTED


@pytest.mark.parametrize(
    "cat",
    ["sfb", "rrb", "ucb_tier3", "state_coop_bank", "central_coop_bank", "nbfc_ml"],
)
def test_prepay_group_b_small_cap_boundary(cat: str) -> None:
    o_at = Offer.model_validate(
        _base_offer(
            principal_rs="5000000.00",
            lender_category=cat,
            borrower_type="mse",
            loan_purpose="business",
            rate={"headline_pct": "12.00", "basis": "reducing", "rate_type": "floating"},
        )
    )
    o_over = Offer.model_validate(
        _base_offer(
            principal_rs="5000001.00",
            lender_category=cat,
            borrower_type="mse",
            loan_purpose="business",
            rate={"headline_pct": "12.00", "basis": "reducing", "rate_type": "floating"},
        )
    )
    assert prepay_regime(o_at) == PrepayRegime.NOT_PERMITTED_BUSINESS_SMALL
    assert prepay_regime(o_over) == PrepayRegime.POLICY_FLOATING_NOT_LISTED


def test_prepay_pre2026_and_fixed_unknown_borrower_and_dual() -> None:
    pre = Offer.model_validate(_base_offer(sanction_date="2025-12-31", first_emi_date="2026-01-31"))
    assert prepay_regime(pre) == PrepayRegime.PRE_2026_REVIEW

    fixed_unk = Offer.model_validate(_base_offer(borrower_type="unknown", loan_purpose="unknown"))
    assert prepay_regime(fixed_unk) == PrepayRegime.POLICY_FIXED

    floating_unk = Offer.model_validate(
        _base_offer(
            borrower_type="unknown",
            rate={"headline_pct": "12.00", "basis": "reducing", "rate_type": "floating"},
        )
    )
    assert prepay_regime(floating_unk) == PrepayRegime.BORROWER_OR_PURPOSE_REVIEW

    dual_unk = Offer.model_validate(
        _base_offer(rate={"headline_pct": "12.00", "basis": "reducing", "rate_type": "dual"})
    )
    assert prepay_regime(dual_unk) == PrepayRegime.RATE_STATUS_AT_PREPAYMENT_REVIEW

    dual_flt = Offer.model_validate(
        _base_offer(
            rate={
                "headline_pct": "12.00",
                "basis": "reducing",
                "rate_type": "dual",
                "prepay_rate_status_at_event": "floating",
            }
        )
    )
    assert prepay_regime(dual_flt) == PrepayRegime.NOT_PERMITTED_INDIVIDUAL_NONBUSINESS


# --- Comparison exact-principal guard F-01 ---
def test_compare_unequal_principal_and_equal_principal_rules() -> None:
    o_500 = Offer.model_validate(_base_offer(offer_id="off_a", principal_rs="500000.00", tenure_months=24))
    o_499 = Offer.model_validate(_base_offer(offer_id="off_b", principal_rs="499000.00", tenure_months=24))
    cmp = compare(analyze_offer(o_500), analyze_offer(o_499))
    assert cmp.comparable is True
    assert cmp.outcome == ComparisonOutcome.TIE
    assert cmp.saving_rs is None
    assert CompareCode.NOTE_PRINCIPAL_DIFFERS_COST_SKIPPED in cmp.reasons

    # Unequal principal with differing APR: apr-only win, no saving_rs
    o_499_hi = Offer.model_validate(
        _base_offer(
            offer_id="off_b",
            principal_rs="499000.00",
            tenure_months=24,
            rate={"headline_pct": "14.00", "basis": "reducing", "rate_type": "fixed"},
        )
    )
    cmp2 = compare(analyze_offer(o_500), analyze_offer(o_499_hi))
    assert cmp2.outcome == ComparisonOutcome.WINNER
    assert cmp2.winner_offer_id == "off_a"
    assert cmp2.winner_basis == "apr"
    assert cmp2.saving_rs is None
    assert CompareCode.NOTE_PRINCIPAL_DIFFERS_COST_SKIPPED in cmp2.reasons


# --- StatedAprPct domain C-01 & strict nested models ---
def test_stated_apr_domain_and_float_rejection() -> None:
    for ok_val in ("0.00", "150.00", "999.99", "1000.00"):
        sf = StatedFigures(apr_pct=ok_val)
        assert sf.apr_pct == Decimal(ok_val)
    for bad_val in ("-0.01", "1000.01", 150.0, "abc"):
        with pytest.raises(ValidationError):
            StatedFigures(apr_pct=bad_val)

    with pytest.raises(ValidationError):
        CurvePoint(month=0, due_date=None, cum_advertised_rs=1.5, cum_structure_rs="0.00", cum_credit_rs="0.00")
    with pytest.raises(ValidationError):
        ScenarioResult(cost_rs=10.5, apr_pct=None, status="computed", apr_reason=None)


# --- Clean flag & fixed-amount prepayment fee ---
def test_reducing_balance_clean_and_fixed_prepay_fee_review() -> None:
    clean = Offer.model_validate(
        _base_offer(penalties={"prepayment_charge_pct": "0.00", "prepayment_charge_amount_rs": None})
    )
    an_clean = analyze_offer(clean)
    assert any(f.code == FlagCode.REDUCING_BALANCE_CLEAN for f in an_clean.flags)

    suppressed = Offer.model_validate(
        _base_offer(
            penalties={
                "prepayment_charge_pct": "0.00",
                "prepayment_charge_amount_rs": None,
                "late_charge_pct_per_month": "3.00",
            }
        )
    )
    an_sup = analyze_offer(suppressed)
    assert not any(f.code == FlagCode.REDUCING_BALANCE_CLEAN for f in an_sup.flags)
    assert any(f.code == FlagCode.PENAL_CHARGE_HIGH for f in an_sup.flags)

    fixed_fee = Offer.model_validate(
        _base_offer(penalties={"prepayment_charge_amount_rs": "2500.00"})
    )
    an_ff = analyze_offer(fixed_fee)
    codes = {f.code for f in an_ff.flags}
    assert FlagCode.PREPAYMENT_CHARGE_STATED in codes
    assert FlagCode.PREPAYMENT_FEE_FORMAT_REVIEW in codes
    assert FlagCode.PREPAYMENT_TERM_NOT_STATED not in codes
