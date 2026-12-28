"""Pure presentation helpers for AsliRate UI (zero Streamlit imports, zero floats)."""

from __future__ import annotations

import html
import json
from decimal import Decimal
from typing import Any

from asli_rate.config import (
    APR_CONVENTION,
    ENGINE_VERSION,
    MAX_PDF_PAGES,
    MAX_TEXT_CHARS,
    MAX_UPLOAD_BYTES,
)
from asli_rate.domain.enums import (
    CompareCode,
    ComparisonOutcome,
    EvidenceStatus,
    LenderCategory,
    PrepayRegime,
    ProductType,
    RateType,
    Severity,
    TaxStatus,
    Verdict,
)
from asli_rate.domain.schemas import Analysis, Comparison, Offer
from asli_rate.engine.charges import amount as charge_amount_pre_tax
from asli_rate.engine.money import fmt_inr, fmt_pct, q2
from asli_rate.engine.regulatory import effective_prepay_date

# Public demo-only simulated sign-in credentials (F06 — provides zero real security)
DEMO_EMAIL = "demo@aslirate.test"
DEMO_PASSWORD = "AsliRateDemo@2026"

TAGLINE = "Understand · Compare · Decide"
SYNTHETIC_BANNER = "Synthetic demonstration document. Not a real lender's offer."
SYNTHETIC_COMPARE_LABEL = "These two synthetic offers are compared with the same rules as real offers."
CARD_EMI_LABEL = "AsliRate APR estimate. KFS applicability not established for card EMI."
P1_DEFERRED_TEXT = "Prepayment simulation not included in this build."
CHECKLIST_DISCLAIMER = "Not a complete KFS compliance review."

MAX_UPLOAD_MB_LABEL = f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB"
MAX_PDF_PAGES_LABEL = str(MAX_PDF_PAGES)
MAX_TEXT_CHARS_LABEL = f"{MAX_TEXT_CHARS:,}"

VERDICT_META: dict[Verdict, dict[str, str]] = {
    Verdict.GREEN: {
        "icon": "●",
        "label": "GREEN — Low visible extra cost",
        "short": "Low extra cost",
        "reason": "No high-severity cost or structure flags triggered on the disclosed terms.",
        "tone": "green",
    },
    Verdict.AMBER: {
        "icon": "▲",
        "label": "AMBER — Needs careful review",
        "short": "Needs review",
        "reason": "One or more amber flags or a moderate gap over the clean reference rate need checking.",
        "tone": "amber",
    },
    Verdict.RED: {
        "icon": "■",
        "label": "RED — High extra cost / review",
        "short": "Needs review",
        "reason": "High-severity flags or a large gap over the clean reference rate were found in the disclosed terms.",
        "tone": "red",
    },
}

VERDICT_NOTE = (
    "Educational heuristic based on disclosed terms and deterministic threshold checks — "
    "not financial advice, lender scoring, or a regulatory ruling."
)

SEVERITY_META: dict[Severity, dict[str, str]] = {
    Severity.RED: {"icon": "■", "label": "High", "tone": "red"},
    Severity.AMBER: {"icon": "▲", "label": "Caution", "tone": "amber"},
    Severity.INFO: {"icon": "ℹ", "label": "Info", "tone": "info"},
    Severity.SCENARIO: {"icon": "◆", "label": "Scenario only", "tone": "scenario"},
}

EVIDENCE_STATUS_META: dict[str, dict[str, str]] = {
    EvidenceStatus.VERIFIED.value: {"icon": "✓", "label": "Supported", "tone": "green"},
    EvidenceStatus.USER_CORRECTED.value: {"icon": "✎", "label": "Entered by you", "tone": "info"},
    EvidenceStatus.UNVERIFIED.value: {"icon": "?", "label": "Needs review", "tone": "amber"},
    EvidenceStatus.NUMERIC_MISMATCH.value: {"icon": "!", "label": "Conflicting", "tone": "red"},
    EvidenceStatus.NOT_IN_SOURCE.value: {"icon": "✕", "label": "Not in source", "tone": "red"},
    EvidenceStatus.MISSING.value: {"icon": "—", "label": "Missing", "tone": "muted"},
}

COMPARE_REASON_LABELS: dict[CompareCode, str] = {
    CompareCode.NOT_COMPARABLE_PRINCIPAL: "Principals differ by more than the comparison tolerance (₹1,000).",
    CompareCode.NOT_COMPARABLE_TENURE: "Loan tenures do not match.",
    CompareCode.NOT_COMPARABLE_RATE_TYPE: "Both offers must be fixed-rate to compare reliably.",
    CompareCode.NOT_COMPARABLE_STRUCTURE: "Bullet loans cannot be compared directly with amortising loans.",
    CompareCode.NOT_COMPARABLE_MORATORIUM: "Offers with a moratorium are excluded from direct side-by-side comparison.",
    CompareCode.NOTE_BASIS_DIFFERS_AMORTISING: "Note: one offer quotes a flat rate and the other quotes reducing balance.",
    CompareCode.NOTE_PRINCIPAL_DIFFERS_COST_SKIPPED: "Note: principals differ slightly, so total rupee cost ranking and saving are skipped.",
    CompareCode.NOTE_PRODUCT_DIFFERS: "Note: product types differ between the two offers.",
    CompareCode.NOTE_CHARGES_DIFFER: "Note: the two offers have a different number of disclosed charges.",
}

SAMPLE_DESCRIPTIONS: dict[str, dict[str, str]] = {
    "01_bank_pl_reducing_fee": {
        "title": "Clean Bank Personal Loan",
        "category": "Baseline · Reducing",
        "summary": "Commercial bank personal loan quoted on reducing balance with a transparent upfront fee.",
        "learning": "Shows how a modest upfront fee slightly raises nominal APR over the stated reducing rate.",
    },
    "02_nbfc_flat_insured": {
        "title": "NBFC Flat Rate + Insurance",
        "category": "Flat rate · Review",
        "summary": "Quoted at a flat annual rate with upfront processing fee (GST) and financed insurance.",
        "learning": "Reveals why flat rates translate to a much higher true reducing-balance APR estimate.",
    },
    "03_gold_bullet_auction": {
        "title": "Gold Loan Bullet Repayment",
        "category": "Bullet · Caution",
        "summary": "Monthly interest-only schedule with full principal due at maturity and default auction clause.",
        "learning": "Illustrates bullet maturity risk and why collateral auction notices matter.",
    },
    "04_bnpl_zero_cliff": {
        "title": "BNPL Step-Up Promo Cliff",
        "category": "Unsupported · Guardrail",
        "summary": "Zero-rate promotional period followed by a step-up interest cliff.",
        "learning": "Demonstrates honest rejection when a loan structure is outside the supported MVP model.",
    },
    "05_card_emi_fee": {
        "title": "Credit Card EMI + Fee",
        "category": "Card EMI · Review",
        "summary": "Card EMI conversion with processing fee and unestablished KFS applicability note.",
        "learning": "Shows how Card EMI applicability warnings are separated from numerical APR estimates.",
    },
    "06_home_loan_baseline": {
        "title": "Home Loan Floating Baseline",
        "category": "Home loan · Baseline",
        "summary": "Long-tenure reducing-balance home loan reference with floating rate disclosures.",
        "learning": "Shows snapshot APR limitations on floating-rate loans and 2026 prepayment regime hints.",
    },
    "07_prepay_penalty": {
        "title": "Prepayment Penalty Scenario",
        "category": "Prepayment · Caution",
        "summary": "Term loan carrying a disclosed prepayment charge and scenario parameters.",
        "learning": "Highlights prepayment regime rules and why deferred simulation is labelled explicitly.",
    },
    "08_credit_shield_insurance": {
        "title": "Bundled Credit-Shield Insurance",
        "category": "Insurance · Review",
        "summary": "Financed credit-shield insurance added to principal without clear optionality disclosure.",
        "learning": "Demonstrates compounding cost impact of financed add-on insurance premiums.",
    },
    "09_bounce_late_penalty": {
        "title": "Bounce & Late Penalty Stress",
        "category": "Stress test · Penalties",
        "summary": "Reducing loan paired with bounce and late-payment charges under optional stress events.",
        "learning": "Separates contractual APR from non-contractual user-entered bounce/late stress impact.",
    },
    "10_moratorium_capitalized": {
        "title": "Capitalized Moratorium Loan",
        "category": "Moratorium · Review",
        "summary": "Loan with initial moratorium period where unpaid interest is capitalized into principal.",
        "learning": "Compares APR estimate with and without moratorium capitalization.",
    },
    "11_net_disbursal_mismatch": {
        "title": "Net Disbursal Mismatch",
        "category": "Needs review · Conflict",
        "summary": "Planted contradiction where printed net disbursal omits disclosed GST on processing fee.",
        "learning": "Shows how AsliRate refuses to calculate over contradictory printed disclosures.",
    },
    "12a_lender_reducing_fee": {
        "title": "Comparison Offer A (Reducing)",
        "category": "Compare pair · 12A",
        "summary": "Higher headline reducing rate paired with transparent fee structure.",
        "learning": "Pairs with 12B to show headline rate alone can mislead when comparing offers.",
    },
    "12b_lender_flat_low_headline": {
        "title": "Comparison Offer B (Flat)",
        "category": "Compare pair · 12B",
        "summary": "Lower headline flat rate that actually costs significantly more over the same tenure.",
        "learning": "Pairs with 12A to expose headline-rate illusion side by side.",
    },
}

ISSUE_GUIDANCE: dict[str, str] = {
    "SCHEMA_INVALID": "Some required fields are missing or malformed. Enter the missing terms manually or re-submit a clearer document.",
    "EVIDENCE_MISSING": "A required term has no supporting quote from the source text. Confirm the value below before calculating.",
    "EVIDENCE_NOT_IN_SOURCE": "A quote could not be matched verbatim in the document text or cited page.",
    "EVIDENCE_VALUE_MISMATCH": "The extracted value does not match the number or date inside its quoted text.",
    "EVIDENCE_NOT_VERIFIED": "The quoted phrase does not unambiguously confirm the extracted category.",
    "NET_DISBURSAL_MISMATCH": "Printed net disbursal disagrees with principal minus upfront charges and disclosed tax. Printed figures are immutable; re-submit a corrected source document.",
    "GST_MISMATCH": "Printed GST total disagrees with the sum of disclosed taxes. Re-submit a corrected source document.",
    "EMI_TOTAL_MISMATCH": "Printed EMI disagrees with the modelled regular EMI at the stated precision. Re-submit a corrected source document.",
    "SIMPLE_INTEREST_MISMATCH": "Printed total interest disagrees with the simple-interest calculation for flat/bullet loans.",
    "TOTAL_REPAYABLE_MISMATCH": "Printed total repayable or total interest disagrees with the modelled repayment schedule.",
    "AMBIGUOUS_RATE": "More than one conflicting interest rate appears in the text. Confirm the intended rate.",
    "UNSUPPORTED_STRUCTURE": "This loan structure is outside AsliRate's supported MVP model domain. No APR estimate is produced.",
    "UNSUPPORTED_PROMO_CLIFF": "Promotional, zero-rate, or step-up cliff periods cannot be modelled in MVP.",
    "UNSUPPORTED_FIRST_PERIOD": "First-period day count is outside the AsliRate model-support domain (25–40 days). This is a model limit, not a finding that the offer is invalid.",
    "UNSUPPORTED_CHARGE_AMOUNT": "A disclosed charge has no rupee amount or percentage stated.",
    "UNSUPPORTED_CHARGE_TIMING": "A disclosed charge does not state whether it is upfront, financed, or recurring.",
    "UNSUPPORTED_RECURRING_CHARGE": "Recurring charges are not modelled in MVP.",
    "UNSUPPORTED_STAGED_DISBURSAL": "Staged multi-tranche disbursements are not modelled in MVP.",
    "UNSUPPORTED_NONMONTHLY_REPAYMENT": "Only monthly repayments are supported in MVP.",
    "UNSUPPORTED_NON_TERM_FACILITY": "Only confirmed term loans are supported in MVP (cash credit / overdraft excluded).",
    "UNSUPPORTED_NONPOSITIVE_NET_DISBURSAL": "Upfront deductions reduce net disbursal to zero or below.",
    "UNSUPPORTED_APR_RANGE": "The computed APR lies outside the supported 0%–1,000% estimate range.",
    "UNSUPPORTED_NEGATIVE_IRR": "Cash flows do not produce a valid non-negative monthly IRR bracket.",
}

KFS_APPLICABILITY_MATRIX: list[dict[str, str]] = [
    {"category": "Commercial Banks (excl. SFB/PB/RRB/LAB)", "origin": "R-KFS (2024)", "direction": "R-RBC-CB para 348, Annex XIII (ID 13140; supv ID 13637)", "status": "HTML verified", "handling": "Scoped educational checklist; not a compliance audit."},
    {"category": "Small Finance Banks (SFB)", "origin": "R-KFS (2024)", "direction": "R-RBC-SFB para 348, Annex XIII (ID 13108; supv ID 13628)", "status": "HTML verified", "handling": "SFB-specific source; CB-only paragraphs not copied."},
    {"category": "NBFCs (Base / Middle / Upper Layer)", "origin": "R-KFS (2024)", "direction": "R-RBC-NBFC para 29 (ID 12942; supv ID 13586)", "status": "HTML verified; sub-category/P2P exceptions OPEN", "handling": "Scoped reminder; sub-category exceptions not automated."},
    {"category": "Regional Rural Banks (RRB)", "origin": "R-KFS (2024)", "direction": "R-RBC-RRB para 368 (ID 13039; supv ID 13598)", "status": "HTML verified", "handling": "RRB-specific direction; product overlays OPEN."},
    {"category": "Local Area Banks (LAB)", "origin": "R-KFS (2024)", "direction": "R-RBC-LAB para 170 (ID 13063; supv ID 13603 para 6)", "status": "HTML verified", "handling": "LAB-specific direction; product overlays OPEN."},
    {"category": "Primary Urban Co-op Banks (UCB Tiers 1–4)", "origin": "R-KFS (2024)", "direction": "R-RBC-UCB para 256 (ID 13013; supv ID 13610 para 13)", "status": "HTML verified; tier differences OPEN", "handling": "Scoped reminder; tier rules not automated."},
    {"category": "Rural Co-op Banks (StCB / CCB)", "origin": "R-KFS (2024)", "direction": "R-RBC-RCB para 309 (ID 12987; supv ID 13600 para 5)", "status": "HTML verified", "handling": "RCB-specific direction; product overlays OPEN."},
    {"category": "All India Financial Institutions (AIFI)", "origin": "Not established", "direction": "R-RBC-AIFI (ID 12968, no standalone KFS); contextual DL/Co-Lending only", "status": "OPEN / context-specific only (AUD-05)", "handling": "Review-only; no general standalone KFS mandate inferred."},
    {"category": "Card Issuers / Card EMI", "origin": "R-KFS para 10", "direction": "Credit-card receivables exempt; Card EMI product-specific", "status": "Review-only / unestablished", "handling": "Emits CARD_EMI_KFS_REVIEW; never claims compliance."},
    {"category": "Unknown / Unconfirmed", "origin": "n/a", "direction": "n/a", "status": "Review-only", "handling": "No KFS applicability inferred."},
]

OPEN_AUDIT_ITEMS: list[dict[str, str]] = [
    {"id": "C-02", "topic": "Actual disbursement date & timing", "status": "Partially applied / OPEN", "note": "Uses evidenced disbursement_date as t0 or falls back to sanction_date with warning. Exact-date vs equal-monthly-period procedure remains open pending Annex B PDF."},
    {"id": "C-05", "topic": "Manual / R6 EMI precision", "status": "Implemented / policy review OPEN", "note": "Explicit precision overrides raw literal fractional digits before Offer quantisation; R6 and R8 stay independent."},
    {"id": "C-06", "topic": "Annex B day-count methodology", "status": "OPEN", "note": "ACT/365 is diagnostic only; periodic equal-month IRR method is not replaced by assumption."},
    {"id": "C-07", "topic": "Annex A / GST net-of-tax disclosure", "status": "OPEN", "note": "No automatic 18% GST inference. Net-of-tax disclosure wording does not overload tax.status=not_applicable."},
    {"id": "F-02", "topic": "Fixed-rupee prepayment charge basis", "status": "OPEN", "note": "Routed to PREPAYMENT_FEE_FORMAT_REVIEW without deciding legal permissibility under para 6."},
    {"id": "AUD-05", "topic": "AIFI KFS applicability", "status": "OPEN / UNRESOLVED", "note": "No general standalone retail/MSME AIFI KFS mandate is proven."},
    {"id": "M-3", "topic": "RBI nominal vs effective APR wording", "status": "OPEN", "note": "RBI HTML uses 'Effective annualized interest rate' alongside a 12 × monthly IRR numerical example (17.07% vs 18.47%)."},
]


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def fmt_money(value: Decimal | None, *, show_paise: bool = True, signed: bool = False) -> str:
    if value is None:
        return "—"
    return fmt_inr(value, show_paise=show_paise, signed=signed)


def fmt_rate(value: Decimal | None, *, decimals: int = 2) -> str:
    if value is None:
        return "—"
    return fmt_pct(value, decimals=decimals)


def fmt_pp(value: Decimal | None, *, decimals: int = 4, signed: bool = False) -> str:
    if value is None:
        return "—"
    quant = Decimal("1").scaleb(-decimals)
    q = value.quantize(quant)
    prefix = "+" if signed and q > Decimal("0") else ""
    return f"{prefix}{q:f} pp"


def format_sample_label(stem: str, lender_name: str) -> str:
    return f"Synthetic sample — {lender_name} ({stem})"


def regular_emi_display(analysis: Analysis | None) -> tuple[str, str]:
    """Return (primary_value, subtitle) handling varying payments explicitly (no fake single EMI)."""
    if analysis is None or not analysis.schedule:
        return ("Unavailable", "No schedule")
    nonzero = [r.pay_rs for r in analysis.schedule if r.month > 0]
    if not nonzero:
        return ("Unavailable", "No payment rows")
    # Last instalment can differ by paise rounding — check body instalments
    body = nonzero[:-1] if len(nonzero) > 2 else nonzero
    distinct = set(body)
    if len(distinct) == 1:
        count = len(nonzero)
        return (fmt_inr(nonzero[0], show_paise=False), f"{count} months · Scheduled")
    return ("Varies", f"{len(nonzero)} months · Check schedule")


def cost_breakdown_components(offer: Offer, analysis: Analysis) -> dict[str, Decimal]:
    """Non-overlapping rupee components reconciling exactly to all_in_cost_rs."""
    upfront_ex_tax = Decimal("0.00")
    financed_ex_tax = Decimal("0.00")
    for ch in offer.charges:
        pre = charge_amount_pre_tax(ch, offer.principal_rs)
        if ch.timing is not None and ch.timing.value == "upfront_deducted":
            upfront_ex_tax = q2(upfront_ex_tax + pre)
        elif ch.timing is not None and ch.timing.value == "financed":
            financed_ex_tax = q2(financed_ex_tax + pre)
    total_check = q2(analysis.interest_rs + upfront_ex_tax + financed_ex_tax + analysis.gst_rs)
    return {
        "interest_rs": analysis.interest_rs,
        "upfront_ex_tax_rs": upfront_ex_tax,
        "financed_ex_tax_rs": financed_ex_tax,
        "gst_rs": analysis.gst_rs,
        "reconciled_total_rs": total_check,
        "all_in_cost_rs": analysis.all_in_cost_rs,
    }


def build_kfs_checklist(offer: Offer) -> list[dict[str, str]]:
    cat = offer.lender_category
    is_cb = cat == LenderCategory.COMMERCIAL_BANK
    is_card = offer.product_type == ProductType.CARD_EMI or cat == LenderCategory.CARD_ISSUER
    is_aifi = cat == LenderCategory.AIFI
    is_unknown = cat == LenderCategory.UNKNOWN
    is_covered_rbc = cat in {
        LenderCategory.COMMERCIAL_BANK,
        LenderCategory.SFB,
        LenderCategory.RRB,
        LenderCategory.LOCAL_AREA_BANK,
        LenderCategory.UCB_TIER1_2,
        LenderCategory.UCB_TIER3,
        LenderCategory.UCB_TIER4,
        LenderCategory.STATE_COOP_BANK,
        LenderCategory.CENTRAL_COOP_BANK,
        LenderCategory.NBFC_BASE,
        LenderCategory.NBFC_ML,
        LenderCategory.NBFC_UL,
    }
    has_third_party = any(c.is_third_party for c in offer.charges)
    is_float_or_dual = offer.rate.rate_type in (RateType.FLOATING, RateType.DUAL)
    has_not_stated_tax = any(c.tax.status == TaxStatus.NOT_STATED for c in offer.charges)

    def _scope() -> str:
        if is_card or is_aifi or is_unknown:
            return "unknown"
        return "applicable" if is_covered_rbc else "unknown"

    cb_or_unknown = "applicable" if is_cb else "unknown"
    reset_scope = (
        "not_applicable"
        if offer.rate.rate_type == RateType.FIXED
        else ("applicable" if (is_cb and is_float_or_dual) else "unknown")
    )

    items = [
        {"item": "Unique proposal number", "reference": "R-KFS para 5; R-RBC-CB para 348" if is_cb else "See entity direction (§6.2.1)", "applicability": cb_or_unknown, "note": "Check that the lender's KFS carries a unique proposal number."},
        {"item": "KFS validity period (3 working days for tenor ≥ 7 days; 1 day for < 7 days)", "reference": "R-KFS para 5; R-RBC-CB para 348" if is_cb else "See entity direction (§6.2.1)", "applicability": cb_or_unknown, "note": "Educational reminder; confirm quote validity with the lender."},
        {"item": "APR computation sheet", "reference": "R-KFS para 6", "applicability": _scope(), "note": "Ask for the lender's own computation sheet. AsliRate does not generate or certify it."},
        {"item": "Amortisation schedule", "reference": "R-KFS para 6", "applicability": _scope(), "note": "Compare the lender's instalment table against the AsliRate modelled schedule."},
        {"item": "Third-party charges & actual-basis receipts", "reference": "R-KFS para 7", "applicability": _scope(), "note": "Third-party charge(s) flagged in this offer — ask for actual-basis receipts." if has_third_party else "Confirm whether any fees are collected on behalf of third parties and request receipts."},
        {"item": "Summary box incorporated in final loan agreement", "reference": "R-KFS; R-RBC-CB para 348" if is_cb else "See entity direction (§6.2.1)", "applicability": cb_or_unknown, "note": "Cannot be verified from one pre-sanction offer document."},
        {"item": "Floating-rate reset communication & switching-charge disclosure", "reference": "R-RBC-CB paras 348–350", "applicability": reset_scope, "note": "Not applicable to fixed-rate loans." if offer.rate.rate_type == RateType.FIXED else "Check reset benchmark, notice method, and fixed-rate switchover charge."},
        {"item": "Undisclosed charges require explicit borrower consent", "reference": "R-KFS para 8", "applicability": _scope(), "note": "Tax status is unstated on one or more charges — absent items mean 'not in this document', not 'zero'." if has_not_stated_tax else "Items absent from the document are 'not in this document', not 'no charge'."},
        {"item": "Digital-lending / co-lending Part 2 disclosures", "reference": "Open — entity/product mapping required", "applicability": "unknown", "note": "Check whether digital-lending or co-lending disclosures apply to your offer."},
    ]
    if is_card:
        items.append({"item": "Card EMI KFS applicability", "reference": "R-KFS para 10", "applicability": "unknown", "note": "Credit-card receivables are exempt under R-KFS para 10; Card EMI status is review-only."})
    return items


def describe_prepay_regime(offer: Offer, analysis: Analysis) -> dict[str, str]:
    eff_date = effective_prepay_date(offer).isoformat()
    reg = analysis.prepay_regime
    descriptions: dict[PrepayRegime, tuple[str, str, str]] = {
        PrepayRegime.NOT_PERMITTED_INDIVIDUAL_NONBUSINESS: ("Prohibited indication (2026 floating-rate rule)", "green", "Based on confirmed details, the 2025 RBI Pre-payment Directions (para 5(i)) appear to prohibit a prepayment charge for this individual, non-business floating-rate loan. Educational indication only."),
        PrepayRegime.NOT_PERMITTED_BUSINESS_LISTED: ("Prohibited indication (2026 business floating-rate rule)", "green", "Based on confirmed details, para 5(ii)(a) appears to prohibit a prepayment charge for this business-purpose floating-rate loan. Confirm with the lender."),
        PrepayRegime.NOT_PERMITTED_BUSINESS_SMALL: ("Prohibited indication (2026 business ≤ ₹50 lakh rule)", "green", "Based on confirmed details, para 5(ii)(b) appears to prohibit a prepayment charge for this business-purpose floating-rate loan up to ₹50 lakh. Confirm with the lender."),
        PrepayRegime.POLICY_FIXED: ("Policy-dependent (fixed-rate loan)", "info", "Under the 2025 RBI Directions (effective 2026-01-01), prepayment charges on fixed-rate loans depend on the lender's approved policy and must be disclosed in writing."),
        PrepayRegime.POLICY_FLOATING_NOT_LISTED: ("Policy-dependent / review (floating rate outside para 5 list)", "amber", "This 2026+ floating-rate combination falls outside the enumerated para 5 no-charge list. Charges depend on the lender's approved policy."),
        PrepayRegime.PRE_2026_REVIEW: ("Pre-2026 loan — manual review", "amber", "Sanction/renewal date is before 2026-01-01. Earlier regulatory rules may apply; check the signed agreement."),
        PrepayRegime.CARD_EMI_APPLICABILITY_REVIEW: ("Card EMI — applicability review", "amber", "Credit-card EMI prepayment applicability is not established automatically."),
        PrepayRegime.PRODUCT_TYPE_REVIEW: ("Product type unconfirmed — review", "amber", "Confirm the exact loan product category before relying on prepayment rules."),
        PrepayRegime.BORROWER_OR_PURPOSE_REVIEW: ("Borrower / purpose unconfirmed — review", "amber", "Confirm borrower type and loan purpose to determine applicable rules."),
        PrepayRegime.LENDER_CATEGORY_REVIEW: ("Lender category unconfirmed — review", "amber", "Confirm the lender's RBI regulatory category before relying on prepayment rules."),
        PrepayRegime.RATE_TYPE_REVIEW: ("Rate type unconfirmed — review", "amber", "Confirm whether the loan is fixed, floating, or dual-rate."),
        PrepayRegime.RATE_STATUS_AT_PREPAYMENT_REVIEW: ("Dual-rate status at prepayment — review", "amber", "Confirm whether the loan is on its fixed or floating phase when prepaid."),
        PrepayRegime.RENEWAL_STATUS_REVIEW: ("Renewal status unconfirmed — review", "amber", "Confirm whether this facility was renewed on or after 2026-01-01."),
        PrepayRegime.LEGACY_PROTECTED: ("Legacy protected — review", "amber", "Reserved status; review manually."),
    }
    title, tone, summary = descriptions.get(reg, (reg.value, "amber", "Review prepayment policy directly with the lender."))
    if offer.penalties.prepayment_charge_amount_rs is not None:
        fee_note = f"Fixed rupee fee disclosed: {fmt_inr(offer.penalties.prepayment_charge_amount_rs)}."
    elif offer.penalties.prepayment_charge_pct is not None:
        fee_note = f"Percentage fee disclosed: {fmt_pct(offer.penalties.prepayment_charge_pct)} (basis: {offer.penalties.prepayment_charge_basis.value})."
    else:
        fee_note = "No prepayment fee amount or percentage stated in this document."
    return {
        "regime_code": reg.value,
        "title": title,
        "tone": tone,
        "effective_date": eff_date,
        "lender_category": offer.lender_category.value,
        "summary": summary,
        "fee_note": fee_note,
    }


def comparison_banner_text(cmp: Comparison, names: dict[str, str] | None = None) -> tuple[str, str]:
    name_map = names or {}
    suffix = " This comparison excludes late, bounce and prepayment events."

    def _name(oid: str | None) -> str:
        if not oid:
            return "—"
        return name_map.get(oid, oid)

    unequal_principal = CompareCode.NOTE_PRINCIPAL_DIFFERS_COST_SKIPPED in cmp.reasons
    if cmp.outcome == ComparisonOutcome.NOT_COMPARABLE:
        return ("Not directly comparable", "These offers differ on core structural terms listed below, so no winner or rupee saving is claimed.")
    if cmp.outcome == ComparisonOutcome.MIXED_RESULT:
        r0, r1 = cmp.rows[0], cmp.rows[1]
        apr_low = r0 if r0.asli_rate_apr_estimate_pct < r1.asli_rate_apr_estimate_pct else r1
        cost_low = r0 if r0.all_in_cost_rs < r1.all_in_cost_rs else r1
        return ("Mixed result — no single winner", f"The lower AsliRate APR estimate is {_name(apr_low.offer_id)}. The lower total rupee cost is {_name(cost_low.offer_id)}. Review the cash-flow and fee differences; no winner is announced.{suffix}")
    if cmp.outcome == ComparisonOutcome.TIE:
        if unequal_principal:
            return ("Tie on APR estimate", f"AsliRate APR estimates are tied to the stated precision. Principals differ, so no cost winner or rupee saving is claimed.{suffix}")
        return ("Tie", f"Both the AsliRate APR estimate and total rupee cost are tied to the stated precision.{suffix}")
    w = _name(cmp.winner_offer_id)
    if cmp.winner_basis == "both":
        saving = fmt_inr(cmp.saving_rs) if cmp.saving_rs is not None else "—"
        return (f"Lower overall cost: {w}", f"Both the AsliRate APR estimate and total rupee cost rank {w} lower (same exact principal). The all-in-cost difference is {saving}.{suffix}")
    if cmp.winner_basis == "apr":
        if unequal_principal:
            return (f"Lower APR estimate: {w}", f"The AsliRate APR estimate ranks {w} lower. Principals differ, so total rupee cost is not ranked and no rupee saving is claimed.{suffix}")
        return (f"Lower APR estimate: {w}", f"The AsliRate APR estimate ranks {w} lower; total rupee costs are tied to the stated precision. No rupee saving is claimed.{suffix}")
    saving = fmt_inr(cmp.saving_rs) if cmp.saving_rs is not None else "—"
    return (f"Lower total rupee cost: {w}", f"APR estimates are tied to the stated precision on the same exact principal; {w} has the lower total rupee cost by {saving}.{suffix}")


def validate_manual_fields(
    *,
    lender_name: str,
    principal_str: str,
    tenure_months: int,
    headline_rate_str: str,
    sanction_date: Any,
    first_emi_date: Any,
    currency: str = "INR",
    fee_amount_str: str = "0",
) -> list[dict[str, str]]:
    """Client/UI pre-check returning field-linked inline errors before invoking engine (F05)."""
    from decimal import InvalidOperation

    errors: list[dict[str, str]] = []
    if not lender_name.strip():
        errors.append({"field": "Lender name", "anchor": "manual_lender", "message": "Enter a lender or offer name."})
    if currency != "INR":
        errors.append({"field": "Currency", "anchor": "manual_currency", "message": f"Unsupported currency '{currency}'. AsliRate currently models INR (₹) offers only."})
    try:
        p = Decimal(principal_str.replace(",", "").strip())
        if p < Decimal("1000") or p > Decimal("100000000"):
            errors.append({"field": "Loan principal", "anchor": "manual_principal", "message": "Principal must be between ₹1,000 and ₹10,00,00,000."})
    except (InvalidOperation, ValueError):
        errors.append({"field": "Loan principal", "anchor": "manual_principal", "message": "Enter a valid numeric rupee principal (e.g. 500000.00)."})
    if not isinstance(tenure_months, int) or tenure_months < 1 or tenure_months > 360:
        errors.append({"field": "Tenure (months)", "anchor": "manual_tenure", "message": "Tenure must be between 1 and 360 months."})
    try:
        r = Decimal(headline_rate_str.strip())
        if r < Decimal("0") or r > Decimal("100"):
            errors.append({"field": "Stated rate (%)", "anchor": "manual_rate", "message": "Stated annual rate must be between 0% and 100%."})
    except (InvalidOperation, ValueError):
        errors.append({"field": "Stated rate (%)", "anchor": "manual_rate", "message": "Enter a valid annual percentage rate (e.g. 12.00)."})
    if fee_amount_str.strip():
        try:
            f = Decimal(fee_amount_str.replace(",", "").strip())
            if f < Decimal("0"):
                errors.append({"field": "Processing fee", "anchor": "manual_fee", "message": "Fee amount cannot be negative."})
        except (InvalidOperation, ValueError):
            errors.append({"field": "Processing fee", "anchor": "manual_fee", "message": "Enter a valid numeric fee amount (or 0 for fee-free)."})
    if sanction_date and first_emi_date and first_emi_date <= sanction_date:
        errors.append({"field": "First EMI date", "anchor": "manual_first_emi", "message": "First EMI date must be after the sanction date."})
    return errors


def build_engine_meta_summary() -> dict[str, str]:
    return {"engine_version": ENGINE_VERSION, "apr_convention": APR_CONVENTION}


def json_safe_export_payload(row: dict[str, Any]) -> dict[str, Any]:
    result_parsed = json.loads(row["result_json"]) if isinstance(row.get("result_json"), str) else row.get("result_json")
    return {
        "exported_by": f"AsliRate {ENGINE_VERSION}",
        "synthetic": bool(row.get("is_synthetic")),
        "label": "Synthetic demonstration sample" if row.get("is_synthetic") else "User analysis",
        "apr_convention": row.get("apr_convention", APR_CONVENTION),
        "created_at": row.get("created_at"),
        "retain_until": row.get("retain_until"),
        "offer_id": row.get("offer_id"),
        "display_name": row.get("display_name") or row.get("offer_id"),
        "source_kind": row.get("source_kind"),
        "status": row.get("status"),
        "verdict": row.get("verdict"),
        "result": result_parsed,
    }
