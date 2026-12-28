"""Evidence checks, categorical phrase mapping, EMI token precision, and R0–R9 reconciliation (§9.3, §9.7)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from asli_rate.config import RS_TOLERANCE
from asli_rate.domain.enums import (
    Basis,
    BorrowerType,
    ChargeTiming,
    DisbursementMode,
    EvidenceStatus,
    LenderCategory,
    LoanPurpose,
    MoratoriumTreatment,
    PrepaymentChargeBasis,
    ProductType,
    RateType,
    ReconCode,
    ReconSeverity,
    ReconStatus,
    RenewalStatus,
    RepaymentFrequency,
    TaxStatus,
    UnsupportedCode,
)
from asli_rate.domain.schemas import (
    EvidenceItem,
    Offer,
    Reconciliation,
    ReconIssue,
)
from asli_rate.engine.analyze import collect_support_issues
from asli_rate.engine.charges import (
    amortised_principal,
    gst_total,
    net_disbursal,
    pre_tax_charge_total,
)
from asli_rate.engine.errors import UnsupportedStructure
from asli_rate.engine.money import fmt_inr, q2
from asli_rate.engine.schedules import (
    build_schedule_with_meta,
    compute_regular_emi,
    equivalent_monthly_rate,
)
from asli_rate.extract.ingest import normalize_text

_ZERO_RS = Decimal("0.00")
_HUNDRED = Decimal("100")
_TWELVE_HUNDRED = Decimal("1200")

# Exact boundary-aware numeric grammar from §9.3
_NUM_TOKEN = r"(?:\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_CURR = r"(?:(?:rs\.?|inr|₹)\s*)?"
_EMI_LABEL = r"(?:emis?|equated\s+monthly\s+instal?lments?)"
_EMI_CONNECTOR = r"(?:\s+(?:of|is|are|amounting\s+to)|\s*[:=])"
_NUM_END = r"(?!(?:\.\d|,\d|\d))"
_EMI_FORM_A_RE = re.compile(
    rf"\b{_EMI_LABEL}\b(?:\s+(?:amount|value))?(?:{_EMI_CONNECTOR})?\s*{_CURR}(?<![\d,])(?P<num>{_NUM_TOKEN}){_NUM_END}",
    re.IGNORECASE,
)
_EMI_FORM_B_RE = re.compile(
    rf"{_CURR}(?<![\d,])(?P<num>{_NUM_TOKEN}){_NUM_END}\s*(?:per\s+month|monthly)?\s*{_EMI_LABEL}\b",
    re.IGNORECASE,
)
_INVALID_GROUPING_RE = re.compile(r"\b\d{1,3}(?:,\d{1,2})(?!\d)\b")
_GENERIC_NUM_RE = re.compile(rf"(?<![\d,])({_NUM_TOKEN}){_NUM_END}")
_ANY_RAW_NUM_RE = re.compile(r"\d+(?:,\d+)*(?:\.\d+)?")


def _norm_for_emi(text: str) -> str:
    # Normalize Unicode spaces and currency spelling without rewriting digits or separators
    s = re.sub(r"[\u00a0\u2007\u202f]+", " ", text)
    s = re.sub(r"\brupees\b", "Rs", s, flags=re.IGNORECASE)
    return s


def parse_emi_precision(
    quote: str | None,
    validated_emi_rs: Decimal,
) -> tuple[int, str]:
    """Deterministic R6 EMI token precision parser (§9.3).

    Returns (d, parse_status) where parse_status in
    {'matched', 'no_match', 'ambiguous', 'no_quote', 'invalid_grouping'}.
    """
    if not quote:
        return 2, "no_quote"

    norm = _norm_for_emi(quote)
    target = q2(validated_emi_rs)

    # Reject malformed grouping adjacent to EMI context (e.g. "EMI ₹12,34")
    has_invalid_grouping = False
    for m in _INVALID_GROUPING_RE.finditer(norm):
        start, end = m.span()
        window = norm[max(0, start - 25) : min(len(norm), end + 25)]
        if re.search(_EMI_LABEL, window, re.IGNORECASE):
            has_invalid_grouping = True

    spans: dict[tuple[int, int], str] = {}
    for pattern in (_EMI_FORM_A_RE, _EMI_FORM_B_RE):
        for m in pattern.finditer(norm):
            spans[m.span("num")] = m.group("num")

    if not spans:
        if has_invalid_grouping:
            return 2, "invalid_grouping"
        return 2, "no_match"

    matching: list[int] = []
    for raw_tok in spans.values():
        clean = raw_tok.replace(",", "")
        try:
            dec_val = Decimal(clean)
        except InvalidOperation:
            continue
        if not dec_val.is_finite():
            continue
        if q2(dec_val) == target:
            if "." in clean:
                frac_len = len(clean.split(".", 1)[1])
                d = min(2, frac_len)
            else:
                d = 0
            matching.append(d)

    if len(matching) == 1:
        return matching[0], "matched"
    if len(matching) > 1:
        return 2, "ambiguous"
    if has_invalid_grouping:
        return 2, "invalid_grouping"
    return 2, "no_match"


def resolve_manual_emi_precision(
    raw_emi_value: Any,
    explicit_d: int | None,
) -> tuple[int, str]:
    """Resolve R6 precision for manual entry BEFORE Offer quantisation (§9.3, C-05)."""
    if explicit_d is not None:
        return explicit_d, "manual_explicit"
    if isinstance(raw_emi_value, str):
        s = raw_emi_value.strip()
        if re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", s):
            if "." in s:
                return min(2, len(s.split(".", 1)[1])), "manual_literal"
            return 0, "manual_literal"
    return 2, "fallback"


# --- Controlled categorical phrase mappings (§9.3, §9.12) ---
_PHRASE_MAPS: dict[str, dict[str, tuple[str, ...]]] = {
    "rate.rate_type": {
        RateType.FIXED.value: ("interest rate is fixed", "fixed interest rate", "fixed rate"),
        RateType.FLOATING.value: ("interest rate is floating", "floating interest rate", "floating rate", "variable interest rate", "variable rate"),
        RateType.DUAL.value: ("interest rate is dual", "dual (special-rate)", "dual rate", "hybrid rate", "special-rate"),
    },
    "rate.basis": {
        Basis.REDUCING.value: ("reducing balance", "diminishing balance"),
        Basis.FLAT.value: ("flat rate", "flat interest"),
        Basis.BULLET.value: ("bullet (interest-only)", "bullet repayment", "interest-only"),
    },
    "moratorium.treatment": {
        MoratoriumTreatment.PAY.value: ("interest is paid", "interest paid during moratorium"),
        MoratoriumTreatment.CAPITALIZE.value: ("added to the balance", "capitalised", "capitalized"),
        MoratoriumTreatment.WAIVED.value: ("interest is waived", "waived during moratorium", "moratorium interest waived"),
    },
    "borrower_type": {
        BorrowerType.INDIVIDUAL.value: ("borrower is an individual", "individual borrower", "borrower: individual"),
        BorrowerType.MSE.value: ("micro or small enterprise", "borrower is a micro or small enterprise", "mse borrower"),
        BorrowerType.NON_INDIVIDUAL.value: ("non-individual entity", "borrower is a non-individual"),
    },
    "loan_purpose": {
        LoanPurpose.NON_BUSINESS.value: ("non-business (personal)", "purpose is non-business", "personal purpose"),
        LoanPurpose.BUSINESS.value: ("purpose is business", "business purpose"),
    },
    "lender_category": {
        LenderCategory.COMMERCIAL_BANK.value: ("commercial bank",),
        LenderCategory.SFB.value: ("small finance bank",),
        LenderCategory.RRB.value: ("regional rural bank",),
        LenderCategory.LOCAL_AREA_BANK.value: ("local area bank",),
        LenderCategory.UCB_TIER1_2.value: ("tier 1/2", "tier 1/2 primary urban co-operative bank"),
        LenderCategory.UCB_TIER3.value: ("tier 3 primary urban co-operative bank", "ucb tier 3", "tier 3"),
        LenderCategory.UCB_TIER4.value: ("tier 4 primary urban co-operative bank", "ucb tier 4", "tier 4"),
        LenderCategory.STATE_COOP_BANK.value: ("state co-operative bank", "state cooperative bank"),
        LenderCategory.CENTRAL_COOP_BANK.value: ("central co-operative bank", "central cooperative bank"),
        LenderCategory.NBFC_BASE.value: ("nbfc base layer", "nbfc-bl"),
        LenderCategory.NBFC_ML.value: ("nbfc middle layer", "nbfc-ml"),
        LenderCategory.NBFC_UL.value: ("nbfc upper layer", "nbfc-ul"),
        LenderCategory.AIFI.value: ("all india financial institution", "aifi"),
        LenderCategory.CARD_ISSUER.value: ("card issuer", "credit card issuer"),
    },
    "product_type": {
        ProductType.NBFC_PERSONAL.value: ("nbfc personal loan",),
        ProductType.PERSONAL_LOAN.value: ("personal loan",),
        ProductType.GOLD_LOAN.value: ("gold loan",),
        ProductType.BNPL.value: ("buy-now-pay-later", "bnpl"),
        ProductType.CARD_EMI.value: ("credit-card emi", "card emi"),
        ProductType.HOME_LOAN.value: ("home loan",),
        ProductType.OTHER.value: ("other loan product",),
    },
    "facility_type": {
        "term_loan": ("is a term loan", "facility: term loan", "term loan"),
        "cash_credit": ("cash-credit facility", "cash credit"),
        "overdraft": ("overdraft",),
    },
    "disbursement_mode": {
        DisbursementMode.SINGLE.value: ("one disbursement", "single disbursement"),
        DisbursementMode.STAGED.value: ("multiple tranches", "staged disbursement"),
    },
    "repayment_frequency": {
        RepaymentFrequency.MONTHLY.value: ("monthly instalments", "monthly installments", "repaid monthly"),
        RepaymentFrequency.NON_MONTHLY.value: ("non-monthly or irregular", "non-monthly", "quarterly instalments", "weekly instalments", "fortnightly instalments"),
    },
    "renewal_status": {
        RenewalStatus.NOT_RENEWED.value: ("not renewed after sanction", "not renewed"),
        RenewalStatus.RENEWED.value: ("was renewed on", "renewed on"),
    },
    "charges.timing": {
        ChargeTiming.UPFRONT_DEDUCTED.value: ("deducted upfront", "upfront from disbursal", "upfront deducted"),
        ChargeTiming.FINANCED.value: ("financed into the loan", "added to loan amount", "financed"),
        ChargeTiming.RECURRING.value: ("recurs every", "recurring"),
    },
    "penalties.prepayment_charge_basis": {
        PrepaymentChargeBasis.AMOUNT_PREPAID.value: ("amount prepaid", "amount being prepaid"),
    },
    "charges.tax.status": {
        TaxStatus.NOT_APPLICABLE.value: ("no tax applies", "tax not applicable", "no gst"),
        TaxStatus.RATE_STATED.value: ("gst", "tax"),
        TaxStatus.INCLUDED_IN_AMOUNT.value: ("inclusive of gst", "including tax", "included in"),
        TaxStatus.NOT_STATED.value: ("tax not stated",),
    },
}


def _check_categorical_phrase(field_key: str, value: str, quote_norm: str) -> bool:
    mapping = _PHRASE_MAPS.get(field_key)
    if mapping is None:
        return True
    phrases = mapping.get(value)
    if not phrases:
        return False
    # For NBFC personal loan vs generic personal loan: avoid false match
    if field_key == "product_type" and value == ProductType.PERSONAL_LOAN.value:
        if "nbfc personal loan" in quote_norm:
            return False
    if field_key == "disbursement_mode" and value == DisbursementMode.SINGLE.value:
        if "multiple" in quote_norm or "staged" in quote_norm:
            return False
    if field_key == "repayment_frequency" and value == RepaymentFrequency.MONTHLY.value:
        if "non-monthly" in quote_norm or "irregular" in quote_norm:
            return False
    if field_key == "renewal_status" and value == RenewalStatus.RENEWED.value:
        if "not renewed" in quote_norm:
            return False
    return any(p in quote_norm for p in phrases)


def _quote_contains_decimal(quote_norm: str, expected: Decimal) -> bool:
    for raw_tok in _GENERIC_NUM_RE.findall(quote_norm):
        try:
            d = Decimal(raw_tok.replace(",", ""))
        except InvalidOperation:
            continue
        if d.is_finite() and q2(d) == q2(expected):
            return True
    return False


def _quote_contains_date(quote_norm: str, iso_date: str) -> bool:
    return iso_date.casefold() in quote_norm


@dataclass(frozen=True)
class ReconciliationMeta:
    reconciliation: Reconciliation
    field_evidence_status: dict[str, EvidenceStatus]
    r6_emi_precision_d: int | None
    r6_precision_source: str
    r6_parse_status: str


def _collect_engine_leaves(offer: Offer) -> list[tuple[str, Any, str, bool]]:
    """Return list of (dotted_path, value, kind, is_blocking).

    kind in {'num', 'date', 'cat', 'bool'}.
    """
    leaves: list[tuple[str, Any, str, bool]] = [
        ("principal_rs", offer.principal_rs, "num", True),
        ("tenure_months", Decimal(offer.tenure_months), "num", True),
        ("sanction_date", offer.sanction_date.isoformat(), "date", True),
        ("first_emi_date", offer.first_emi_date.isoformat(), "date", True),
        ("facility_type", offer.facility_type, "cat", True),
        ("disbursement_mode", offer.disbursement_mode.value, "cat", True),
        ("repayment_frequency", offer.repayment_frequency.value, "cat", True),
        ("rate.headline_pct", offer.rate.headline_pct, "num", True),
        ("rate.basis", offer.rate.basis.value, "cat", True),
    ]
    if offer.disbursement_date is not None:
        leaves.append(("disbursement_date", offer.disbursement_date.isoformat(), "date", True))
    if offer.moratorium.months > 0:
        leaves.append(("moratorium.months", Decimal(offer.moratorium.months), "num", True))
        leaves.append(("moratorium.treatment", offer.moratorium.treatment.value, "cat", True))

    for i, ch in enumerate(offer.charges):
        if ch.timing is not None:
            leaves.append((f"charges.{i}.timing", ch.timing.value, "cat", True))
        if ch.amount_rs is not None:
            leaves.append((f"charges.{i}.amount_rs", ch.amount_rs, "num", True))
        elif ch.amount_pct is not None:
            leaves.append((f"charges.{i}.amount_pct", ch.amount_pct, "num", True))
        if ch.tax.status == TaxStatus.RATE_STATED and ch.tax.rate_pct is not None:
            leaves.append((f"charges.{i}.tax.rate_pct", ch.tax.rate_pct, "num", True))

    # Non-blocking regulatory classification leaves (tracked for status only)
    for path, val in (
        ("lender_category", offer.lender_category.value),
        ("product_type", offer.product_type.value),
        ("borrower_type", offer.borrower_type.value),
        ("loan_purpose", offer.loan_purpose.value),
        ("rate.rate_type", offer.rate.rate_type.value),
        ("renewal_status", offer.renewal_status.value),
    ):
        leaves.append((path, val, "cat", False))
    return leaves


def _cat_map_key(dotted_path: str) -> str:
    if re.fullmatch(r"charges\.\d+\.timing", dotted_path):
        return "charges.timing"
    if re.fullmatch(r"charges\.\d+\.tax\.status", dotted_path):
        return "charges.tax.status"
    return dotted_path


def _check_quote_in_source(
    item: EvidenceItem,
    normalized_source: str,
    normalized_pages: tuple[str, ...] | None,
) -> tuple[bool, str]:
    q_norm = normalize_text(item.quote)
    if not q_norm:
        return False, "Evidence quote is empty."
    if normalized_pages is not None:
        if item.page is None:
            return False, "PDF evidence quote must cite a page number."
        page_idx = item.page - 1
        if page_idx < 0 or page_idx >= len(normalized_pages):
            return False, f"Cited page {item.page} is out of range for this PDF."
        if q_norm in normalized_pages[page_idx]:
            return True, ""
        # Check if it appears on another page
        for idx, ptext in enumerate(normalized_pages):
            if q_norm in ptext:
                return False, f"Quote not found on page {item.page}; found on page {idx + 1}."
        return False, f"Quote not found in document (cited page {item.page})."
    if q_norm in normalized_source:
        return True, ""
    return False, "Quote not found in source text."


def _reconcile_stated_figures(
    offer: Offer,
    *,
    r6_d: int,
) -> list[ReconIssue]:
    """Run R4–R8 independently when prerequisites hold (§9.7)."""
    issues: list[ReconIssue] = []
    stated = offer.stated
    if stated is None:
        return issues

    # Compute charge totals via canonical engine/charges.py
    net = net_disbursal(offer)
    gst = gst_total(offer)
    amort_p = amortised_principal(offer)

    # R4: Net disbursal
    if stated.net_disbursal_rs is not None:
        if abs(net - stated.net_disbursal_rs) > RS_TOLERANCE:
            issues.append(
                ReconIssue(
                    code=ReconCode.NET_DISBURSAL_MISMATCH,
                    severity=ReconSeverity.BLOCKING,
                    path="stated.net_disbursal_rs",
                    message=(
                        f"Printed net disbursal {fmt_inr(stated.net_disbursal_rs)} differs from "
                        f"computed net disbursal {fmt_inr(net)}."
                    ),
                )
            )

    # R5: GST total
    if stated.gst_rs is not None:
        if abs(gst - stated.gst_rs) > RS_TOLERANCE:
            issues.append(
                ReconIssue(
                    code=ReconCode.GST_MISMATCH,
                    severity=ReconSeverity.BLOCKING,
                    path="stated.gst_rs",
                    message=(
                        f"Printed GST {fmt_inr(stated.gst_rs)} differs from "
                        f"computed disclosed tax {fmt_inr(gst)}."
                    ),
                )
            )

    # Compute flat_i once if needed
    flat_i: Decimal | None = None
    if offer.rate.basis == Basis.FLAT:
        flat_i = equivalent_monthly_rate(offer.rate.headline_pct, offer.tenure_months)

    # R6: Regular EMI (reducing/flat, no moratorium, independent of R8)
    if (
        stated.emi_rs is not None
        and offer.rate.basis in (Basis.REDUCING, Basis.FLAT)
        and offer.moratorium.months == 0
    ):
        reg_emi = compute_regular_emi(offer, flat_i=flat_i)
        delta_tol = Decimal("0.5") * (Decimal(10) ** (-r6_d))
        if abs(reg_emi - stated.emi_rs) > delta_tol:
            issues.append(
                ReconIssue(
                    code=ReconCode.EMI_TOTAL_MISMATCH,
                    severity=ReconSeverity.BLOCKING,
                    path="stated.emi_rs",
                    message=(
                        f"Printed EMI {fmt_inr(stated.emi_rs)} differs from modelled regular EMI "
                        f"{fmt_inr(reg_emi)} (tolerance ₹{delta_tol:f})."
                    ),
                )
            )

    # R7: Simple interest (flat/bullet, no moratorium)
    if (
        stated.total_interest_rs is not None
        and offer.rate.basis in (Basis.FLAT, Basis.BULLET)
        and offer.moratorium.months == 0
    ):
        n = offer.tenure_months
        if offer.rate.basis == Basis.FLAT:
            simple_int = q2(amort_p * offer.rate.headline_pct * Decimal(n) / _TWELVE_HUNDRED)
        else:
            simple_int = q2(Decimal(n) * q2(amort_p * offer.rate.headline_pct / _TWELVE_HUNDRED))
        tol_r7 = RS_TOLERANCE + Decimal(n) * Decimal("0.005")
        if abs(simple_int - stated.total_interest_rs) > tol_r7:
            issues.append(
                ReconIssue(
                    code=ReconCode.SIMPLE_INTEREST_MISMATCH,
                    severity=ReconSeverity.BLOCKING,
                    path="stated.total_interest_rs",
                    message=(
                        f"Printed total interest {fmt_inr(stated.total_interest_rs)} differs from "
                        f"simple-interest total {fmt_inr(simple_int)}."
                    ),
                )
            )

    # R8: Total repayable and total interest (independent of R6)
    if stated.total_repayable_rs is not None or stated.total_interest_rs is not None:
        credit_rows, _ = build_schedule_with_meta(offer, "credit", flat_i=flat_i)
        total_repayable = q2(sum((r.pay_rs for r in credit_rows if r.month >= 1), _ZERO_RS))
        interest_rs = q2(total_repayable - amort_p)

        if stated.total_repayable_rs is not None:
            if abs(total_repayable - stated.total_repayable_rs) > RS_TOLERANCE:
                issues.append(
                    ReconIssue(
                        code=ReconCode.TOTAL_REPAYABLE_MISMATCH,
                        severity=ReconSeverity.BLOCKING,
                        path="stated.total_repayable_rs",
                        message=(
                            f"Printed total repayable {fmt_inr(stated.total_repayable_rs)} differs from "
                            f"computed total repayable {fmt_inr(total_repayable)}."
                        ),
                    )
                )

        if stated.total_interest_rs is not None:
            if abs(interest_rs - stated.total_interest_rs) > RS_TOLERANCE:
                issues.append(
                    ReconIssue(
                        code=ReconCode.TOTAL_REPAYABLE_MISMATCH,
                        severity=ReconSeverity.BLOCKING,
                        path="stated.total_interest_rs",
                        message=(
                            f"Printed total interest {fmt_inr(stated.total_interest_rs)} differs from "
                            f"computed interest {fmt_inr(interest_rs)}."
                        ),
                    )
                )

        if stated.total_repayable_rs is not None and stated.total_interest_rs is not None:
            printed_sum = q2(amort_p + stated.total_interest_rs)
            if abs(stated.total_repayable_rs - printed_sum) > RS_TOLERANCE:
                issues.append(
                    ReconIssue(
                        code=ReconCode.TOTAL_REPAYABLE_MISMATCH,
                        severity=ReconSeverity.BLOCKING,
                        path="stated.total_repayable_rs",
                        message=(
                            f"Printed total repayable {fmt_inr(stated.total_repayable_rs)} differs from "
                            f"amortised principal plus printed interest {fmt_inr(printed_sum)}."
                        ),
                    )
                )

    return issues


def _first_blocking_reason(issues: list[ReconIssue]) -> ReconCode | None:
    blocking = [i for i in issues if i.severity == ReconSeverity.BLOCKING]
    if not blocking:
        return None
    if any(isinstance(i.code, UnsupportedCode) for i in blocking):
        return ReconCode.UNSUPPORTED_STRUCTURE
    for i in blocking:
        if isinstance(i.code, ReconCode):
            return i.code
    return ReconCode.UNSUPPORTED_STRUCTURE


def reconcile_offer(
    offer: Offer,
    *,
    source_text: str | None = None,
    normalized_pages: tuple[str, ...] | None = None,
    evidence: dict[str, EvidenceItem] | None = None,
    prior_issues: list[ReconIssue] | None = None,
    manual_mode: bool = False,
    baseline_evidence_status: dict[str, EvidenceStatus] | None = None,
    confirmed_paths: set[str] | None = None,
    r6_precision_d_override: int | None = None,
    r6_precision_source_override: str | None = None,
) -> ReconciliationMeta:
    """Run full R1–R9 reconciliation and return ReconciliationMeta."""
    issues: list[ReconIssue] = list(prior_issues or [])
    ev_map = evidence or {}
    norm_src = normalize_text(source_text) if source_text is not None else ""
    field_statuses: dict[str, EvidenceStatus] = {}
    confirmed = confirmed_paths or set()

    # Step 1: Evidence checks (R2, R3, R3b, R3c)
    if manual_mode:
        for path, val, _kind, _blocking in _collect_engine_leaves(offer):
            if val != "unknown":
                field_statuses[path] = EvidenceStatus.USER_CORRECTED
    elif baseline_evidence_status is not None:
        # Correction flow: preserve baseline status unless explicitly confirmed
        for path, val, _kind, is_blocking in _collect_engine_leaves(offer):
            if path in confirmed:
                field_statuses[path] = EvidenceStatus.USER_CORRECTED
            else:
                prev = baseline_evidence_status.get(path, EvidenceStatus.MISSING)
                field_statuses[path] = prev
                if is_blocking and val != "unknown" and prev not in (
                    EvidenceStatus.VERIFIED,
                    EvidenceStatus.USER_CORRECTED,
                ):
                    code = {
                        EvidenceStatus.NOT_IN_SOURCE: ReconCode.EVIDENCE_NOT_IN_SOURCE,
                        EvidenceStatus.NUMERIC_MISMATCH: ReconCode.EVIDENCE_VALUE_MISMATCH,
                        EvidenceStatus.UNVERIFIED: ReconCode.EVIDENCE_NOT_VERIFIED,
                    }.get(prev, ReconCode.EVIDENCE_MISSING)
                    issues.append(
                        ReconIssue(
                            code=code,
                            severity=ReconSeverity.BLOCKING,
                            path=path,
                            message=f"Field '{path}' requires explicit user confirmation.",
                        )
                    )
    elif source_text is not None:
        for path, val, kind, is_blocking in _collect_engine_leaves(offer):
            if val == "unknown":
                # Explicit unknown sentinel: routed to R9 (if cash-flow) or review-only (if regulatory)
                field_statuses[path] = EvidenceStatus.MISSING
                continue
            item = ev_map.get(path)
            if item is None:
                field_statuses[path] = EvidenceStatus.MISSING
                if is_blocking:
                    issues.append(
                        ReconIssue(
                            code=ReconCode.EVIDENCE_MISSING,
                            severity=ReconSeverity.BLOCKING,
                            path=path,
                            message=f"No evidence quote provided for '{path}'.",
                        )
                    )
                continue
            in_src, err_msg = _check_quote_in_source(item, norm_src, normalized_pages)
            if not in_src:
                field_statuses[path] = EvidenceStatus.NOT_IN_SOURCE
                if is_blocking:
                    issues.append(
                        ReconIssue(
                            code=ReconCode.EVIDENCE_NOT_IN_SOURCE,
                            severity=ReconSeverity.BLOCKING,
                            path=path,
                            message=err_msg,
                        )
                    )
                continue
            q_norm = normalize_text(item.quote)
            if kind == "num":
                if not _quote_contains_decimal(q_norm, val):
                    field_statuses[path] = EvidenceStatus.NUMERIC_MISMATCH
                    if is_blocking:
                        issues.append(
                            ReconIssue(
                                code=ReconCode.EVIDENCE_VALUE_MISMATCH,
                                severity=ReconSeverity.BLOCKING,
                                path=path,
                                message=f"Evidence quote for '{path}' does not contain matching value.",
                            )
                        )
                    continue
                field_statuses[path] = EvidenceStatus.VERIFIED
            elif kind == "date":
                if not _quote_contains_date(q_norm, val):
                    field_statuses[path] = EvidenceStatus.NUMERIC_MISMATCH
                    if is_blocking:
                        issues.append(
                            ReconIssue(
                                code=ReconCode.EVIDENCE_VALUE_MISMATCH,
                                severity=ReconSeverity.BLOCKING,
                                path=path,
                                message=f"Evidence quote for '{path}' does not contain date {val}.",
                            )
                        )
                    continue
                field_statuses[path] = EvidenceStatus.VERIFIED
            elif kind == "cat":
                if not _check_categorical_phrase(_cat_map_key(path), str(val), q_norm):
                    field_statuses[path] = EvidenceStatus.UNVERIFIED
                    if is_blocking:
                        issues.append(
                            ReconIssue(
                                code=ReconCode.EVIDENCE_NOT_VERIFIED,
                                severity=ReconSeverity.BLOCKING,
                                path=path,
                                message=f"Evidence quote for '{path}' does not unambiguously confirm '{val}'.",
                            )
                        )
                    continue
                field_statuses[path] = EvidenceStatus.VERIFIED
            else:
                field_statuses[path] = EvidenceStatus.VERIFIED
    else:
        # Direct pre-validated Offer (fixture/benchmark mode): treat populated leaves as verified
        for path, val, _kind, _blocking in _collect_engine_leaves(offer):
            field_statuses[path] = (
                EvidenceStatus.VERIFIED if val != "unknown" else EvidenceStatus.MISSING
            )

    # Resolve R6 EMI precision (§9.3)
    if r6_precision_d_override is not None:
        r6_d = r6_precision_d_override
        r6_src = r6_precision_source_override or "override"
        r6_status = "override"
    elif offer.stated is not None and offer.stated.emi_rs is not None and not manual_mode:
        emi_ev = ev_map.get("stated.emi_rs")
        r6_d, r6_status = parse_emi_precision(emi_ev.quote if emi_ev else None, offer.stated.emi_rs)
        r6_src = "quote" if r6_status == "matched" else "fallback"
    else:
        r6_d = 2
        r6_status = "no_quote"
        r6_src = "fallback"

    # Step 2: R9 non-amount-dependent support gates
    r9_raw = collect_support_issues(offer)
    r9_issues: list[ReconIssue] = [
        ReconIssue(code=code, severity=ReconSeverity.BLOCKING, path=path, message=msg)
        for code, path, msg in r9_raw
    ]
    issues.extend(r9_issues)

    # Step 3: Amount-dependent R9 gates & R4–R8 (skipped when R9 already blocks)
    if not r9_issues:
        from asli_rate.config import MAX_CHARGE_SHARE

        if pre_tax_charge_total(offer) > MAX_CHARGE_SHARE * offer.principal_rs:
            issues.append(
                ReconIssue(
                    code=UnsupportedCode.UNSUPPORTED_CHARGE_SHARE_LIMIT,
                    severity=ReconSeverity.BLOCKING,
                    path="charges",
                    message="Total pre-tax charges exceed the supported share of principal.",
                )
            )
        elif net_disbursal(offer) <= _ZERO_RS:
            issues.append(
                ReconIssue(
                    code=UnsupportedCode.UNSUPPORTED_NONPOSITIVE_NET_DISBURSAL,
                    severity=ReconSeverity.BLOCKING,
                    path="charges",
                    message="Upfront charges leave zero or negative net disbursal.",
                )
            )
        else:
            try:
                stated_issues = _reconcile_stated_figures(offer, r6_d=r6_d)
                issues.extend(stated_issues)
            except UnsupportedStructure as exc:
                issues.append(
                    ReconIssue(
                        code=exc.reason_code,
                        severity=ReconSeverity.BLOCKING,
                        path=exc.path,
                        message=exc.message,
                    )
                )

    has_blocking = any(i.severity == ReconSeverity.BLOCKING for i in issues)
    status = ReconStatus.NEEDS_REVIEW if has_blocking else ReconStatus.PASS
    recon = Reconciliation(
        status=status,
        issues=issues,
        draft=offer.model_dump(mode="json"),
        offer=offer,
    )
    return ReconciliationMeta(
        reconciliation=recon,
        field_evidence_status=field_statuses,
        r6_emi_precision_d=r6_d,
        r6_precision_source=r6_src,
        r6_parse_status=r6_status,
    )
