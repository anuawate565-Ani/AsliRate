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

# Exact boundary-aware numeric grammar from §9.3 (linear-time, non-overlapping whitespace)
_NUM_TOKEN = r"(?:\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_VALID_INT_GROUP_RE = re.compile(r"^(?:\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+|\d+)$")
_RAW_NUM_SPAN_RE = re.compile(r"(?<![\d,])\d[\d,]*(?:\.\d+)?(?!(?:\.\d|\d))")
_CURR = r"(?:(?:rs\.?|inr|₹)\s*)?"
_EMI_LABEL = r"(?:emis?|equated\s+monthly\s+instal?lments?)"
_EMI_CONNECTOR = r"(?:\s+(?:of|is|are|amounting\s+to)\s+|\s*[:=]\s*|\s+)"
_NUM_END = r"(?!(?:\.\d|,\d|\d))"
_EMI_FORM_A_RE = re.compile(
    rf"\b{_EMI_LABEL}\b(?:\s+(?:amount|value))?{_EMI_CONNECTOR}{_CURR}(?<![\d,])(?P<num>{_NUM_TOKEN}){_NUM_END}",
    re.IGNORECASE,
)
_EMI_FORM_B_RE = re.compile(
    rf"{_CURR}(?<![\d,])(?P<num>{_NUM_TOKEN}){_NUM_END}(?:\s+(?:per\s+month|monthly))?\s+{_EMI_LABEL}\b",
    re.IGNORECASE,
)
_EMI_CONTEXT_LABEL_RE = re.compile(rf"\b{_EMI_LABEL}\b", re.IGNORECASE)
_GENERIC_NUM_RE = re.compile(rf"(?<![\d,])({_NUM_TOKEN}){_NUM_END}")

# --- Bounded, conservative source-consistency detectors ---
_LINE_SPLIT_RE = re.compile(r"[\r\n;]+")
_FX_SYMBOL_RE = re.compile(
    r"(?:(?:US|A|C|S|NZ|HK)\$|\$|€|£|¥)\s*\d[\d,]*(?:\.\d+)?(?!(?:\.\d|\d))"
)
_FX_CODE_WORDS = (
    r"USD|EUR|GBP|JPY|AUD|CAD|SGD|CHF|AED|SAR|CNY|RMB|HKD|NZD|"
    r"SEK|NOK|DKK|ZAR|KRW|MYR|THB|QAR|KWD|BHD|OMR"
)
_FX_CODE_BEFORE_NUM_RE = re.compile(
    rf"(?<![A-Za-z])(?:{_FX_CODE_WORDS})(?![A-Za-z])\s*[:=]?\s*\d[\d,]*(?:\.\d+)?(?!(?:\.\d|\d))",
    re.IGNORECASE,
)
_FX_NUM_BEFORE_CODE_RE = re.compile(
    rf"(?<![\d,])\d[\d,]*(?:\.\d+)?(?!(?:\.\d|\d))\s*(?<![A-Za-z])(?:{_FX_CODE_WORDS})(?![A-Za-z])",
    re.IGNORECASE,
)
_FX_PHRASE_RE = re.compile(
    rf"\b(?:payable|denominated|repayable|repaid|billed|charged|settled|invoiced)\s+in\s+"
    rf"(?:foreign\s+currency|us\s+dollars?|dollars?|euros?|pounds?(?:\s+sterling)?|"
    rf"british\s+pounds?|japanese\s+yen|dirhams?|riyals?|swiss\s+francs?|{_FX_CODE_WORDS})\b",
    re.IGNORECASE,
)
_FX_WORD_AMT_RE = re.compile(
    r"(?<![\d,])\d[\d,]*(?:\.\d+)?(?!(?:\.\d|\d))\s*"
    r"(?:us\s+dollars?|dollars?|euros?|pounds?\s+sterling|british\s+pounds?|"
    r"japanese\s+yen|dirhams?|riyals?|swiss\s+francs?)\b",
    re.IGNORECASE,
)

# Contractual interest-rate candidate detection (R3d AMBIGUOUS_RATE)
_RATE_PCT_NUM = r"(?P<num>\d+(?:\.\d+)?)\s*(?:%|per\s+cent|percent)"
_RATE_UNIT = r"(?P<unit>p\.?\s*a\.?|per\s+annum|annual(?:ly)?|p\.?\s*m\.?|per\s+month|monthly|flat|reducing)"
_RATE_LABEL_RE = re.compile(
    rf"(?:(?:advertised|stated|contractual|effective|applicable|revised|reset|floating|fixed|"
    rf"borrowing|nominal|reducing(?:\s+balance)?|flat|coupon|interest)\s+(?:interest\s+)?rate|"
    rf"rate\s+of\s+interest|\broi\b|reset\s+to|interest\s+at|interest\s+@)"
    rf"\s*(?:is|of|at|:|=|-)?\s*{_RATE_PCT_NUM}(?:\s*{_RATE_UNIT})?",
    re.IGNORECASE,
)
_RATE_UNIT_RE = re.compile(
    rf"(?<![\d.]){_RATE_PCT_NUM}\s*{_RATE_UNIT}",
    re.IGNORECASE,
)
_RATE_RANGE_RE = re.compile(
    r"(?<![\d.])(?P<lo>\d+(?:\.\d+)?)\s*(?:%|per\s+cent|percent)?\s*(?:to|[-–—])\s*"
    r"(?P<hi>\d+(?:\.\d+)?)\s*(?:%|per\s+cent|percent)(?:\s*(?P<unit>p\.?\s*a\.?|per\s+annum|annual(?:ly)?|p\.?\s*m\.?|per\s+month|monthly))?",
    re.IGNORECASE,
)
_NON_CONTRACTUAL_RATE_PREFIX_RE = re.compile(
    r"\b(?:apr|annual\s+percentage\s+rate|gst|tax|vat|tds|cess|"
    r"processing\s+(?:fee|charge)|origination\s+fee|admin(?:istrative)?\s+fee|"
    r"documentation\s+(?:fee|charge)|stamp\s+duty|commission|brokerage|"
    r"insurance|valuation|legal|prepay(?:ment)?|foreclos(?:ure)?|pre-?closure|"
    r"part-?payment|late(?:\s+payment)?|penal(?:ty)?|bounce|overdue|default|"
    r"ltv|loan[- ]to[- ]value|margin|cashback|discount|rebate|subsidy|down\s+payment)\b",
    re.IGNORECASE,
)
_MONTHLY_UNIT_RE = re.compile(r"^(?:p\.?\s*m\.?|per\s+month|monthly)$", re.IGNORECASE)
_ANNUAL_UNIT_RE = re.compile(r"^(?:p\.?\s*a\.?|per\s+annum|annual(?:ly)?)$", re.IGNORECASE)

# Zero-charge & penalty contradiction patterns
_CHARGE_KIND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "processing_fee",
        re.compile(
            r"\b(?:processing|origination|application|admin(?:istrative)?|convenience|login)\s+(?:fees?|charges?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "insurance",
        re.compile(
            r"\b(?:insurance\s+(?:premium|charges?|fees?)|credit\s+shield|credit\s+life|loan\s+insurance)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "other_charge",
        re.compile(
            r"\b(?:documentation|legal|valuation|cersai|cibil|technical|platform|service|onboarding|file|account\s+opening|disbursal|maintenance|joining|annual)\s+(?:fees?|charges?)\b|\bstamp\s+duty\b",
            re.IGNORECASE,
        ),
    ),
)
_PENALTY_PATTERNS: dict[str, tuple[re.Pattern[str], str]] = {
    "penalties.bounce_charge_rs": (
        re.compile(r"\b(?:bounce|dishonou?r|nach\s+return|ecs\s+return)\s+(?:charges?|fees?)\b", re.IGNORECASE),
        "rs",
    ),
    "penalties.late_charge_rs": (
        re.compile(r"\b(?:late(?:\s+payment)?|overdue|penal(?:ty)?)\s+(?:charges?|fees?)\b", re.IGNORECASE),
        "rs",
    ),
    "penalties.late_charge_pct_per_month": (
        re.compile(r"\b(?:late(?:\s+payment)?|overdue|penal(?:ty)?)\s+(?:charges?|fees?|interest)\b", re.IGNORECASE),
        "pct",
    ),
    "penalties.prepayment_charge_pct": (
        re.compile(r"\b(?:pre-?pay(?:ment)?|foreclos(?:ure)?|pre-?closure|part-?payment)\s+(?:charges?|fees?|penalt(?:y|ies))\b", re.IGNORECASE),
        "pct",
    ),
    "penalties.prepayment_charge_amount_rs": (
        re.compile(r"\b(?:pre-?pay(?:ment)?|foreclos(?:ure)?|pre-?closure|part-?payment)\s+(?:charges?|fees?|penalt(?:y|ies))\b", re.IGNORECASE),
        "rs",
    ),
}
_INR_AMT_RE = re.compile(
    r"(?:rs\.?|inr|₹)\s*(?P<num>\d[\d,]*(?:\.\d+)?)(?!(?:\.\d|\d))",
    re.IGNORECASE,
)
_PCT_AMT_RE = re.compile(r"(?<![\d.])(?P<num>\d+(?:\.\d+)?)\s*(?:%|per\s+cent|percent)", re.IGNORECASE)
_TAX_LINE_PREFIX_RE = re.compile(r"^\s*(?:gst|tax|printed\s+gst|printed\s+net|printed\s+emi|printed\s+apr|total\s+amount|total\s+interest)\b", re.IGNORECASE)
_ZERO_WORD_RE = re.compile(r"\b(?:nil|none|waived|zero|no\s+(?:separate\s+)?(?:fixed\s+)?(?:processing|origination|application|admin|documentation|legal|valuation|insurance|bounce|late|overdue|penal|pre-?pay(?:ment)?|foreclos(?:ure)?|pre-?closure|part-?payment|service|platform|file|joining|annual|hidden)\s+(?:fees?|charges?|penalt(?:y|ies))|no\s+fees?|no\s+charges?|fee[- ]free|charge[- ]free)\b", re.IGNORECASE)
_ZERO_TAX_ONLY_RE = re.compile(r"\bno\s+tax\s+applies\b", re.IGNORECASE)


def _is_valid_grouping(raw_tok: str) -> bool:
    int_part = raw_tok.split(".", 1)[0]
    if "," not in int_part:
        return True
    return _VALID_INT_GROUP_RE.fullmatch(int_part) is not None


def _norm_for_emi(text: str) -> str:
    # Normalize Unicode spaces and currency spelling without rewriting digits or separators
    s = re.sub(r"[\u00a0\u2007\u202f]+", " ", text)
    s = re.sub(r"\brupees\b", "Rs", s, flags=re.IGNORECASE)
    return s


def _normalize_nfkc_preserve_case(raw: str) -> str:
    import unicodedata

    return " ".join(unicodedata.normalize("NFKC", raw).split())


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

    # Detect malformed comma grouping adjacent to an EMI label in O(n) time
    has_invalid_grouping = False
    for m in _RAW_NUM_SPAN_RE.finditer(norm):
        raw_num = m.group(0)
        if "," in raw_num and not _is_valid_grouping(raw_num):
            start, end = m.span()
            window = norm[max(0, start - 25) : min(len(norm), end + 25)]
            if _EMI_CONTEXT_LABEL_RE.search(window):
                has_invalid_grouping = True

    spans: dict[tuple[int, int], str] = {}
    for pattern in (_EMI_FORM_A_RE, _EMI_FORM_B_RE):
        for m in pattern.finditer(norm):
            tok = m.group("num")
            if _is_valid_grouping(tok):
                spans[m.span("num")] = tok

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


def _detect_foreign_currency_obligations(source_text: str) -> list[ReconIssue]:
    """Detect non-INR currency payment obligations in source text (linear-time, conservative)."""
    if not source_text:
        return []
    text = _normalize_nfkc_preserve_case(source_text)
    if (
        _FX_SYMBOL_RE.search(text)
        or _FX_CODE_BEFORE_NUM_RE.search(text)
        or _FX_NUM_BEFORE_CODE_RE.search(text)
        or _FX_PHRASE_RE.search(text)
        or _FX_WORD_AMT_RE.search(text)
    ):
        return [
            ReconIssue(
                code=ReconCode.UNSUPPORTED_STRUCTURE,
                severity=ReconSeverity.BLOCKING,
                path="",
                message="Source document references a non-INR (foreign-currency) payment obligation; AsliRate supports INR-only loans.",
            )
        ]
    return []


def _parse_rate_decimal(raw: str) -> Decimal | None:
    try:
        d = Decimal(raw)
    except InvalidOperation:
        return None
    if not d.is_finite() or d < Decimal("0") or d > Decimal("1000"):
        return None
    return d


def _annualize_rate(val: Decimal, unit: str | None) -> Decimal:
    if unit and _MONTHLY_UNIT_RE.fullmatch(unit.strip()):
        return (val * Decimal("12")).quantize(Decimal("0.0001"))
    return val.quantize(Decimal("0.0001"))


def _local_prefix_is_non_contractual(clause: str, match_start: int) -> bool:
    prefix = clause[max(0, match_start - 48) : match_start]
    # Keep check bounded to the immediate sub-clause after the last comma/paren/colon break?
    # Keep commas when phrases like "late payment, penal" exist; split only at sentence/conjunction breaks.
    parts = re.split(r"[.(?!]|\b(?:while|whereas|and|but|however)\b", prefix, flags=re.IGNORECASE)
    tail = parts[-1] if parts else prefix
    return _NON_CONTRACTUAL_RATE_PREFIX_RE.search(tail) is not None


def _detect_ambiguous_rate_candidates(
    source_text: str,
    offer: Offer,
    *,
    rate_confirmed: bool = False,
) -> list[ReconIssue]:
    """Detect conflicting contractual interest-rate candidates (R3d AMBIGUOUS_RATE)."""
    if not source_text or rate_confirmed:
        return []

    candidates: set[Decimal] = set()
    # Split on line/semicolon boundaries for bounded O(n) local analysis
    for raw_clause in _LINE_SPLIT_RE.split(source_text):
        clause = " ".join(raw_clause.split())
        if not clause:
            continue
        matched_spans: list[tuple[int, int]] = []

        # 1. Explicit rate ranges (e.g. "12% to 16% p.a.")
        for m in _RATE_RANGE_RE.finditer(clause):
            if _local_prefix_is_non_contractual(clause, m.start()):
                continue
            unit = m.group("unit")
            # Only treat a bare range as interest rate if it has a unit or explicit rate label nearby
            prefix = clause[max(0, m.start() - 40) : m.start()]
            if not unit and not re.search(r"\b(?:interest|rate|roi|coupon)\b", prefix, re.IGNORECASE):
                continue
            lo_val = _parse_rate_decimal(m.group("lo"))
            hi_val = _parse_rate_decimal(m.group("hi"))
            if lo_val is not None:
                candidates.add(_annualize_rate(lo_val, unit))
            if hi_val is not None:
                candidates.add(_annualize_rate(hi_val, unit))
            matched_spans.append(m.span())

        # 2. Labelled rate mentions (e.g. "interest rate: 12.00%", "ROI 14.5%", "reset to 15%")
        for m in _RATE_LABEL_RE.finditer(clause):
            if _local_prefix_is_non_contractual(clause, m.start()):
                continue
            num_start, num_end = m.span("num")
            if any(s <= num_start and num_end <= e for s, e in matched_spans):
                continue
            val = _parse_rate_decimal(m.group("num"))
            if val is not None:
                candidates.add(_annualize_rate(val, m.group("unit")))
                matched_spans.append((num_start, num_end))

        # 3. Unit-qualified rate mentions (e.g. "12.00% p.a.", "1.5% per month", "10.5% flat")
        for m in _RATE_UNIT_RE.finditer(clause):
            if _local_prefix_is_non_contractual(clause, m.start()):
                continue
            num_start, num_end = m.span("num")
            if any(s <= num_start and num_end <= e for s, e in matched_spans):
                continue
            val = _parse_rate_decimal(m.group("num"))
            if val is not None:
                candidates.add(_annualize_rate(val, m.group("unit")))
                matched_spans.append((num_start, num_end))

    if len(candidates) > 1:
        sorted_rates = ", ".join(f"{r.normalize():f}%" for r in sorted(candidates))
        return [
            ReconIssue(
                code=ReconCode.AMBIGUOUS_RATE,
                severity=ReconSeverity.BLOCKING,
                path="rate.headline_pct",
                message=(
                    f"Source document contains conflicting contractual interest-rate candidates "
                    f"({sorted_rates}). Confirm the applicable rate."
                ),
            )
        ]

    if len(candidates) == 1:
        only = next(iter(candidates))
        headline = offer.rate.headline_pct.quantize(Decimal("0.0001"))
        if only != headline:
            return [
                ReconIssue(
                    code=ReconCode.AMBIGUOUS_RATE,
                    severity=ReconSeverity.BLOCKING,
                    path="rate.headline_pct",
                    message=(
                        f"Extracted headline rate ({headline.normalize():f}%) does not match the "
                        f"contractual interest rate stated in the document ({only.normalize():f}%)."
                    ),
                )
            ]

    return []


def _extract_positive_amounts(clause: str) -> tuple[bool, bool]:
    """Return (has_positive_rs, has_positive_pct) in a single clause."""
    has_pos_rs = False
    has_pos_pct = False
    for m in _INR_AMT_RE.finditer(clause):
        tok = m.group("num")
        if _is_valid_grouping(tok):
            try:
                if Decimal(tok.replace(",", "")) > Decimal("0"):
                    has_pos_rs = True
            except InvalidOperation:
                pass
    for m in _PCT_AMT_RE.finditer(clause):
        try:
            if Decimal(m.group("num")) > Decimal("0"):
                has_pos_pct = True
        except InvalidOperation:
            pass
    return has_pos_rs, has_pos_pct


def _detect_zero_charge_contradictions(
    source_text: str,
    offer: Offer,
    *,
    confirmed_paths: set[str] | None = None,
) -> list[ReconIssue]:
    """Detect zero-charge / zero-penalty contradictions against the source document."""
    if not source_text:
        return []
    confirmed = confirmed_paths or set()
    issues: list[ReconIssue] = []

    charge_pos_seen: dict[str, bool] = {}
    charge_zero_seen: dict[str, bool] = {}
    penalty_pos_seen: dict[str, tuple[bool, bool]] = {}  # path -> (rs, pct)
    penalty_zero_seen: dict[str, tuple[bool, bool]] = {}  # path -> (rs, pct)

    for raw_clause in _LINE_SPLIT_RE.split(source_text):
        clause = " ".join(raw_clause.split())
        if not clause:
            continue
        if _TAX_LINE_PREFIX_RE.search(clause) or _ZERO_TAX_ONLY_RE.search(clause):
            continue

        has_pos_rs, has_pos_pct = _extract_positive_amounts(clause)
        # Skip tax percentages when evaluating a fee clause that explicitly mentions GST/tax rate
        if has_pos_pct and re.search(r"\b(?:gst|tax)\b\s*(?:at|of|:)?\s*\d", clause, re.IGNORECASE):
            has_pos_pct = False
        has_zero_word = _ZERO_WORD_RE.search(clause) is not None
        has_explicit_zero_rs = (
            re.search(r"(?:rs\.?|inr|₹)\s*0+(?:\.0+)?(?!(?:\.\d|\d))", clause, re.IGNORECASE) is not None
        )
        has_explicit_zero_pct = (
            re.search(r"\b0+(?:\.0+)?\s*(?:%|per\s+cent|percent)", clause, re.IGNORECASE) is not None
        )
        mentions_fixed_only_zero = bool(
            has_zero_word and re.search(r"\b(?:fixed|flat\s+rupee|rupee)\b", clause, re.IGNORECASE)
        )
        mentions_pct_only_zero = bool(
            has_zero_word and re.search(r"\b(?:percent(?:age)?)\b", clause, re.IGNORECASE)
        )

        # Charges (avoid matching penalty clauses as regular charges)
        is_penalty_clause = any(pat.search(clause) for pat, _ in _PENALTY_PATTERNS.values())
        if not is_penalty_clause:
            for kind, pat in _CHARGE_KIND_PATTERNS:
                if pat.search(clause):
                    if has_pos_rs or has_pos_pct:
                        charge_pos_seen[kind] = True
                    elif has_zero_word or has_explicit_zero_rs or has_explicit_zero_pct:
                        charge_zero_seen[kind] = True

        # Penalties (unit-aware so "no separate fixed late fee" never contradicts a 3% late rate)
        for path, (pat, unit) in _PENALTY_PATTERNS.items():
            if not pat.search(clause):
                continue
            prev_rs, prev_pct = penalty_pos_seen.get(path, (False, False))
            if has_pos_rs or has_pos_pct:
                penalty_pos_seen[path] = (prev_rs or has_pos_rs, prev_pct or has_pos_pct)
            else:
                z_rs = has_explicit_zero_rs or (
                    has_zero_word and not mentions_pct_only_zero
                )
                z_pct = has_explicit_zero_pct or (
                    has_zero_word and not mentions_fixed_only_zero
                )
                if z_rs or z_pct:
                    pz_rs, pz_pct = penalty_zero_seen.get(path, (False, False))
                    penalty_zero_seen[path] = (pz_rs or z_rs, pz_pct or z_pct)

    # 1. Self-contradictory zero vs positive fee claims in the source document
    for kind in sorted(set(charge_pos_seen) & set(charge_zero_seen)):
        issues.append(
            ReconIssue(
                code=ReconCode.EVIDENCE_VALUE_MISMATCH,
                severity=ReconSeverity.BLOCKING,
                path="charges",
                message=f"Source document contains contradictory zero and positive '{kind}' statements.",
            )
        )

    # 2. Unaccounted or zeroed-out charges relative to source document
    for kind in sorted(charge_pos_seen):
        matching_charges = [c for c in offer.charges if c.kind.value == kind]
        if not matching_charges:
            if "charges" not in confirmed:
                issues.append(
                    ReconIssue(
                        code=ReconCode.EVIDENCE_VALUE_MISMATCH,
                        severity=ReconSeverity.BLOCKING,
                        path="charges",
                        message=(
                            f"Source document discloses a positive '{kind}' charge that is missing "
                            f"from the extracted charge list."
                        ),
                    )
                )
        else:
            all_zero = all(
                (c.amount_rs is not None and c.amount_rs == Decimal("0"))
                or (c.amount_pct is not None and c.amount_pct == Decimal("0"))
                for c in matching_charges
            )
            if all_zero and "charges" not in confirmed:
                issues.append(
                    ReconIssue(
                        code=ReconCode.EVIDENCE_VALUE_MISMATCH,
                        severity=ReconSeverity.BLOCKING,
                        path="charges",
                        message=(
                            f"Extracted '{kind}' charge is zero, contradicting a positive charge "
                            f"stated in the source document."
                        ),
                    )
                )

    # 3. Penalty zero-vs-positive contradictions
    pen = offer.penalties
    penalty_values: dict[str, Decimal | None] = {
        "penalties.bounce_charge_rs": pen.bounce_charge_rs,
        "penalties.late_charge_rs": pen.late_charge_rs,
        "penalties.late_charge_pct_per_month": pen.late_charge_pct_per_month,
        "penalties.prepayment_charge_pct": pen.prepayment_charge_pct,
        "penalties.prepayment_charge_amount_rs": pen.prepayment_charge_amount_rs,
    }
    for path in sorted(penalty_pos_seen):
        pos_rs, pos_pct = penalty_pos_seen[path]
        unit = _PENALTY_PATTERNS[path][1]
        unit_pos = pos_rs if unit == "rs" else pos_pct
        if not unit_pos:
            continue
        pz_rs, pz_pct = penalty_zero_seen.get(path, (False, False))
        unit_zero = pz_rs if unit == "rs" else pz_pct
        if unit_zero:
            issues.append(
                ReconIssue(
                    code=ReconCode.EVIDENCE_VALUE_MISMATCH,
                    severity=ReconSeverity.BLOCKING,
                    path=path,
                    message=f"Source document contains contradictory zero and positive statements for '{path}'.",
                )
            )
        val = penalty_values[path]
        if val is not None and val == Decimal("0") and path not in confirmed:
            issues.append(
                ReconIssue(
                    code=ReconCode.EVIDENCE_VALUE_MISMATCH,
                    severity=ReconSeverity.BLOCKING,
                    path=path,
                    message=f"Extracted '{path}' is zero, contradicting a positive charge stated in the source document.",
                )
            )

    return issues


def reconcile_offer(
    offer: Offer,
    *,
    source_text: str | None = None,
    normalized_pages: tuple[str, ...] | None = None,
    evidence: dict[str, EvidenceItem] | None = None,
    prior_issues: list[ReconIssue] | None = None,
    manual_mode: bool = False,
    baseline_evidence_status: dict[str, EvidenceStatus] | None = None,
    baseline_blocking_issues: list[ReconIssue] | None = None,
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

    # Step 1: Evidence checks (R2, R3, R3b, R3c, R3d, zero-charge, foreign-currency)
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
        # Preserve non-leaf/unresolved baseline blocking issues (e.g. AMBIGUOUS_RATE, foreign-currency,
        # unknown financial fields, zero-charge contradictions) so unrelated edits never clear them.
        for b_issue in baseline_blocking_issues or []:
            if b_issue.code == ReconCode.AMBIGUOUS_RATE and "rate.headline_pct" in confirmed:
                continue
            if b_issue.code == ReconCode.SCHEMA_INVALID:
                # Schema validation is re-run on the corrected Offer itself
                continue
            if b_issue.code in (
                ReconCode.EVIDENCE_MISSING,
                ReconCode.EVIDENCE_NOT_IN_SOURCE,
                ReconCode.EVIDENCE_VALUE_MISMATCH,
                ReconCode.EVIDENCE_NOT_VERIFIED,
            ) and b_issue.path in confirmed:
                continue
            if b_issue.code == ReconCode.EVIDENCE_VALUE_MISMATCH and b_issue.path in (
                "charges",
                "penalties.bounce_charge_rs",
                "penalties.late_charge_rs",
                "penalties.late_charge_pct_per_month",
                "penalties.prepayment_charge_pct",
                "penalties.prepayment_charge_amount_rs",
            ):
                # Keep unresolved contradictions unless explicitly confirmed at that path
                if b_issue.path in confirmed:
                    continue
                issues.append(b_issue)
                continue
            if b_issue.code in (
                ReconCode.AMBIGUOUS_RATE,
                ReconCode.UNKNOWN_FIELD_DROPPED,
                ReconCode.UNSUPPORTED_STRUCTURE,
            ):
                issues.append(b_issue)
    elif source_text is not None:
        # Source-level consistency gates: foreign currency, ambiguous rates, zero-charge contradictions
        issues.extend(_detect_foreign_currency_obligations(source_text))
        issues.extend(
            _detect_ambiguous_rate_candidates(
                source_text,
                offer,
                rate_confirmed=("rate.headline_pct" in confirmed),
            )
        )
        issues.extend(
            _detect_zero_charge_contradictions(
                source_text,
                offer,
                confirmed_paths=confirmed,
            )
        )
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
