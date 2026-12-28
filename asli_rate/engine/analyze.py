"""Main deterministic analysis pipeline (§10.4, §10.10)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext
from typing import Literal

from asli_rate.constants import (
    APR_CONVENTION,
    DECIMAL_CONTEXT_PRECISION,
    ENGINE_VERSION,
    FIRST_PERIOD_MAX_DAYS,
    FIRST_PERIOD_MIN_DAYS,
    MAX_CHARGE_SHARE,
    MAX_CHARGES,
    MORATORIUM_MAX_MONTHS,
)
from asli_rate.domain.enums import (
    Basis,
    ChargeKind,
    ChargeTiming,
    DisbursementMode,
    FlagCode,
    MoratoriumTreatment,
    ProductType,
    RepaymentFrequency,
    TaxStatus,
    UnsupportedCode,
)
from asli_rate.domain.schemas import Analysis, CurvePoint, Offer, ScheduleRow
from asli_rate.engine.apr import (
    clean_loan_rate_reference,
    effective_annual,
    monthly_irr,
)
from asli_rate.engine.charges import (
    amortised_principal,
    financed_total,
    gst_total,
    insurance_total,
    net_disbursal,
    pre_tax_charge_total,
    upfront_total,
    without_charges,
)
from asli_rate.engine.errors import IrrError, UnsupportedStructure
from asli_rate.engine.flags import CoreFigures, evaluate_flags
from asli_rate.engine.money import q2, q4
from asli_rate.engine.regulatory import prepay_regime
from asli_rate.engine.scenario import scenario_metrics, validate_scenario
from asli_rate.engine.schedules import (
    build_schedule_with_meta,
    equivalent_monthly_rate,
)
from asli_rate.engine.verdict import classify

_ZERO_RS = Decimal("0.00")
_TWELVE_HUNDRED = Decimal("1200")


def resolve_t0(offer: Offer) -> tuple[date, Literal["disbursement_date", "sanction_date_fallback"]]:
    """Return (t0_date, t0_date_source) per §7.2 (C-02)."""
    if offer.disbursement_date is not None:
        return offer.disbursement_date, "disbursement_date"
    return offer.sanction_date, "sanction_date_fallback"


def collect_support_issues(offer: Offer) -> list[tuple[UnsupportedCode, str, str]]:
    """Collect non-amount-dependent R9 support blockers in deterministic order (§10.4 step 1).

    Returns list of (UnsupportedCode, dotted_path, message).
    """
    issues: list[tuple[UnsupportedCode, str, str]] = []

    # Unresolved charges first: timing before amount, ascending index
    for idx, ch in enumerate(offer.charges):
        if ch.timing is None:
            issues.append(
                (
                    UnsupportedCode.UNSUPPORTED_CHARGE_TIMING,
                    f"charges.{idx}.timing",
                    f"Charge {idx} timing is not stated; specify upfront, financed, or recurring.",
                )
            )
        if ch.amount_rs is None and ch.amount_pct is None:
            issues.append(
                (
                    UnsupportedCode.UNSUPPORTED_CHARGE_AMOUNT,
                    f"charges.{idx}",
                    f"Charge {idx} has neither a rupee amount nor a percentage stated.",
                )
            )

    if len(offer.charges) > MAX_CHARGES:
        issues.append(
            (
                UnsupportedCode.UNSUPPORTED_TOO_MANY_CHARGES,
                "charges",
                f"Offer contains more than {MAX_CHARGES} charges.",
            )
        )

    for idx, ch in enumerate(offer.charges):
        if ch.timing == ChargeTiming.RECURRING:
            issues.append(
                (
                    UnsupportedCode.UNSUPPORTED_RECURRING_CHARGE,
                    f"charges.{idx}.timing",
                    f"Charge {idx} is recurring; recurring fees are not modelled in MVP.",
                )
            )

    if offer.facility_type != "term_loan":
        issues.append(
            (
                UnsupportedCode.UNSUPPORTED_NON_TERM_FACILITY,
                "facility_type",
                "Only confirmed term_loan facilities are supported in MVP.",
            )
        )

    if offer.disbursement_mode == DisbursementMode.STAGED:
        issues.append(
            (
                UnsupportedCode.UNSUPPORTED_STAGED_DISBURSAL,
                "disbursement_mode",
                "Multiple disbursement tranches are not supported in MVP.",
            )
        )
    elif offer.disbursement_mode == DisbursementMode.UNKNOWN:
        issues.append(
            (
                UnsupportedCode.UNSUPPORTED_UNKNOWN_DISBURSEMENT_MODE,
                "disbursement_mode",
                "Confirm whether the loan is disbursed in a single disbursement or staged tranches.",
            )
        )

    if offer.repayment_frequency == RepaymentFrequency.NON_MONTHLY:
        issues.append(
            (
                UnsupportedCode.UNSUPPORTED_NONMONTHLY_REPAYMENT,
                "repayment_frequency",
                "Only monthly repayments are supported in MVP.",
            )
        )
    elif offer.repayment_frequency == RepaymentFrequency.UNKNOWN:
        issues.append(
            (
                UnsupportedCode.UNSUPPORTED_UNKNOWN_REPAYMENT_FREQUENCY,
                "repayment_frequency",
                "Confirm whether repayments are monthly.",
            )
        )

    if offer.rate.basis == Basis.UNKNOWN:
        issues.append(
            (
                UnsupportedCode.UNSUPPORTED_UNKNOWN_RATE_BASIS,
                "rate.basis",
                "Rate basis (reducing, flat, or bullet) is not stated or confirmed.",
            )
        )

    if offer.rate.promo_or_step_clause:
        issues.append(
            (
                UnsupportedCode.UNSUPPORTED_PROMO_CLIFF,
                "rate.promo_or_step_clause",
                "Promotional, zero-rate, or step-up cliff periods are not supported in MVP.",
            )
        )

    if offer.moratorium.months > MORATORIUM_MAX_MONTHS:
        issues.append(
            (
                UnsupportedCode.UNSUPPORTED_MORATORIUM_LIMIT,
                "moratorium.months",
                f"Moratorium exceeds the supported maximum of {MORATORIUM_MAX_MONTHS} months.",
            )
        )

    if offer.moratorium.months > 0:
        if offer.rate.basis == Basis.FLAT:
            issues.append(
                (
                    UnsupportedCode.UNSUPPORTED_FLAT_WITH_MORATORIUM,
                    "moratorium.months",
                    "Flat-rate loans with a moratorium are not supported in MVP.",
                )
            )
        if offer.rate.basis == Basis.BULLET:
            issues.append(
                (
                    UnsupportedCode.UNSUPPORTED_BULLET_WITH_MORATORIUM,
                    "moratorium.months",
                    "Bullet loans with a moratorium are not supported in MVP.",
                )
            )
        if offer.moratorium.treatment == MoratoriumTreatment.WAIVED:
            issues.append(
                (
                    UnsupportedCode.UNSUPPORTED_WAIVED_MORATORIUM,
                    "moratorium.treatment",
                    "Waived-interest moratoriums are not supported in MVP.",
                )
            )
        elif offer.moratorium.treatment == MoratoriumTreatment.UNKNOWN:
            issues.append(
                (
                    UnsupportedCode.UNSUPPORTED_UNKNOWN_MORATORIUM_TREATMENT,
                    "moratorium.treatment",
                    "Confirm whether moratorium interest is paid, capitalised, or waived.",
                )
            )

    t0_date, _ = resolve_t0(offer)
    gap_days = (offer.first_emi_date - t0_date).days
    if gap_days < FIRST_PERIOD_MIN_DAYS or gap_days > FIRST_PERIOD_MAX_DAYS:
        issues.append(
            (
                UnsupportedCode.UNSUPPORTED_FIRST_PERIOD,
                "first_emi_date",
                (
                    f"First period is {gap_days} days, outside the AsliRate model-support domain "
                    f"of {FIRST_PERIOD_MIN_DAYS}–{FIRST_PERIOD_MAX_DAYS} days. This is a model limit "
                    f"for stub/long first periods, not a finding that the offer is invalid."
                ),
            )
        )

    return issues


def _sum_pays(rows: list[ScheduleRow]) -> Decimal:
    return q2(sum((r.pay_rs for r in rows if r.month >= 1), _ZERO_RS))


def _compute_group_impact(
    base_offer: Offer,
    drop_indices: list[int],
    base_cost: Decimal,
    base_r: Decimal,
    flat_i: Decimal | None,
) -> tuple[Decimal, Decimal | None]:
    reduced = without_charges(base_offer, drop_indices)
    red_net = net_disbursal(reduced)
    if red_net <= _ZERO_RS:
        return (_ZERO_RS, None)
    red_rows, _ = build_schedule_with_meta(reduced, "credit", flat_i=flat_i)
    red_pays = [r.pay_rs for r in red_rows if r.month >= 1]
    red_cost = q2(_sum_pays(red_rows) - red_net)
    rupee_delta = q2(base_cost - red_cost)
    try:
        red_r = monthly_irr(red_net, red_pays)
    except IrrError as exc:
        if exc.code in ("NO_BRACKET", "OUT_OF_SUPPORTED_RANGE"):
            return (rupee_delta, None)
        raise
    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        apr_delta = q4(_TWELVE_HUNDRED * (base_r - red_r))
    return (rupee_delta, apr_delta)


def _build_cost_curve(
    principal: Decimal,
    net: Decimal,
    adv_rows: list[ScheduleRow],
    struct_rows: list[ScheduleRow],
    credit_rows: list[ScheduleRow],
) -> list[CurvePoint]:
    cum_adv = -q2(principal)
    cum_str = -q2(principal)
    cum_crd = -q2(net)
    points = [
        CurvePoint(
            month=0,
            due_date=None,
            cum_advertised_rs=cum_adv,
            cum_structure_rs=cum_str,
            cum_credit_rs=cum_crd,
        )
    ]
    for ar, sr, cr in zip(adv_rows[1:], struct_rows[1:], credit_rows[1:], strict=True):
        cum_adv = q2(cum_adv + ar.pay_rs)
        cum_str = q2(cum_str + sr.pay_rs)
        cum_crd = q2(cum_crd + cr.pay_rs)
        points.append(
            CurvePoint(
                month=cr.month,
                due_date=cr.due_date,
                cum_advertised_rs=cum_adv,
                cum_structure_rs=cum_str,
                cum_credit_rs=cum_crd,
            )
        )
    return points


def analyze_offer(offer: Offer) -> Analysis:
    """Run the complete deterministic AsliRate analysis pipeline (§10.4)."""
    # Step 1: Scenario bounds validation & support gates
    validate_scenario(offer)
    support_issues = collect_support_issues(offer)
    if support_issues:
        first_code, first_path, first_msg = support_issues[0]
        raise UnsupportedStructure(first_code, path=first_path, message=first_msg)

    t0_date, t0_date_source = resolve_t0(offer)

    # Step 2: Charge & net-disbursal guards
    pre_tax_total = pre_tax_charge_total(offer)
    if pre_tax_total > MAX_CHARGE_SHARE * offer.principal_rs:
        raise UnsupportedStructure(
            UnsupportedCode.UNSUPPORTED_CHARGE_SHARE_LIMIT,
            path="charges",
            message="Total pre-tax charges exceed the supported share of principal.",
        )

    upfront = upfront_total(offer)
    financed = financed_total(offer)
    gst = gst_total(offer)
    ins = insurance_total(offer)
    net = net_disbursal(offer)
    amort_p = amortised_principal(offer)

    if net <= _ZERO_RS:
        raise UnsupportedStructure(
            UnsupportedCode.UNSUPPORTED_NONPOSITIVE_NET_DISBURSAL,
            path="charges",
            message="Upfront charges leave zero or negative net disbursal.",
        )

    # Flat-equivalent monthly rate shared by structure and credit paths
    flat_i: Decimal | None = None
    if offer.rate.basis == Basis.FLAT:
        flat_i = equivalent_monthly_rate(offer.rate.headline_pct, offer.tenure_months)

    # Step 3: Build credit, structure, advertised schedules
    credit_rows, cap_interest = build_schedule_with_meta(offer, "credit", flat_i=flat_i)
    struct_rows, _ = build_schedule_with_meta(offer, "structure", flat_i=flat_i)
    adv_rows, _ = build_schedule_with_meta(offer, "advertised")

    # Step 5: Costs (§7.6)
    total_repayable = _sum_pays(credit_rows)
    interest_rs = q2(total_repayable - amort_p)
    all_in_cost = q2(total_repayable - net)
    cost_advertised = q2(_sum_pays(adv_rows) - offer.principal_rs)
    cost_structure = q2(_sum_pays(struct_rows) - offer.principal_rs)
    structure_effect = q2(cost_structure - cost_advertised)
    addon_effect = q2(all_in_cost - cost_structure)
    extra_cost = q2(structure_effect + addon_effect)

    # Step 6: APR estimate & effective annual diagnostic
    credit_pays = [r.pay_rs for r in credit_rows if r.month >= 1]
    credit_root = monthly_irr(net, credit_pays)
    with localcontext() as ctx:
        ctx.prec = DECIMAL_CONTEXT_PRECISION
        apr_estimate_pct = q4(_TWELVE_HUNDRED * credit_root)
    eff_annual_pct = effective_annual(credit_root)
    clean_ref_pct = clean_loan_rate_reference(offer)

    # Capitalised moratorium counterfactual
    r_no_mora: Decimal | None = None
    apr_no_mora: Decimal | None = None
    cost_no_mora: Decimal | None = None
    if offer.moratorium.months > 0 and offer.moratorium.treatment == MoratoriumTreatment.CAPITALIZE:
        cf_rows, _ = build_schedule_with_meta(
            offer, "credit", flat_i=flat_i, moratorium_months_override=0
        )
        cf_pays = [r.pay_rs for r in cf_rows if r.month >= 1]
        r_no_mora = monthly_irr(net, cf_pays)
        with localcontext() as ctx:
            ctx.prec = DECIMAL_CONTEXT_PRECISION
            apr_no_mora = q4(_TWELVE_HUNDRED * r_no_mora)
        cost_no_mora = q2(_sum_pays(cf_rows) - net)

    # Charge-group counterfactual impacts (§10.8)
    group_impacts: dict[str, tuple[Decimal, Decimal | None]] = {}
    bundled_idx = [
        i
        for i, c in enumerate(offer.charges)
        if c.kind == ChargeKind.INSURANCE
        and c.timing == ChargeTiming.FINANCED
        and c.optional is not True
    ]
    if bundled_idx:
        group_impacts[FlagCode.BUNDLED_INSURANCE.value] = _compute_group_impact(
            offer, bundled_idx, all_in_cost, credit_root, flat_i
        )
    proc_idx = [i for i, c in enumerate(offer.charges) if c.kind == ChargeKind.PROCESSING_FEE]
    if proc_idx:
        group_impacts[FlagCode.PROCESSING_FEE.value] = _compute_group_impact(
            offer, proc_idx, all_in_cost, credit_root, flat_i
        )

    # Step 7: APR estimate note
    if any(c.tax.status == TaxStatus.NOT_STATED for c in offer.charges):
        apr_note: Literal[
            "nominal_monthly_irr_x12_estimate",
            "excludes_undisclosed_tax",
            "card_emi_kfs_applicability_not_established",
        ] = "excludes_undisclosed_tax"
    elif offer.product_type == ProductType.CARD_EMI:
        apr_note = "card_emi_kfs_applicability_not_established"
    else:
        apr_note = "nominal_monthly_irr_x12_estimate"

    # Step 8: Prepayment regime (core)
    regime = prepay_regime(offer)

    # Step 9: Optional P1 prepayment simulator (deferred in this build)
    if offer.stress.prepay_month is not None:
        if offer.rate.basis in (Basis.BULLET, Basis.FLAT):
            prepay_sim_status: Literal["not_requested", "computed", "needs_review", "deferred"] = (
                "needs_review"
            )
            prepay_sim_reason: str | None = UnsupportedCode.UNSUPPORTED_PREPAY_BULLET_OR_FLAT.value
        else:
            prepay_sim_status = "deferred"
            prepay_sim_reason = "P1_SIMULATOR_DEFERRED"
    else:
        prepay_sim_status = "not_requested"
        prepay_sim_reason = None

    # Step 10: Bounce / late scenario
    scen_result, scen_r = scenario_metrics(offer, credit_rows, net)

    # Step 11: CoreFigures
    core = CoreFigures(
        asli_rate_apr_estimate_pct=apr_estimate_pct,
        clean_loan_rate_reference_pct=clean_ref_pct,
        monthly_irr=credit_root,
        monthly_irr_without_moratorium=r_no_mora,
        scenario_monthly_irr=scen_r,
        asli_rate_apr_estimate_without_pct={},
        charge_group_impacts=group_impacts,
        cost_advertised=cost_advertised,
        cost_structure=cost_structure,
        cost_credit=all_in_cost,
        structure_effect=structure_effect,
        addon_effect=addon_effect,
        cost_credit_without_moratorium=cost_no_mora,
        asli_rate_apr_estimate_without_moratorium_pct=apr_no_mora,
        cost_credit_without_charge={},
        prepay_regime=regime,
        prepay_penalty_at_stress=None,
        prepay_breakeven_month=None,
        scenario_apr_pct=scen_result.apr_pct,
        scenario_cost=scen_result.cost_rs,
        scenario_status=scen_result.status,
        scenario_apr_reason=scen_result.apr_reason,
        scenario_missing_inputs=tuple(scen_result.missing_inputs),
        capitalised_interest=cap_interest,
    )

    # Step 12 & 13: Flags & verdict
    flags = evaluate_flags(offer, core)
    excess_pp = apr_estimate_pct - clean_ref_pct
    verdict = classify(flags, excess_pp)

    # Step 14: Cost curve
    cost_curve = _build_cost_curve(offer.principal_rs, net, adv_rows, struct_rows, credit_rows)

    return Analysis(
        offer_id=offer.offer_id,
        engine_version=ENGINE_VERSION,
        apr_convention=APR_CONVENTION,
        t0_date=t0_date,
        t0_date_source=t0_date_source,
        advertised_rate_pct=offer.rate.headline_pct,
        asli_rate_apr_estimate_pct=apr_estimate_pct,
        apr_estimate_note=apr_note,
        clean_loan_rate_reference_pct=clean_ref_pct,
        effective_annual_pct=eff_annual_pct,
        asli_rate_apr_estimate_without_moratorium_pct=apr_no_mora,
        principal_rs=offer.principal_rs,
        net_disbursal_rs=net,
        total_repayable_rs=total_repayable,
        interest_rs=interest_rs,
        upfront_charges_rs=upfront,
        financed_charges_rs=financed,
        gst_rs=gst,
        insurance_rs=ins,
        all_in_cost_rs=all_in_cost,
        cost_advertised_rs=cost_advertised,
        cost_structure_rs=cost_structure,
        structure_effect_rs=structure_effect,
        addon_effect_rs=addon_effect,
        extra_cost_vs_advertised_rs=extra_cost,
        scenario_cost_rs=scen_result.cost_rs,
        scenario_apr_pct=scen_result.apr_pct,
        scenario_status=scen_result.status,
        scenario_apr_reason=scen_result.apr_reason,
        scenario_missing_inputs=scen_result.missing_inputs,
        prepay_regime=regime,
        prepay_simulator_status=prepay_sim_status,
        prepay_simulator_reason=prepay_sim_reason,
        prepay_breakeven_month=None,
        prepay_net_saving_rs=None,
        verdict=verdict,
        flags=flags,
        schedule=credit_rows,
        cost_curve=cost_curve,
    )
