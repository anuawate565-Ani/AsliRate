<picture>
  <source media="(prefers-color-scheme: dark)" srcset="ui/assets/logo_wordmark_dark.svg">
  <img alt="AsliRate" src="ui/assets/logo_wordmark_light.svg" height="44">
</picture>

# AsliRate

**Understand · Compare · Decide**

Deterministic loan APR-estimate and KFS term analysis engine implementing `AsliRate_MASTER_ENGINEERING_SPEC_v1.0.md` (engine/schema version `2.9.1`, APR convention `asli_rate_nominal_monthly_irr_x12_v2`). Every rupee, schedule, and APR estimate is calculated in pure Python `Decimal` — never by an LLM.

> **Disclaimer.** All 13 bundled documents and offer files are **synthetic demonstration samples**, not real lender offers. Outputs are numerical estimates from the provided terms only — not a Key Facts Statement, lender APR, regulatory certification, financial advice, or legal opinion.

## Offline synthetic-demo quick start (Windows PowerShell)

**Branch note:** While PR #5 (`apex/apex_20261228_081138_72fc59`) is pending merge to `main`, run these steps from the PR #5 branch (or the follow-up branch containing this UI polish).

**Prerequisites:** Python `>=3.11` (see `pyproject.toml`). No API key or live model is required for the offline demo.

```powershell
# 1. Create and populate a local virtual environment (from the repository root)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 2. Start the offline demo UI (Streamlit) and API (FastAPI)
.\start_demo.ps1

# 3. Stop both local demo processes when finished
.\stop_demo.ps1
```

| Service | Local URL |
| --- | --- |
| Demo UI | <http://127.0.0.1:8501> |
| API health | <http://127.0.0.1:8000/api/health> |

**Simulated demo login** (local demo gate only — provides no real account security):

- **Email:** `demo@aslirate.test`
- **Password:** `AsliRateDemo@2026`
- Click **Use demo credentials** to autofill without auto-submitting, or type them directly. Use the eye icon inside the password field to reveal or hide your entry.

### Offline demo limitations

- **Bundled synthetic cache only:** In offline mode, **Upload document** and **Paste text** recognize only the unmodified bundled synthetic sample files in [`fixtures/documents/`](fixtures/documents/). A newly written or edited offer — even a fictional one — can miss the offline cache.
- **Custom terms:** Use the **Manual entry** tab on **Analyze Loan** to analyze your own contractual terms directly in offline mode.
- **Prewritten / deterministic explanations & Q&A:** Offline mode uses deterministic Python rules and prewritten template responses grounded in the engine results and bundled synthetic sample text. No live AI model or external API call is made.
- **Simulated login & local data:** Demo credentials are public presentation values. History is stored in an isolated local SQLite file (`data/asli_rate_demo.db` when launched via `.\start_demo.ps1`). Source document text and verbatim quotes are not persisted in SQLite.

### 4-step demo reel walkthrough

1. Open **Sample Docs** and preview **NBFC Flat Rate + Insurance** (`02_nbfc_flat_insured`). Point out the 12% flat rate and disclosed charges.
2. Click **Try this sample** to analyze Demo 02. Review the **APR estimate** (`12 × monthly IRR`), **net disbursal**, fee breakdown, and how the nominal APR estimate differs from the separate **effective annual rate**.
3. Click **Ask about this offer** and ask whether insurance is mandatory. Inspect the document evidence excerpt showing that optionality is not specified in the offer.
4. Open **My Analyses** and reopen the saved record. Point out the **Saved result** label (source text is intentionally not retained in SQLite).

## Optional checks & CLI commands

```powershell
$env:ASLIRATE_OFFLINE="1"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m asli_rate.cli check
.\.venv\Scripts\python.exe -m asli_rate.cli analyze fixtures/offers/02_nbfc_flat_insured.json
.\.venv\Scripts\python.exe -m asli_rate.cli purge
```

## Optional live AI mode (separate from offline demo)

Live document extraction and optional plain-language rewrites require configuring `GEMINI_API_KEY` and `GEMINI_MODEL` server-side, setting `ASLIRATE_OFFLINE=0`, and granting per-document user consent in the UI. `.\start_demo.ps1` intentionally clears `GEMINI_API_KEY` and runs with `ASLIRATE_OFFLINE=1`. See `.env.example` for variable names. Never commit real keys or `.env` files.

## Architecture summary

- **Domain contracts (`asli_rate/domain/`)**: Strict Pydantic v2 schemas (`extra="forbid"`, `frozen=True`), Decimal aliases rejecting floats/bools, `StatedAprPct` (`0.00–1000.00`), and normative enums (§8).
- **Deterministic financial engine (`asli_rate/engine/`)**: Zero floats, zero I/O at import, 50-digit local Decimal context, `ROUND_HALF_UP` quantisation:
  - Reducing, flat-to-reducing bisection (`[0, E]`, width `<= 1e-15`), and bullet schedules with `pay`/`capitalize` moratorium and first-period paise-feasibility gate (§7.2, §10.2)
  - Exact rational endpoint checks (`[0, 5/6]`) and Decimal bisection monthly IRR solver (`<= 1e-12`), nominal `12 × monthly IRR` APR estimate, and compound effective annual diagnostic (§7.1, §10.3)
  - Canonical charge/tax/net-disbursal helpers (`engine/charges.py`), 2026 prepayment regime classifier (`engine/regulatory.py`), stress scenarios (`engine/scenario.py`), all 24 flag codes, verdict classifier, cost curve, and two-offer comparator (`engine/compare.py`)
- **Document input, extraction, and reconciliation (`asli_rate/extract/`)**: In-memory paste, UTF-8 `.txt`, and text-based `.pdf` (`pdfplumber`) ingestion with scanned-PDF detection, NFKC normalization, SHA-256 hashing, envelope sanitization, R2–R9 reconciliation, offline cache lookup, and consent-gated Gemini client boundary.
- **Services, exports, narration, CLI, FastAPI (`asli_rate/services/`, `asli_rate/narrate/`, `asli_rate/cli.py`, `api/main.py`)**: Session-isolated SQLite audit log, PDF/CSV/JSON exports (`exports.py`), deterministic offline explanations (`explain.py`), grounded Q&A & clause flags (`ai_assistant.py`), and REST endpoints `/api/health`, `/api/fixtures`, `/api/analyze`, `/api/manual`, `/api/compare`.
- **Streamlit UI (`ui/`, `.streamlit/config.toml`)**: Top-navigation shell with Light/Dark theme switching, approved Option 01 AR brand assets (`ui/assets/`, reference in [`docs/brand/AsliRate-AR-approved.png`](docs/brand/AsliRate-AR-approved.png)), Plotly cost charts, simulated demo login, extraction review gate, comparison view, searchable sample library, session-isolated history, documentation, and settings.
- **Fixtures, oracle, and benchmark**: 13 synthetic offers (`fixtures/offers/`), rendered `.txt` documents (`fixtures/documents/`), offline cache (`fixtures/cache/extraction_cache.json`), independent Decimal oracle (`tests/reference.py`), and RBI KFS illustration benchmark (`tests/benchmarks/rbi_kfs_illustration.json`).

## Known limitations & deferred items

- Scanned image-only PDFs are rejected with a manual-entry fallback.
- Optional P1 fixed-rate reducing prepayment simulator is deferred (`prepay_simulator_status = "deferred"`).
- Live Gemini API calls are not part of the offline demo walkthrough and are tested only with injected fake callers when no key is configured.
- Open specification/audit items (`C-02`, `C-05`, `C-06`, `C-07`, `F-02`, `AUD-05`, `M-3`) remain open and are surfaced on the **Documentation** screen.
- Not a standalone RBI Annex B PDF procedural equivalence or legal/regulatory compliance claim.

## Retention & privacy

Default local SQLite retention is `30` days (`ASLIRATE_AUDIT_RETENTION_DAYS`, valid range `1–365`). Source document text, evidence quotes, and verbatim `rate.reset_clause_text` are never stored in SQLite or logs. Delete `data/asli_rate_demo.db` / `data/asli_rate.db` (or use **Clear session history** / `storage.delete_all()`) to remove local history.
