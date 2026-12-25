"""Extraction envelope parsing, R0 schema validation, R1 unknown-field filter (§8.6, §9.7, §9.9)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError

from asli_rate.config import MAX_ASLIRATE_APR_ESTIMATE_PCT
from asli_rate.domain.enums import ReconCode, ReconSeverity
from asli_rate.domain.schemas import ExtractionEnvelope, Offer, ReconIssue

STATED_KEYS: tuple[str, ...] = (
    "emi_rs",
    "total_interest_rs",
    "total_repayable_rs",
    "net_disbursal_rs",
    "gst_rs",
    "apr_pct",
)

_HARMLESS_PII_KEY_TOKENS: tuple[str, ...] = (
    "name",
    "address",
    "phone",
    "mobile",
    "email",
    "pan",
    "aadhaar",
    "aadhar",
    "account",
    "customer",
    "applicant",
    "borrower_name",
    "cif",
    "kyc",
    "dob",
    "birth",
    "city",
    "state",
    "pin",
    "pincode",
    "zip",
    "contact",
)

_FINANCIAL_KEY_TOKENS: tuple[str, ...] = (
    "amount",
    "fee",
    "charge",
    "tax",
    "gst",
    "rate",
    "apr",
    "emi",
    "interest",
    "principal",
    "disburs",
    "repay",
    "tenure",
    "moratorium",
    "penalty",
    "penal",
    "bounce",
    "late",
    "prepay",
    "foreclos",
    "insurance",
    "collateral",
    "auction",
    "cost",
    "payment",
    "instalment",
    "installment",
    "date",
    "schedule",
    "tranche",
    "cadence",
    "frequency",
    "basis",
    "reset",
    "promo",
    "cliff",
    "step",
)

_ALLOWED_OFFER_KEYS: frozenset[str] = frozenset(Offer.model_fields.keys())
_CANONICAL_RAW_DEC_RE = re.compile(r"^(?:0|[1-9][0-9]*)(?:\.[0-9]{1,2})?$")


@dataclass(frozen=True)
class EnvelopeParseResult:
    envelope: ExtractionEnvelope | None
    cleaned_offer: dict[str, Any] | None
    dropped_pii_count: int
    issues: list[ReconIssue]


def sanitize_stated_dict(raw_stated: Any) -> tuple[dict[str, str | None], list[ReconIssue]]:
    """Total sanitizer for stated.* snapshot (§9.9 R0 implementation contract).

    Accepts only finite non-negative decimal strings with 0–2 fractional digits
    (no grouping commas, leading plus, exponent, whitespace, float, bool).
    Enforces 0.00 <= apr_pct <= MAX_ASLIRATE_APR_ESTIMATE_PCT.
    """
    issues: list[ReconIssue] = []
    out: dict[str, str | None] = {k: None for k in STATED_KEYS}
    if raw_stated is None:
        return out, issues
    if not isinstance(raw_stated, dict):
        issues.append(
            ReconIssue(
                code=ReconCode.SCHEMA_INVALID,
                severity=ReconSeverity.BLOCKING,
                path="stated",
                message="Printed stated figures must be an object.",
            )
        )
        return out, issues

    for key in STATED_KEYS:
        if key not in raw_stated or raw_stated[key] is None:
            out[key] = None
            continue
        val = raw_stated[key]
        if isinstance(val, (bool, float, list, dict)) or not isinstance(val, str):
            issues.append(
                ReconIssue(
                    code=ReconCode.SCHEMA_INVALID,
                    severity=ReconSeverity.BLOCKING,
                    path=f"stated.{key}",
                    message=f"Invalid stated.{key} value; cleared in draft snapshot.",
                )
            )
            continue
        # Reject surrounding whitespace, commas, signs, exponents, >2 dp, redundant leading zeros
        if _CANONICAL_RAW_DEC_RE.fullmatch(val) is None:
            issues.append(
                ReconIssue(
                    code=ReconCode.SCHEMA_INVALID,
                    severity=ReconSeverity.BLOCKING,
                    path=f"stated.{key}",
                    message=f"Invalid decimal format for stated.{key}; cleared in draft snapshot.",
                )
            )
            continue
        try:
            d = Decimal(val)
        except InvalidOperation:
            issues.append(
                ReconIssue(
                    code=ReconCode.SCHEMA_INVALID,
                    severity=ReconSeverity.BLOCKING,
                    path=f"stated.{key}",
                    message=f"Invalid decimal value for stated.{key}; cleared in draft snapshot.",
                )
            )
            continue
        if not d.is_finite() or d < Decimal("0"):
            issues.append(
                ReconIssue(
                    code=ReconCode.SCHEMA_INVALID,
                    severity=ReconSeverity.BLOCKING,
                    path=f"stated.{key}",
                    message=f"Invalid stated.{key} value; cleared in draft snapshot.",
                )
            )
            continue
        if key == "apr_pct" and d > MAX_ASLIRATE_APR_ESTIMATE_PCT:
            issues.append(
                ReconIssue(
                    code=ReconCode.SCHEMA_INVALID,
                    severity=ReconSeverity.BLOCKING,
                    path="stated.apr_pct",
                    message="stated.apr_pct exceeds the supported maximum domain.",
                )
            )
            continue
        out[key] = f"{d.quantize(Decimal('0.01')):f}"

    return out, issues


def _classify_unknown_key(key: str) -> str:
    """Return 'financial' (blocking) or 'pii_harmless' (warning, dropped)."""
    low = key.casefold()
    if any(tok in low for tok in _FINANCIAL_KEY_TOKENS):
        return "financial"
    if any(tok in low for tok in _HARMLESS_PII_KEY_TOKENS):
        return "pii_harmless"
    # Conservative: unknown non-PII keys are blocking
    return "financial"


def filter_unknown_offer_keys(
    raw_offer: dict[str, Any],
) -> tuple[dict[str, Any], int, list[ReconIssue]]:
    """Apply R1: drop harmless PII-like keys (counting only); block financial unknowns."""
    cleaned: dict[str, Any] = {}
    dropped_count = 0
    issues: list[ReconIssue] = []

    for key, val in raw_offer.items():
        if key in _ALLOWED_OFFER_KEYS:
            cleaned[key] = val
            continue
        cls = _classify_unknown_key(key)
        if cls == "pii_harmless":
            dropped_count += 1
        else:
            issues.append(
                ReconIssue(
                    code=ReconCode.UNKNOWN_FIELD_DROPPED,
                    severity=ReconSeverity.BLOCKING,
                    path=key,
                    message="An unrecognised financial or timing field was present and requires review.",
                )
            )

    if dropped_count > 0:
        issues.append(
            ReconIssue(
                code=ReconCode.UNKNOWN_FIELD_DROPPED,
                severity=ReconSeverity.WARNING,
                path="",
                message=f"Dropped {dropped_count} non-financial metadata field(s).",
            )
        )

    return cleaned, dropped_count, issues


def parse_envelope_json(raw_json: str) -> EnvelopeParseResult:
    """Parse JSON with parse_float=Decimal and validate ExtractionEnvelope (R0, R1)."""
    try:
        payload = json.loads(raw_json, parse_float=Decimal)
    except (json.JSONDecodeError, ValueError):
        return EnvelopeParseResult(
            envelope=None,
            cleaned_offer=None,
            dropped_pii_count=0,
            issues=[
                ReconIssue(
                    code=ReconCode.SCHEMA_INVALID,
                    severity=ReconSeverity.BLOCKING,
                    path="",
                    message="Extraction output is not valid JSON.",
                )
            ],
        )
    return parse_envelope_dict(payload)


def parse_envelope_dict(payload: Any) -> EnvelopeParseResult:
    """Validate an already-parsed envelope dict (R0, R1)."""
    if not isinstance(payload, dict):
        return EnvelopeParseResult(
            envelope=None,
            cleaned_offer=None,
            dropped_pii_count=0,
            issues=[
                ReconIssue(
                    code=ReconCode.SCHEMA_INVALID,
                    severity=ReconSeverity.BLOCKING,
                    path="",
                    message="Extraction envelope must be a JSON object.",
                )
            ],
        )

    try:
        envelope = ExtractionEnvelope.model_validate(payload)
    except ValidationError:
        return EnvelopeParseResult(
            envelope=None,
            cleaned_offer=None,
            dropped_pii_count=0,
            issues=[
                ReconIssue(
                    code=ReconCode.SCHEMA_INVALID,
                    severity=ReconSeverity.BLOCKING,
                    path="",
                    message="Extraction envelope failed schema validation.",
                )
            ],
        )

    cleaned_offer, dropped_count, r1_issues = filter_unknown_offer_keys(envelope.offer)
    return EnvelopeParseResult(
        envelope=envelope,
        cleaned_offer=cleaned_offer,
        dropped_pii_count=dropped_count,
        issues=r1_issues,
    )
