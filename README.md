# AsliRate

Deterministic Indian loan APR-estimate and KFS term analysis application implementing `AsliRate_MASTER_ENGINEERING_SPEC_v1.0.md` (schema/engine version `2.9.1`, APR convention `asli_rate_nominal_monthly_irr_x12_v2`).

> **Disclaimer.** All 13 bundled documents and offer files are **synthetic demonstration samples**, not real lender offers. Outputs are numerical estimates from the provided terms — not a Key Facts Statement, lender APR, regulatory certification, or legal opinion.

## Features Implemented

### Backend, Financial Engine & Persistence (`asli_rate/`, `api/`)
- **Domain contracts (`asli_rate/domain/`)**: Strict Pydantic v2 schemas (`extra="forbid"`, `frozen=True`), Decimal money/percent/APR aliases rejecting floats/bools, `StatedAprPct` (`0.00–1000.00`), and all normative enums (§8).
- **Pure deterministic financial engine (`asli_rate/engine/`)**: Zero floats, zero I/O at import, 50-digit local Decimal context, `ROUND_HALF_UP` quantisation:
  - Reducing, flat-to-reducing bisection (`[0, E]`, width `<= 1e-15`), and bullet schedules with `pay`/`capitalize` moratorium and first-period paise-feasibility gate (§7.2, §10.2)
  - Exact rational endpoint checks (`[0, 5/6]`) and Decimal bisection monthly IRR solver (`<= 1e-12`), nominal `12 × monthly IRR` APR estimate, and compound effective annual diagnostic `(1 + r)^12 − 1` (§7.1, §10.3)
  - Canonical charge/tax/net-disbursal helpers (`engine/charges.py`, §7.5, §8.5)
  - 2026 prepayment regime classifier (`engine/regulatory.py`, §6.3, §10.5)
  - Bounce and late-charge scenario stress calculation (`engine/scenario.py`, §7.4)
  - All 24 flag codes in exact §10.8 order with group-removal unrounded-root APR deltas, educational verdict classifier (§10.9), cost curve (§10.10), and two-offer comparator with exact-principal guard (§11, F-01)
- **Document input, extraction, and reconciliation (`asli_rate/extract/`)**:
  - In-memory paste, UTF-8 `.txt`, and text-based `.pdf` (`pdfplumber`) ingestion with scanned-PDF detection, NFKC normalization, and SHA-256 hashing (§9.1, §9.2)
  - Envelope parsing (`parse_float=Decimal`), R0 total `stated.*` snapshot sanitizer, R1 PII-key drop filter (§9.7, §9.9)
  - Deterministic EMI token precision parser (`parse_emi_precision`), controlled categorical phrase mapping, and R2–R9 reconciliation (`extract/reconcile.py`)
  - Offline synthetic cache lookup (`fixtures/cache/extraction_cache.json`) and consent-gated live Gemini client boundary (`extract/gemini_client.py`)
- **Services, SQLite audit log & FastAPI (`asli_rate/services/`, `asli_rate/cli.py`, `api/main.py`)**:
  - SQLite audit log with read-time expiry filtering, privacy scrubbing of source text/evidence/reset-clause wording, single-row unexpired lookup for O2 JSON export, hard delete, and `VACUUM` (§15.2, §15.3)
  - Service facade covering `run_fixture`, `run_text`, `run_file`, `run_manual` (AUD-04 direct validation, C-05 raw literal precision), `run_corrected` (baseline & immutable `stated_snapshot`), `run_compare`, plus transient in-memory evidence display (`get_transient_evidence_rows`) and `load_fixture_offer_with_overrides`
  - FastAPI endpoints `/api/health`, `/api/fixtures`, `/api/analyze`, `/api/manual`, `/api/compare` (now applies `printed_overrides` on fixture comparisons so fixture 11 returns `422 NEEDS_REVIEW`), 1 MB raw body cap (`413 TOO_LARGE`), 30 req/min per-IP rate limit (`429`), `X-Request-ID`, and generic `ErrorBody` mapping

### Streamlit Frontend (`ui/`, `.streamlit/config.toml`)
- **Approved brand & dual-mode theming**: Symbol 7 geometric A/arch + rupee SVG marks (`ui/assets/`), wordmark lockups for Light and Dark modes, default Light Mode with deep-navy sidebar and native dual-mode Light/Dark configuration in `.streamlit/config.toml` (switch in `⋮ → Settings → Choose app theme`), zero custom JS.
- **Navigation**: `Analyze Loan`, `Compare Loans`, `Sample Documents`, `My Analyses` (O2 local history with JSON export, per-row delete, confirmed delete-all, and dynamic retention disclosure), `How It Works`, and `Regulatory & Method References`.
- **Input modes**: Sample selector (13 synthetic offers), in-memory Upload (`.txt`/text `.pdf` with size/page limits), Paste text (with automatic Manual Entry fallback on `NOT_CACHED` / `EXTRACTION_FAILED`), Complete Manual Entry form (preserving raw literal `stated.emi_rs` + optional R6 precision selector), and immutable-stated Correction workflow.
- **Results dashboard**: Processing strip, verdict card, 4 Money In & Out cards, Rates & timing panel (with AUD-02 nominal-vs-effective note and C-02 `t0_date` fallback warning), theme-aware Plotly cost breakdown bar (reconciling exactly without double-counting tax) and 3-line cumulative cost curve with table equivalents, full repayment schedule table, transient evidence table, severity-sorted flag cards with N-03 paise-rounding note, lender questions, scoped §6.2.1/§6.7 KFS educational checklist, prepayment regime panel, scenario stress panel, F-01 comparison banners, and exact §14.6 footer.

### Fixtures, Docs & Tests
- 13 synthetic offers (`fixtures/offers/`), `fixtures/meta.json`, rendered `.txt` documents (`fixtures/documents/`), and offline cache (`fixtures/cache/extraction_cache.json`)
- Independent Decimal oracle (`tests/reference.py`), `tests/expected/expected.json`, and RBI KFS illustration benchmark (`tests/benchmarks/rbi_kfs_illustration.json`)
- Documentation: `docs/verified_versions.md`, `docs/regulatory_sources.md`, `docs/demo_script.md`
- Tests: engine/golden/oracle/benchmark/ingest/reconcile/API/storage tests plus `tests/test_ui_smoke.py` (`AppTest`), `tests/test_e2e_workflows.py`, and `tests/test_spec_lint.py`

## Not Delivered / Deferred / Open Items
- Optional **P1** fixed-rate reducing prepayment simulator (`engine/prepay.py`; requests return `prepay_simulator_status = "deferred"`)
- Optional **O1** (`hypothesis` property tests) and **O4** (Gemini explanation rewrite)
- Live Gemini API runtime verification (no `GEMINI_API_KEY` / `GEMINI_MODEL` configured; offline mode verified)
- Open regulatory/audit items preserved from the Master Spec: **C-02**, **C-05**, **C-06**, **C-07**, **F-02**, **AUD-05**, **M-3** (standalone RBI Annex B PDF procedural equivalence remains uninspected)
- `tests/data/` extended ambiguous/failure corpus files

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `ASLIRATE_OFFLINE` | `0` (use `1` for offline demo) | Forces offline synthetic-cache mode |
| `GEMINI_API_KEY` | empty | Optional live extraction only; never logged |
| `GEMINI_MODEL` | empty | Required alongside key for live mode |
| `ASLIRATE_DB` | `data/asli_rate.db` | Local SQLite audit database path |
| `ASLIRATE_AUDIT_RETENTION_DAYS` | `30` | Retention window (`1–365` days); drives UI disclosure |
| `ASLIRATE_API_HOST` | `127.0.0.1` | FastAPI bind host |
| `ASLIRATE_ENV` | `prod` | Set `dev` to enable FastAPI docs |
| `ASLIRATE_LOG_LEVEL` | `INFO` | Logging level (never logs raw text) |

## Setup & Launch Commands (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env

# Run offline checks and tests
$env:ASLIRATE_OFFLINE="1"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m asli_rate.cli check
.\.venv\Scripts\python.exe -m asli_rate.cli analyze fixtures/offers/02_nbfc_flat_insured.json

# Launch FastAPI backend (http://127.0.0.1:8000/api/health)
.\.venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000

# Launch Streamlit UI in offline mode (http://127.0.0.1:8501)
.\.venv\Scripts\python.exe -m streamlit run ui/app.py --server.headless true --server.port 8501 -- --offline

# Purge expired audit rows
.\.venv\Scripts\python.exe -m asli_rate.cli purge
```

## Retention & Privacy
Default local SQLite retention is `30` days (`ASLIRATE_AUDIT_RETENTION_DAYS`, valid range `1–365`). Source document text, evidence quotes, and verbatim `rate.reset_clause_text` are never stored in SQLite or logs. Delete `data/asli_rate.db` (or use **My Analyses → Delete all history**) to remove all local history.
