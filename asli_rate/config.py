"""AsliRate configuration constants (§8.2) and environment loading."""

from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from asli_rate.constants import (
    APR_CONVENTION,
    COMPARE_APR_TIE_PP,
    COMPARE_PRINCIPAL_TOLERANCE_RS,
    COMPARE_TIE_RS,
    DECIMAL_CONTEXT_PRECISION,
    ENGINE_VERSION,
    EVIDENCE_MAX_CHARS,
    EXCESS_AMBER_PP,
    EXCESS_RED_PP,
    FIRST_PERIOD_MAX_DAYS,
    FIRST_PERIOD_MIN_DAYS,
    FLAT_RATE_BRACKET_TOLERANCE,
    FLAT_RATE_MAX_ITERATIONS,
    IDENTITY_TOLERANCE,
    IRR_MAX_ITERATIONS,
    IRR_RATE_BRACKET_TOLERANCE,
    KFS_APPLIES_FROM,
    LATE_CHARGE_HIGH_PCT,
    LEGACY_PREPAY_CUTOFF,
    MAX_API_BODY_BYTES,
    MAX_ASLIRATE_APR_ESTIMATE_PCT,
    MAX_CHARGES,
    MAX_CHARGE_SHARE,
    MAX_PDF_PAGES,
    MAX_TEXT_CHARS,
    MAX_UPLOAD_BYTES,
    MORATORIUM_MAX_MONTHS,
    PREPAY_BUSINESS_SMALL_CAP_RS,
    PREPAY_DIRECTIONS_EFFECTIVE,
    PREPAY_LOCKIN_MAX_MONTHS,
    PRINCIPAL_MAX_RS,
    PRINCIPAL_MIN_RS,
    PROCESSING_AMBER_MAX_PCT,
    PROCESSING_INFO_MAX_PCT,
    RS_TOLERANCE,
    SCANNED_PDF_MIN_CHARS_PER_PAGE,
    SCENARIO_EVENT_MAX,
    SCENARIO_PENALTY_GAP_PP,
    SCHEMA_VERSION,
    STATED_APR_DIFFERS_TOLERANCE_PP,
    TENURE_MAX_MONTHS,
    TENURE_MIN_MONTHS,
    UPFRONT_AMBER_MAX_PCT,
    UPFRONT_INFO_MAX_PCT,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "fixtures"
OFFERS_DIR = FIXTURES_DIR / "offers"
DOCUMENTS_DIR = FIXTURES_DIR / "documents"
CACHE_PATH = FIXTURES_DIR / "cache" / "extraction_cache.json"
META_PATH = FIXTURES_DIR / "meta.json"
DEFAULT_DB_PATH = str(REPO_ROOT / "data" / "asli_rate.db")
DEFAULT_LOG_PATH = str(REPO_ROOT / "logs" / "asli_rate.log")

RETENTION_DAYS_MIN = 1
RETENTION_DAYS_MAX = 365
DEFAULT_RETENTION_DAYS = 30


def get_retention_days() -> int:
    raw = os.environ.get("ASLIRATE_AUDIT_RETENTION_DAYS", str(DEFAULT_RETENTION_DAYS)).strip()
    try:
        days = int(raw)
    except ValueError as exc:
        raise ValueError(
            f"ASLIRATE_AUDIT_RETENTION_DAYS must be an integer between {RETENTION_DAYS_MIN} and {RETENTION_DAYS_MAX}"
        ) from exc
    if not (RETENTION_DAYS_MIN <= days <= RETENTION_DAYS_MAX):
        raise ValueError(
            f"ASLIRATE_AUDIT_RETENTION_DAYS must be between {RETENTION_DAYS_MIN} and {RETENTION_DAYS_MAX}"
        )
    return days


def get_db_path(override: str | None = None) -> str:
    if override:
        return override
    return os.environ.get("ASLIRATE_DB", DEFAULT_DB_PATH)


def is_gemini_key_present() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def get_gemini_model() -> str | None:
    val = os.environ.get("GEMINI_MODEL", "").strip()
    return val or None


def resolve_mode(*, force_offline: bool = False) -> str:
    if force_offline or os.environ.get("ASLIRATE_OFFLINE", "").strip() == "1":
        return "offline"
    if is_gemini_key_present() and get_gemini_model():
        return "live"
    return "offline"


def get_api_host() -> str:
    return os.environ.get("ASLIRATE_API_HOST", "127.0.0.1").strip() or "127.0.0.1"


def get_env() -> str:
    return os.environ.get("ASLIRATE_ENV", "prod").strip().lower()


__all__ = [
    "APR_CONVENTION",
    "CACHE_PATH",
    "COMPARE_APR_TIE_PP",
    "COMPARE_PRINCIPAL_TOLERANCE_RS",
    "COMPARE_TIE_RS",
    "DECIMAL_CONTEXT_PRECISION",
    "DEFAULT_DB_PATH",
    "DEFAULT_LOG_PATH",
    "DEFAULT_RETENTION_DAYS",
    "DOCUMENTS_DIR",
    "ENGINE_VERSION",
    "EVIDENCE_MAX_CHARS",
    "EXCESS_AMBER_PP",
    "EXCESS_RED_PP",
    "FIRST_PERIOD_MAX_DAYS",
    "FIRST_PERIOD_MIN_DAYS",
    "FIXTURES_DIR",
    "FLAT_RATE_BRACKET_TOLERANCE",
    "FLAT_RATE_MAX_ITERATIONS",
    "IDENTITY_TOLERANCE",
    "IRR_MAX_ITERATIONS",
    "IRR_RATE_BRACKET_TOLERANCE",
    "KFS_APPLIES_FROM",
    "LATE_CHARGE_HIGH_PCT",
    "LEGACY_PREPAY_CUTOFF",
    "MAX_API_BODY_BYTES",
    "MAX_ASLIRATE_APR_ESTIMATE_PCT",
    "MAX_CHARGES",
    "MAX_CHARGE_SHARE",
    "MAX_PDF_PAGES",
    "MAX_TEXT_CHARS",
    "MAX_UPLOAD_BYTES",
    "META_PATH",
    "MORATORIUM_MAX_MONTHS",
    "OFFERS_DIR",
    "PREPAY_BUSINESS_SMALL_CAP_RS",
    "PREPAY_DIRECTIONS_EFFECTIVE",
    "PREPAY_LOCKIN_MAX_MONTHS",
    "PRINCIPAL_MAX_RS",
    "PRINCIPAL_MIN_RS",
    "PROCESSING_AMBER_MAX_PCT",
    "PROCESSING_INFO_MAX_PCT",
    "REPO_ROOT",
    "RETENTION_DAYS_MAX",
    "RETENTION_DAYS_MIN",
    "RS_TOLERANCE",
    "SCANNED_PDF_MIN_CHARS_PER_PAGE",
    "SCENARIO_EVENT_MAX",
    "SCENARIO_PENALTY_GAP_PP",
    "SCHEMA_VERSION",
    "STATED_APR_DIFFERS_TOLERANCE_PP",
    "TENURE_MAX_MONTHS",
    "TENURE_MIN_MONTHS",
    "UPFRONT_AMBER_MAX_PCT",
    "UPFRONT_INFO_MAX_PCT",
    "get_api_host",
    "get_db_path",
    "get_env",
    "get_gemini_model",
    "get_retention_days",
    "is_gemini_key_present",
    "resolve_mode",
]
