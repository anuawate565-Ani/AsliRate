"""Deterministic offline plain-language explanation service (F04).

Produces structured, zero-AI explanations tied strictly to the deterministic
engine Analysis and Offer objects. Zero float arithmetic; zero hallucination risk.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from asli_rate.config import APR_CONVENTION
from asli_rate.domain.enums import Basis, ChargeTiming, PrepayRegime, TaxStatus
from asli_rate.domain.schemas import Analysis, AnalyzeResponse, Offer
from asli_rate.engine.charges import amount as charge_amount_pre_tax
from asli_rate.engine.money import fmt_inr, fmt_pct, q2
from asli_rate.narrate.templates import render_flag_explanation


@dataclass(frozen=True)
class BreakdownComponent:
    label: str
    amount_rs: str
    share_note: str
    source_section: str
    detail: str


@dataclass(frozen=True)
class OfflineExplanation:
    headline: str
    rate_basis_summary: str
    disbursal_summary: str
    repayment_summary: str
    apr_convention_note: str
    components: tuple[BreakdownComponent, ...]
    unsupported_reason: str | None
    narrative_paragraphs: tuple[str, ...]
    is_supported: bool
    source_label: str = "Deterministic offline breakdown (no AI used)"


def _pp(val: Decimal) -> str:
    return f"{q2(val):.2f} percentage points"


def explain_response(response: AnalyzeResponse) -> OfflineExplanation:
    """Build a reliable, offline explanation for either ok or needs_review results (F04)."""
    if response.status != "ok" or response.analysis is None:
        issues = response.reconciliation.issues
        reasons = [f"{i.code.value}: {i.message}" for i in issues] or [
            "Required inputs are missing, contradictory, or outside the supported model domain."
        ]
        reason_code = response.reason_code.value if response.reason_code else "NEEDS_REVIEW"
        return OfflineExplanation(
            headline=f"No APR estimate produced ({reason_code})",
            rate_basis_summary=(
                "AsliRate blocks calculation when terms are incomplete, inconsistent with printed "
                "figures, or outside the supported fixed/bullet/reducing/flat model."
            ),
            disbursal_summary="Net disbursal is not finalized until blocking issues are resolved.",
            repayment_summary="Repayment totals are withheld to avoid presenting unverified figures.",
            apr_convention_note=(
                f"Calculation method when eligible: {APR_CONVENTION} (nominal 12 × monthly IRR of "
                "modelled cash flows). This is distinct from effective annual rate (1 + r)^12 - 1."
            ),
            components=(),
            unsupported_reason="; ".join(reasons),
            narrative_paragraphs=(
                "Why you are seeing this: " + " | ".join(reasons),
                "What to do next: Review the highlighted items in the validation summary or ask the "
                "lender for a written Key Facts Statement (KFS) computation sheet confirming the exact terms.",
            ),
            is_supported=False,
        )

    a: Analysis = response.analysis
    offer: Offer | None = response.reconciliation.offer
    basis = offer.rate.basis if offer else Basis.UNKNOWN
    tenure = offer.tenure_months if offer else (len([r for r in a.schedule if r.month > 0]) or 1)
    has_upfront = a.upfront_charges_rs > Decimal("0")
    has_financed = a.financed_charges_rs > Decimal("0")
    has_fees = has_upfront or has_financed

    gap_pp = a.asli_rate_apr_estimate_pct - a.advertised_rate_pct
    headline = (
        f"Stated {fmt_pct(a.advertised_rate_pct)} ({basis.value.replace('_', ' ')}) "
        f"translates to {fmt_pct(a.asli_rate_apr_estimate_pct)} AsliRate APR estimate "
        f"(+{_pp(gap_pp)} vs stated)."
        if gap_pp > Decimal("0.005")
        else f"Stated {fmt_pct(a.advertised_rate_pct)} ({basis.value.replace('_', ' ')}) "
        f"matches {fmt_pct(a.asli_rate_apr_estimate_pct)} AsliRate APR estimate."
    )

    if basis == Basis.FLAT:
        eq_red = None
        for fl in a.flags:
            if fl.code.value == "FLAT_RATE_QUOTE" and fl.params.get("equivalent_reducing_pct"):
                eq_red = fl.params["equivalent_reducing_pct"]
                break
        if eq_red:
            rate_basis_summary = (
                f"This loan quotes a {fmt_pct(a.advertised_rate_pct)} flat rate, which charges interest "
                "on the full initial principal throughout the tenure even as you repay principal each month. "
                f"Before fees, that flat structure is equivalent to {eq_red} nominal p.a. on a reducing-balance basis "
                f"(structure effect: {fmt_inr(a.structure_effect_rs)})."
            )
        else:
            rate_basis_summary = (
                f"This loan quotes a {fmt_pct(a.advertised_rate_pct)} flat rate, which charges interest "
                "on the full initial principal throughout the tenure even as you repay principal each month. "
                f"Compared with a reducing-balance loan at the same nominal rate, the flat structure adds "
                f"{fmt_inr(a.structure_effect_rs)} in interest before fees."
            )
    elif basis == Basis.BULLET:
        rate_basis_summary = (
            f"This loan uses a bullet repayment structure at {fmt_pct(a.advertised_rate_pct)} p.a.: "
            "interest is paid monthly and the entire principal is due at maturity."
        )
    else:
        rate_basis_summary = (
            f"This loan uses a reducing-balance rate of {fmt_pct(a.advertised_rate_pct)} p.a., "
            "where interest each month is computed on the remaining unpaid principal."
        )

    if has_upfront:
        disbursal_summary = (
            f"Sanctioned principal is {fmt_inr(a.principal_rs)}, minus {fmt_inr(a.upfront_charges_rs)} "
            f"in upfront deductions (including disclosed tax of {fmt_inr(a.gst_rs)} where applicable), "
            f"so net disbursal received in hand is {fmt_inr(a.net_disbursal_rs)}."
        )
    else:
        disbursal_summary = (
            f"No upfront charges are deducted from disbursal. Net amount received equals "
            f"sanctioned principal: {fmt_inr(a.net_disbursal_rs)}."
        )

    repayment_summary = (
        f"Across {tenure} monthly period(s), total scheduled cash repaid is {fmt_inr(a.total_repayable_rs)}. "
        f"Total all-in borrowing cost is {fmt_inr(a.all_in_cost_rs)} = interest ({fmt_inr(a.interest_rs)}) "
        f"+ upfront charges ({fmt_inr(a.upfront_charges_rs)}) + financed charges ({fmt_inr(a.financed_charges_rs)}). "
        "Each rupee is counted exactly once."
    )

    apr_convention_note = (
        f"Nominal APR estimate ({APR_CONVENTION}): {fmt_pct(a.asli_rate_apr_estimate_pct)} = 12 × monthly IRR "
        "of the modelled cash-flow series. "
        f"Separate effective annual rate (1 + r)^12 - 1: {fmt_pct(a.effective_annual_pct)}. "
        "Do not compare nominal 12 × monthly IRR directly with an effective annual yield without noting the basis."
    )

    components: list[BreakdownComponent] = [
        BreakdownComponent(
            label="Base interest on reducing balance (advertised baseline)",
            amount_rs=fmt_inr(a.cost_advertised_rs),
            share_note="Baseline before flat/structure or add-on charges",
            source_section="Cost breakdown",
            detail=f"What the principal would cost over {tenure} months at {fmt_pct(a.advertised_rate_pct)} reducing.",
        ),
        BreakdownComponent(
            label="Rate / repayment structure effect",
            amount_rs=fmt_inr(a.structure_effect_rs),
            share_note="Difference from structure vs clean reducing baseline",
            source_section="Schedule",
            detail=(
                "Captures flat-rate quoting, bullet maturity, or moratorium compounding compared with "
                "a plain reducing-balance loan."
            ),
        ),
        BreakdownComponent(
            label="Add-on charges effect (fees, financed items, GST)",
            amount_rs=fmt_inr(a.addon_effect_rs),
            share_note="Extra rupee cost caused by fees and financed charges",
            source_section="Cost breakdown",
            detail=(
                f"Upfront deductions: {fmt_inr(a.upfront_charges_rs)}; "
                f"financed charges added to principal: {fmt_inr(a.financed_charges_rs)}; "
                f"disclosed GST included above: {fmt_inr(a.gst_rs)}; "
                f"insurance included above: {fmt_inr(a.insurance_rs)}."
            ),
        ),
        BreakdownComponent(
            label="Total all-in borrowing cost (no double counting)",
            amount_rs=fmt_inr(a.all_in_cost_rs),
            share_note=f"Extra vs advertised baseline: {fmt_inr(a.extra_cost_vs_advertised_rs)}",
            source_section="Schedule",
            detail=(
                f"Interest {fmt_inr(a.interest_rs)} + Upfront {fmt_inr(a.upfront_charges_rs)} "
                f"+ Financed {fmt_inr(a.financed_charges_rs)}."
            ),
        ),
    ]

    paragraphs: list[str] = [rate_basis_summary, disbursal_summary, repayment_summary]

    if not has_fees:
        paragraphs.append(
            "Fee-free offer: No upfront or financed charges are disclosed, so all-in cost consists "
            "solely of scheduled interest."
        )
    elif offer is not None and offer.charges:
        fee_bits: list[str] = []
        for ch in offer.charges:
            pre = charge_amount_pre_tax(ch, offer.principal_rs)
            timing_label = ch.timing.value if ch.timing else "unknown timing"
            tax_note = (
                f"plus {fmt_pct(ch.tax.rate_pct)} GST"
                if ch.tax.status == TaxStatus.RATE_STATED and ch.tax.rate_pct is not None
                else (
                    "no tax applicable"
                    if ch.tax.status == TaxStatus.NOT_APPLICABLE
                    else (
                        "tax included in amount"
                        if ch.tax.status == TaxStatus.INCLUDED_IN_AMOUNT
                        else "tax not disclosed (excluded from estimate)"
                    )
                )
            )
            fee_bits.append(f"{ch.kind.value.replace('_', ' ')} ({timing_label}): {fmt_inr(pre)} ({tax_note})")
        paragraphs.append("Itemized charges (without double counting): " + "; ".join(fee_bits) + ".")

    paragraphs.append(f"Prepayment regime classification (informational): {a.prepay_regime.value}.")

    if a.flags:
        top_flags = [render_flag_explanation(f) for f in a.flags[:3]]
        paragraphs.append("Key rule-based observations: " + " ".join(top_flags))

    return OfflineExplanation(
        headline=headline,
        rate_basis_summary=rate_basis_summary,
        disbursal_summary=disbursal_summary,
        repayment_summary=repayment_summary,
        apr_convention_note=apr_convention_note,
        components=tuple(components),
        unsupported_reason=None,
        narrative_paragraphs=tuple(paragraphs),
        is_supported=True,
    )


def build_cost_attribution_rows(analysis: Analysis) -> list[dict[str, Any]]:
    """Return structured rows linking cost attribution components to engine totals."""
    return [
        {
            "Component": "Advertised reducing baseline",
            "Amount (₹)": fmt_inr(analysis.cost_advertised_rs),
            "Amount value": str(analysis.cost_advertised_rs),
            "Section": "Cost breakdown",
        },
        {
            "Component": "Structure effect (flat / bullet / moratorium)",
            "Amount (₹)": fmt_inr(analysis.structure_effect_rs),
            "Amount value": str(analysis.structure_effect_rs),
            "Section": "Schedule",
        },
        {
            "Component": "Add-on effect (fees, financed items, disclosed GST)",
            "Amount (₹)": fmt_inr(analysis.addon_effect_rs),
            "Amount value": str(analysis.addon_effect_rs),
            "Section": "Cost breakdown",
        },
        {
            "Component": "Total extra cost vs advertised",
            "Amount (₹)": fmt_inr(analysis.extra_cost_vs_advertised_rs),
            "Amount value": str(analysis.extra_cost_vs_advertised_rs),
            "Section": "Summary",
        },
        {
            "Component": "All-in borrowing cost (interest + fees + disclosed tax)",
            "Amount (₹)": fmt_inr(analysis.all_in_cost_rs),
            "Amount value": str(analysis.all_in_cost_rs),
            "Section": "Summary",
        },
    ]
