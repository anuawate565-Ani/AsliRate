"""In-process service facade used by CLI, API, and UI (§13.1)."""

from __future__ import annotations

import json
import time
import uuid
from decimal import Decimal
from typing import Any, Literal

from pydantic import ValidationError

from asli_rate.config import (
    MAX_TEXT_CHARS,
    META_PATH,
    OFFERS_DIR,
    resolve_mode,
)
from asli_rate.domain.enums import (
    EvidenceStatus,
    IngestCode,
    ProductType,
    ReconCode,
    ReconSeverity,
    ReconStatus,
    SourceKind,
    UnsupportedCode,
)
from asli_rate.domain.schemas import (
    AnalyzeResponse,
    Comparison,
    FixtureInfo,
    Offer,
    Reconciliation,
    ReconIssue,
    Stress,
)
from asli_rate.engine.analyze import analyze_offer
from asli_rate.engine.compare import compare as engine_compare
from asli_rate.engine.errors import IrrError, UnsupportedStructure
from asli_rate.engine.scenario import validate_scenario as engine_validate_scenario
from asli_rate.extract.cache import lookup_cache
from asli_rate.extract.envelope import (
    STATED_KEYS,
    EnvelopeParseResult,
    parse_envelope_dict,
    sanitize_stated_dict,
)
from asli_rate.extract.gemini_client import ExtractionTransportError, TextModelCaller, extract_with_retry
from asli_rate.extract.ingest import (
    IngestError,
    ingest_file,
    ingest_text,
    manual_offer_fingerprint,
)
from asli_rate.extract.reconcile import (
    ReconciliationMeta,
    _collect_engine_leaves,
    reconcile_offer,
    resolve_manual_emi_precision,
)
from asli_rate.logging_setup import configure_logging
from asli_rate.services import storage

_logger = configure_logging()


class UnknownFixture(ValueError):
    """Requested fixture stem does not exist."""


class NotCached(ValueError):
    """Offline text hash was not found in the synthetic cache."""


class ExtractionFailed(RuntimeError):
    """Live extraction failed after retry."""


class UnsupportedFile(ValueError):
    """Unsupported file type or scanned PDF."""


class TooLarge(ValueError):
    """Input exceeds configured size or page limits."""


class NeedsReview(ValueError):
    """Offer did not reconcile; cannot be compared."""


class InvalidScenario(ValueError):
    """Scenario bounds invalid for the offer."""


class InvalidManualOffer(ValueError):
    """Manual offer payload or precision parameter is invalid."""


class ConsentRequired(ValueError):
    """Live extraction called without explicit user consent."""


class CorrectionConflict(ValueError):
    """Original correction baseline missing/expired or protected fields changed."""


def _new_request_id() -> str:
    return uuid.uuid4().hex


def _load_meta() -> dict[str, Any]:
    return json.loads(META_PATH.read_text(encoding="utf-8"))


def list_fixtures() -> list[FixtureInfo]:
    """Return metadata for all 13 bundled synthetic sample offers."""
    meta = _load_meta()
    items: list[FixtureInfo] = []
    for stem in sorted(meta["fixtures"].keys()):
        raw = json.loads((OFFERS_DIR / f"{stem}.json").read_text(encoding="utf-8"))
        items.append(
            FixtureInfo(
                stem=stem,
                lender_name=raw.get("lender_name", "Not stated in document"),
                product_type=ProductType(raw.get("product_type", ProductType.UNKNOWN.value)),
                synthetic=True,
            )
        )
    return items


def load_fixture_offer(stem: str, *, stress: Stress | None = None) -> Offer:
    """Load raw fixture JSON, optionally inject Stress, and validate Offer."""
    meta = _load_meta()
    if stem not in meta["fixtures"]:
        raise UnknownFixture("Unknown fixture identifier.")
    path = OFFERS_DIR / f"{stem}.json"
    if not path.exists():
        raise UnknownFixture("Unknown fixture identifier.")
    raw = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    if stress is not None:
        raw["stress"] = stress.model_dump(mode="python")
    return Offer.model_validate(raw)


def load_fixture_offer_with_overrides(stem: str, *, stress: Stress | None = None) -> Offer:
    """Load fixture Offer and apply meta.json printed_overrides (used by run_fixture and API compare)."""
    meta_doc = _load_meta()
    if stem not in meta_doc["fixtures"]:
        raise UnknownFixture("Unknown fixture identifier.")
    fmeta = meta_doc["fixtures"][stem]
    effective_stress = stress
    if effective_stress is None and fmeta.get("scenario"):
        effective_stress = Stress.model_validate(fmeta["scenario"])
    offer = load_fixture_offer(stem, stress=effective_stress)
    overrides = fmeta.get("printed_overrides") or {}
    if overrides:
        data = offer.model_dump(mode="python")
        data["stated"] = {**(data.get("stated") or {}), **overrides}
        offer = Offer.model_validate(data)
    return offer


def get_fixture_meta(stem: str) -> dict[str, Any]:
    """Return meta.json entry for a synthetic fixture stem."""
    meta_doc = _load_meta()
    if stem not in meta_doc["fixtures"]:
        raise UnknownFixture("Unknown fixture identifier.")
    return dict(meta_doc["fixtures"][stem])


def get_fixture_text(stem: str) -> str:
    """Read the bundled synthetic document text for a fixture stem."""
    meta_doc = _load_meta()
    if stem not in meta_doc["fixtures"]:
        raise UnknownFixture("Unknown fixture identifier.")
    doc_path = OFFERS_DIR.parent / "documents" / f"{stem}.txt"
    if not doc_path.exists():
        raise UnknownFixture("Fixture document file not found.")
    return doc_path.read_text(encoding="utf-8")


def get_transient_evidence_rows(
    offer: Offer,
    *,
    source_text: str | None = None,
    normalized_pages: tuple[str, ...] | None = None,
    manual_mode: bool = False,
) -> list[dict[str, Any]]:
    """Build transient in-memory evidence display rows for the UI (§14.2 item 8).

    Never persists source text or evidence quotes to SQLite or logs.
    """
    from asli_rate.extract.ingest import ingest_text as _ingest_text

    ev_map = {}
    if not manual_mode and source_text is not None:
        doc = _ingest_text(source_text, source_kind=SourceKind.PASTE)
        hit = lookup_cache(doc.text_sha256)
        if hit is not None:
            pr = parse_envelope_dict(hit.envelope)
            if pr.envelope is not None:
                ev_map = pr.envelope.evidence

    rmeta = reconcile_offer(
        offer,
        source_text=source_text if (not manual_mode and source_text is not None and ev_map) else None,
        normalized_pages=normalized_pages,
        evidence=ev_map if ev_map else None,
        manual_mode=manual_mode,
    )
    rows: list[dict[str, Any]] = []
    for path, val, _kind, is_blocking in _collect_engine_leaves(offer):
        ev = ev_map.get(path)
        status = rmeta.field_evidence_status.get(path, EvidenceStatus.MISSING)
        source_label = "entered by you" if manual_mode else ("printed" if ev is not None else "derived / fixture")
        rows.append(
            {
                "path": path,
                "value": str(val),
                "source_label": source_label,
                "status": status.value,
                "quote": ev.quote if ev is not None else None,
                "page": ev.page if ev is not None else None,
                "required": is_blocking,
            }
        )
    return rows


def validate_scenario(offer: Offer) -> None:
    try:
        engine_validate_scenario(offer)
    except ValueError as exc:
        raise InvalidScenario("Scenario bounce count exceeds offer tenure.") from exc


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


def _finalize_from_recon(
    *,
    offer_id: str,
    text_sha256: str,
    source_kind: SourceKind,
    extraction_mode: Literal["offline", "live", "none"],
    is_synthetic: bool,
    meta: ReconciliationMeta,
    request_id: str,
    start_ns: int,
    changed_paths: list[str] | None = None,
    confirmed_paths: list[str] | None = None,
    db_path: str | None = None,
    session_id: str | None = None,
    display_name: str | None = None,
) -> AnalyzeResponse:
    recon = meta.reconciliation
    analysis = None
    reason_code: ReconCode | None = None
    status: Literal["ok", "needs_review"] = "needs_review"

    if recon.status == ReconStatus.PASS and recon.offer is not None:
        try:
            validate_scenario(recon.offer)
            analysis = analyze_offer(recon.offer)
            status = "ok"
            reason_code = None
        except UnsupportedStructure as exc:
            issue = ReconIssue(
                code=exc.reason_code,
                severity=ReconSeverity.BLOCKING,
                path=exc.path,
                message=exc.message,
            )
            recon = Reconciliation(
                status=ReconStatus.NEEDS_REVIEW,
                issues=[*recon.issues, issue],
                draft=recon.draft,
                offer=recon.offer,
            )
            status = "needs_review"
            reason_code = ReconCode.UNSUPPORTED_STRUCTURE
        except IrrError as exc:
            if exc.code == "NO_BRACKET":
                ucode = UnsupportedCode.UNSUPPORTED_NEGATIVE_IRR
            elif exc.code == "OUT_OF_SUPPORTED_RANGE":
                ucode = UnsupportedCode.UNSUPPORTED_APR_RANGE
            else:
                raise
            issue = ReconIssue(
                code=ucode,
                severity=ReconSeverity.BLOCKING,
                path="",
                message=str(exc),
            )
            recon = Reconciliation(
                status=ReconStatus.NEEDS_REVIEW,
                issues=[*recon.issues, issue],
                draft=recon.draft,
                offer=recon.offer,
            )
            status = "needs_review"
            reason_code = ReconCode.UNSUPPORTED_STRUCTURE
    else:
        reason_code = _first_blocking_reason(recon.issues)

    # Enforce strict invariant (§8.8)
    assert (status == "ok") == (recon.status == ReconStatus.PASS) == (analysis is not None)

    resp = AnalyzeResponse(
        status=status,
        reason_code=reason_code,
        reconciliation=recon,
        analysis=analysis,
    )

    input_obj = recon.draft if isinstance(recon.draft, dict) else {}
    result_obj = resp.model_dump(mode="json")
    storage.log_analysis(
        request_id=request_id,
        offer_id=offer_id,
        is_synthetic=is_synthetic,
        text_sha256=text_sha256,
        source_kind=source_kind.value,
        extraction_mode=extraction_mode,
        status=status,
        reason_code=reason_code.value if reason_code is not None else None,
        verdict=analysis.verdict.value if analysis is not None else None,
        asli_rate_apr_estimate_pct=(
            f"{analysis.asli_rate_apr_estimate_pct:f}" if analysis is not None else None
        ),
        all_in_cost_rs=f"{analysis.all_in_cost_rs:f}" if analysis is not None else None,
        changed_paths=changed_paths,
        confirmed_paths=confirmed_paths,
        field_evidence_status={k: v.value for k, v in meta.field_evidence_status.items()},
        r6_emi_precision_d=meta.r6_emi_precision_d,
        input_obj=input_obj,
        result_obj=result_obj,
        session_id=session_id,
        display_name=display_name,
        path=db_path,
    )

    duration_ms = int((time.monotonic_ns() - start_ns) / 1_000_000)
    _logger.info(
        "analysis_completed",
        extra={
            "event": "analysis_completed",
            "request_id": request_id,
            "offer_id": offer_id,
            "status": status,
            "reason_code": reason_code.value if reason_code else None,
            "duration_ms": duration_ms,
            "mode": extraction_mode,
        },
    )
    return resp


def _handle_r0_draft(
    *,
    raw_offer: dict[str, Any],
    offer_id: str,
    text_sha256: str,
    source_kind: SourceKind,
    extraction_mode: Literal["offline", "live", "none"],
    is_synthetic: bool,
    prior_issues: list[ReconIssue],
    request_id: str,
    start_ns: int,
    db_path: str | None = None,
    session_id: str | None = None,
    display_name: str | None = None,
) -> AnalyzeResponse:
    """Persist a total, audit-safe R0 SCHEMA_INVALID draft and return HTTP 200 needs_review (§9.9)."""
    safe_draft = dict(raw_offer)
    sanitized_stated, stated_issues = sanitize_stated_dict(raw_offer.get("stated"))
    if "stated" in raw_offer or any(v is not None for v in sanitized_stated.values()):
        safe_draft["stated"] = sanitized_stated
    safe_draft["offer_id"] = offer_id
    safe_draft["source"] = {"kind": source_kind.value, "text_sha256": text_sha256}

    all_issues = [*prior_issues, *stated_issues]
    if not any(i.code == ReconCode.SCHEMA_INVALID for i in all_issues):
        all_issues.append(
            ReconIssue(
                code=ReconCode.SCHEMA_INVALID,
                severity=ReconSeverity.BLOCKING,
                path="",
                message="Extracted offer failed schema validation.",
            )
        )

    recon = Reconciliation(
        status=ReconStatus.NEEDS_REVIEW,
        issues=all_issues,
        draft=safe_draft,
        offer=None,
    )
    resp = AnalyzeResponse(
        status="needs_review",
        reason_code=ReconCode.SCHEMA_INVALID,
        reconciliation=recon,
        analysis=None,
    )
    storage.log_analysis(
        request_id=request_id,
        offer_id=offer_id,
        is_synthetic=is_synthetic,
        text_sha256=text_sha256,
        source_kind=source_kind.value,
        extraction_mode=extraction_mode,
        status="needs_review",
        reason_code=ReconCode.SCHEMA_INVALID.value,
        verdict=None,
        asli_rate_apr_estimate_pct=None,
        all_in_cost_rs=None,
        changed_paths=None,
        confirmed_paths=None,
        field_evidence_status={},
        r6_emi_precision_d=None,
        input_obj=safe_draft,
        result_obj=resp.model_dump(mode="json"),
        session_id=session_id,
        display_name=display_name,
        path=db_path,
    )
    duration_ms = int((time.monotonic_ns() - start_ns) / 1_000_000)
    _logger.info(
        "analysis_completed",
        extra={
            "event": "analysis_completed",
            "request_id": request_id,
            "offer_id": offer_id,
            "status": "needs_review",
            "reason_code": ReconCode.SCHEMA_INVALID.value,
            "duration_ms": duration_ms,
            "mode": extraction_mode,
        },
    )
    return resp


def _run_from_envelope(
    *,
    parse_result: EnvelopeParseResult,
    offer_id: str,
    source_text: str,
    normalized_pages: tuple[str, ...] | None,
    text_sha256: str,
    source_kind: SourceKind,
    extraction_mode: Literal["offline", "live"],
    is_synthetic: bool,
    scenario: Stress | None,
    request_id: str,
    start_ns: int,
    db_path: str | None = None,
    session_id: str | None = None,
    display_name: str | None = None,
) -> AnalyzeResponse:
    if parse_result.dropped_pii_count > 0:
        _logger.info(
            "r1_pii_dropped",
            extra={
                "event": "r1_pii_dropped",
                "request_id": request_id,
                "dropped_key_count": parse_result.dropped_pii_count,
            },
        )

    if parse_result.envelope is None or parse_result.cleaned_offer is None:
        return _handle_r0_draft(
            raw_offer={},
            offer_id=offer_id,
            text_sha256=text_sha256,
            source_kind=source_kind,
            extraction_mode=extraction_mode,
            is_synthetic=is_synthetic,
            prior_issues=parse_result.issues,
            request_id=request_id,
            start_ns=start_ns,
            db_path=db_path,
            session_id=session_id,
            display_name=display_name,
        )

    raw_offer = dict(parse_result.cleaned_offer)
    raw_offer["offer_id"] = offer_id
    raw_offer["source"] = {"kind": source_kind.value, "text_sha256": text_sha256}
    if scenario is not None:
        raw_offer["stress"] = scenario.model_dump(mode="python")
    else:
        raw_offer.pop("stress", None)

    try:
        offer = Offer.model_validate(raw_offer)
    except ValidationError:
        return _handle_r0_draft(
            raw_offer=raw_offer,
            offer_id=offer_id,
            text_sha256=text_sha256,
            source_kind=source_kind,
            extraction_mode=extraction_mode,
            is_synthetic=is_synthetic,
            prior_issues=parse_result.issues,
            request_id=request_id,
            start_ns=start_ns,
            db_path=db_path,
            session_id=session_id,
            display_name=display_name,
        )

    meta = reconcile_offer(
        offer,
        source_text=source_text,
        normalized_pages=normalized_pages,
        evidence=parse_result.envelope.evidence,
        prior_issues=parse_result.issues,
    )
    return _finalize_from_recon(
        offer_id=offer.offer_id,
        text_sha256=text_sha256,
        source_kind=source_kind,
        extraction_mode=extraction_mode,
        is_synthetic=is_synthetic,
        meta=meta,
        request_id=request_id,
        start_ns=start_ns,
        db_path=db_path,
        session_id=session_id,
        display_name=display_name,
    )


def run_fixture(
    stem: str,
    *,
    scenario: Stress | None = None,
    request_id: str | None = None,
    db_path: str | None = None,
    session_id: str | None = None,
    display_name: str | None = None,
) -> AnalyzeResponse:
    """Analyze a bundled synthetic offer using its meta.json scenario preset."""
    req_id = request_id or _new_request_id()
    start_ns = time.monotonic_ns()
    meta_doc = _load_meta()
    if stem not in meta_doc["fixtures"]:
        raise UnknownFixture("Unknown fixture identifier.")
    fmeta = meta_doc["fixtures"][stem]
    preset = fmeta.get("scenario")
    effective_stress = scenario
    if effective_stress is None and preset:
        effective_stress = Stress.model_validate(preset)

    offer = load_fixture_offer(stem, stress=effective_stress)
    # Attach printed_overrides as stated figures only if present on fixture
    overrides = fmeta.get("printed_overrides") or {}
    if overrides:
        data = offer.model_dump(mode="python")
        data["stated"] = {**(data.get("stated") or {}), **overrides}
        offer = Offer.model_validate(data)

    # Deterministic synthetic sha for fixture mode
    doc_path = OFFERS_DIR.parent / "documents" / f"{stem}.txt"
    if doc_path.exists():
        from asli_rate.extract.ingest import text_sha256 as calc_sha

        sha = calc_sha(doc_path.read_text(encoding="utf-8"))
    else:
        sha = manual_offer_fingerprint(offer.model_dump(mode="python"))

    data = offer.model_dump(mode="python")
    data["source"] = {"kind": SourceKind.FIXTURE.value, "text_sha256": sha}
    offer = Offer.model_validate(data)

    rmeta = reconcile_offer(offer)
    return _finalize_from_recon(
        offer_id=offer.offer_id,
        text_sha256=sha,
        source_kind=SourceKind.FIXTURE,
        extraction_mode="offline",
        is_synthetic=True,
        meta=rmeta,
        request_id=req_id,
        start_ns=start_ns,
        db_path=db_path,
        session_id=session_id,
        display_name=display_name or offer.lender_name,
    )


def run_text(
    text: str,
    *,
    mode: Literal["offline", "live"] | None = None,
    live_consent: bool = False,
    scenario: Stress | None = None,
    live_caller: TextModelCaller | None = None,
    request_id: str | None = None,
    db_path: str | None = None,
    session_id: str | None = None,
    display_name: str | None = None,
) -> AnalyzeResponse:
    """Ingest, extract (offline cache or consent-gated live), reconcile, and analyze text."""
    req_id = request_id or _new_request_id()
    start_ns = time.monotonic_ns()
    if len(text) > MAX_TEXT_CHARS:
        raise TooLarge(f"Text exceeds the maximum length of {MAX_TEXT_CHARS} characters.")

    try:
        doc = ingest_text(text, source_kind=SourceKind.PASTE)
    except IngestError as exc:
        if exc.code == IngestCode.TOO_LARGE:
            raise TooLarge(exc.message) from exc
        raise ValueError(exc.message) from exc

    eff_mode: Literal["offline", "live"] = mode if mode is not None else resolve_mode()  # type: ignore[assignment]
    if eff_mode == "offline":
        hit = lookup_cache(doc.text_sha256)
        if hit is None:
            raise NotCached("Text is not in the bundled synthetic cache. Enter terms manually.")
        parse_result = parse_envelope_dict(hit.envelope)
        return _run_from_envelope(
            parse_result=parse_result,
            offer_id=hit.fixture,
            source_text=doc.raw_text,
            normalized_pages=None,
            text_sha256=doc.text_sha256,
            source_kind=SourceKind.PASTE,
            extraction_mode="offline",
            is_synthetic=True,
            scenario=scenario,
            request_id=req_id,
            start_ns=start_ns,
            db_path=db_path,
            session_id=session_id,
            display_name=display_name,
        )

    if not live_consent:
        raise ConsentRequired("Explicit consent is required before sending text to Gemini.")
    try:
        parse_result = extract_with_retry(doc.raw_text, caller=live_caller)
    except ExtractionTransportError as exc:
        _logger.warning(
            "extraction_failed",
            extra={"event": "extraction_failed", "request_id": req_id, "error_code": "EXTRACTION_FAILED"},
        )
        raise ExtractionFailed("Live extraction failed after retry.") from exc

    offer_id = f"offer_{uuid.uuid4().hex}"
    return _run_from_envelope(
        parse_result=parse_result,
        offer_id=offer_id,
        source_text=doc.raw_text,
        normalized_pages=None,
        text_sha256=doc.text_sha256,
        source_kind=SourceKind.PASTE,
        extraction_mode="live",
        is_synthetic=False,
        scenario=scenario,
        request_id=req_id,
        start_ns=start_ns,
        db_path=db_path,
        session_id=session_id,
        display_name=display_name,
    )


def run_file(
    data: bytes,
    filename: str,
    *,
    mode: Literal["offline", "live"] | None = None,
    live_consent: bool = False,
    scenario: Stress | None = None,
    live_caller: TextModelCaller | None = None,
    request_id: str | None = None,
    db_path: str | None = None,
    session_id: str | None = None,
    display_name: str | None = None,
) -> AnalyzeResponse:
    """Ingest uploaded .txt or text-based .pdf bytes in memory and run analysis."""
    req_id = request_id or _new_request_id()
    start_ns = time.monotonic_ns()
    try:
        doc = ingest_file(data, filename)
    except IngestError as exc:
        _logger.warning(
            "ingest_rejected",
            extra={"event": "ingest_rejected", "request_id": req_id, "reason_code": exc.code.value},
        )
        if exc.code == IngestCode.TOO_LARGE:
            raise TooLarge(exc.message) from exc
        if exc.code in (IngestCode.UNSUPPORTED_FILE, IngestCode.UNSUPPORTED_SCANNED_PDF):
            raise UnsupportedFile(exc.message) from exc
        raise ValueError(exc.message) from exc

    eff_mode: Literal["offline", "live"] = mode if mode is not None else resolve_mode()  # type: ignore[assignment]
    if eff_mode == "offline":
        hit = lookup_cache(doc.text_sha256)
        if hit is None:
            raise NotCached("Document is not in the bundled synthetic cache. Enter terms manually.")
        parse_result = parse_envelope_dict(hit.envelope)
        return _run_from_envelope(
            parse_result=parse_result,
            offer_id=hit.fixture,
            source_text=doc.raw_text,
            normalized_pages=doc.normalized_pages,
            text_sha256=doc.text_sha256,
            source_kind=doc.source_kind,
            extraction_mode="offline",
            is_synthetic=True,
            scenario=scenario,
            request_id=req_id,
            start_ns=start_ns,
            db_path=db_path,
            session_id=session_id,
            display_name=display_name or filename,
        )

    if not live_consent:
        raise ConsentRequired("Explicit consent is required before sending text to Gemini.")
    try:
        parse_result = extract_with_retry(doc.raw_text, caller=live_caller)
    except ExtractionTransportError as exc:
        raise ExtractionFailed("Live extraction failed after retry.") from exc

    offer_id = f"offer_{uuid.uuid4().hex}"
    return _run_from_envelope(
        parse_result=parse_result,
        offer_id=offer_id,
        source_text=doc.raw_text,
        normalized_pages=doc.normalized_pages,
        text_sha256=doc.text_sha256,
        source_kind=doc.source_kind,
        extraction_mode="live",
        is_synthetic=False,
        scenario=scenario,
        request_id=req_id,
        start_ns=start_ns,
        db_path=db_path,
        session_id=session_id,
        display_name=display_name or filename,
    )


def run_manual(
    raw_offer: dict[str, Any],
    *,
    confirmed_manual_entry: Literal[True],
    stated_emi_precision_d: int | None = None,
    request_id: str | None = None,
    db_path: str | None = None,
    session_id: str | None = None,
    display_name: str | None = None,
) -> AnalyzeResponse:
    """Analyze a complete user-entered manual Offer without an extraction baseline (§13.1, AUD-04, C-05)."""
    req_id = request_id or _new_request_id()
    start_ns = time.monotonic_ns()

    if confirmed_manual_entry is not True:
        raise InvalidManualOffer("Manual entry must be explicitly confirmed.")

    # Direct AUD-04 validation inside service (bypasses Pydantic StrictInt for direct Python callers)
    if stated_emi_precision_d is not None and (
        isinstance(stated_emi_precision_d, bool)
        or type(stated_emi_precision_d) is not int
        or stated_emi_precision_d not in (0, 1, 2)
    ):
        raise InvalidManualOffer("stated_emi_precision_d must be integer 0, 1, 2, or None")

    if not isinstance(raw_offer, dict):
        raise InvalidManualOffer("Manual offer must be a JSON object.")

    if "offer_id" in raw_offer or "source" in raw_offer:
        raise InvalidManualOffer("Client may not supply offer_id or source.")

    # C-05: capture raw stated.emi_rs literal precision BEFORE Offer.model_validate() quantises it
    raw_stated = raw_offer.get("stated")
    raw_emi_val = raw_stated.get("emi_rs") if isinstance(raw_stated, dict) else None
    r6_d, r6_src = resolve_manual_emi_precision(raw_emi_val, stated_emi_precision_d)

    offer_id = f"manual_{uuid.uuid4().hex}"
    fingerprint = manual_offer_fingerprint(raw_offer)
    assembled = dict(raw_offer)
    assembled["offer_id"] = offer_id
    assembled["source"] = {"kind": SourceKind.MANUAL.value, "text_sha256": fingerprint}

    try:
        offer = Offer.model_validate(assembled)
    except ValidationError as exc:
        raise InvalidManualOffer("Manual offer payload is invalid.") from exc

    rmeta = reconcile_offer(
        offer,
        manual_mode=True,
        r6_precision_d_override=r6_d,
        r6_precision_source_override=r6_src,
    )
    return _finalize_from_recon(
        offer_id=offer.offer_id,
        text_sha256=fingerprint,
        source_kind=SourceKind.MANUAL,
        extraction_mode="none",
        is_synthetic=False,
        meta=rmeta,
        request_id=req_id,
        start_ns=start_ns,
        db_path=db_path,
        session_id=session_id,
        display_name=display_name or offer.lender_name,
    )


def _flatten_canonical_leaves(data: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in data.items():
        if k in ("offer_id", "source", "reset_clause_text"):
            continue
        full = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(_flatten_canonical_leaves(v, full))
        elif isinstance(v, list):
            for idx, item in enumerate(v):
                if isinstance(item, dict):
                    out.update(_flatten_canonical_leaves(item, f"{full}.{idx}"))
                else:
                    out[f"{full}.{idx}"] = item
        else:
            out[full] = v
    return out


def run_corrected(
    offer: Offer,
    *,
    confirmed_paths: list[str],
    request_id: str | None = None,
    db_path: str | None = None,
    session_id: str | None = None,
    display_name: str | None = None,
) -> AnalyzeResponse:
    """Re-validate a user-corrected Offer against its unexpired CorrectionBaseline (§9.9, §13.1)."""
    req_id = request_id or _new_request_id()
    start_ns = time.monotonic_ns()

    if offer.source is None:
        raise CorrectionConflict("Corrected offer must carry original source metadata.")

    baseline = storage.load_correction_baseline(
        offer_id=offer.offer_id,
        text_sha256=offer.source.text_sha256,
        path=db_path,
    )
    if baseline is None:
        raise CorrectionConflict("No unexpired correction baseline found for this offer.")

    # Verify immutable stated_snapshot
    cand_dict = offer.model_dump(mode="json")
    cand_stated, _ = sanitize_stated_dict(cand_dict.get("stated"))
    base_stated = baseline.stated_snapshot.model_dump(mode="json")
    for key in STATED_KEYS:
        if cand_stated[key] != base_stated[key]:
            raise CorrectionConflict("Printed stated figures are immutable and cannot be edited.")

    # Validate confirmed_paths: no duplicates, must exist as allowlisted leaf path
    if len(confirmed_paths) != len(set(confirmed_paths)):
        raise ValueError("Duplicate paths in confirmed_paths.")
    cand_leaves = _flatten_canonical_leaves(cand_dict)
    base_leaves = _flatten_canonical_leaves(baseline.raw_draft)
    # Also allow engine leaf paths present in the candidate
    allowed_paths = set(cand_leaves.keys()) | {p for p, _, _, _ in _collect_engine_leaves(offer)}
    confirmed_sorted = sorted(set(confirmed_paths))
    for p in confirmed_sorted:
        if p not in allowed_paths:
            raise ValueError(f"Unknown or non-present path in confirmed_paths: {p}")

    # Server-derived changed_paths diff (excluding offer_id, source, reset_clause_text)
    changed_paths = sorted(
        k
        for k in (set(cand_leaves.keys()) | set(base_leaves.keys()))
        if cand_leaves.get(k) != base_leaves.get(k)
        and not k.startswith("stress.")
    )

    # Every changed engine-used leaf must be in confirmed_paths
    engine_paths = {p for p, _, _, _ in _collect_engine_leaves(offer)}
    confirmed_set = set(confirmed_sorted)
    for cp in changed_paths:
        if cp in engine_paths and cp not in confirmed_set:
            raise CorrectionConflict(f"Changed engine field '{cp}' must be explicitly confirmed.")

    # Reconstruct frozen Offer with source.kind = user_corrected via full validation
    rebuilt = offer.model_dump(mode="python")
    rebuilt["source"] = {
        "kind": SourceKind.USER_CORRECTED.value,
        "text_sha256": offer.source.text_sha256,
    }
    validated = Offer.model_validate(rebuilt)

    # Preserve baseline evidence status and R6 precision
    rmeta = reconcile_offer(
        validated,
        baseline_evidence_status=baseline.field_evidence_status,
        confirmed_paths=confirmed_set,
        r6_precision_d_override=baseline.r6_emi_precision_d,
        r6_precision_source_override="baseline",
    )
    return _finalize_from_recon(
        offer_id=validated.offer_id,
        text_sha256=offer.source.text_sha256,
        source_kind=SourceKind.USER_CORRECTED,
        extraction_mode="none",
        is_synthetic=(baseline.source_kind == SourceKind.FIXTURE),
        meta=rmeta,
        request_id=req_id,
        start_ns=start_ns,
        changed_paths=changed_paths,
        confirmed_paths=confirmed_sorted,
        db_path=db_path,
        session_id=session_id,
        display_name=display_name or validated.lender_name,
    )


def run_compare(a: Offer, b: Offer) -> Comparison:
    """Compare two Offers; raises NeedsReview if either fails reconciliation (§11.2)."""
    ra = reconcile_offer(a)
    if ra.reconciliation.status != ReconStatus.PASS:
        raise NeedsReview(f"Offer {a.offer_id} requires review before comparison.")
    rb = reconcile_offer(b)
    if rb.reconciliation.status != ReconStatus.PASS:
        raise NeedsReview(f"Offer {b.offer_id} requires review before comparison.")

    try:
        aa = analyze_offer(a)
    except (UnsupportedStructure, IrrError) as exc:
        raise NeedsReview(f"Offer {a.offer_id} requires review before comparison.") from exc
    try:
        ab = analyze_offer(b)
    except (UnsupportedStructure, IrrError) as exc:
        raise NeedsReview(f"Offer {b.offer_id} requires review before comparison.") from exc

    meta_a = (a.rate.basis, a.rate.rate_type, a.tenure_months, a.moratorium.months, a.product_type.value, len(a.charges))
    meta_b = (b.rate.basis, b.rate.rate_type, b.tenure_months, b.moratorium.months, b.product_type.value, len(b.charges))
    return engine_compare(aa, ab, meta_a=meta_a, meta_b=meta_b)
