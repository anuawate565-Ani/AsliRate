"""SQLite audit log with retention, hard delete, and privacy sanitization (§15.2, §15.3)."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

from pydantic import BeforeValidator, Field, StrictStr

from asli_rate.config import (
    APR_CONVENTION,
    ENGINE_VERSION,
    MAX_ASLIRATE_APR_ESTIMATE_PCT,
    get_db_path,
    get_retention_days,
)
from asli_rate.domain.enums import EvidenceStatus, SourceKind
from asli_rate.domain.schemas import StrictModel
from asli_rate.extract.envelope import STATED_KEYS, sanitize_stated_dict

_CREATE_SQL = """
CREATE TABLE IF NOT EXISTS audit_log (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at         TEXT    NOT NULL,
  retain_until       TEXT    NOT NULL,
  request_id         TEXT    NOT NULL,
  offer_id           TEXT    NOT NULL,
  is_synthetic       INTEGER NOT NULL CHECK (is_synthetic IN (0,1)),
  text_sha256        TEXT    NOT NULL,
  source_kind        TEXT    NOT NULL CHECK (source_kind IN ('paste','txt','pdf','fixture','manual','user_corrected')),
  extraction_mode    TEXT    NOT NULL CHECK (extraction_mode IN ('offline','live','none')),
  engine_version     TEXT    NOT NULL,
  apr_convention     TEXT    NOT NULL,
  status             TEXT    NOT NULL CHECK (status IN ('ok','needs_review')),
  reason_code        TEXT,
  verdict            TEXT,
  asli_rate_apr_estimate_pct TEXT,
  all_in_cost_rs     TEXT,
  changed_paths_json TEXT,
  input_json         TEXT    NOT NULL,
  result_json        TEXT    NOT NULL,
  session_id         TEXT,
  display_name       TEXT
);
CREATE INDEX IF NOT EXISTS ix_audit_sha ON audit_log (text_sha256);
CREATE INDEX IF NOT EXISTS ix_audit_retain ON audit_log (retain_until);
CREATE INDEX IF NOT EXISTS ix_audit_correction_source ON audit_log (offer_id, text_sha256, source_kind, id);
"""

_CANONICAL_2DP_RE = re.compile(r"^(?:0|[1-9][0-9]*)\.[0-9]{2}$")
_STRIP_KEYS = frozenset({"evidence", "model_confidence", "source_text", "normalized_text", "raw_text", "prompt", "response"})


def validate_canonical_2dp_decimal_string(value: object) -> str:
    if not isinstance(value, str) or _CANONICAL_2DP_RE.fullmatch(value) is None:
        raise ValueError("expected canonical non-negative fixed-point decimal with exactly 2 dp")
    return value


def validate_canonical_apr_pct_string(value: object) -> str:
    s = validate_canonical_2dp_decimal_string(value)
    if Decimal(s) > MAX_ASLIRATE_APR_ESTIMATE_PCT:
        raise ValueError("stated_snapshot.apr_pct exceeds MAX_ASLIRATE_APR_ESTIMATE_PCT")
    return s


CanonicalDecimalString = Annotated[StrictStr, BeforeValidator(validate_canonical_2dp_decimal_string)]
CanonicalAprPctString = Annotated[StrictStr, BeforeValidator(validate_canonical_apr_pct_string)]


class StatedSnapshot(StrictModel):
    emi_rs: CanonicalDecimalString | None
    total_interest_rs: CanonicalDecimalString | None
    total_repayable_rs: CanonicalDecimalString | None
    net_disbursal_rs: CanonicalDecimalString | None
    gst_rs: CanonicalDecimalString | None
    apr_pct: CanonicalAprPctString | None


class CorrectionBaseline(StrictModel):
    offer_id: str
    text_sha256: str
    source_kind: SourceKind
    raw_draft: dict[str, Any]
    stated_snapshot: StatedSnapshot
    reset_clause_present: bool
    field_evidence_status: dict[str, EvidenceStatus]
    r6_emi_precision_d: int | None = Field(None, ge=0, le=2)


def _connect(path: str | None = None) -> sqlite3.Connection:
    db_file = Path(get_db_path(path))
    db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_file))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(path: str | None = None) -> None:
    with _connect(path) as conn:
        conn.executescript(_CREATE_SQL)
        # Additive safe migration for existing local databases (F02 session isolation & display name)
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(audit_log)").fetchall()}
        if "session_id" not in cols:
            conn.execute("ALTER TABLE audit_log ADD COLUMN session_id TEXT")
        if "display_name" not in cols:
            conn.execute("ALTER TABLE audit_log ADD COLUMN display_name TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_audit_session ON audit_log (session_id, id)")
        conn.commit()


def _scrub_obj(obj: Any, *, forbidden_exact: str | None) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k in _STRIP_KEYS or k == "reset_clause_text":
                continue
            out[k] = _scrub_obj(v, forbidden_exact=forbidden_exact)
        return out
    if isinstance(obj, list):
        return [_scrub_obj(x, forbidden_exact=forbidden_exact) for x in obj]
    if isinstance(obj, str):
        if forbidden_exact and forbidden_exact in obj:
            return "[REDACTED_CLAUSE]"
        return obj
    return obj


def _extract_reset_clause(raw_offer: Any) -> tuple[bool, str | None]:
    if not isinstance(raw_offer, dict):
        return False, None
    rate = raw_offer.get("rate")
    if not isinstance(rate, dict):
        return False, None
    clause = rate.get("reset_clause_text")
    if isinstance(clause, str) and clause.strip():
        return True, clause.strip()
    return False, None


def audit_safe_serialize(
    input_obj: dict[str, Any],
    result_obj: dict[str, Any],
    *,
    offer_id: str | None = None,
    text_sha256: str | None = None,
    source_kind: str | None = None,
    field_evidence_status: dict[str, str] | None = None,
    r6_emi_precision_d: int | None = None,
) -> tuple[str, str]:
    """Build canonical audit-safe (input_json, result_json) stripping all source text/evidence/reset wording."""
    reset_present, reset_text = _extract_reset_clause(input_obj)

    sanitized_stated, _ = sanitize_stated_dict(input_obj.get("stated") if isinstance(input_obj, dict) else None)
    stated_snapshot = StatedSnapshot.model_validate(sanitized_stated)

    raw_draft = _scrub_obj(input_obj if isinstance(input_obj, dict) else {}, forbidden_exact=reset_text)
    raw_draft.pop("offer_id", None)
    raw_draft.pop("source", None)
    if "stated" in raw_draft or (isinstance(input_obj, dict) and input_obj.get("stated") is not None):
        raw_draft["stated"] = {k: sanitized_stated[k] for k in STATED_KEYS}

    envelope = {
        "offer_id": offer_id or (input_obj.get("offer_id", "") if isinstance(input_obj, dict) else ""),
        "text_sha256": text_sha256 or "",
        "source_kind": source_kind or "paste",
        "raw_draft": raw_draft,
        "stated_snapshot": stated_snapshot.model_dump(mode="json"),
        "reset_clause_present": reset_present,
        "field_evidence_status": dict(sorted((field_evidence_status or {}).items())),
        "r6_emi_precision_d": r6_emi_precision_d,
    }
    safe_result = _scrub_obj(result_obj, forbidden_exact=reset_text)
    return (
        json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
        json.dumps(safe_result, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
    )


def _now_iso(now: datetime | None = None) -> str:
    dt = now or datetime.now(UTC)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def purge_expired(now: datetime | None = None, path: str | None = None) -> int:
    init_db(path)
    cutoff = _now_iso(now)
    with _connect(path) as conn:
        cur = conn.execute("DELETE FROM audit_log WHERE retain_until <= ?", (cutoff,))
        conn.commit()
        return cur.rowcount


def log_analysis(
    *,
    request_id: str,
    offer_id: str,
    is_synthetic: bool,
    text_sha256: str,
    source_kind: str,
    extraction_mode: str,
    status: str,
    reason_code: str | None,
    verdict: str | None,
    asli_rate_apr_estimate_pct: str | None,
    all_in_cost_rs: str | None,
    changed_paths: list[str] | None,
    confirmed_paths: list[str] | None,
    field_evidence_status: dict[str, str] | None,
    r6_emi_precision_d: int | None,
    input_obj: dict[str, Any],
    result_obj: dict[str, Any],
    session_id: str | None = None,
    display_name: str | None = None,
    now: datetime | None = None,
    path: str | None = None,
) -> int:
    init_db(path)
    base_now = now or datetime.now(UTC)
    if base_now.tzinfo is None:
        base_now = base_now.replace(tzinfo=UTC)
    purge_expired(now=base_now, path=path)

    retention_days = get_retention_days()
    created_at = base_now.astimezone(UTC).isoformat()
    retain_until = (base_now + timedelta(days=retention_days)).astimezone(UTC).isoformat()

    input_json, result_json = audit_safe_serialize(
        input_obj,
        result_obj,
        offer_id=offer_id,
        text_sha256=text_sha256,
        source_kind=source_kind,
        field_evidence_status=field_evidence_status,
        r6_emi_precision_d=r6_emi_precision_d,
    )
    changed_json = (
        json.dumps(sorted(set(changed_paths)), separators=(",", ":"))
        if changed_paths is not None
        else None
    )
    _ = confirmed_paths  # kept in API signature; stored via server-derived changed/status maps

    with _connect(path) as conn:
        cur = conn.execute(
            """
            INSERT INTO audit_log (
              created_at, retain_until, request_id, offer_id, is_synthetic,
              text_sha256, source_kind, extraction_mode, engine_version, apr_convention,
              status, reason_code, verdict, asli_rate_apr_estimate_pct, all_in_cost_rs,
              changed_paths_json, input_json, result_json, session_id, display_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                retain_until,
                request_id,
                offer_id,
                1 if is_synthetic else 0,
                text_sha256,
                source_kind,
                extraction_mode,
                ENGINE_VERSION,
                APR_CONVENTION,
                status,
                reason_code,
                verdict,
                asli_rate_apr_estimate_pct,
                all_in_cost_rs,
                changed_json,
                input_json,
                result_json,
                session_id,
                display_name,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def load_correction_baseline(
    *,
    offer_id: str,
    text_sha256: str,
    now: datetime | None = None,
    path: str | None = None,
) -> CorrectionBaseline | None:
    """Load earliest unexpired non-user_corrected audit row as CorrectionBaseline (§15.2)."""
    init_db(path)
    cutoff = _now_iso(now)
    with _connect(path) as conn:
        row = conn.execute(
            """
            SELECT input_json
            FROM audit_log
            WHERE offer_id = ?
              AND text_sha256 = ?
              AND source_kind != 'user_corrected'
              AND retain_until > ?
            ORDER BY id ASC
            LIMIT 1
            """,
            (offer_id, text_sha256, cutoff),
        ).fetchone()
    if row is None:
        return None
    env = json.loads(row["input_json"])
    return CorrectionBaseline(
        offer_id=env["offer_id"],
        text_sha256=env["text_sha256"],
        source_kind=SourceKind(env["source_kind"]),
        raw_draft=env["raw_draft"],
        stated_snapshot=StatedSnapshot.model_validate(env["stated_snapshot"]),
        reset_clause_present=bool(env["reset_clause_present"]),
        field_evidence_status={
            k: EvidenceStatus(v) for k, v in (env.get("field_evidence_status") or {}).items()
        },
        r6_emi_precision_d=env.get("r6_emi_precision_d"),
    )


def recent(
    limit: int = 20,
    now: datetime | None = None,
    path: str | None = None,
    session_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return recent unexpired audit rows (filtering retain_until > now_utc and optional session_id in SQL)."""
    init_db(path)
    cutoff = _now_iso(now)
    with _connect(path) as conn:
        if session_id is not None:
            rows = conn.execute(
                """
                SELECT id, created_at, retain_until, request_id, offer_id, is_synthetic,
                       text_sha256, source_kind, extraction_mode, engine_version, apr_convention,
                       status, reason_code, verdict, asli_rate_apr_estimate_pct, all_in_cost_rs,
                       changed_paths_json, session_id, display_name
                FROM audit_log
                WHERE retain_until > ?
                  AND session_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (cutoff, session_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, created_at, retain_until, request_id, offer_id, is_synthetic,
                       text_sha256, source_kind, extraction_mode, engine_version, apr_convention,
                       status, reason_code, verdict, asli_rate_apr_estimate_pct, all_in_cost_rs,
                       changed_paths_json, session_id, display_name
                FROM audit_log
                WHERE retain_until > ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (cutoff, limit),
            ).fetchall()
    return [dict(r) for r in rows]


def get_unexpired_row(
    row_id: int,
    now: datetime | None = None,
    path: str | None = None,
    session_id: str | None = None,
) -> dict[str, Any] | None:
    """Return one unexpired sanitized audit row (including result_json/input_json) enforcing optional session isolation."""
    init_db(path)
    cutoff = _now_iso(now)
    with _connect(path) as conn:
        if session_id is not None:
            row = conn.execute(
                """
                SELECT id, created_at, retain_until, request_id, offer_id, is_synthetic,
                       text_sha256, source_kind, extraction_mode, engine_version, apr_convention,
                       status, reason_code, verdict, asli_rate_apr_estimate_pct, all_in_cost_rs,
                       changed_paths_json, input_json, result_json, session_id, display_name
                FROM audit_log
                WHERE id = ?
                  AND retain_until > ?
                  AND session_id = ?
                LIMIT 1
                """,
                (row_id, cutoff, session_id),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT id, created_at, retain_until, request_id, offer_id, is_synthetic,
                       text_sha256, source_kind, extraction_mode, engine_version, apr_convention,
                       status, reason_code, verdict, asli_rate_apr_estimate_pct, all_in_cost_rs,
                       changed_paths_json, input_json, result_json, session_id, display_name
                FROM audit_log
                WHERE id = ?
                  AND retain_until > ?
                LIMIT 1
                """,
                (row_id, cutoff),
            ).fetchone()
    return dict(row) if row is not None else None


def rename_row(
    row_id: int,
    display_name: str,
    *,
    session_id: str | None = None,
    path: str | None = None,
) -> bool:
    """Rename a saved analysis without altering any calculated results or financial inputs."""
    cleaned = display_name.strip()[:120]
    if not cleaned:
        raise ValueError("Display name cannot be empty.")
    init_db(path)
    with _connect(path) as conn:
        if session_id is not None:
            cur = conn.execute(
                "UPDATE audit_log SET display_name = ? WHERE id = ? AND session_id = ?",
                (cleaned, row_id, session_id),
            )
        else:
            cur = conn.execute(
                "UPDATE audit_log SET display_name = ? WHERE id = ?",
                (cleaned, row_id),
            )
        conn.commit()
        return cur.rowcount > 0


def delete_row(
    row_id: int,
    path: str | None = None,
    session_id: str | None = None,
) -> bool:
    init_db(path)
    with _connect(path) as conn:
        if session_id is not None:
            cur = conn.execute(
                "DELETE FROM audit_log WHERE id = ? AND session_id = ?",
                (row_id, session_id),
            )
        else:
            cur = conn.execute("DELETE FROM audit_log WHERE id = ?", (row_id,))
        conn.commit()
        return cur.rowcount > 0


def delete_all(path: str | None = None, session_id: str | None = None) -> int:
    init_db(path)
    with _connect(path) as conn:
        if session_id is not None:
            cur = conn.execute("DELETE FROM audit_log WHERE session_id = ?", (session_id,))
            count = cur.rowcount
            conn.commit()
            return count
        cur = conn.execute("DELETE FROM audit_log")
        count = cur.rowcount
        conn.commit()
        conn.execute("VACUUM")
    return count
