"""Two-offer comparison engine with exact-principal guard (§11, F-01)."""

from __future__ import annotations

from decimal import Decimal

from asli_rate.constants import (
    COMPARE_APR_TIE_PP,
    COMPARE_PRINCIPAL_TOLERANCE_RS,
    COMPARE_TIE_RS,
)
from asli_rate.domain.enums import (
    Basis,
    CompareCode,
    ComparisonOutcome,
    RateType,
    Severity,
)
from asli_rate.domain.schemas import Analysis, Comparison, ComparisonRow
from asli_rate.engine.money import q2, q4


def _row(analysis: Analysis, basis: Basis, rate_type: RateType, tenure_months: int) -> ComparisonRow:
    return ComparisonRow(
        offer_id=analysis.offer_id,
        principal_rs=analysis.principal_rs,
        tenure_months=tenure_months,
        basis=basis,
        rate_type=rate_type,
        asli_rate_apr_estimate_pct=analysis.asli_rate_apr_estimate_pct,
        all_in_cost_rs=analysis.all_in_cost_rs,
        extra_cost_vs_advertised_rs=analysis.extra_cost_vs_advertised_rs,
        net_disbursal_rs=analysis.net_disbursal_rs,
        red_flag_count=sum(1 for f in analysis.flags if f.severity == Severity.RED),
    )


def compare(
    a: Analysis,
    b: Analysis,
    *,
    meta_a: tuple[Basis, RateType, int, int, str, int] | None = None,
    meta_b: tuple[Basis, RateType, int, int, str, int] | None = None,
) -> Comparison:
    """Compare two reconciled Analysis objects (§11.3–11.5).

    Optional meta tuples: (basis, rate_type, tenure_months, moratorium_months, product_type, charge_count).
    When omitted, inferred conservatively from Analysis (schedule length / flags).
    """
    from asli_rate.domain.enums import FlagCode

    def _infer(an: Analysis) -> tuple[Basis, RateType, int, int, str, int]:
        tenure = max((r.month for r in an.schedule), default=0)
        codes = {f.code for f in an.flags}
        if FlagCode.BULLET_REPAYMENT in codes:
            basis = Basis.BULLET
        elif FlagCode.FLAT_RATE_QUOTE in codes:
            basis = Basis.FLAT
        else:
            basis = Basis.REDUCING
        rate_type = RateType.FLOATING if FlagCode.FLOATING_RATE_SNAPSHOT in codes else RateType.FIXED
        mora = 1 if FlagCode.MORATORIUM_CAPITALIZED in codes else 0
        if mora == 0:
            # Check for pay moratorium: interest > 0 and principal == 0 and closing == opening
            for row in an.schedule:
                if row.month >= 1 and row.principal_rs == Decimal("0.00") and row.opening_rs == row.closing_rs and basis != Basis.BULLET:
                    mora = 1
                    break
        product = "unknown"
        charge_count = 0
        return (basis, rate_type, tenure, mora, product, charge_count)

    ba, rta, ta, ma, pa, ca = meta_a if meta_a is not None else _infer(a)
    bb, rtb, tb, mb, pb, cb = meta_b if meta_b is not None else _infer(b)

    rows = [_row(a, ba, rta, ta), _row(b, bb, rtb, tb)]
    reasons: list[CompareCode] = []
    blocking = False

    if abs(a.principal_rs - b.principal_rs) > COMPARE_PRINCIPAL_TOLERANCE_RS:
        reasons.append(CompareCode.NOT_COMPARABLE_PRINCIPAL)
        blocking = True
    if ta != tb:
        reasons.append(CompareCode.NOT_COMPARABLE_TENURE)
        blocking = True
    if rta != RateType.FIXED or rtb != RateType.FIXED:
        reasons.append(CompareCode.NOT_COMPARABLE_RATE_TYPE)
        blocking = True
    if (ba == Basis.BULLET) != (bb == Basis.BULLET):
        reasons.append(CompareCode.NOT_COMPARABLE_STRUCTURE)
        blocking = True
    if ma != mb or ma > 0 or mb > 0:
        reasons.append(CompareCode.NOT_COMPARABLE_MORATORIUM)
        blocking = True

    if blocking:
        return Comparison(
            comparable=False,
            outcome=ComparisonOutcome.NOT_COMPARABLE,
            reasons=reasons,
            winner_offer_id=None,
            winner_basis=None,
            saving_rs=None,
            apr_gap_pp=None,
            rows=rows,
        )

    # Info notes
    if (ba == Basis.REDUCING and bb == Basis.FLAT) or (ba == Basis.FLAT and bb == Basis.REDUCING):
        reasons.append(CompareCode.NOTE_BASIS_DIFFERS_AMORTISING)
    exact_principal = a.principal_rs == b.principal_rs
    if not exact_principal:
        reasons.append(CompareCode.NOTE_PRINCIPAL_DIFFERS_COST_SKIPPED)
    if pa != pb and meta_a is not None and meta_b is not None:
        reasons.append(CompareCode.NOTE_PRODUCT_DIFFERS)
    if ca != cb and meta_a is not None and meta_b is not None:
        reasons.append(CompareCode.NOTE_CHARGES_DIFFER)

    apr_gap = q4(abs(a.asli_rate_apr_estimate_pct - b.asli_rate_apr_estimate_pct))
    if apr_gap >= COMPARE_APR_TIE_PP:
        apr_winner: str | None = (
            a.offer_id if a.asli_rate_apr_estimate_pct < b.asli_rate_apr_estimate_pct else b.offer_id
        )
    else:
        apr_winner = None

    # Exact-principal guard (F-01)
    if not exact_principal:
        if apr_winner is not None:
            return Comparison(
                comparable=True,
                outcome=ComparisonOutcome.WINNER,
                reasons=reasons,
                winner_offer_id=apr_winner,
                winner_basis="apr",
                saving_rs=None,
                apr_gap_pp=apr_gap,
                rows=rows,
            )
        return Comparison(
            comparable=True,
            outcome=ComparisonOutcome.TIE,
            reasons=reasons,
            winner_offer_id=None,
            winner_basis=None,
            saving_rs=None,
            apr_gap_pp=apr_gap,
            rows=rows,
        )

    # Exact principal equality: rank by both APR and all-in cost
    cost_diff = q2(abs(a.all_in_cost_rs - b.all_in_cost_rs))
    if cost_diff >= COMPARE_TIE_RS:
        cost_winner: str | None = a.offer_id if a.all_in_cost_rs < b.all_in_cost_rs else b.offer_id
    else:
        cost_winner = None

    if apr_winner is not None and cost_winner is not None:
        if apr_winner == cost_winner:
            return Comparison(
                comparable=True,
                outcome=ComparisonOutcome.WINNER,
                reasons=reasons,
                winner_offer_id=apr_winner,
                winner_basis="both",
                saving_rs=cost_diff,
                apr_gap_pp=apr_gap,
                rows=rows,
            )
        return Comparison(
            comparable=True,
            outcome=ComparisonOutcome.MIXED_RESULT,
            reasons=reasons,
            winner_offer_id=None,
            winner_basis=None,
            saving_rs=None,
            apr_gap_pp=apr_gap,
            rows=rows,
        )

    if apr_winner is not None and cost_winner is None:
        return Comparison(
            comparable=True,
            outcome=ComparisonOutcome.WINNER,
            reasons=reasons,
            winner_offer_id=apr_winner,
            winner_basis="apr",
            saving_rs=None,
            apr_gap_pp=apr_gap,
            rows=rows,
        )

    if apr_winner is None and cost_winner is not None:
        return Comparison(
            comparable=True,
            outcome=ComparisonOutcome.WINNER,
            reasons=reasons,
            winner_offer_id=cost_winner,
            winner_basis="all_in_cost",
            saving_rs=cost_diff,
            apr_gap_pp=apr_gap,
            rows=rows,
        )

    return Comparison(
        comparable=True,
        outcome=ComparisonOutcome.TIE,
        reasons=reasons,
        winner_offer_id=None,
        winner_basis=None,
        saving_rs=None,
        apr_gap_pp=apr_gap,
        rows=rows,
    )
