"""FastAPI backend for AsliRate (§13.2–13.6)."""

from __future__ import annotations

from contextlib import asynccontextmanager
import threading
import time
import uuid
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field, StrictInt, model_validator

from asli_rate.config import (
    APR_CONVENTION,
    ENGINE_VERSION,
    MAX_API_BODY_BYTES,
    get_env,
    get_retention_days,
    is_gemini_key_present,
    resolve_mode,
)
from asli_rate.domain.schemas import (
    AnalyzeResponse,
    Comparison,
    FixtureInfo,
    Offer,
    Stress,
    StrictModel,
)
from asli_rate.logging_setup import configure_logging
from asli_rate.services import service, storage

_logger = configure_logging()

# Validate retention config at module load (§15.3)
get_retention_days()


class FixtureRequest(StrictModel):
    mode: Literal["fixture"]
    fixture_id: str


class TextRequest(StrictModel):
    mode: Literal["text"]
    text: str = Field(min_length=1)
    extraction: Literal["offline", "live"] = "offline"
    live_consent: bool = False
    scenario: Stress | None = None


class CorrectedRequest(StrictModel):
    mode: Literal["corrected"]
    offer: Offer
    confirmed_paths: list[str] = Field(default_factory=list)


class ManualEntryRequest(StrictModel):
    mode: Literal["manual"]
    offer: dict[str, Any]
    confirmed_manual_entry: Literal[True]
    stated_emi_precision_d: StrictInt | None = Field(None, ge=0, le=2)


AnalyzeRequest = Annotated[
    FixtureRequest | TextRequest | CorrectedRequest,
    Field(discriminator="mode"),
]


class CompareRequest(StrictModel):
    fixture_ids: list[str] | None = Field(None, min_length=2, max_length=2)
    offers: list[Offer] | None = Field(None, min_length=2, max_length=2)

    @model_validator(mode="after")
    def _exactly_one_input(self) -> CompareRequest:
        if (self.fixture_ids is None) == (self.offers is None):
            raise ValueError("exactly one of fixture_ids or offers must be supplied")
        return self


class _TokenBucketLimiter:
    """In-process 30 req/min per-IP token bucket (§13.5)."""

    def __init__(self, rate_per_min: int = 30) -> None:
        self._capacity = float(rate_per_min)
        self._refill_per_sec = rate_per_min / 60.0
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[float, float]] = {}

    def allow(self, client_key: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            tokens, last = self._buckets.get(client_key, (self._capacity, now))
            elapsed = max(0.0, now - last)
            tokens = min(self._capacity, tokens + elapsed * self._refill_per_sec)
            if tokens >= 1.0:
                self._buckets[client_key] = (tokens - 1.0, now)
                return True, 0
            retry_after = max(1, int((1.0 - tokens) / self._refill_per_sec) + 1)
            self._buckets[client_key] = (tokens, now)
            return False, retry_after

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


rate_limiter = _TokenBucketLimiter(rate_per_min=30)

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    storage.init_db()
    storage.purge_expired()
    _logger.info(
        "startup",
        extra={
            "event": "startup",
            "mode": resolve_mode(),
            "engine_version": ENGINE_VERSION,
            "apr_convention": APR_CONVENTION,
            "gemini_key_present": is_gemini_key_present(),
        },
    )
    yield


_is_dev = get_env() == "dev"
app = FastAPI(
    title="AsliRate API",
    version=ENGINE_VERSION,
    docs_url="/docs" if _is_dev else None,
    redoc_url="/redoc" if _is_dev else None,
    openapi_url="/openapi.json" if _is_dev else None,
    lifespan=_lifespan,
)


def _error_response(
    request: Request,
    status_code: int,
    error: str,
    message: str,
    extra_headers: dict[str, str] | None = None,
) -> JSONResponse:
    req_id = getattr(request.state, "request_id", uuid.uuid4().hex)
    headers = {"X-Request-ID": req_id}
    if extra_headers:
        headers.update(extra_headers)
    return JSONResponse(
        status_code=status_code,
        content={"error": error, "message": message},
        headers=headers,
    )


@app.middleware("http")
async def request_id_body_limit_and_rate_limit(request: Request, call_next):
    req_id = uuid.uuid4().hex
    request.state.request_id = req_id

    if request.method == "POST" and request.url.path in (
        "/api/analyze",
        "/api/manual",
        "/api/compare",
    ):
        # 1 MB raw body limit before routing/parsing (§13.5, N-04)
        cl = request.headers.get("content-length")
        if cl is not None:
            try:
                if int(cl) > MAX_API_BODY_BYTES:
                    return _error_response(
                        request,
                        413,
                        "TOO_LARGE",
                        "Request body exceeds the 1 MB limit.",
                    )
            except ValueError:
                return _error_response(request, 400, "BAD_REQUEST", "Request body is invalid.")

        body = await request.body()
        if len(body) > MAX_API_BODY_BYTES:
            return _error_response(
                request,
                413,
                "TOO_LARGE",
                "Request body exceeds the 1 MB limit.",
            )

        client_ip = request.client.host if request.client else "unknown"
        allowed, retry_after = rate_limiter.allow(client_ip)
        if not allowed:
            _logger.warning(
                "rate_limited",
                extra={"event": "rate_limited", "request_id": req_id},
            )
            return _error_response(
                request,
                429,
                "RATE_LIMITED",
                "Too many requests. Please wait and retry.",
                extra_headers={"Retry-After": str(retry_after)},
            )

    response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    return response


@app.exception_handler(RequestValidationError)
async def request_validation_error_handler(request: Request, exc: RequestValidationError):
    _ = exc
    return _error_response(request, 400, "BAD_REQUEST", "Request body is invalid.")


@app.exception_handler(service.UnknownFixture)
async def unknown_fixture_handler(request: Request, exc: service.UnknownFixture):
    _ = exc
    return _error_response(request, 400, "BAD_REQUEST", "Unknown fixture identifier.")


@app.exception_handler(service.ConsentRequired)
async def consent_handler(request: Request, exc: service.ConsentRequired):
    _ = exc
    return _error_response(request, 400, "BAD_REQUEST", "Live extraction requires explicit consent.")


@app.exception_handler(service.InvalidScenario)
async def scenario_handler(request: Request, exc: service.InvalidScenario):
    _ = exc
    return _error_response(request, 400, "BAD_REQUEST", "Scenario input is invalid for this offer.")


@app.exception_handler(service.InvalidManualOffer)
async def manual_handler(request: Request, exc: service.InvalidManualOffer):
    _ = exc
    return _error_response(request, 400, "BAD_REQUEST", "Manual offer payload is invalid.")


@app.exception_handler(service.NotCached)
async def not_cached_handler(request: Request, exc: service.NotCached):
    _ = exc
    return _error_response(
        request,
        404,
        "NOT_CACHED",
        "Text is not in the bundled synthetic cache. Enter terms manually.",
    )


@app.exception_handler(service.TooLarge)
async def too_large_handler(request: Request, exc: service.TooLarge):
    _ = exc
    return _error_response(request, 413, "TOO_LARGE", "Input exceeds the configured size limit.")


@app.exception_handler(service.NeedsReview)
async def needs_review_handler(request: Request, exc: service.NeedsReview):
    _ = exc
    return _error_response(
        request,
        422,
        "NEEDS_REVIEW",
        "One or both offers require review before comparison.",
    )


@app.exception_handler(service.CorrectionConflict)
async def correction_conflict_handler(request: Request, exc: service.CorrectionConflict):
    _ = exc
    return _error_response(
        request,
        409,
        "CORRECTION_CONFLICT",
        "The original correction record is unavailable or protected values changed. Re-submit the source document.",
    )


@app.exception_handler(service.ExtractionFailed)
async def extraction_failed_handler(request: Request, exc: service.ExtractionFailed):
    _ = exc
    return _error_response(
        request,
        502,
        "EXTRACTION_FAILED",
        "Live extraction did not succeed after retry. Enter terms manually.",
    )


@app.exception_handler(Exception)
async def generic_error_handler(request: Request, exc: Exception):
    req_id = getattr(request.state, "request_id", uuid.uuid4().hex)
    _logger.error(
        "unhandled_error",
        extra={
            "event": "unhandled_error",
            "request_id": req_id,
            "exc_type": type(exc).__name__,
            "error_code": "INTERNAL",
        },
    )
    return _error_response(
        request,
        500,
        "INTERNAL",
        "Something went wrong. Nothing was saved from this request.",
    )


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "engine_version": ENGINE_VERSION,
        "apr_convention": APR_CONVENTION,
        "mode": resolve_mode(),
        "gemini_key_present": is_gemini_key_present(),
    }


@app.get("/api/fixtures", response_model=list[FixtureInfo])
def get_fixtures() -> list[FixtureInfo]:
    return service.list_fixtures()


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze(request: Request, body: AnalyzeRequest) -> AnalyzeResponse:
    req_id = request.state.request_id
    if isinstance(body, FixtureRequest):
        return service.run_fixture(body.fixture_id, request_id=req_id)
    if isinstance(body, TextRequest):
        return service.run_text(
            body.text,
            mode=body.extraction,
            live_consent=body.live_consent,
            scenario=body.scenario,
            request_id=req_id,
        )
    if isinstance(body, CorrectedRequest):
        try:
            return service.run_corrected(
                body.offer,
                confirmed_paths=body.confirmed_paths,
                request_id=req_id,
            )
        except ValueError as exc:
            if isinstance(exc, service.CorrectionConflict):
                raise
            raise service.InvalidManualOffer("Correction request is invalid.") from exc
    raise service.InvalidManualOffer("Unsupported request mode.")


@app.post("/api/manual", response_model=AnalyzeResponse)
def manual_entry(request: Request, body: ManualEntryRequest) -> AnalyzeResponse:
    return service.run_manual(
        body.offer,
        confirmed_manual_entry=body.confirmed_manual_entry,
        stated_emi_precision_d=body.stated_emi_precision_d,
        request_id=request.state.request_id,
    )


@app.post("/api/compare", response_model=Comparison)
def compare_offers(body: CompareRequest) -> Comparison:
    if body.fixture_ids is not None:
        a = service.load_fixture_offer_with_overrides(body.fixture_ids[0])
        b = service.load_fixture_offer_with_overrides(body.fixture_ids[1])
    else:
        assert body.offers is not None
        a, b = body.offers[0], body.offers[1]
    return service.run_compare(a, b)
