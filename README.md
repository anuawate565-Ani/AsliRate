# AsliRate

Deterministic loan APR-estimate and KFS term analysis engine implementing the core document-input, extraction, reconciliation, financial calculation, and analysis workflow specified in `AsliRate_MASTER_ENGINEERING_SPEC_v1.0.md` (schema/engine version `2.9.1`, APR convention `asli_rate_nominal_monthly_irr_x12_v2`).

> **Disclaimer.** All 13 bundled documents and offer files are **synthetic demonstration samples**, not real lender offers. Outputs are numerical estimates from the provided terms—not a Key Facts Statement, lender APR, regulatory certification, or legal opinion.

## Implemented in this increment

- **Domain contracts (`asli_rate/domain/`)**: Strict Pydantic v2 schemas (`extra="forbid"`, `frozen=True`), Decimal money/percent/APR aliases rejecting floats/bools, `StatedAprPct` (`0.00–1000.00`), and all normative enums (§8).
- **Pure deterministic financial engine (`asli_rate/engine/`)**: Zero floats, zero I/O at import, 50-digit local Decimal context, `ROUND_HALF_UP` quantisation:
  - Reducing, flat-to-reducing bisection (`[0, E]`, width `<= 1e-15`), and bullet schedules with `pay`/`capitalize` moratorium and first-period paise-feasibility gate (§7.2, §10.2)
  - Exact rational endpoint checks (`[0, 5/6]`) and Decimal bisection monthly IRR solver (`<= 1e-12`), nominal `12 × monthly IRR` APR estimate, and compound effective annual diagnostic (§7.1, §10.3)
  - Canonical charge/tax/net-disbursal helpers (`engine/charges.py`, §7.5, §8.5)
  - 2026 prepayment regime classifier (`engine/regulatory.py`, §6.3, §10.5)
  - Bounce and late-charge scenario stress calculation (`engine/scenario.py`, §7.4)
  - All 24 flag codes in exact §10.8 order with group-removal unrounded-root APR deltas, educational verdict classifier (§10.9), cost curve (§10.10), and two-offer comparator with exact-principal guard (§11, F-01)
- **Document input, extraction, and reconciliation (`asli_rate/extract/`)**:
  - In-memory paste, UTF-8 `.txt`, and text-based `.pdf` (`pdfplumber`) ingestion with scanned-PDF detection, NFKC normalization, and SHA-256 hashing (§9.1, §9.2)
  - Envelope parsing (`parse_float=Decimal`), R0 total `stated.*` snapshot sanitizer, R1 PII-key drop filter (§9.7, §9.9)
  - Deterministic EMI token precision parser (`parse_emi_precision`), controlled categorical phrase mapping, and R2–R9 reconciliation (`extract/reconcile.py`)
  - Offline synthetic cache lookup (`fixtures/cache/extraction_cache.json`) and consent-gated live Gemini client boundary (`extract/gemini_client.py`)
  - Runtime prompt builder (`extract/prompt.py`) excluding `offer_id`, `source`, `stress`, and `rate.prepay_rate_status_at_event`
- **Services, storage, narration, CLI, and FastAPI (`asli_rate/services/`, `asli_rate/narrate/`, `asli_rate/cli.py`, `api/main.py`)**:
  - SQLite audit log with read-time expiry filtering, privacy scrubbing of evidence/reset-clause text, hard delete, and `VACUUM` (§15.2, §15.3)
  - In-process service facade with `run_fixture`, `run_text`, `run_file`, `run_manual` (AUD-04 direct validation, C-05 raw literal precision), `run_corrected` (baseline & immutable `stated_snapshot`), and `run_compare` (§13.1)
  - Plain-language flag templates, lender questions, footer, and retention disclosure (`narrate/templates.py`, §14.5, §14.6, §15.7)
  - FastAPI endpoints `/api/health`, `/api/fixtures`, `/api/analyze`, `/api/manual`, `/api/compare` with 1 MB body limit, 30 req/min rate limit, `X-Request-ID`, and generic `ErrorBody` mapping (§13.2–13.5)
- **Fixtures, independent oracle, and benchmark**:
  - 13 synthetic offer JSONs (`fixtures/offers/`), `fixtures/meta.json`, rendered `.txt` documents (`fixtures/documents/`), and offline cache (`fixtures/cache/extraction_cache.json`)
  - Independent Decimal oracle (`tests/reference.py`, zero `asli_rate` imports), `tests/build_expected.py`, and `tests/expected/expected.json`
  - RBI KFS illustration numerical benchmark (`tests/benchmarks/rbi_kfs_illustration.json`)

## Not delivered / deferred in this increment

- Streamlit frontend UI (`ui/app.py`), Light/Dark theme switcher, Plotly charts (O3), and Brand SVG assets
- Optional P1 fixed-rate reducing prepayment simulator (`engine/prepay.py`; requests return `prepay_simulator_status = "deferred"`)
- Optional O1 (`hypothesis` property tests), O2 (History UI page), and O4 (Gemini explanation rewrite)
- Live Gemini API runtime verification (no `GEMINI_API_KEY` / `GEMINI_MODEL` configured; tested with injected fake caller only)
- Standalone RBI Annex B PDF procedural equivalence (open audit items C-02, C-06, C-07, F-02, AUD-05, M-3 preserved from the specification)
- `tests/data/` synthetic ambiguous/failure corpus files and remaining Phase 4 clean-clone/cold-start documentation

## Quick start (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:ASLIRATE_OFFLINE="1"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m asli_rate.cli check
.\.venv\Scripts\python.exe -m asli_rate.cli analyze fixtures/offers/02_nbfc_flat_insured.json
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m asli_rate.cli purge
```

## Retention & privacy

Default local SQLite retention is `30` days (`ASLIRATE_AUDIT_RETENTION_DAYS`, valid range `1–365`). Source document text, evidence quotes, and verbatim `rate.reset_clause_text` are never stored in SQLite or logs. Delete `data/asli_rate.db` (or run `storage.delete_all()`) to remove all local history.
