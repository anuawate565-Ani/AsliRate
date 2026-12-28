"""RBI KFS illustration numerical benchmark test (§7.9, §12.6)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from asli_rate.domain.enums import FlagCode, Severity
from asli_rate.domain.schemas import Offer
from asli_rate.engine import analyze_offer
from asli_rate.engine.apr import asli_rate_apr_estimate
from asli_rate.engine.money import q2
from tests import reference

ROOT = Path(__file__).resolve().parent.parent
BENCH = json.loads((ROOT / "tests" / "benchmarks" / "rbi_kfs_illustration.json").read_text(encoding="utf-8"))


def test_rbi_benchmark_exact_and_published() -> None:
    offer = Offer.model_validate(BENCH["offer"])
    an = analyze_offer(offer)

    # Exact Variant A Decimal outputs
    assert an.net_disbursal_rs == Decimal("19600.00")
    assert an.interest_rs == Decimal("3273.58")
    assert an.all_in_cost_rs == Decimal("3673.58")
    assert an.asli_rate_apr_estimate_pct == Decimal("17.0705")
    assert an.effective_annual_pct == Decimal("18.4715")
    assert an.t0_date == offer.sanction_date
    assert an.t0_date_source == "sanction_date_fallback"

    # Published RBI HTML tolerances
    assert abs(an.asli_rate_apr_estimate_pct - Decimal("17.07")) <= Decimal("0.005")
    assert abs(an.interest_rs - Decimal("3274")) <= Decimal("1.00")
    # Effective annual rate is diagnostic and NOT equal to 17.07%
    assert abs(an.effective_annual_pct - Decimal("17.07")) > Decimal("1.00")

    # Fee split: ₹240 RE (1.20% PROCESSING_FEE amber) + ₹160 third-party
    pf = next(f for f in an.flags if f.code == FlagCode.PROCESSING_FEE)
    assert pf.severity == Severity.AMBER
    assert pf.params["share_pct"] == "1.20%"
    assert pf.rupee_impact_rs == Decimal("240.00")
    assert pf.apr_impact_pp == Decimal("1.2495")

    up = next(f for f in an.flags if f.code == FlagCode.UPFRONT_DEDUCTION)
    assert up.severity == Severity.AMBER
    assert up.params["share_pct"] == "2.00%"
    assert up.rupee_impact_rs == Decimal("400.00")

    # Third-party unrecognised label emits info-only UNCLASSIFIED_CHARGE
    uc = next(f for f in an.flags if f.code == FlagCode.UNCLASSIFIED_CHARGE)
    assert uc.severity == Severity.INFO

    # Regular EMI rounds to ₹970 for display
    assert q2(an.schedule[1].pay_rs).quantize(Decimal("1")) == Decimal("970")

    # Variant D (24 × ₹970 = ₹23,280 literal rounded schedule) diagnostic
    variant_d_apr = asli_rate_apr_estimate(Decimal("19600.00"), [Decimal("970.00")] * 24)
    assert variant_d_apr == Decimal("17.0989")


def test_oracle_rbi_benchmark() -> None:
    out = reference.compute_offer(BENCH["offer"])
    assert out["net_disbursal"] == "19600.00"
    assert out["interest_rs"] == "3273.58"
    assert out["all_in_cost"] == "3673.58"
    assert out["asli_rate_apr_estimate_pct"] == "17.0705"
    assert out["effective_annual_pct"] == "18.4715"
