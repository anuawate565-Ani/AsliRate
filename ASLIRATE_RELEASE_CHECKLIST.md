# AsliRate Release Checklist (Synthetic Local Demo)

**Engine:** `2.9.1` · **APR convention:** `asli_rate_nominal_monthly_irr_x12_v2` · **Worktree:** `apex_20261228_081138_72fc59`

## 1. Prerequisites

- Python `3.11+` (tested on Python `3.13.14`)
- Installed packages from `requirements.txt` (`pydantic`, `fastapi`, `uvicorn`, `python-dotenv`, `pdfplumber`, `streamlit==1.69.0`, `plotly==7.3.0`)
- No `GEMINI_API_KEY` required for offline synthetic demo
- For Unicode `₹` PDF rendering: Windows `segoeui.ttf`/`arial.ttf` (automatic), or Linux `fonts-dejavu-core` (included in `Dockerfile`), or override via `ASLIRATE_PDF_FONT`

## 2. Configuration (Secret-Free)

| Variable | Demo Default | Purpose |
|---|---|---|
| `ASLIRATE_OFFLINE` | `1` | Keeps extraction strictly offline (synthetic cache only) |
| `ASLIRATE_DB` | `data\asli_rate_demo.db` | Isolated SQLite audit/history DB |
| `ASLIRATE_API_HOST` | `127.0.0.1` | FastAPI bind host |
| `ASLIRATE_ENV` | `prod` | Disables OpenAPI `/docs` in non-dev mode |
| `ASLIRATE_AUDIT_RETENTION_DAYS` | `30` | Retention window (`1–365`) |
| `ASLIRATE_PDF_FONT` | *(auto-detected)* | Optional path to a `.ttf` font with `U+20B9` (`₹`) |

## 3. Reproducible Start / Stop (Windows PowerShell)

```powershell
# Start isolated offline demo (API :8000 + UI :8501)
.\start_demo.ps1

# Verify health endpoints
Invoke-RestMethod http://127.0.0.1:8000/api/health
Invoke-RestMethod http://127.0.0.1:8501/_stcore/health

# Stop demo processes
.\stop_demo.ps1
```

Manual single-UI launch:

```powershell
$env:ASLIRATE_OFFLINE = "1"
$env:ASLIRATE_DB = ".\data\asli_rate_demo.db"
python -m streamlit run ui/app.py --server.headless=true --server.address=127.0.0.1 --server.port=8501
```

## 4. Smoke Checks

- [x] Login screen shows `"Demo only · Use the sample credentials below"` and theme toggle works
- [x] Wrong password shows inline error; **Use demo credentials** fills both fields without auto-submitting
- [x] **Try Demo 02 (12% flat)** yields `26.62%` nominal `12 × monthly IRR` APR estimate (`30.11%` effective annual shown separately)
- [x] **Try Demo 11 (Needs review)** blocks calculation with `NET_DISBURSAL_MISMATCH`
- [x] **Compare Loans** ranks `12a` over `12b` (`WINNER`, saving `₹53,742.36`) and supports **Swap**
- [x] **My Analyses** isolates records per demo session, supports reopen, rename, JSON export, confirmed deletion, and clear
- [x] **Export** produces Unicode PDF (`₹` verified via `pdfplumber`), formula-safe CSV, and JSON
- [x] **Sign out** clears transient offer/evidence/chat state and retains only theme preference
- [x] `python -m pytest -q` passes (`83 passed, 0 failed`)

## 5. Recovery & Rollback

- **Backend unavailable:** Verify `logs\demo_api.log.err`; note the Streamlit UI runs in-process against `asli_rate.services` and stays functional even if FastAPI is stopped.
- **Port already in use:** Pass `-ApiPort 8010 -UiPort 8510` to `.\start_demo.ps1`.
- **Reset demo history:** Run `.\stop_demo.ps1` and delete `data\asli_rate_demo.db` (synthetic data only).
- **Missing font for `₹` in PDF:** Set `ASLIRATE_PDF_FONT` to a Unicode `.ttf` containing `U+20B9`; otherwise PDF falls back cleanly to `"Rs. "`.
- **Rollback:** Revert only the modified working-tree files or check out the previous commit `91cdcd1` in a clean branch without discarding unrelated user files.

## 6. Final Release Decisions

- **DEMO DEPLOYMENT READY:** **READY** (local offline synthetic demo)
- **FULL FEATURE VERIFICATION COMPLETE:** **BLOCKED** (live Gemini API check UNVERIFIED — no API key configured)
- **PRODUCTION ACCESS CONTROL:** **NOT IN SCOPE** (simulated demo login only)
