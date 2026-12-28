"""Plain-language flag explanation templates and lender question map (§14.5, §14.6)."""

from __future__ import annotations

from decimal import Decimal

from asli_rate.config import APR_CONVENTION
from asli_rate.domain.enums import FlagCode, Severity
from asli_rate.domain.schemas import Flag

FLAG_TEMPLATES: dict[FlagCode, str] = {
    FlagCode.BOUNCE_CHARGE: "A bounce charge of {bounce_rs} per event is disclosed.",
    FlagCode.BUNDLED_INSURANCE: (
        "Financed insurance ({count} charge(s), {amount_rs} before tax; optionality: {optional_status}) "
        "is added to the loan balance and earns interest over the tenure."
    ),
    FlagCode.BULLET_REPAYMENT: "Interest is paid monthly and the full principal is due at maturity.",
    FlagCode.CARD_EMI_KFS_REVIEW: "AsliRate APR estimate. KFS applicability not established for card EMI.",
    FlagCode.FLAT_RATE_QUOTE: (
        "Quoted as a {flat_pct} flat rate. On a reducing-balance basis that is equivalent to "
        "{equivalent_reducing_pct} nominal p.a. before fees."
    ),
    FlagCode.FLOATING_RATE_SNAPSHOT: (
        "This loan has a floating or dual rate. Figures are a snapshot at the stated rate only; "
        "future resets are not modelled."
    ),
    FlagCode.GOLD_AUCTION_CLAUSE: "The offer includes a collateral auction clause on default.",
    FlagCode.GST_ON_FEE: "Disclosed tax (GST) on stated charges totals {tax_rs}.",
    FlagCode.MORATORIUM_CAPITALIZED: (
        "During the {months}-month moratorium, interest ({capitalised_rs}) is added to the principal. "
        "Estimated APR with moratorium: {apr_with_moratorium_pct}; without moratorium: {apr_without_moratorium_pct}."
    ),
    FlagCode.PENAL_CHARGE_COMPARISON_REVIEW: (
        "Review whether penalty terms are expressed as fixed penal charges rather than penal interest."
    ),
    FlagCode.PENAL_CHARGE_HIGH: "The disclosed late-payment charge is {late_pct} per month.",
    FlagCode.PREPAYMENT_BASIS_REVIEW: (
        "For this term loan (effective {effective_date}, {lender_category}), the disclosed prepayment-fee "
        "basis is '{declared_basis}' rather than '{expected_basis}'. Confirm with the lender."
    ),
    FlagCode.PREPAYMENT_CHARGE_NOT_PERMITTED: (
        "A prepayment charge is disclosed in a category where zero charge is indicated under the 2026 Directions. "
        "Verify with the lender."
    ),
    FlagCode.PREPAYMENT_CHARGE_STATED: "A prepayment charge is disclosed in the offer terms.",
    FlagCode.PREPAYMENT_TERM_NOT_STATED: "No prepayment charge or zero-charge term is stated in the document.",
    FlagCode.PREPAY_REGIME_REVIEW: "Prepayment rule classification requires review ({regime}).",
    FlagCode.PROCESSING_FEE: "Processing fees ({count} charge(s)) total {share_pct} of sanctioned principal before tax.",
    FlagCode.REDUCING_BALANCE_CLEAN: "Reducing-balance loan with no fees, no moratorium, and confirmed zero prepayment charge.",
    FlagCode.SCENARIO_PENALTY_HIGH: (
        "Under the user-entered stress scenario only, the scenario APR index reaches {scenario_apr_pct}. "
        "This is not part of the loan's contractual rate."
    ),
    FlagCode.STATED_APR_DIFFERS: (
        "The printed APR ({stated_pct}) is not reproducible from the disclosed terms under AsliRate's "
        "nominal 12 x monthly IRR estimate ({estimate_pct}; gap {absolute_gap_pp}). "
        "A difference may reflect unmodelled charges or a different annualisation/day-count convention "
        "(such as compound effective annual (1 + r)^12 - 1 vs nominal 12 x monthly IRR). "
        "Request the lender's KFS computation sheet."
    ),
    FlagCode.TAX_NOT_DISCLOSED: "Tax status is not stated for {count} charge(s). The APR estimate excludes undisclosed tax.",
    FlagCode.UNCLASSIFIED_CHARGE: "{count} other charge(s) could not be matched to a standard category label.",
    FlagCode.UPFRONT_DEDUCTION: "Upfront deductions total {share_pct} of sanctioned principal (including disclosed tax).",
    FlagCode.PREPAYMENT_FEE_FORMAT_REVIEW: (
        "The disclosed prepayment fee is a fixed rupee amount or combines formats ({reason}). "
        "The current simulator supports percentage-based fees only; confirm the exact clause with the lender."
    ),
}

QUESTION_MAP: dict[FlagCode, str] = {
    FlagCode.BUNDLED_INSURANCE: "Is this insurance optional? If so, what does the loan cost without it?",
    FlagCode.PROCESSING_FEE: "What is the processing fee in rupees, and is GST included in the amount shown?",
    FlagCode.FLAT_RATE_QUOTE: "What is the reducing-balance rate, and what is the APR in writing?",
    FlagCode.UPFRONT_DEDUCTION: "What amount will be credited to my account on disbursal?",
    FlagCode.MORATORIUM_CAPITALIZED: "Is moratorium interest added to my principal? What is the balance after the moratorium?",
    FlagCode.PREPAYMENT_CHARGE_STATED: "Does a prepayment charge apply to this loan, and on what amount?",
    FlagCode.PREPAYMENT_TERM_NOT_STATED: "What is the prepayment policy for this loan?",
    FlagCode.PREPAYMENT_FEE_FORMAT_REVIEW: (
        "Is this a fixed rupee fee, a percentage, or a combined/'whichever is higher' charge, and how is it applied?"
    ),
    FlagCode.PENAL_CHARGE_HIGH: "What is the late-payment charge per month, and on which amount is it calculated?",
    FlagCode.BULLET_REPAYMENT: "What is the total amount due at maturity?",
    FlagCode.GOLD_AUCTION_CLAUSE: "What notice do I get before any auction?",
    FlagCode.TAX_NOT_DISCLOSED: "What tax applies to each charge?",
    FlagCode.STATED_APR_DIFFERS: (
        "The APR printed in the document is not reproducible from the disclosed terms under AsliRate's nominal "
        "12 x monthly IRR estimate (printed figures may also use a different annualisation convention, such as "
        "effective annual (1 + r)^12 - 1, or a different day-count method). Please ask the lender for the APR "
        "computation sheet in the Key Facts Statement to confirm how it was calculated."
    ),
}

FIXED_FINAL_QUESTION = (
    "Check the lender's APR computation sheet and amortisation schedule in the Key Facts Statement. "
    "This AsliRate estimate uses a simplified monthly-period convention and may differ."
)

NEGATIVE_CHARGE_ROUNDING_NOTE = (
    "A negative rupee delta on a small positive charge is a discrete paise-rounding schedule effect, "
    "not a borrower benefit or fee reduction."
)


def render_flag_explanation(flag: Flag) -> str:
    """Render a flag's plain-language explanation without arithmetic."""
    template = FLAG_TEMPLATES[flag.code]
    safe_params = dict(flag.params)
    text = template.format(**safe_params) if "{" in template else template
    if (
        flag.code in (FlagCode.BUNDLED_INSURANCE, FlagCode.PROCESSING_FEE)
        and flag.rupee_impact_rs is not None
        and flag.rupee_impact_rs < Decimal("0")
    ):
        text = f"{text} {NEGATIVE_CHARGE_ROUNDING_NOTE}"
    return text


def select_questions(flags: list[Flag], *, limit: int = 3) -> list[str]:
    """Select up to `limit` lender questions by severity, rupee impact, then enum order."""
    sev_rank = {Severity.RED: 0, Severity.AMBER: 1, Severity.INFO: 2, Severity.SCENARIO: 3}
    enum_rank = {code: idx for idx, code in enumerate(FlagCode)}
    candidates = [f for f in flags if f.code in QUESTION_MAP]
    candidates.sort(
        key=lambda f: (
            sev_rank[f.severity],
            -(abs(f.rupee_impact_rs) if f.rupee_impact_rs is not None else Decimal("0")),
            enum_rank[f.code],
        )
    )
    selected: list[str] = []
    for f in candidates:
        q = QUESTION_MAP[f.code]
        if q not in selected:
            selected.append(q)
        if len(selected) >= limit:
            break
    selected.append(FIXED_FINAL_QUESTION)
    return selected


def footer_text() -> str:
    return (
        "Estimate from the document you provided. Not financial advice. Not a Key Facts Statement, "
        "lender APR, regulatory certification or legal opinion. Confirm the lender's APR computation "
        "sheet and amortisation schedule before signing.\n"
        f"AsliRate APR estimate method: {APR_CONVENTION} (12 × monthly IRR of modelled cash flows; "
        "equal monthly periods; one disbursement). Official RBI HTML requirements and the published "
        "numerical illustration are referenced, but this is a numerical estimate, not a claim that "
        "the complete RBI Annex B PDF procedure has been reproduced."
    )


def retention_disclosure(retention_days: int) -> str:
    return (
        "Your original file is read in memory and is not retained. Local history stores normalized "
        "loan fields, status, calculated results, flags, correction-change paths and a SHA-256 "
        f"document fingerprint for {retention_days} days. The fingerprint identifies repeated input "
        "without storing the source text. For analyses needing review, this can include extracted "
        "draft values that you have not yet confirmed. The original document text, evidence quotes "
        "and verbatim reset-clause wording are not stored. A reset-clause presence marker may be "
        "retained. Live extraction sends the source text to Google Gemini only after your explicit consent."
    )
