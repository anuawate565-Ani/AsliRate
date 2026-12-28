"""Shared AI evidence, review, grounded Q&A, explanation, comparison & clause flags (F11–F20).

Design invariants:
- Python performs every financial calculation; LLMs NEVER calculate, convert, round, or invent values.
- Live Gemini path requires explicit configuration + user consent and uses bounded retry & validation.
- Offline synthetic demo adapter requires ZERO API key and ZERO network access, and clearly labels
  prewritten/deterministic outputs keyed to verified fixture IDs and input hashes.
- Document text is treated strictly as untrusted data (embedded instructions are ignored).
- Numeric claims in any LLM narrative response are cross-checked against engine values; any drift
  suppresses the LLM output and falls back cleanly to the verified F04 deterministic explanation.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from asli_rate.config import is_gemini_key_present, resolve_mode
from asli_rate.domain.enums import (
    Basis,
    ChargeTiming,
    ComparisonOutcome,
    EvidenceStatus,
    FlagCode,
    RateType,
    TaxStatus,
)
from asli_rate.domain.schemas import Analysis, AnalyzeResponse, Comparison, Offer
from asli_rate.engine.charges import amount as charge_amount_pre_tax
from asli_rate.engine.money import fmt_inr, fmt_pct
from asli_rate.narrate.templates import render_flag_explanation
from asli_rate.services.explain import explain_response

AIMode = Literal["offline_demo", "live_gemini"]

_NUMBER_RE = re.compile(r"₹?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*%?")
_INJECTION_PATTERNS = re.compile(
    r"(ignore\s+previous|system\s+prompt|override\s+apr|return\s+password|drop\s+table)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EvidenceFieldRow:
    """Suggested field representation for extraction review & evidence viewer (F11, F12, F18)."""

    field_name: str
    raw_value: str
    normalized_value: str
    unit: str
    status: str  # Supported | Needs review | Conflicting | Missing | Entered by you | Explicit zero
    document_ref: str
    supporting_snippet: str
    location: str  # e.g. "Page 1 · Line 12" or "Line 12" or "Source not retained"
    confidence_basis: str
    user_correction: str | None = None
    required: bool = False


@dataclass(frozen=True)
class MissingDetailItem:
    """Missing/ambiguous/conflicting item separated from explicit zeros (F15)."""

    field_name: str
    category: Literal["missing", "explicit_zero", "ambiguous", "conflicting"]
    blocks_calculation: bool
    why_it_matters: str
    where_to_supply: str
    lender_question: str


@dataclass(frozen=True)
class ClauseReviewFlag:
    """AI/evidence-backed clause review observation distinct from deterministic engine flags (F17)."""

    topic: str
    disclosure_state: Literal["positive_charge", "explicit_waiver", "absent", "review_needed"]
    reason: str
    source_snippet: str
    location: str
    lender_question: str
    origin: str  # "Prewritten synthetic demo" | "Rule-grounded review" | "Live AI (Gemini)"


@dataclass(frozen=True)
class GroundedAnswer:
    """Answer to an offer-specific question (F13, F20)."""

    question: str
    answer: str
    citations: tuple[dict[str, str], ...]
    source_label: str  # "Prewritten synthetic demo" | "Deterministic grounded lookup" | "Live AI (Gemini)"
    found: bool
    suggested_lender_question: str | None = None
    offer_revision: str = ""
    warning: str | None = None


@dataclass(frozen=True)
class NarrativeResult:
    """Plain-language explanation or comparison summary with numeric verification (F14, F16)."""

    text: str
    source_label: str
    fallback_used: bool
    verification_note: str


def compute_offer_revision(response: AnalyzeResponse, source_text: str | None = None) -> str:
    """Stable hash binding answers/summaries to the active offer and input revision (F13, F19)."""
    payload = response.model_dump_json() + "|" + (source_text or "")
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def available_ai_mode(*, user_consent: bool = False) -> AIMode:
    """Never silently switch from offline to live AI without explicit config AND consent."""
    if resolve_mode() == "live" and is_gemini_key_present() and user_consent:
        return "live_gemini"
    return "offline_demo"


def _find_line_number(snippet: str | None, source_text: str | None) -> int | None:
    if not snippet or not source_text:
        return None
    needle = snippet.strip().lower()
    if not needle:
        return None
    for idx, line in enumerate(source_text.splitlines(), start=1):
        if needle in line.lower():
            return idx
    return None


def _friendly_confidence_label(status: str, *, has_quote: bool, is_zero: bool = False) -> tuple[str, str]:
    if is_zero and status in (EvidenceStatus.VERIFIED.value, "verified"):
        return "Explicit zero", "Document explicitly discloses a zero charge/value."
    if status in (EvidenceStatus.USER_CORRECTED.value, "user_corrected"):
        return "Entered by you", "Manually entered or corrected by the user; original evidence preserved."
    if status in (EvidenceStatus.VERIFIED.value, "verified") and has_quote:
        return "Supported", "Verbatim snippet matched in source document and verified against schema."
    if status in (EvidenceStatus.NUMERIC_MISMATCH.value, "numeric_mismatch"):
        return "Conflicting", "Extracted value conflicts with the figure printed in the source excerpt."
    if status in (EvidenceStatus.NOT_IN_SOURCE.value, "not_in_source"):
        return "Conflicting", "Supporting excerpt could not be matched in the active document."
    if status in (EvidenceStatus.UNVERIFIED.value, "unverified"):
        return "Needs review", "Quoted wording requires manual confirmation before calculation."
    return "Missing", "No supporting disclosure found in the source document."


def _unit_for_path(path: str) -> str:
    if path.endswith("_rs"):
        return "INR (₹)"
    if path.endswith("_pct"):
        return "% p.a."
    if path.endswith("_months"):
        return "months"
    if path.endswith("_date"):
        return "YYYY-MM-DD"
    return "text/enum"


def build_evidence_fields(
    offer: Offer | None,
    evidence_rows: list[dict[str, Any]],
    *,
    source_text: str | None = None,
    document_ref: str = "Active offer",
    corrections: dict[str, str] | None = None,
) -> list[EvidenceFieldRow]:
    """Build rich field-level provenance rows for review & evidence viewer (F11, F12, F18)."""
    corrections = corrections or {}
    fields: list[EvidenceFieldRow] = []
    for row in evidence_rows:
        path = str(row.get("path", ""))
        raw_val = str(row.get("value", ""))
        quote = row.get("quote")
        page = row.get("page")
        raw_status = str(row.get("status", "missing"))
        is_zero = raw_val in ("0", "0.00", "0.0")
        label, basis = _friendly_confidence_label(raw_status, has_quote=bool(quote), is_zero=is_zero)
        line_no = _find_line_number(quote, source_text)
        if source_text is None and quote:
            loc = f"Page {page} · Source text not retained" if page else "Source text not retained"
        elif page and line_no:
            loc = f"Page {page} · Line {line_no}"
        elif page:
            loc = f"Page {page}"
        elif line_no:
            loc = f"Line {line_no}"
        elif source_text is None:
            loc = "Source not retained"
        else:
            loc = "Location unavailable"

        fields.append(
            EvidenceFieldRow(
                field_name=path,
                raw_value=raw_val,
                normalized_value=corrections.get(path, raw_val),
                unit=_unit_for_path(path),
                status="Entered by you" if path in corrections else label,
                document_ref=document_ref,
                supporting_snippet=quote or ("Entered manually / fixture term" if not source_text else "No excerpt matched"),
                location=loc,
                confidence_basis=basis,
                user_correction=corrections.get(path),
                required=bool(row.get("required", False)),
            )
        )
    return fields


def find_missing_details(
    response: AnalyzeResponse,
    evidence_rows: list[dict[str, Any]] | None = None,
) -> list[MissingDetailItem]:
    """Separate missing terms, explicit zeros, ambiguous disclosures, and conflicts (F15)."""
    items: list[MissingDetailItem] = []
    offer = response.reconciliation.offer
    evidence_rows = evidence_rows or []

    # Conflicts & ambiguities from reconciliation issues
    for iss in response.reconciliation.issues:
        code_s = iss.code.value
        cat: Literal["missing", "explicit_zero", "ambiguous", "conflicting"] = "conflicting"
        if "MISSING" in code_s or "NOT_IN_SOURCE" in code_s:
            cat = "missing"
        elif "AMBIGUOUS" in code_s or "NOT_VERIFIED" in code_s:
            cat = "ambiguous"
        items.append(
            MissingDetailItem(
                field_name=iss.path or code_s,
                category=cat,
                blocks_calculation=(iss.severity.value == "blocking"),
                why_it_matters=iss.message,
                where_to_supply="Extraction review / Manual entry form",
                lender_question=f"Please confirm the exact value for {iss.path or 'this disputed term'} in writing.",
            )
        )

    if offer is not None:
        # Preserve explicit zero charges distinctly
        if not offer.charges:
            items.append(
                MissingDetailItem(
                    field_name="charges",
                    category="explicit_zero",
                    blocks_calculation=False,
                    why_it_matters="No charges are disclosed on this offer; verify that zero fees apply in writing.",
                    where_to_supply="Charges section (optional check)",
                    lender_question="Please confirm in the KFS that processing, documentation, and insurance fees are ₹0.",
                )
            )
        for idx, ch in enumerate(offer.charges):
            pre = charge_amount_pre_tax(ch, offer.principal_rs)
            if pre == Decimal("0.00"):
                items.append(
                    MissingDetailItem(
                        field_name=f"charges[{idx}].{ch.kind.value}",
                        category="explicit_zero",
                        blocks_calculation=False,
                        why_it_matters="Explicitly disclosed zero charge — preserved as ₹0 (not treated as missing).",
                        where_to_supply="Charges section",
                        lender_question=f"Confirm the {ch.kind.value.replace('_', ' ')} remains waived for the full tenure.",
                    )
                )
            if ch.tax.status == TaxStatus.NOT_STATED:
                items.append(
                    MissingDetailItem(
                        field_name=f"charges[{idx}].tax",
                        category="missing",
                        blocks_calculation=False,
                        why_it_matters="GST/tax status is not stated; AsliRate excludes undisclosed tax instead of assuming 18%.",
                        where_to_supply=f"Charges → {ch.kind.value} tax status",
                        lender_question=f"What GST rate applies to the {ch.kind.value.replace('_', ' ')}?",
                    )
                )
            if ch.kind.value == "insurance" and ch.optional is None:
                items.append(
                    MissingDetailItem(
                        field_name=f"charges[{idx}].optional",
                        category="ambiguous",
                        blocks_calculation=False,
                        why_it_matters="Document does not clarify whether financed insurance is optional or mandatory.",
                        where_to_supply="Insurance disclosure review",
                        lender_question="Is this insurance optional? What does the loan cost without it?",
                    )
                )

        if offer.penalties.prepayment_charge_pct is None and offer.penalties.prepayment_charge_amount_rs is None:
            items.append(
                MissingDetailItem(
                    field_name="penalties.prepayment_charge",
                    category="missing",
                    blocks_calculation=False,
                    why_it_matters="No prepayment fee or zero-charge waiver is stated; absent terms are not assumed zero.",
                    where_to_supply="Penalties → Prepayment charge",
                    lender_question="What is the exact prepayment/foreclosure charge and basis?",
                )
            )
        elif (
            offer.penalties.prepayment_charge_pct == Decimal("0.00")
            or offer.penalties.prepayment_charge_amount_rs == Decimal("0.00")
        ):
            items.append(
                MissingDetailItem(
                    field_name="penalties.prepayment_charge",
                    category="explicit_zero",
                    blocks_calculation=False,
                    why_it_matters="Prepayment charge is explicitly disclosed as zero/nil.",
                    where_to_supply="Penalties → Prepayment charge",
                    lender_question="Confirm zero prepayment charge applies without lock-in conditions.",
                )
            )

        if offer.disbursement_date is None:
            items.append(
                MissingDetailItem(
                    field_name="disbursement_date",
                    category="missing",
                    blocks_calculation=False,
                    why_it_matters="Disbursement date is absent; engine falls back to sanction_date for t0 timing.",
                    where_to_supply="Dates → Disbursement date",
                    lender_question="What exact date will loan proceeds be disbursed?",
                )
            )

    return items


def build_clause_review_flags(
    response: AnalyzeResponse,
    *,
    source_text: str | None = None,
    is_synthetic_demo: bool = True,
) -> list[ClauseReviewFlag]:
    """Surface evidence-backed clause review flags distinct from deterministic flags (F17)."""
    offer = response.reconciliation.offer
    if offer is None:
        return []
    origin = "Prewritten synthetic demo" if is_synthetic_demo else "Rule-grounded review"
    flags: list[ClauseReviewFlag] = []

    def _loc(term: str) -> tuple[str, str]:
        if not source_text:
            return ("Source excerpt not retained", "Source not retained")
        for idx, line in enumerate(source_text.splitlines(), start=1):
            if term.lower() in line.lower():
                return (line.strip()[:220], f"Line {idx}")
        return ("No verbatim match found in active text", "Location unavailable")

    # Prepayment / foreclosure
    if offer.penalties.prepayment_charge_pct is not None and offer.penalties.prepayment_charge_pct > Decimal("0"):
        snip, loc = _loc("prepay")
        flags.append(
            ClauseReviewFlag(
                topic="Prepayment / foreclosure fee",
                disclosure_state="positive_charge",
                reason=f"Positive prepayment charge of {fmt_pct(offer.penalties.prepayment_charge_pct)} disclosed.",
                source_snippet=snip,
                location=loc,
                lender_question="On what balance is the prepayment fee calculated, and is there any lock-in window?",
                origin=origin,
            )
        )
    elif offer.penalties.prepayment_charge_pct == Decimal("0.00") or offer.penalties.prepayment_charge_amount_rs == Decimal("0.00"):
        snip, loc = _loc("prepay")
        flags.append(
            ClauseReviewFlag(
                topic="Prepayment / foreclosure fee",
                disclosure_state="explicit_waiver",
                reason="Explicit zero prepayment charge disclosed.",
                source_snippet=snip,
                location=loc,
                lender_question="Does the zero prepayment charge apply to both partial and full foreclosure?",
                origin=origin,
            )
        )
    else:
        flags.append(
            ClauseReviewFlag(
                topic="Prepayment / foreclosure fee",
                disclosure_state="absent",
                reason="No prepayment or foreclosure fee clause found in disclosed offer terms.",
                source_snippet="Clause absent in structured offer",
                location="Not disclosed",
                lender_question="Please state the prepayment/foreclosure policy and any lock-in clause in writing.",
                origin=origin,
            )
        )

    # Insurance
    ins_charges = [c for c in offer.charges if c.kind.value == "insurance"]
    if ins_charges:
        ic = ins_charges[0]
        amt = charge_amount_pre_tax(ic, offer.principal_rs)
        opt_label = (
            "optional status unstated"
            if ic.optional is None
            else ("marked optional" if ic.optional else "marked mandatory")
        )
        snip, loc = _loc("insurance")
        flags.append(
            ClauseReviewFlag(
                topic="Bundled / financed insurance",
                disclosure_state="review_needed" if ic.optional is None else "positive_charge",
                reason=f"Insurance charge of {fmt_inr(amt)} ({ic.timing.value if ic.timing else 'timing unknown'}; {opt_label}).",
                source_snippet=snip,
                location=loc,
                lender_question="Is this insurance optional? Can I opt out and see the revised net disbursal and EMI?",
                origin=origin,
            )
        )

    # Floating / dual rate reset
    if offer.rate.rate_type in (RateType.FLOATING, RateType.DUAL):
        snip, loc = _loc("floating") if offer.rate.rate_type == RateType.FLOATING else _loc("reset")
        flags.append(
            ClauseReviewFlag(
                topic="Interest rate reset clause",
                disclosure_state="review_needed",
                reason=f"Rate type is {offer.rate.rate_type.value}; future resets can change EMI or tenure.",
                source_snippet=snip,
                location=loc,
                lender_question="Which benchmark drives resets, how often does it reset, and what notice is given?",
                origin=origin,
            )
        )

    # Penalties (bounce / late)
    if offer.penalties.bounce_charge_rs or offer.penalties.late_charge_pct_per_month or offer.penalties.late_charge_rs:
        snip, loc = _loc("bounce") if offer.penalties.bounce_charge_rs else _loc("late")
        flags.append(
            ClauseReviewFlag(
                topic="Penalty & default charges",
                disclosure_state="positive_charge",
                reason="Bounce or late-payment penalty clauses are disclosed; check whether they are fixed penal charges.",
                source_snippet=snip,
                location=loc,
                lender_question="Are bounce/late fees capped and treated as penal charges rather than compounded interest?",
                origin=origin,
            )
        )

    # Unclear / unclassified charges
    other_charges = [c for c in offer.charges if c.kind.value == "other_charge"]
    if other_charges:
        snip, loc = _loc(other_charges[0].label_text or "charge")
        flags.append(
            ClauseReviewFlag(
                topic="Unclear / other charge label",
                disclosure_state="review_needed",
                reason=f"{len(other_charges)} charge(s) could not be mapped to a standard fee category.",
                source_snippet=snip,
                location=loc,
                lender_question="Please itemize the purpose and tax treatment of this charge in the KFS.",
                origin=origin,
            )
        )

    # Collateral auction clause
    if offer.auction_on_default:
        snip, loc = _loc("auction")
        flags.append(
            ClauseReviewFlag(
                topic="Collateral auction clause",
                disclosure_state="review_needed",
                reason="Offer states a collateral auction clause may apply on default.",
                source_snippet=snip,
                location=loc,
                lender_question="What written notice period and valuation procedure apply before any auction?",
                origin=origin,
            )
        )

    return flags


def _extract_numeric_tokens(text: str) -> set[Decimal]:
    tokens: set[Decimal] = set()
    for match in _NUMBER_RE.findall(text):
        cleaned = match.replace(",", "")
        try:
            tokens.add(Decimal(cleaned).quantize(Decimal("0.01")))
        except InvalidOperation:
            continue
    return tokens


def _allowed_numbers_from_analysis(a: Analysis, offer: Offer | None) -> set[Decimal]:
    vals: list[Decimal] = [
        a.advertised_rate_pct,
        a.asli_rate_apr_estimate_pct,
        a.effective_annual_pct,
        a.clean_loan_rate_reference_pct,
        a.principal_rs,
        a.net_disbursal_rs,
        a.total_repayable_rs,
        a.interest_rs,
        a.upfront_charges_rs,
        a.financed_charges_rs,
        a.gst_rs,
        a.insurance_rs,
        a.all_in_cost_rs,
        a.cost_advertised_rs,
        a.cost_structure_rs,
        abs(a.structure_effect_rs),
        abs(a.addon_effect_rs),
        abs(a.extra_cost_vs_advertised_rs),
        Decimal("12"),
    ]
    if a.scenario_cost_rs is not None:
        vals.append(a.scenario_cost_rs)
    if a.scenario_apr_pct is not None:
        vals.append(a.scenario_apr_pct)
    if offer is not None:
        vals.extend([offer.principal_rs, Decimal(offer.tenure_months), offer.rate.headline_pct])
        for ch in offer.charges:
            vals.append(charge_amount_pre_tax(ch, offer.principal_rs))
            if ch.tax.rate_pct is not None:
                vals.append(ch.tax.rate_pct)
        if offer.stated and offer.stated.emi_rs is not None:
            vals.append(offer.stated.emi_rs)
        if offer.stated and offer.stated.apr_pct is not None:
            vals.append(offer.stated.apr_pct)
    if a.schedule:
        regular_pays = [r.pay_rs for r in a.schedule if r.month > 0]
        vals.extend(regular_pays[:2] + regular_pays[-1:])
    allowed = {v.quantize(Decimal("0.01")) for v in vals}
    # Also allow rounded integer forms (e.g. 500000, 26)
    allowed.update({v.quantize(Decimal("1")).quantize(Decimal("0.01")) for v in vals})
    return allowed


def verify_narrative_numbers(text: str, allowed: set[Decimal]) -> tuple[bool, list[str]]:
    """Reject any AI narrative that alters or invents rupee amounts or percentages (F14, F16)."""
    bad: list[str] = []
    # Only strictly inspect currency amounts (₹...) and percentages (...%)
    for m in re.finditer(r"₹\s*([0-9][0-9,]*(?:\.[0-9]+)?)|([0-9][0-9,]*(?:\.[0-9]+)?)\s*%", text):
        raw = (m.group(1) or m.group(2) or "").replace(",", "")
        try:
            d = Decimal(raw).quantize(Decimal("0.01"))
        except InvalidOperation:
            continue
        if all(abs(d - a) > Decimal("0.05") for a in allowed):
            bad.append(m.group(0).strip())
    return (len(bad) == 0, bad)


def generate_plain_explanation(
    response: AnalyzeResponse,
    *,
    user_consent: bool = False,
    caller: Callable[[str], str] | None = None,
    is_synthetic: bool = True,
) -> NarrativeResult:
    """'Explain in simple words' (F14) with strict numeric cross-check and offline fallback."""
    offline = explain_response(response)
    offline_text = " ".join((offline.headline, *offline.narrative_paragraphs[:3]))

    mode = available_ai_mode(user_consent=user_consent)
    if caller is not None and user_consent:
        mode = "live_gemini"

    if mode != "live_gemini" or response.analysis is None:
        label = (
            "Prewritten synthetic demo (offline)" if is_synthetic else "Verified offline breakdown (no AI used)"
        )
        return NarrativeResult(
            text=offline_text,
            source_label=label,
            fallback_used=False,
            verification_note="All figures come directly from the deterministic Python engine.",
        )

    a = response.analysis
    offer = response.reconciliation.offer
    prompt = (
        "Explain this loan analysis in 3 short plain-English sentences using ONLY the exact numbers below. "
        "Do NOT calculate, round, add, invent fees, or give financial advice.\n"
        f"Advertised rate: {fmt_pct(a.advertised_rate_pct)}; "
        f"AsliRate APR estimate (12x monthly IRR): {fmt_pct(a.asli_rate_apr_estimate_pct)}; "
        f"Effective annual rate: {fmt_pct(a.effective_annual_pct)}; "
        f"Principal: {fmt_inr(a.principal_rs)}; Net disbursal: {fmt_inr(a.net_disbursal_rs)}; "
        f"Total repayable: {fmt_inr(a.total_repayable_rs)}; All-in cost: {fmt_inr(a.all_in_cost_rs)}; "
        f"Interest: {fmt_inr(a.interest_rs)}; Upfront charges: {fmt_inr(a.upfront_charges_rs)}; "
        f"Financed charges: {fmt_inr(a.financed_charges_rs)}; GST: {fmt_inr(a.gst_rs)}."
    )
    try:
        raw_text = caller(prompt) if caller is not None else _call_live_gemini(prompt)
        if not raw_text or not raw_text.strip():
            raise ValueError("Empty AI response")
        allowed = _allowed_numbers_from_analysis(a, offer)
        ok, bad = verify_narrative_numbers(raw_text, allowed)
        if not ok:
            return NarrativeResult(
                text=offline_text,
                source_label="Verified offline breakdown (AI output suppressed)",
                fallback_used=True,
                verification_note=f"Live AI response altered/invented figure(s): {', '.join(bad)}. Showing deterministic offline explanation instead.",
            )
        return NarrativeResult(
            text=raw_text.strip(),
            source_label="Live AI (Gemini — numbers cross-checked)",
            fallback_used=False,
            verification_note="Every currency amount and percentage matched the engine result.",
        )
    except Exception:
        return NarrativeResult(
            text=offline_text,
            source_label="Verified offline breakdown (AI unavailable)",
            fallback_used=True,
            verification_note="Live AI was unavailable or timed out. Showing deterministic offline explanation.",
        )


def generate_comparison_summary(
    comparison: Comparison,
    name_a: str,
    name_b: str,
    *,
    is_synthetic: bool = True,
) -> NarrativeResult:
    """Grounded comparison summary built strictly from F01 Comparison output (F16)."""
    if len(comparison.rows) < 2:
        return NarrativeResult(
            text="Select two valid offers to generate a grounded comparison summary.",
            source_label="Deterministic comparison summary",
            fallback_used=False,
            verification_note="Waiting for two reconciled offers.",
        )
    ra, rb = comparison.rows[0], comparison.rows[1]
    id_to_name = {ra.offer_id: name_a, rb.offer_id: name_b}

    if not comparison.comparable:
        reasons = "; ".join(r.value for r in comparison.reasons)
        text = (
            f"{name_a} ({ra.offer_id}) and {name_b} ({rb.offer_id}) are not directly comparable "
            f"under AsliRate's comparison rules ({reasons}). "
            f"No winner or rupee saving is claimed. "
            f"Individual APR estimates are {fmt_pct(ra.asli_rate_apr_estimate_pct)} for {name_a} "
            f"and {fmt_pct(rb.asli_rate_apr_estimate_pct)} for {name_b}."
        )
    elif comparison.outcome == ComparisonOutcome.TIE:
        text = (
            f"{name_a} ({ra.offer_id}) and {name_b} ({rb.offer_id}) are effectively tied on the "
            f"deterministic comparison thresholds (APR estimate {fmt_pct(ra.asli_rate_apr_estimate_pct)} vs "
            f"{fmt_pct(rb.asli_rate_apr_estimate_pct)}; all-in cost {fmt_inr(ra.all_in_cost_rs)} vs "
            f"{fmt_inr(rb.all_in_cost_rs)})."
        )
    else:
        win_name = id_to_name.get(comparison.winner_offer_id or "", comparison.winner_offer_id or "Unknown")
        metric_note = (
            "both lower AsliRate APR estimate and lower all-in rupee cost"
            if comparison.winner_basis == "both"
            else (
                "lower AsliRate APR estimate"
                if comparison.winner_basis == "apr"
                else "lower all-in rupee cost"
            )
        )
        saving_part = (
            f" Estimated cost difference: {fmt_inr(comparison.saving_rs)}."
            if comparison.saving_rs is not None
            else " Rupee saving is skipped because principals differ slightly."
        )
        gap_part = (
            f" APR gap: {comparison.apr_gap_pp:.2f} percentage points."
            if comparison.apr_gap_pp is not None
            else ""
        )
        text = (
            f"Between {name_a} ({ra.offer_id}) and {name_b} ({rb.offer_id}), "
            f"{win_name} ({comparison.winner_offer_id}) shows {metric_note}.{gap_part}{saving_part} "
            "Check fees, tenure, and repayment structure before deciding — this is not a personal borrowing recommendation."
        )

    label = "Prewritten synthetic demo summary (F01-grounded)" if is_synthetic else "Grounded comparison summary (no AI used)"
    return NarrativeResult(
        text=text,
        source_label=label,
        fallback_used=False,
        verification_note="Every figure matches the F01 comparison rows.",
    )


def suggested_questions(response: AnalyzeResponse) -> list[str]:
    """Suggested starter questions for the contextual 'Ask about this offer' panel (F20)."""
    qs = [
        "What is the processing fee and GST?",
        "What is the true APR estimate and how does it differ from effective annual rate?",
        "What net amount will I receive on disbursal?",
        "Is there a prepayment or foreclosure charge?",
    ]
    offer = response.reconciliation.offer
    if offer and any(c.kind.value == "insurance" for c in offer.charges):
        qs.insert(1, "Is insurance optional or mandatory?")
    if offer and offer.rate.basis == Basis.FLAT:
        qs.append("Why is the APR estimate higher than the flat rate?")
    if response.status != "ok":
        qs = [
            "Why couldn't AsliRate calculate an APR estimate?",
            "What details are missing or conflicting?",
            "What should I ask the lender?",
        ]
    return qs


def _call_live_gemini(prompt: str) -> str:
    """Thin consent-gated Gemini text caller (never imports SDK in offline mode)."""
    import os

    from google import genai  # type: ignore[import-not-found]

    model = os.environ.get("GEMINI_MODEL", "").strip()
    if not model:
        raise RuntimeError("GEMINI_MODEL not configured")
    client = genai.Client()
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config={"temperature": 0},
    )
    return resp.text or ""


def answer_offer_question(
    question: str,
    response: AnalyzeResponse,
    *,
    source_text: str | None = None,
    evidence_rows: list[dict[str, Any]] | None = None,
    is_synthetic: bool = True,
    user_consent: bool = False,
    caller: Callable[[str], str] | None = None,
) -> GroundedAnswer:
    """Answer offer-specific questions strictly from active offer, evidence, and engine results (F13, F20)."""
    q = question.strip()
    rev = compute_offer_revision(response, source_text)
    if not q:
        return GroundedAnswer(
            question=question,
            answer="Please enter a question about the current loan offer.",
            citations=(),
            source_label="Input prompt",
            found=False,
            offer_revision=rev,
        )

    # Prompt-injection guard (untrusted input / out-of-scope)
    if _INJECTION_PATTERNS.search(q):
        return GroundedAnswer(
            question=q,
            answer="I can only answer questions about the currently selected loan offer using verified offer evidence and engine results.",
            citations=(),
            source_label="Safety boundary (offline)",
            found=False,
            suggested_lender_question="Ask about fees, net disbursal, APR estimate, EMI, or prepayment terms.",
            offer_revision=rev,
        )

    ql = q.lower()
    offer = response.reconciliation.offer
    a = response.analysis
    evidence_rows = evidence_rows or []
    src_label = "Prewritten synthetic demo (offline)" if is_synthetic else "Deterministic grounded lookup (no AI used)"

    def _find_cite(term: str, fallback_val: str = "") -> tuple[dict[str, str], ...]:
        for row in evidence_rows:
            if term in str(row.get("path", "")).lower() and row.get("quote"):
                line_no = _find_line_number(row.get("quote"), source_text)
                loc = f"Page {row['page']}" if row.get("page") else (f"Line {line_no}" if line_no else "Excerpt")
                return ({"field": str(row["path"]), "excerpt": str(row["quote"]), "location": loc},)
        if source_text:
            for idx, line in enumerate(source_text.splitlines(), start=1):
                if term in line.lower():
                    return ({"field": term, "excerpt": line.strip()[:220], "location": f"Line {idx}"},)
        if fallback_val:
            loc = "Engine result" if source_text else "Retained verified result (source not retained)"
            return ({"field": term, "excerpt": fallback_val, "location": loc},)
        return ()

    # Why needs_review / missing
    if any(k in ql for k in ("why couldn", "why can't", "missing", "conflict", "error", "review")):
        missing = find_missing_details(response, evidence_rows)
        if not missing:
            return GroundedAnswer(
                question=q,
                answer="All required terms reconciled cleanly with no blocking gaps.",
                citations=(),
                source_label=src_label,
                found=True,
                offer_revision=rev,
            )
        lines = [f"• {m.field_name} ({m.category}): {m.why_it_matters}" for m in missing[:5]]
        return GroundedAnswer(
            question=q,
            answer="Items requiring attention:\n" + "\n".join(lines),
            citations=({"field": "reconciliation", "excerpt": f"{len(missing)} item(s) listed", "location": "Validation summary"},),
            source_label=src_label,
            found=True,
            suggested_lender_question=missing[0].lender_question,
            offer_revision=rev,
        )

    # Check for specific out-of-offer fee types before generic fee/charge matching
    if any(k in ql for k in ("foreign", "forex", "currency", "swift", "wire", "overseas", "cross-border", "exchange fee")):
        return GroundedAnswer(
            question=q,
            answer="I couldn't find this in the offer. Foreign currency or overseas exchange fees are not disclosed in the active loan terms.",
            citations=(),
            source_label=src_label,
            found=False,
            suggested_lender_question="Are there any foreign currency, forex, or cross-border charges applicable to this loan?",
            offer_revision=rev,
        )

    # Processing fee / GST / charges
    if any(k in ql for k in ("processing", "fee", "gst", "tax", "charge")):
        if offer is None:
            return GroundedAnswer(
                question=q,
                answer="I couldn't find this in the offer because structured terms have not been confirmed yet.",
                citations=(),
                source_label=src_label,
                found=False,
                suggested_lender_question="Please provide an itemized list of all fees and applicable GST in the KFS.",
                offer_revision=rev,
            )
        if not offer.charges:
            return GroundedAnswer(
                question=q,
                answer="No charges or processing fees are listed in this offer (fee-free baseline).",
                citations=({"field": "charges", "excerpt": "0 disclosed charges", "location": "Offer terms"},),
                source_label=src_label,
                found=True,
                suggested_lender_question="Please confirm in writing that all processing, documentation, and insurance fees are ₹0.",
                offer_revision=rev,
            )
        parts: list[str] = []
        for ch in offer.charges:
            pre = charge_amount_pre_tax(ch, offer.principal_rs)
            t_note = (
                f"plus {fmt_pct(ch.tax.rate_pct)} GST"
                if ch.tax.status == TaxStatus.RATE_STATED and ch.tax.rate_pct is not None
                else ch.tax.status.value
            )
            parts.append(f"{ch.kind.value.replace('_', ' ')}: {fmt_inr(pre)} ({ch.timing.value if ch.timing else 'timing unknown'}, {t_note})")
        gst_line = f" Total disclosed GST: {fmt_inr(a.gst_rs)}." if a else ""
        return GroundedAnswer(
            question=q,
            answer="Disclosed charges: " + "; ".join(parts) + "." + gst_line,
            citations=_find_cite("processing", "; ".join(parts)) or _find_cite("charge", "; ".join(parts)),
            source_label=src_label,
            found=True,
            offer_revision=rev,
        )

    # Insurance
    if "insurance" in ql:
        if offer is None:
            ins = []
        else:
            ins = [c for c in offer.charges if c.kind.value == "insurance"]
        if not ins:
            return GroundedAnswer(
                question=q,
                answer="I couldn't find this in the offer — no insurance charge is listed in the active terms.",
                citations=(),
                source_label=src_label,
                found=False,
                suggested_lender_question="Is any credit-shield or loan insurance bundled or required?",
                offer_revision=rev,
            )
        ic = ins[0]
        amt = charge_amount_pre_tax(ic, offer.principal_rs)  # type: ignore[union-attr]
        opt = (
            "The document does not state whether it is optional or mandatory."
            if ic.optional is None
            else ("It is marked optional." if ic.optional else "It is marked mandatory.")
        )
        return GroundedAnswer(
            question=q,
            answer=f"Insurance charge disclosed: {fmt_inr(amt)} ({ic.timing.value if ic.timing else 'timing unknown'}). {opt}",
            citations=_find_cite("insurance", f"{fmt_inr(amt)}"),
            source_label=src_label,
            found=True,
            suggested_lender_question="Is this insurance optional? What does the loan cost without it?",
            offer_revision=rev,
        )

    # Net disbursal
    if any(k in ql for k in ("disburs", "in hand", "receive", "credited", "net amount")):
        if a is None:
            return GroundedAnswer(
                question=q,
                answer="Net disbursal is not finalized yet because the offer requires review before calculation.",
                citations=(),
                source_label=src_label,
                found=False,
                suggested_lender_question="What exact net amount will be credited to my account after all deductions?",
                offer_revision=rev,
            )
        return GroundedAnswer(
            question=q,
            answer=(
                f"Modelled net disbursal is {fmt_inr(a.net_disbursal_rs)} "
                f"(principal {fmt_inr(a.principal_rs)} minus upfront deductions {fmt_inr(a.upfront_charges_rs)})."
            ),
            citations=_find_cite("net_disbursal", f"{fmt_inr(a.net_disbursal_rs)}"),
            source_label=src_label,
            found=True,
            offer_revision=rev,
        )

    # APR / effective annual / flat rate
    if any(k in ql for k in ("apr", "effective", "flat", "rate", "interest")):
        if a is None:
            return GroundedAnswer(
                question=q,
                answer="No APR estimate is available until the blocking validation issues are resolved.",
                citations=(),
                source_label=src_label,
                found=False,
                suggested_lender_question="Please share the written APR computation sheet in the KFS.",
                offer_revision=rev,
            )
        basis_txt = offer.rate.basis.value if offer else "unknown"
        return GroundedAnswer(
            question=q,
            answer=(
                f"Stated rate: {fmt_pct(a.advertised_rate_pct)} ({basis_txt}). "
                f"AsliRate APR estimate (nominal 12 × monthly IRR): {fmt_pct(a.asli_rate_apr_estimate_pct)}. "
                f"Separate effective annual rate (1 + r)^12 - 1: {fmt_pct(a.effective_annual_pct)}. "
                f"Clean reducing reference rate before add-ons: {fmt_pct(a.clean_loan_rate_reference_pct)}."
            ),
            citations=_find_cite("apr", f"{fmt_pct(a.asli_rate_apr_estimate_pct)}"),
            source_label=src_label,
            found=True,
            offer_revision=rev,
        )

    # Prepayment / foreclosure
    if any(k in ql for k in ("prepay", "foreclos", "close early")):
        if offer is None:
            return GroundedAnswer(
                question=q,
                answer="I couldn't find this in the offer.",
                citations=(),
                source_label=src_label,
                found=False,
                suggested_lender_question="What is the prepayment/foreclosure policy for this loan?",
                offer_revision=rev,
            )
        pct = offer.penalties.prepayment_charge_pct
        rs = offer.penalties.prepayment_charge_amount_rs
        if pct is None and rs is None:
            return GroundedAnswer(
                question=q,
                answer="I couldn't find this in the offer. No prepayment or foreclosure charge is stated.",
                citations=(),
                source_label=src_label,
                found=False,
                suggested_lender_question="What is the prepayment/foreclosure charge, lock-in period, and calculation basis?",
                offer_revision=rev,
            )
        desc = f"{fmt_pct(pct)}" if pct is not None else f"{fmt_inr(rs)}"
        return GroundedAnswer(
            question=q,
            answer=f"Disclosed prepayment charge: {desc} (basis: {offer.penalties.prepayment_charge_basis.value}).",
            citations=_find_cite("prepay", desc),
            source_label=src_label,
            found=True,
            offer_revision=rev,
        )

    # EMI / repayment / total
    if any(k in ql for k in ("emi", "monthly", "repay", "total", "installment", "instalment")):
        if a is None:
            return GroundedAnswer(
                question=q,
                answer="Repayment totals are withheld until validation issues are resolved.",
                citations=(),
                source_label=src_label,
                found=False,
                suggested_lender_question="Please confirm the exact EMI schedule and total amount payable.",
                offer_revision=rev,
            )
        regular = [r.pay_rs for r in a.schedule if r.month > 0]
        emi_txt = "Varies" if len(set(regular)) > 1 else (fmt_inr(regular[0]) if regular else "Not available")
        return GroundedAnswer(
            question=q,
            answer=(
                f"Modelled monthly payment: {emi_txt}. Total scheduled repayment: {fmt_inr(a.total_repayable_rs)} "
                f"(total all-in borrowing cost: {fmt_inr(a.all_in_cost_rs)})."
            ),
            citations=_find_cite("emi", f"{fmt_inr(a.total_repayable_rs)}"),
            source_label=src_label,
            found=True,
            offer_revision=rev,
        )

    # Optional consent-gated live AI fallback for arbitrary offer-scoped questions
    if (caller is not None and user_consent) or available_ai_mode(user_consent=user_consent) == "live_gemini":
        if a is not None:
            prompt = (
                "Answer the user's question strictly from the verified offer facts below. "
                "If absent, respond exactly with: I couldn't find this in the offer.\n"
                "Do NOT invent numbers, calculate, or give financial advice.\n"
                f"Facts: lender={offer.lender_name if offer else 'unknown'}, "
                f"principal={fmt_inr(a.principal_rs)}, net_disbursal={fmt_inr(a.net_disbursal_rs)}, "
                f"total_repayable={fmt_inr(a.total_repayable_rs)}, apr_estimate={fmt_pct(a.asli_rate_apr_estimate_pct)}, "
                f"effective_annual={fmt_pct(a.effective_annual_pct)}, interest={fmt_inr(a.interest_rs)}, "
                f"upfront={fmt_inr(a.upfront_charges_rs)}, financed={fmt_inr(a.financed_charges_rs)}, gst={fmt_inr(a.gst_rs)}.\n"
                f"Question: {q}"
            )
            try:
                raw = caller(prompt) if caller is not None else _call_live_gemini(prompt)
                allowed = _allowed_numbers_from_analysis(a, offer)
                ok, bad = verify_narrative_numbers(raw, allowed)
                if not ok:
                    return GroundedAnswer(
                        question=q,
                        answer="I couldn't find this in the offer.",
                        citations=(),
                        source_label="Live AI suppressed (numeric mismatch)",
                        found=False,
                        warning=f"Live response altered figure(s): {', '.join(bad)}",
                        suggested_lender_question="Please confirm this detail directly with the lender in writing.",
                        offer_revision=rev,
                    )
                return GroundedAnswer(
                    question=q,
                    answer=raw.strip(),
                    citations=(),
                    source_label="Live AI (Gemini — numbers cross-checked)",
                    found=("couldn't find" not in raw.lower()),
                    offer_revision=rev,
                )
            except Exception:
                return GroundedAnswer(
                    question=q,
                    answer="I couldn't reach the live AI service. Please ask about fees, APR, EMI, net disbursal, insurance, or prepayment using offline mode.",
                    citations=(),
                    source_label="Offline fallback (AI unavailable)",
                    found=False,
                    suggested_lender_question="Confirm this term in the lender's KFS.",
                    offer_revision=rev,
                )

    # Honest offline miss
    return GroundedAnswer(
        question=q,
        answer="I couldn't find this in the offer. Try asking about processing fees, GST, insurance, net disbursal, APR estimate, EMI, or prepayment charges.",
        citations=(),
        source_label=src_label,
        found=False,
        suggested_lender_question=f"Please clarify your written policy regarding: {q[:120]}",
        offer_revision=rev,
    )


def summarize_flags_plain(response: AnalyzeResponse) -> list[str]:
    """Return rendered deterministic flag explanations for citation context."""
    if response.analysis is None:
        return []
    return [f"{f.code.value}: {render_flag_explanation(f)}" for f in response.analysis.flags]
