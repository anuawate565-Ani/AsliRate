"""Flag evaluator implementing all 24 normative codes in §10.8 order."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal

from asli_rate.constants import (
    DECIMAL_CONTEXT_PRECISION,
    LATE_CHARGE_HIGH_PCT,
    PREPAY_DIRECTIONS_EFFECTIVE,
    PROCESSING_AMBER_MAX_PCT,
    PROCESSING_INFO_MAX_PCT,
    SCENARIO_PENALTY_GAP_PP,
    STATED_APR_DIFFERS_TOLERANCE_PP,
    UPFRONT_AMBER_MAX_PCT,
    UPFRONT_INFO_MAX_PCT,
)
from asli_rate.domain.enums import (
    Basis,
    BorrowerType,
    ChargeKind,
    ChargeTiming,
    FlagCode,
    LoanPurpose,
    MoratoriumTreatment,
    PrepaymentChargeBasis,
    PrepayRegime,
    ProductType,
    RateType,
    Severity,
    TaxStatus,
)
from asli_rate.domain.schemas import Flag, Offer
from asli_rate.engine.charges import amount, tax, upfront_total
from asli_rate.engine.money import fmt_inr, fmt_pct, q2, q4
from asli_rate.engine.regulatory import (
    COVERED_LENDER_CATEGORIES,
    NOT_PERMITTED_REGIMES,
    REVIEW_REGIMES,
    effective_prepay_date,
)
from asli_rate.engine.schedules import equivalent_monthly_rate

_ZERO = Decimal("0")
_ZERO_RS = Decimal("0.00")
_HUNDRED = Decimal("100")
_TWELVE_HUNDRED = Decimal("1200")
_PREPAY_EFFECTIVE_DATE = date.fromisoformat(PREPAY_DIRECTIONS_EFFECTIVE)

_RECOGNISED_OTHER_LABELS: frozenset[str] = frozenset(
    {
        "documentation charges",
        "documentation fee",
        "stamp duty",
        "legal charges",
        "legal fee",
        "valuation fee",
        "valuation charges",
        "login fee",
        "franked stamp duty",
        "cibil charges",
        "cersai charges",
        "technical charges",
    }
)


@dataclass(frozen=True)
class CoreFigures:
    asli_rate_apr_estimate_pct: Decimal
    clean_loan_rate_reference_pct: Decimal
    monthly_irr: Decimal
    monthly_irr_without_moratorium: Decimal | None
    scenario_monthly_irr: Decimal | None
    asli_rate_apr_estimate_without_pct: dict[int, Decimal]
    charge_group_impacts: dict[str, tuple[Decimal, Decimal | None]]
    cost_advertised: Decimal
    cost_structure: Decimal
    cost_credit: Decimal
    structure_effect: Decimal
    addon_effect: Decimal
    cost_credit_without_moratorium: Decimal | None
    asli_rate_apr_estimate_without_moratorium_pct: Decimal | None
    cost_credit_without_charge: dict[int, Decimal]
    prepay_regime: PrepayRegime
    prepay_penalty_at_stress: Decimal | None
    prepay_breakeven_month: int | None
    scenario_apr_pct: Decimal | None
    scenario_cost: Decimal | None
    scenario_status: Literal["not_requested", "needs_inputs", "computed", "out_of_supported_range"]
    scenario_apr_reason: Literal["SCENARIO_CHARGE_UNKNOWN", "UNSUPPORTED_APR_RANGE"] | None
    scenario_missing_inputs: tuple[str, ...]
    capitalised_interest: Decimal


def _is_recognised_other_label(label_text: str | None) -> bool:
    if not label_text:
        return False
    return " ".join(label_text.casefold().split()) in _RECOGNISED_OTHER_LABELS


def evaluate_flags(offer: Offer, core: CoreFigures) -> list[Flag]:
    """Emit each applicable FlagCode at most once in exact §10.8 order."""
    flags: list[Flag] = []
    principal = offer.principal_rs

    # 1. BOUNCE_CHARGE
    if offer.penalties.bounce_charge_rs is not None and offer.penalties.bounce_charge_rs > _ZERO_RS:
        flags.append(
            Flag(
                code=FlagCode.BOUNCE_CHARGE,
                severity=Severity.INFO,
                rupee_impact_rs=offer.penalties.bounce_charge_rs,
                params={"bounce_rs": fmt_inr(offer.penalties.bounce_charge_rs)},
            )
        )

    # 2. BUNDLED_INSURANCE
    bundled = [
        c
        for c in offer.charges
        if c.kind == ChargeKind.INSURANCE
        and c.timing == ChargeTiming.FINANCED
        and c.optional is not True
    ]
    if bundled:
        opt_vals = {c.optional for c in bundled}
        if opt_vals == {False}:
            opt_status = "false"
        elif opt_vals == {None}:
            opt_status = "not_stated"
        else:
            opt_status = "mixed"
        total_ins = q2(sum((amount(c, principal) for c in bundled), _ZERO_RS))
        impact = core.charge_group_impacts.get(FlagCode.BUNDLED_INSURANCE.value)
        rupee_imp = impact[0] if impact is not None else None
        apr_imp = impact[1] if impact is not None else None
        params = {
            "count": str(len(bundled)),
            "amount_rs": fmt_inr(total_ins),
            "optional_status": opt_status,
        }
        if impact is not None and apr_imp is None:
            params["impact_status"] = "out_of_supported_range"
        flags.append(
            Flag(
                code=FlagCode.BUNDLED_INSURANCE,
                severity=Severity.RED,
                rupee_impact_rs=rupee_imp,
                apr_impact_pp=apr_imp,
                params=params,
            )
        )

    # 3. BULLET_REPAYMENT
    if offer.rate.basis == Basis.BULLET:
        flags.append(Flag(code=FlagCode.BULLET_REPAYMENT, severity=Severity.AMBER))

    # 4. CARD_EMI_KFS_REVIEW
    if offer.product_type == ProductType.CARD_EMI:
        flags.append(Flag(code=FlagCode.CARD_EMI_KFS_REVIEW, severity=Severity.INFO))

    # 5. FLAT_RATE_QUOTE
    if offer.rate.basis == Basis.FLAT:
        eq_i = equivalent_monthly_rate(offer.rate.headline_pct, offer.tenure_months)
        with localcontext() as ctx:
            ctx.prec = DECIMAL_CONTEXT_PRECISION
            eq_pct = q4(eq_i * _TWELVE_HUNDRED)
        flags.append(
            Flag(
                code=FlagCode.FLAT_RATE_QUOTE,
                severity=Severity.RED,
                rupee_impact_rs=core.structure_effect,
                params={
                    "flat_pct": fmt_pct(offer.rate.headline_pct),
                    "equivalent_reducing_pct": fmt_pct(eq_pct, decimals=4),
                },
            )
        )

    # 6. FLOATING_RATE_SNAPSHOT
    if offer.rate.rate_type in (RateType.FLOATING, RateType.DUAL):
        flags.append(Flag(code=FlagCode.FLOATING_RATE_SNAPSHOT, severity=Severity.INFO))

    # 7. GOLD_AUCTION_CLAUSE
    if offer.auction_on_default is True:
        flags.append(Flag(code=FlagCode.GOLD_AUCTION_CLAUSE, severity=Severity.AMBER))

    # 8. GST_ON_FEE
    gst_sum = q2(
        sum(
            (tax(c, principal) for c in offer.charges if c.tax.status == TaxStatus.RATE_STATED),
            _ZERO_RS,
        )
    )
    if gst_sum > _ZERO_RS:
        flags.append(
            Flag(
                code=FlagCode.GST_ON_FEE,
                severity=Severity.INFO,
                rupee_impact_rs=gst_sum,
                params={"tax_rs": fmt_inr(gst_sum)},
            )
        )

    # 9. MORATORIUM_CAPITALIZED
    if offer.moratorium.months > 0 and offer.moratorium.treatment == MoratoriumTreatment.CAPITALIZE:
        rupee_imp = (
            q2(core.cost_credit - core.cost_credit_without_moratorium)
            if core.cost_credit_without_moratorium is not None
            else None
        )
        apr_imp = None
        if core.monthly_irr_without_moratorium is not None:
            with localcontext() as ctx:
                ctx.prec = DECIMAL_CONTEXT_PRECISION
                apr_imp = q4(_TWELVE_HUNDRED * (core.monthly_irr - core.monthly_irr_without_moratorium))
        params = {
            "months": str(offer.moratorium.months),
            "capitalised_rs": fmt_inr(core.capitalised_interest),
            "apr_with_moratorium_pct": fmt_pct(core.asli_rate_apr_estimate_pct, decimals=4),
            "apr_without_moratorium_pct": (
                fmt_pct(core.asli_rate_apr_estimate_without_moratorium_pct, decimals=4)
                if core.asli_rate_apr_estimate_without_moratorium_pct is not None
                else ""
            ),
        }
        flags.append(
            Flag(
                code=FlagCode.MORATORIUM_CAPITALIZED,
                severity=Severity.RED,
                rupee_impact_rs=rupee_imp,
                apr_impact_pp=apr_imp,
                params=params,
            )
        )

    # 10. PENAL_CHARGE_COMPARISON_REVIEW
    p = offer.penalties
    has_penalty_terms = any(
        v is not None and v > _ZERO
        for v in (p.bounce_charge_rs, p.late_charge_rs, p.late_charge_pct_per_month)
    )
    if (
        has_penalty_terms
        and offer.borrower_type == BorrowerType.INDIVIDUAL
        and offer.loan_purpose == LoanPurpose.NON_BUSINESS
    ):
        flags.append(Flag(code=FlagCode.PENAL_CHARGE_COMPARISON_REVIEW, severity=Severity.INFO))

    # 11. PENAL_CHARGE_HIGH
    if p.late_charge_pct_per_month is not None and p.late_charge_pct_per_month >= LATE_CHARGE_HIGH_PCT:
        flags.append(
            Flag(
                code=FlagCode.PENAL_CHARGE_HIGH,
                severity=Severity.RED,
                params={"late_pct": fmt_pct(p.late_charge_pct_per_month)},
            )
        )

    # 12. PREPAYMENT_BASIS_REVIEW
    eff_date = effective_prepay_date(offer)
    if (
        offer.facility_type == "term_loan"
        and eff_date >= _PREPAY_EFFECTIVE_DATE
        and offer.lender_category in COVERED_LENDER_CATEGORIES
        and core.prepay_regime in (PrepayRegime.POLICY_FIXED, PrepayRegime.POLICY_FLOATING_NOT_LISTED)
        and p.prepayment_charge_pct is not None
        and p.prepayment_charge_pct > _ZERO_RS
        and p.prepayment_charge_basis != PrepaymentChargeBasis.AMOUNT_PREPAID
    ):
        flags.append(
            Flag(
                code=FlagCode.PREPAYMENT_BASIS_REVIEW,
                severity=Severity.INFO,
                params={
                    "effective_date": eff_date.isoformat(),
                    "lender_category": offer.lender_category.value,
                    "declared_basis": p.prepayment_charge_basis.value,
                    "expected_basis": PrepaymentChargeBasis.AMOUNT_PREPAID.value,
                },
            )
        )

    has_pos_prepay_pct = p.prepayment_charge_pct is not None and p.prepayment_charge_pct > _ZERO_RS
    has_pos_prepay_amt = p.prepayment_charge_amount_rs is not None and p.prepayment_charge_amount_rs > _ZERO_RS
    has_pos_prepay = has_pos_prepay_pct or has_pos_prepay_amt

    # 13. PREPAYMENT_CHARGE_NOT_PERMITTED
    if core.prepay_regime in NOT_PERMITTED_REGIMES and has_pos_prepay:
        np_params: dict[str, str] = {}
        if has_pos_prepay_pct and p.prepayment_charge_pct is not None:
            np_params["penalty_pct"] = fmt_pct(p.prepayment_charge_pct)
        if has_pos_prepay_amt and p.prepayment_charge_amount_rs is not None:
            np_params["penalty_amount_rs"] = fmt_inr(p.prepayment_charge_amount_rs)
        flags.append(
            Flag(
                code=FlagCode.PREPAYMENT_CHARGE_NOT_PERMITTED,
                severity=Severity.AMBER,
                params=np_params,
            )
        )

    # 14. PREPAYMENT_CHARGE_STATED
    if has_pos_prepay:
        st_params: dict[str, str] = {}
        if has_pos_prepay_pct and p.prepayment_charge_pct is not None:
            st_params["penalty_pct"] = fmt_pct(p.prepayment_charge_pct)
        if has_pos_prepay_amt and p.prepayment_charge_amount_rs is not None:
            st_params["penalty_amount_rs"] = fmt_inr(p.prepayment_charge_amount_rs)
        if core.prepay_breakeven_month is not None:
            st_params["latest_eligible_month_with_nonnegative_net_saving"] = str(core.prepay_breakeven_month)
        flags.append(
            Flag(
                code=FlagCode.PREPAYMENT_CHARGE_STATED,
                severity=Severity.AMBER,
                rupee_impact_rs=core.prepay_penalty_at_stress,
                params=st_params,
            )
        )

    # 15. PREPAYMENT_TERM_NOT_STATED
    if p.prepayment_charge_pct is None and p.prepayment_charge_amount_rs is None:
        flags.append(Flag(code=FlagCode.PREPAYMENT_TERM_NOT_STATED, severity=Severity.INFO))

    # 16. PREPAY_REGIME_REVIEW
    if core.prepay_regime in REVIEW_REGIMES:
        flags.append(
            Flag(
                code=FlagCode.PREPAY_REGIME_REVIEW,
                severity=Severity.INFO,
                params={"regime": core.prepay_regime.value},
            )
        )

    # 17. PROCESSING_FEE (pre-tax aggregate share)
    proc_charges = [c for c in offer.charges if c.kind == ChargeKind.PROCESSING_FEE]
    if proc_charges:
        proc_total = q2(sum((amount(c, principal) for c in proc_charges), _ZERO_RS))
        with localcontext() as ctx:
            ctx.prec = DECIMAL_CONTEXT_PRECISION
            proc_share = proc_total * _HUNDRED / principal
        if proc_share > _ZERO:
            if proc_share <= PROCESSING_INFO_MAX_PCT:
                sev = Severity.INFO
            elif proc_share <= PROCESSING_AMBER_MAX_PCT:
                sev = Severity.AMBER
            else:
                sev = Severity.RED
            impact = core.charge_group_impacts.get(FlagCode.PROCESSING_FEE.value)
            rupee_imp = impact[0] if impact is not None else None
            apr_imp = impact[1] if impact is not None else None
            pf_params = {
                "count": str(len(proc_charges)),
                "share_pct": fmt_pct(proc_share),
            }
            if impact is not None and apr_imp is None:
                pf_params["impact_status"] = "out_of_supported_range"
            flags.append(
                Flag(
                    code=FlagCode.PROCESSING_FEE,
                    severity=sev,
                    rupee_impact_rs=rupee_imp,
                    apr_impact_pp=apr_imp,
                    params=pf_params,
                )
            )

    # 18. REDUCING_BALANCE_CLEAN (placeholder checked after evaluating 19..24)
    emit_clean_candidate = (
        offer.rate.basis == Basis.REDUCING
        and len(offer.charges) == 0
        and offer.moratorium.months == 0
        and offer.rate.rate_type == RateType.FIXED
        and p.prepayment_charge_pct == _ZERO_RS
        and p.prepayment_charge_amount_rs is None
    )

    # 19. SCENARIO_PENALTY_HIGH
    if (
        core.scenario_status == "computed"
        and core.scenario_apr_pct is not None
        and core.scenario_cost is not None
        and core.scenario_monthly_irr is not None
        and (core.scenario_apr_pct - core.asli_rate_apr_estimate_pct) >= SCENARIO_PENALTY_GAP_PP
    ):
        with localcontext() as ctx:
            ctx.prec = DECIMAL_CONTEXT_PRECISION
            sc_apr_imp = q4(_TWELVE_HUNDRED * (core.scenario_monthly_irr - core.monthly_irr))
        flags.append(
            Flag(
                code=FlagCode.SCENARIO_PENALTY_HIGH,
                severity=Severity.SCENARIO,
                rupee_impact_rs=q2(core.scenario_cost - core.cost_credit),
                apr_impact_pp=sc_apr_imp,
                params={"scenario_apr_pct": fmt_pct(core.scenario_apr_pct)},
            )
        )

    # 20. STATED_APR_DIFFERS
    if offer.stated is not None and offer.stated.apr_pct is not None:
        gap = abs(core.asli_rate_apr_estimate_pct - offer.stated.apr_pct)
        if gap >= STATED_APR_DIFFERS_TOLERANCE_PP:
            flags.append(
                Flag(
                    code=FlagCode.STATED_APR_DIFFERS,
                    severity=Severity.INFO,
                    apr_impact_pp=q4(gap),
                    params={
                        "stated_pct": fmt_pct(offer.stated.apr_pct),
                        "estimate_pct": fmt_pct(core.asli_rate_apr_estimate_pct),
                        "absolute_gap_pp": fmt_pct(q4(gap)),
                    },
                )
            )

    # 21. TAX_NOT_DISCLOSED
    unstated_tax_count = sum(1 for c in offer.charges if c.tax.status == TaxStatus.NOT_STATED)
    if unstated_tax_count > 0:
        flags.append(
            Flag(
                code=FlagCode.TAX_NOT_DISCLOSED,
                severity=Severity.AMBER,
                params={"count": str(unstated_tax_count)},
            )
        )

    # 22. UNCLASSIFIED_CHARGE
    unclass_count = sum(
        1
        for c in offer.charges
        if c.kind == ChargeKind.OTHER_CHARGE and not _is_recognised_other_label(c.label_text)
    )
    if unclass_count > 0:
        flags.append(
            Flag(
                code=FlagCode.UNCLASSIFIED_CHARGE,
                severity=Severity.INFO,
                params={"count": str(unclass_count)},
            )
        )

    # 23. UPFRONT_DEDUCTION (tax-inclusive share)
    upfront = upfront_total(offer)
    if upfront > _ZERO_RS:
        with localcontext() as ctx:
            ctx.prec = DECIMAL_CONTEXT_PRECISION
            up_share = upfront * _HUNDRED / principal
        if up_share <= UPFRONT_INFO_MAX_PCT:
            up_sev = Severity.INFO
        elif up_share <= UPFRONT_AMBER_MAX_PCT:
            up_sev = Severity.AMBER
        else:
            up_sev = Severity.RED
        flags.append(
            Flag(
                code=FlagCode.UPFRONT_DEDUCTION,
                severity=up_sev,
                rupee_impact_rs=upfront,
                params={"share_pct": fmt_pct(up_share)},
            )
        )

    # 24. PREPAYMENT_FEE_FORMAT_REVIEW
    if has_pos_prepay_amt or (
        p.prepayment_charge_amount_rs is not None and p.prepayment_charge_pct is not None
    ):
        fmt_params: dict[str, str] = {"reason": "FIXED_OR_COMBINED_FEE_FORMAT"}
        if p.prepayment_charge_amount_rs is not None:
            fmt_params["penalty_amount_rs"] = fmt_inr(p.prepayment_charge_amount_rs)
        if p.prepayment_charge_pct is not None:
            fmt_params["penalty_pct"] = fmt_pct(p.prepayment_charge_pct)
        flags.append(
            Flag(
                code=FlagCode.PREPAYMENT_FEE_FORMAT_REVIEW,
                severity=Severity.INFO,
                params=fmt_params,
            )
        )

    # Insert REDUCING_BALANCE_CLEAN at position 18 if no contractual red/amber flag exists
    if emit_clean_candidate and not any(f.severity in (Severity.RED, Severity.AMBER) for f in flags):
        clean_flag = Flag(code=FlagCode.REDUCING_BALANCE_CLEAN, severity=Severity.INFO)
        # Keep exact §10.8 ordering: insert before SCENARIO_PENALTY_HIGH..PREPAYMENT_FEE_FORMAT_REVIEW
        order = list(FlagCode)
        clean_pos = order.index(FlagCode.REDUCING_BALANCE_CLEAN)
        insert_at = len(flags)
        for i, existing in enumerate(flags):
            if order.index(existing.code) > clean_pos:
                insert_at = i
                break
        flags.insert(insert_at, clean_flag)

    return flags
