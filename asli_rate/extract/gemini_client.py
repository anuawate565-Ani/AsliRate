"""Consent-gated BYOM Gemini client boundary (§9.6).

This is the only module permitted to import the Google Gemini SDK.
Offline workflows never import the SDK.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from asli_rate.config import get_gemini_model, is_gemini_key_present
from asli_rate.extract.envelope import EnvelopeParseResult, parse_envelope_json
from asli_rate.extract.prompt import build_extraction_prompt


class ExtractionTransportError(RuntimeError):
    """Raised when live extraction fails after retry (§9.6, §9.11)."""


class TextModelCaller(Protocol):
    def __call__(self, prompt: str) -> str: ...


def _default_gemini_caller(prompt: str) -> str:
    if not is_gemini_key_present():
        raise ExtractionTransportError("GEMINI_API_KEY is not configured")
    model = get_gemini_model()
    if not model:
        raise ExtractionTransportError("GEMINI_MODEL is not configured")
    try:
        from google import genai  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ExtractionTransportError("google-genai SDK is not installed") from exc

    try:
        client = genai.Client()
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config={"response_mime_type": "application/json", "temperature": 0},
        )
        return response.text or ""
    except Exception as exc:
        raise ExtractionTransportError("Live extraction request failed") from exc


def extract_with_retry(
    document_text: str,
    *,
    caller: TextModelCaller | None = None,
) -> EnvelopeParseResult:
    """Call Gemini (or injected fake caller) with one retry on invalid JSON/envelope (§9.6)."""
    fn: Callable[[str], str] = caller if caller is not None else _default_gemini_caller
    prompt = build_extraction_prompt(document_text)

    first_raw = fn(prompt)
    first_result = parse_envelope_json(first_raw)
    if first_result.envelope is not None:
        return first_result

    error_summary = "; ".join(i.message for i in first_result.issues if i.message)
    retry_prompt = f"{prompt}\n\nPREVIOUS_VALIDATION_ERROR: {error_summary}\nReturn one valid JSON object only."
    second_raw = fn(retry_prompt)
    second_result = parse_envelope_json(second_raw)
    if second_result.envelope is not None:
        return second_result
    raise ExtractionTransportError("Live extraction failed schema validation after retry")
