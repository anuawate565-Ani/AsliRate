# AsliRate Implementation & Verification Report

**Date:** 2026-12-28  
**Verified Active Worktree:** `C:\Users\Aniruddha\.kepler-trial\worktrees\AsliRate\apex_20261228_081138_72fc59`  
**Branch:** `apex/apex_20261228_081138_72fc59`  
**Base Commit:** `91cdcd1` (`Merge remote-tracking branch 'origin/main' into main`)  
**Engine / Schema Version:** `2.9.1` · **APR Convention:** `asli_rate_nominal_monthly_irr_x12_v2`

> **Worktree identity note.** The handoff prompt referenced the historical worktree `C:\Users\Aniruddha\.kepler-trial\worktrees\AsliRate\apex_20261225_212031_0aaeb6` (branch `apex/apex_20261225_212031_0aaeb6`, commit `6ddae3e`). This execution runs inside Kepler's assigned active worktree `apex_20261228_081138_72fc59` (`91cdcd1`), which already holds `ASLIRATE_KEPLER_MASTER_IMPLEMENTATION.md` and all four reference images at root (`01-dark-reference.webp`, `02-light-reference.png`, `03-theme-pair.png`, `04-current-before.webp`) without the earlier `ui/` folder. All changes were made inside `apex_20261228_081138_72fc59`; `apex_20261225_212031_0aaeb6` was not modified. Brand SVG assets and proven helper patterns from `6ddae3e` were reused read-only via `git show`.

## 1. Baseline Findings

- Python `3.13.14` with `streamlit 1.69.0`, `fastapi 0.168.4`, `uvicorn 0.58.0`, `plotly 7.3.0`, `pdfplumber 0.11.11`, `pytest 9.2.0`, `httpx 0.29.0`, and Chromium headless (`chromium-1260`).
- Baseline `python -m pytest -q`: **71 passed, 1 failed** (`tests/test_purity.py::test_expected_json_oracle_hash_matches`).
  - **Root cause:** Windows `core.autocrlf=true` converted 242 LF newlines in `tests/reference.py` to CRLF (`ce3b8c44...` on LF vs `36e88248...` on CRLF).
  - **Fix:** Normalized `\r\n` to `\n` in `tests/test_purity.py` (`_canonical_sha256`) without altering `tests/reference.py` or `tests/expected/expected.json`. Added `test_canonical_sha256_normalizes_crlf_and_lf`.
- Note on untracked external files listed by the harness (`pytest-output.txt` and `tests/test_*remediation.py` / `tests/test_final_edge_cases.py`): not present in this git worktree and intentionally not recreated.

## 2. Architecture & Changed Files

| Path | Role |
|---|---|
| `asli_rate/services/storage.py` | Additive safe SQLite migration (`session_id`, `display_name`), `get_unexpired_row`, `rename_row`, session-isolated `recent` / `delete_row` / `delete_all` |
| `asli_rate/services/service.py` | Added `load_fixture_offer_with_overrides`, `get_fixture_meta`, `get_fixture_text`, `get_transient_evidence_rows`, plus optional `session_id` / `display_name` forwarding |
| `asli_rate/services/exports.py` | New F03 export service: JSON, formula-safe CSV (numeric types preserved), pure-Python Unicode TrueType PDF writer with embedded TTF & `U+20B9` (`₹`) support |
| `asli_rate/services/explain.py` | New F04 deterministic offline explanation breakdown using exact `FLAT_RATE_QUOTE` equivalent reducing rate when flat, zero AI required |
| `asli_rate/services/ai_assistant.py` | New F11–F20 shared AI evidence, missing-details finder, clause review flags, grounded Q&A, numeric cross-check guard with F04 fallback, F16 comparison summary, synthetic offline adapter |
| `api/main.py` | Fixed `/api/compare` to use `load_fixture_offer_with_overrides` |
| `.streamlit/config.toml` | Dual Light/Dark theme tokens, `gatherUsageStats = false`, `toolbarMode = "minimal"` |
| `ui/__init__.py`, `ui/helpers.py`, `ui/charts.py`, `ui/theme.py`, `ui/views.py`, `ui/app.py`, `ui/assets/*.svg` | Complete redesigned top-navigation shell (no permanent sidebar), Light/Dark themes matching reference images, `localStorage` + URL theme persistence, Demo login, all 9 screens, and `st.dialog(position="right")` contextual chat panel |
| `pyproject.toml`, `requirements.txt` | Added `streamlit==1.69.0`, `plotly==7.3.0`, and `ui*` package discovery |
| `start_demo.ps1`, `stop_demo.ps1`, `Dockerfile` | Reproducible offline local demo launcher, stopper, and container image (installs `fonts-dejavu-core` for Linux PDF `₹` rendering) |
| `docs/demo_script.md`, `docs/regulatory_sources.md` | Demo walkthrough & method reference docs |
| `tests/test_purity.py`, `tests/test_features_f01_f20.py`, `tests/test_ui_smoke.py`, `tests/test_spec_lint.py` | CRLF-safe oracle hash test + F01–F20 contract, `AppTest` UI smoke, and static hygiene tests |
| `release_evidence/` | 16 real Chromium screenshots (360–1920 px, Light/Dark), representative synthetic PDF/CSV/JSON exports, and `verification_summary.json` |

## 3. Feature Status Matrix (F01–F20)

| ID | Feature | Implementation Path | Verification | Status | Remaining Gap / Notes |
|---|---|---|---|---|---|
| F01 | Loan comparison | `ui/views.py` (`render_compare_screen`), `service.py`, `api/main.py` | `test_f01_compare_valid_swap_tie_and_incompatible`, `AppTest` swap, live `/api/compare`, `16_compare_dark_1366.png` | PASS | — |
| F02 | My Analyses & history | `storage.py`, `ui/views.py` (`render_history_screen`) | `test_f02_session_isolated_history_rename_and_delete`, `AppTest`, `14_history_light_1366.png` | PASS | — |
| F03 | Results export (PDF/CSV/JSON) | `asli_rate/services/exports.py`, `ui/views.py` | `test_f03_exports_pdf_rupee_csv_neutralization_json` (`pdfplumber` verifies `₹`), `release_evidence/sample_02_report.*` | PASS | Linux container relies on `fonts-dejavu-core` (`Dockerfile`) |
| F04 | Offline result explanation | `asli_rate/services/explain.py`, `ui/views.py` | `test_f04_offline_explain_covers_fee_free_flat_and_unsupported`, `05_analyze_demo02_light_1366.png` | PASS | — |
| F05 | Input validation & recovery | `ui/helpers.py` (`validate_manual_fields`), `ui/views.py` | `test_f05_manual_validation_catches_bad_inputs`, manual form in `ui/views.py` | PASS | — |
| F06 | Demo-only authentication | `ui/views.py` (`render_login_screen`, `sign_out_demo`), `ui/app.py` | `AppTest` wrong/autofill/sign-in/sign-out, `01_login_light_1366.png`, `02_login_dark_1366.png` | PASS | Simulated demo only (not production auth) |
| F07 | Theme persistence | `.streamlit/config.toml`, `ui/theme.py`, `ui/app.py` | `AppTest` toggle + sign-out retention, Chromium Light/Dark screenshots | PASS | `stSelectbox` dropdown fill follows OS dark scheme under Chromium headless |
| F08 | Sample Documents & Quick Demo | `ui/helpers.py` (`SAMPLE_DESCRIPTIONS`), `ui/views.py` | `test_all_registered_fixtures_have_sample_descriptions`, `AppTest` `qd_02`/`qd_11`, `13_samples_light_1366.png` | PASS | — |
| F09 | Responsive layout & accessibility | `ui/theme.py`, `ui/app.py` | Chromium CDP screenshots at 360, 390, 768, 1024, 1366, 1920 px — all `overflow=0px` | PASS | — |
| F10 | Privacy & processing status | `ui/app.py`, `ui/views.py` (Settings & header pills) | Offline mode verified with `GEMINI_API_KEY` unset; no external network calls | PASS | — |
| F11 | AI document extraction | `asli_rate/extract/`, `service.py`, `ai_assistant.py` | Existing `test_ingest_reconcile.py` (all 13 docs offline) + live fake caller tests | PASS (offline) | Live Gemini API runtime check UNVERIFIED (no API key) |
| F12 | Extraction review & corrections | `ui/views.py` (`_render_extraction_review_gate`) | Review gate wired with explicit checkbox required before calculation | PASS | — |
| F13 | Document-grounded Q&A | `ai_assistant.py` (`answer_offer_question`) | `test_f13_to_f19_ai_assistant_guardrails_and_fallback` | PASS (offline) | Live Gemini Q&A UNVERIFIED (no API key) |
| F14 | AI plain-language explanations | `ai_assistant.py` (`generate_plain_explanation`) | Numeric guard & timeout fallback verified with injected test doubles | PASS (offline) | Live Gemini runtime UNVERIFIED |
| F15 | Missing-details finder | `ai_assistant.py` (`find_missing_details`), `ui/views.py` | Unit tests + Evidence tab | PASS | — |
| F16 | AI comparison summary | `ai_assistant.py` (`generate_comparison_summary`) | `test_f01_compare_valid_swap_tie_and_incompatible` + Compare screen | PASS | — |
| F17 | Clause review flags | `ai_assistant.py` (`build_clause_review_flags`) | `test_f13_to_f19_ai_assistant_guardrails_and_fallback` | PASS | — |
| F18 | Confidence & evidence viewer | `ai_assistant.py` (`build_evidence_fields`) | Unit tests (no invented page numbers when source unretained) | PASS | — |
| F19 | Synthetic AI demo | `ai_assistant.py`, `fixtures/cache/extraction_cache.json` | Zero-key offline flow verified | PASS | — |
| F20 | Ask about this offer panel | `ui/views.py` (`_open_ask_offer_dialog`) | Implemented as `st.dialog(position="right")` side drawer with starters, citations, retry, clear | PASS | Interactive drawer opening verified structurally; full click-through inside dialog via CDP not separately scripted |

## 4. Test Commands & Results

- `python -m pytest -q` → **83 passed, 1 warning (Starlette/httpx deprecation), exit code 0**
- `python verify_browser.py` (live FastAPI `:8019` + Streamlit `:8519` + Chromium headless CDP) → **exit code 0**
  - `/api/health`: `{"status":"ok","engine_version":"2.9.1","apr_convention":"asli_rate_nominal_monthly_irr_x12_v2","mode":"offline","gemini_key_present":false}`
  - `/api/fixtures`: **13** synthetic fixtures
  - `/api/compare` (`12a` vs `12b`): **`WINNER`**, saving **`53742.36`**
  - `/_stcore/health`: **`ok`**
  - `/_stcore/agent/interact`: **`ready`**
  - 16 screenshots saved in `release_evidence/screenshots/` — **0 px horizontal overflow** at all 6 widths (`360`, `390`, `768`, `1024`, `1366`, `1920`).

## 5. Verification Journeys (J01–J12)

| ID | Result | Evidence |
|---|---|---|
| J01 | PASS | Live FastAPI + Streamlit startup, health endpoints, Agent API `ready` |
| J02 | PASS | `AppTest` wrong login, autofill (no auto-submit), sign-in, sign-out clearing state |
| J03 | PASS | Chromium Light/Dark screenshots across Login, Analyze, Compare, Samples, History, Docs (`overflow=0px`) |
| J04 | PASS | Quick Demo 02 (`26.62%` APR est, `₹5,00,000` principal, `₹6,34,879` total repayment, `₹26,453` EMI, `21.5712%` flat equiv.) |
| J05 | PASS | Existing `test_ingest_reconcile.py` + manual entry form wired |
| J06 | PASS | `qd_11` (`needs_review`), `04_bnpl_zero_cliff` unsupported, `test_f05_manual_validation_catches_bad_inputs` |
| J07 | PASS | `12a/12b` `WINNER` (`₹53,742.36`), swap verified in `AppTest`, tie & incompatible verified in pytest |
| J08 | PASS | `test_f02_session_isolated_history_rename_and_delete` + `sample_02_report.{pdf,csv,json}` |
| J09 | PASS | Zero-key offline flow, `test_f13_to_f19_ai_assistant_guardrails_and_fallback` |
| J10 | PASS | Numeric drift + timeout fallback verified with injected test doubles |
| J11 | PASS | Session-isolated SQLite tests block cross-session read/rename/delete |
| J12 | READY (scripted) | `start_demo.ps1`, `stop_demo.ps1`, `Dockerfile` created; clean-container rebuild NOT RUN (Docker daemon not verified) |

## 6. Release Decisions

| Gate | Decision | Notes |
|---|---|---|
| **DEMO DEPLOYMENT READY** | **READY (local offline synthetic demo)** | Starts cleanly with zero API keys; all 83 tests pass; live UI + API + Chromium screenshots verified |
| **FULL FEATURE VERIFICATION COMPLETE** | **BLOCKED** | Live Gemini API check **UNVERIFIED** (no `GEMINI_API_KEY` / `GEMINI_MODEL` configured); Docker clean build NOT RUN; open regulatory items C-02, C-05, C-06, C-07, F-02, AUD-05, M-3 preserved |
| **PRODUCTION ACCESS CONTROL** | **NOT IN SCOPE** | Demo login (`demo@aslirate.test` / `AsliRateDemo@2026`) is simulated only |
