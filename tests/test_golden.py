"""Golden comparison: engine vs independent oracle across all 13 synthetic offers (§12.3, §18.2)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from asli_rate.domain.enums import (
    ComparisonOutcome,
    FlagCode,
    ReconCode,
    Severity,
    UnsupportedCode,
)
from asli_rate.domain.schemas import Offer, Stress
from asli_rate.engine import analyze_offer, compare
from asli_rate.services import service

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = json.loads((ROOT / "tests" / "expected" / "expected.json").read_text(encoding="utf-8"))
META = json.loads((ROOT / "fixtures" / "meta.json").read_text(encoding="utf-8"))

RS_TOL = Decimal("1.00")
APR_TOL = Decimal("0.0050")


@pytest.mark.parametrize("stem", sorted(META["fixtures"].keys()))
def test_fixture_against_oracle_and_meta(stem: str) -> None:
    fmeta = META["fixtures"][stem]
    resp = service.run_fixture(stem)

    # Core invariant (§8.8)
    assert (resp.status == "ok") == (resp.reconciliation.status.value == "pass") == (resp.analysis is not None)
    assert resp.status == fmeta["expected_status"]

    if resp.status != "ok":
        assert resp.analysis is None
        assert resp.reason_code == ReconCode(fmeta["expected_reason"])
        if "expected_issue_code" in fmeta:
            assert any(
                i.code == UnsupportedCode(fmeta["expected_issue_code"])
                for i in resp.reconciliation.issues
            )
        return

    an = resp.analysis
    assert an is not None
    assert an.verdict.value == fmeta["expected_verdict"]

    # Scenario flags never affect contractual verdict
    ora = EXPECTED["offers"][stem]
    assert abs(an.net_disbursal_rs - Decimal(ora["net_disbursal"])) <= RS_TOL
    assert abs(an.cost_advertised_rs - Decimal(ora["cost_advertised"])) <= RS_TOL
    assert abs(an.cost_structure_rs - Decimal(ora["cost_structure"])) <= RS_TOL
    assert abs(an.all_in_cost_rs - Decimal(ora["all_in_cost"])) <= RS_TOL
    assert abs(an.structure_effect_rs - Decimal(ora["structure_effect"])) <= RS_TOL
    assert abs(an.addon_effect_rs - Decimal(ora["addon_effect"])) <= RS_TOL
    assert abs(an.asli_rate_apr_estimate_pct - Decimal(ora["asli_rate_apr_estimate_pct"])) <= APR_TOL
    assert abs(an.effective_annual_pct - Decimal(ora["effective_annual_pct"])) <= APR_TOL
    assert an.clean_loan_rate_reference_pct == Decimal(ora["clean_loan_rate_reference_pct"])

    # Cost curve terminal identities (§10.10)
    last_pt = an.cost_curve[-1]
    assert last_pt.month == len(an.schedule) - 1
    assert last_pt.cum_advertised_rs == an.cost_advertised_rs
    assert last_pt.cum_structure_rs == an.cost_structure_rs
    assert last_pt.cum_credit_rs == an.all_in_cost_rs

    # Flags emitted in exact §10.8 order, each at most once
    flag_codes = [f.code for f in an.flags]
    assert len(flag_codes) == len(set(flag_codes))
    order = list(FlagCode)
    positions = [order.index(c) for c in flag_codes]
    assert positions == sorted(positions)

    # Scenario expectations
    if stem == "09_bounce_late_penalty":
        assert an.scenario_status == "computed"
        assert an.scenario_cost_rs == Decimal(ora["scenario_cost"])
        assert an.scenario_apr_pct == Decimal(ora["scenario_apr_pct"])
        sc_flag = next(f for f in an.flags if f.code == FlagCode.SCENARIO_PENALTY_HIGH)
        assert sc_flag.severity == Severity.SCENARIO
        # Base APR unchanged by late/bounce stress
        base_offer = service.load_fixture_offer(stem)
        base_an = analyze_offer(base_offer)
        assert an.asli_rate_apr_estimate_pct == base_an.asli_rate_apr_estimate_pct
    elif stem == "07_prepay_penalty":
        # P1 simulator deferred in this build; bounce/late scenario still not_requested
        assert an.scenario_status == "not_requested"
        assert an.prepay_simulator_status == "deferred"
        assert an.prepay_net_saving_rs is None
        assert an.prepay_breakeven_month is None
    else:
        assert an.scenario_status == "not_requested"
        assert an.scenario_cost_rs is None
        assert an.scenario_apr_pct is None


def test_fixture10_moratorium_apr_impact_exact() -> None:
    offer = service.load_fixture_offer("10_moratorium_capitalized")
    an = analyze_offer(offer)
    flag = next(f for f in an.flags if f.code == FlagCode.MORATORIUM_CAPITALIZED)
    assert flag.apr_impact_pp == Decimal("-0.0487")
    assert an.asli_rate_apr_estimate_pct == Decimal("12.7405")
    assert an.asli_rate_apr_estimate_without_moratorium_pct == Decimal("12.7891")
    # Unrounded diff (-0.0487) must NOT match subtracting displayed q4 values (-0.0486)
    assert flag.apr_impact_pp != (an.asli_rate_apr_estimate_pct - an.asli_rate_apr_estimate_without_moratorium_pct)


def test_fixture02_stated_apr_not_reproducible() -> None:
    raw = json.loads((ROOT / "fixtures" / "offers" / "02_nbfc_flat_insured.json").read_text(encoding="utf-8"))
    raw["stated"] = {"apr_pct": "18.00"}
    an = analyze_offer(Offer.model_validate(raw))
    assert an.asli_rate_apr_estimate_pct == Decimal("26.6154")
    assert an.effective_annual_pct == Decimal("30.1146")
    st_flag = next(f for f in an.flags if f.code == FlagCode.STATED_APR_DIFFERS)
    assert st_flag.severity == Severity.INFO
    # PROCESSING_FEE group removal APR delta from unrounded roots (§12.3.2)
    pf_flag = next(f for f in an.flags if f.code == FlagCode.PROCESSING_FEE)
    assert pf_flag.apr_impact_pp == Decimal("2.5441")


def test_fixture12_pair_comparison() -> None:
    a = service.load_fixture_offer("12a_lender_reducing_fee")
    b = service.load_fixture_offer("12b_lender_flat_low_headline")
    cmp = service.run_compare(a, b)
    assert cmp.comparable is True
    assert cmp.outcome == ComparisonOutcome.WINNER
    assert cmp.winner_offer_id == "12a_lender_reducing_fee"
    assert cmp.winner_basis == "both"
    assert cmp.saving_rs == Decimal("53742.36")
    assert any(r.value == "NOTE_BASIS_DIFFERS_AMORTISING" for r in cmp.reasons)
    assert any(r.value == "NOTE_CHARGES_DIFFER" for r in cmp.reasons)
