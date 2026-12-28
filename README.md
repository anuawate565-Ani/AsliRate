<picture>
  <source media="(prefers-color-scheme: dark)" srcset="ui/assets/logo_wordmark_dark.svg">
  <img src="ui/assets/logo_wordmark_light.svg" alt="AsliRate" height="48">
</picture>

# AsliRate

**Compare what you receive with what you repay.**

AsliRate is a local app for exploring the cost of Indian loan offers. It shows how interest, upfront deductions and financed add-ons affect the cash a borrower receives, the repayments and the estimated annual percentage rate (APR).

In the [comparison example](#compare-two-offers), a loan advertised at **12% on a reducing balance** costs **₹53,742.36 less** than a **10.5% flat-rate** loan over the same 36 months. You can inspect both offers, follow the repayment schedules and see how the app reached that result.

> [!IMPORTANT]
> **The standard demo runs offline with 13 fictional offers.** Upload and paste only recognize text that matches a bundled sample in the local cache. **The demo cannot extract terms from arbitrary real loan documents.** Even a new fictional offer can return **Not found in offline cache**. Start with **Sample Docs** or use **Manual entry** to explore different numbers.
>
> After setup, the demo needs no API key, cloud account or hosted service. Explanations and answers use local rules and prepared text. The Python engine calculates all financial figures.

**[Run locally](#run-locally-on-windows) · [See the worked example](#follow-the-money-in-demo-02) · [Open a sample report](release_evidence/sample_02_report.pdf) · [Record a demo](#record-a-short-demo)**

## Contents

- [Run locally on Windows](#run-locally-on-windows)
- [Choose an input method](#choose-an-input-method)
- [Follow the money in Demo 02](#follow-the-money-in-demo-02)
- [Understand the APR estimate](#understand-the-apr-estimate)
- [Compare two offers](#compare-two-offers)
- [Explore the app](#explore-the-app)
- [Browse all 13 samples](#browse-all-13-samples)
- [Record a short demo](#record-a-short-demo)
- [History, privacy and exports](#history-privacy-and-exports)
- [Local API](#local-api)
- [Project checks](#project-checks)
- [How the code fits together](#how-the-code-fits-together)
- [Optional Gemini integration](#optional-gemini-integration)
- [Troubleshooting](#troubleshooting)
- [Scope and limitations](#scope-and-limitations)

## Run locally on Windows

Use **Git**, **PowerShell** and **Python 3.11 or later**. Check `python --version` before you start. The first download and package installation require internet access unless you already have the files locally.

### 1. Get the source

Open PowerShell in the directory where you want to put the project.

```powershell
git clone https://github.com/anuawate565-Ani/AsliRate.git
Set-Location .\AsliRate
```

If your checkout already contains `start_demo.ps1` and `ui/app.py`, continue to step 2. If the default branch is missing the demo, fetch the [UI and demo revision in PR #6](https://github.com/anuawate565-Ani/AsliRate/pull/6) in the fresh clone.

```powershell
git fetch origin refs/pull/6/head
git switch --detach FETCH_HEAD
```

Run the remaining commands from the repository root, alongside [pyproject.toml](pyproject.toml) and [start_demo.ps1](start_demo.ps1).

### 2. Install the dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

[requirements-dev.txt](requirements-dev.txt) includes the [runtime packages](requirements.txt) plus pytest, HTTPX and coverage. The launcher uses the local virtual environment automatically. Activation is optional.

### 3. Start the demo

```powershell
.\start_demo.ps1
```

Wait for both processes to start. Open [AsliRate in your browser](http://127.0.0.1:8501). The [API health response](http://127.0.0.1:8000/api/health) should contain `"status": "ok"` and `"mode": "offline"`. Both addresses point to your own computer.

| Demo sign-in | Public example value |
| --- | --- |
| Email | `demo@aslirate.test` |
| Password | `AsliRateDemo@2026` |

Select **Use demo credentials**, then **Sign in**. The sign-in screen simulates account access for a presentation. Anyone with these values can enter the demo.

**To see your first result**, open **Sample Docs**, search for `flat` and choose **NBFC Flat Rate + Insurance**. Expand **Preview document text**, then select **Try this sample**. The result should show **26.62%** as the AsliRate APR estimate. You can also use **Try Demo 02 (12% flat)** on **Analyze Loan**.

### 4. Stop both processes when finished

```powershell
.\stop_demo.ps1
```

The [stop script](stop_demo.ps1) reads `logs/demo_pids.json` and stops the recorded UI and API processes. Closing the browser leaves them running. Stop the current demo before starting another instance from the same folder.

## Choose an input method

| Analyze Loan tab | How it works offline |
| --- | --- |
| **Sample offer** | Select a bundled example, optionally set bounce events or late-payment months, then click **Analyze loan**. |
| **Upload document** | Choose a bundled UTF-8 TXT file, or a text PDF whose extracted content matches the cache. Click **Extract & review document**. |
| **Paste text** | Copy the complete text from a sample preview, including the synthetic sample notice. Click **Extract & review pasted text**. |
| **Manual entry** | Enter supported loan terms directly and confirm them. This route works without a document or cache match. |

### Try the document review flow

1. In the cloned repository, locate [02_nbfc_flat_insured.txt](fixtures/documents/02_nbfc_flat_insured.txt) under `fixtures/documents/`.
2. Upload that file through **Analyze Loan → Upload document**. Use the original TXT for this walkthrough. The exported PDF is a result report with different text.
3. Inspect the proposed values, source excerpts where available, and any issues. Tick the review checkbox and choose **Confirm & view calculated result**.
4. To change the terms used in a calculation, use **Manual entry**. Saving a review annotation records a note in the current session. It does not recalculate the offer.

The [reader](asli_rate/extract/ingest.py) normalizes Unicode, letter case and whitespace, then computes a SHA-256 fingerprint of the text. The [local cache](fixtures/cache/extraction_cache.json) maps known fingerprints to prepared extraction data. The file name alone cannot produce a match. A changed amount, missing line or PDF layout change can alter the fingerprint.

**If you see “Not found in offline cache”**, pick the original TXT file or enter the terms manually. The app has read the input but could not match it to a prepared example.

The reader accepts files up to 5,000,000 bytes, PDFs up to 30 pages and text up to 60,000 characters. The UI rounds the displayed limit down to 4 MB. Image-only scans and PDFs averaging fewer than 20 extracted characters per page are rejected. There is no OCR step.

### Try your own numbers

For a simple manual example, enter a fictional lender, INR `500000.00`, 24 months, `12.00` percent, a fixed reducing rate, and a fee of `0.00`. Set the sanction date to 10 January 2026 and the first EMI to 10 February 2026. Tick the confirmation and select **Calculate manual offer**.

Repeat with a ₹5,000 upfront processing fee and a stated GST rate of 18%. Compare the amount received and the APR estimate. With these inputs, the payout falls from ₹5,00,000 to ₹4,94,100 and the nominal APR estimate rises from 12.00% to 13.20%.

The form models an individual commercial-bank personal term loan with a single disbursement and monthly payments. It takes the principal, tenure, rate basis, rate type, dates, processing fee and fee tax details. It does not expose every charge type in the sample library. Validation accepts INR, principal from ₹1,000 to ₹10,00,00,000, tenure from 1 to 360 months and a stated annual rate from 0% to 100%. Additional model checks apply.

## Follow the money in Demo 02

The [synthetic offer](fixtures/documents/02_nbfc_flat_insured.txt) quotes **12% flat** on a ₹5,00,000 loan for 24 months. Two charges affect the borrower differently.

| What happens | Amount | Effect |
| --- | ---: | --- |
| Principal sanctioned | ₹5,00,000.00 | Starting amount |
| Processing fee | ₹10,000.00 | 2% of principal, deducted upfront |
| GST on that fee | ₹1,800.00 | Deducted with the fee |
| **Cash received** | **₹4,88,200.00** | Principal minus ₹11,800 |
| Insurance premium | ₹12,000.00 | Financed, bringing the opening balance to ₹5,12,000 |
| Scheduled interest | ₹1,22,879.99 | Interest on the financed balance |
| **Total repaid** | **₹6,34,879.99** | Sum of 24 scheduled payments |
| **Total borrowing cost** | **₹1,46,679.99** | Total repaid minus cash received |

The regular equated monthly instalment (EMI) is ₹26,453.33. The final instalment is ₹26,453.40 after rounding. The insurance is already in the repayment balance, and the upfront fee and GST have already reduced the cash received. Subtracting cash received from total repayment counts each charge once.

The result carries a **red review flag**. Ask **“Is insurance optional or mandatory?”** The sample discloses the premium but leaves that question unanswered. A useful follow-up for the lender is to request the same quotation without insurance.

[Read the PDF](release_evidence/sample_02_report.pdf) · [Inspect the repayment rows in CSV](release_evidence/sample_02_report.csv) · [View the structured JSON](release_evidence/sample_02_report.json)

## Understand the APR estimate

A flat rate applies to the original balance throughout the term. A reducing rate applies to the outstanding balance as principal is repaid. Even with the same quoted percentage, these methods can produce different payments.

The [financial engine](asli_rate/engine/analyze.py) builds the monthly schedule using Python `Decimal` arithmetic. It subtracts upfront deductions from the principal to find the cash received. The [rate solver](asli_rate/engine/apr.py) then finds the monthly internal rate of return (IRR), the rate `r` at which the discounted payments equal that cash amount.

```text
Cash received = sum of payment[t] / (1 + r)^t for months t = 1 through n
```

| Rate shown for Demo 02 | Value | Meaning |
| --- | ---: | --- |
| Advertised annual rate | 12.00% | Flat interest quote |
| Printed APR | 18.00% | Figure written in the synthetic document |
| AsliRate APR estimate | **26.62%** | Monthly IRR multiplied by 12, expressed as a percentage |
| Effective annual rate | **30.11%** | The same monthly IRR compounded over 12 months, `((1 + r)^12 − 1) × 100` |

The estimate is **14.62 percentage points** above the advertised flat rate and **8.62 percentage points** above the printed APR. The two gaps answer different questions. The printed APR cannot be reproduced under this model from the disclosed terms alone. Ask for the lender’s calculation sheet to understand its timing, charges and annualization convention.

The model uses equal monthly periods. The rate convention is `asli_rate_nominal_monthly_irr_x12_v2`. Keep the same convention on both sides of a comparison.

## Compare two offers

Open **Compare Loans** and select **Comparison Offer A (Reducing)** and **Comparison Offer B (Flat)**. Use **Swap** to reverse the columns. The last column shows B minus A where a difference is available.

| Both loans are ₹5,00,000 over 36 months | [12A](fixtures/documents/12a_lender_reducing_fee.txt) | [12B](fixtures/documents/12b_lender_flat_low_headline.txt) |
| --- | ---: | ---: |
| Advertised annual rate | 12.00% reducing | 10.50% flat |
| Cash received | ₹4,94,100.00 | ₹5,00,000.00 |
| Total repayment | ₹5,97,857.63 | ₹6,57,499.99 |
| Total borrowing cost | ₹1,03,757.63 | ₹1,57,499.99 |

**12A costs ₹53,742.36 less** in this example. The upfront fee reduces the cash received under 12A, but the smaller scheduled payments more than offset that deduction. The [comparison test](tests/test_golden.py) checks both the selected offer and the difference.

The [comparison rules](asli_rate/engine/compare.py) block a direct ranking when tenures differ, either rate is variable, the principal gap exceeds ₹1,000, only one loan has a bullet repayment, or either loan has a moratorium. For a smaller principal difference, the engine can compare APR but withholds a rupee saving. A rupee cost comparison requires exactly equal principals.

Try **08** against **12A** to see **Not directly comparable**. The table still shows the terms that differ.

## Explore the app

| Page | What to try |
| --- | --- |
| **Analyze Loan** | Review the verdict, amount received, EMI, total repayment and APR. Open the schedule or inspect the cost curve. |
| **Compare Loans** | Select two bundled offers, swap them and inspect any reasons a ranking is withheld. |
| **Sample Docs** | Search by name or topic, filter by category, preview a source document and run it. |
| **My Analyses** | Reopen a saved result, rename its display label, download JSON, delete an entry or clear the session history. |
| **How It Works** | Follow the analysis steps and open the flat-rate example. |
| **Documentation** | Review the calculation method, references and model limitations. |
| **Settings** | Switch light or dark mode, check the processing mode and retention window, or sign out. |

On a calculated result, **Breakdown & explain** separates the interest structure from the effect of add-ons. **Charts & cost curve** and **Schedule** show how payments develop over time. **Flags, clauses & questions** suggests points to clarify with the lender. **Evidence & missing** distinguishes missing details from explicit zero values and shows source excerpts where available.

Use **Ask about this offer** for questions about the selected result. The offline assistant handles supported topics with rules and prepared answers. **Explain in simple words** summarizes the engine figures. The chat and explanations do not supply new financial terms.

## Browse all 13 samples

The [sample catalogue](fixtures/meta.json) lists the expected outcome for each case. A calculated result can still have a red warning. A `needs_review` status means a conflict or unsupported structure blocked the calculation.

| Sample document | What to look for |
| --- | --- |
| [01 · Clean Bank Personal Loan](fixtures/documents/01_bank_pl_reducing_fee.txt) | How an upfront fee changes the APR on a reducing loan |
| [02 · NBFC Flat Rate + Insurance](fixtures/documents/02_nbfc_flat_insured.txt) | Flat interest, financed insurance and a printed APR discrepancy |
| [03 · Gold Loan Bullet Repayment](fixtures/documents/03_gold_bullet_auction.txt) | A large payment at maturity and collateral terms |
| [04 · BNPL Step-Up Promo Cliff](fixtures/documents/04_bnpl_zero_cliff.txt) | Review required for an unsupported change in promotional terms |
| [05 · Credit Card EMI + Fee](fixtures/documents/05_card_emi_fee.txt) | The effect of a fee on an instalment plan |
| [06 · Home Loan Floating Baseline](fixtures/documents/06_home_loan_baseline.txt) | A snapshot at the current rate, before any future reset |
| [07 · Prepayment Penalty Scenario](fixtures/documents/07_prepay_penalty.txt) | Prepayment terms and the limits of the simulator |
| [08 · Bundled Credit-Shield Insurance](fixtures/documents/08_credit_shield_insurance.txt) | Interest on a financed add-on |
| [09 · Bounce & Late Penalty Stress](fixtures/documents/09_bounce_late_penalty.txt) | Scenario charges shown separately from contractual APR |
| [10 · Capitalized Moratorium Loan](fixtures/documents/10_moratorium_capitalized.txt) | How interest added to the balance affects later payments |
| [11 · Net Disbursal Mismatch](fixtures/documents/11_net_disbursal_mismatch.txt) | Review required because the printed net amount omits GST |
| [12A · Comparison Offer A](fixtures/documents/12a_lender_reducing_fee.txt) | Reducing interest with a processing fee |
| [12B · Comparison Offer B](fixtures/documents/12b_lender_flat_low_headline.txt) | A lower headline quote using flat interest |

## Record a short demo

| Time | Show on screen | Explain |
| --- | --- | --- |
| 0–10 s | **Sample Docs → 02 → Preview document text** | “This fictional offer quotes 12% flat. How much does the borrower actually receive?” |
| 10–25 s | **Try this sample → Breakdown & explain** | “The fee and GST bring the payout down to ₹4,88,200. Insurance is added to the balance.” |
| 25–40 s | **Schedule** and the APR card | “The borrower repays ₹6,34,879.99 over 24 months. Those cash flows give a nominal APR estimate of 26.62%.” |
| 40–50 s | **Ask about this offer** and the insurance question | “The document gives a price but leaves out whether the cover is optional.” |
| 50–60 s | **My Analyses → Reopen** | “The result is saved locally. This walkthrough uses the offline demo.” |

## History, privacy and exports

**My Analyses** lists up to 50 recent, unexpired records for the current demo session. **Reopen** displays the saved calculation. **Rename analysis** changes its label. Delete an individual entry or use **Clear session history** to remove that session’s records after confirmation.

- The launcher sets the SQLite path to `data/asli_rate_demo.db`. A direct run without an override uses `data/asli_rate.db`. The `ASLIRATE_DB` environment variable selects a different path.
- The [storage layer](asli_rate/services/storage.py) retains structured inputs, calculation results, flags, a fingerprint, timestamps, session identifiers and display names. An uploaded file name can appear as the display name. It strips raw document text, evidence quotes and reset-clause wording from the audit payload.
- The default retention window is **30 days**. `ASLIRATE_AUDIT_RETENTION_DAYS` accepts 1–365. Expired records are filtered from history and purged on subsequent writes or by the CLI purge command.
- Sign-out clears the active session. A later sign-in gets a new session ID. Signing out does not erase the existing database. To remove visible records, clear the session’s history before signing out.
- For uploaded or pasted text, the service can already calculate and save a result when extraction succeeds. Confirmation controls when that result becomes active in the UI. Reopened results lack the original source excerpts.

Open **Export** on a current result to download a PDF report, CSV with schedule rows or JSON. Recalculate if the app marks a result as stale. Downloads are separate local copies and can contain loan details. Use fictional data for demonstrations.

## Local API

The launcher starts FastAPI on `127.0.0.1:8000`. The Streamlit UI calls the Python services directly. The HTTP endpoints expose those services to other local clients. The demo login belongs to the UI and provides no API authentication.

| Method | Route | Request or response |
| --- | --- | --- |
| GET | `/api/health` | Status, engine version, APR convention, mode and a key-presence flag |
| GET | `/api/fixtures` | Bundled identifiers in `stem`, lender names, product types and synthetic flags |
| POST | `/api/analyze` | JSON with `mode` set to `fixture`, `text` or `corrected`. Text defaults to offline lookup. |
| POST | `/api/manual` | JSON with `mode` set to `manual`, an `offer` object and `confirmed_manual_entry` set to `true`. Omit the server-generated `offer_id` and `source`. |
| POST | `/api/compare` | Supply exactly two `fixture_ids` or two complete `offers` in a single request. |

### PowerShell examples

Run these while the demo is running. Adjust the port if you chose a custom one.

```powershell
$apiRoot = 'http://127.0.0.1:8000/api'
Invoke-RestMethod -Uri "$apiRoot/health"
Invoke-RestMethod -Uri "$apiRoot/fixtures"

$sample = @{ mode = 'fixture'
             fixture_id = '02_nbfc_flat_insured' } | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri "$apiRoot/analyze" -ContentType 'application/json' -Body $sample
$result.status
$result.analysis.asli_rate_apr_estimate_pct

$pair = @{ fixture_ids = @('12a_lender_reducing_fee', '12b_lender_flat_low_headline') } | ConvertTo-Json
$comparison = Invoke-RestMethod -Method Post -Uri "$apiRoot/compare" -ContentType 'application/json' -Body $pair
$comparison.winner_offer_id
$comparison.saving_rs
```

For Demo 02, expect `ok` and `26.6154`. The comparison should return `12a_lender_reducing_fee` and `53742.36`. Read the response status before using `analysis`. A request can complete successfully with a `needs_review` result and no calculated APR.

[api/main.py](api/main.py) defines the JSON contracts and error handling. The API accepts request bodies up to 1 MiB and uses a per-IP token bucket with capacity 30 and a refill rate of 30 requests per minute. An unknown offline text returns HTTP 404 with `NOT_CACHED`. The file picker is part of Streamlit. The API has no multipart file-upload route.

## Project checks

Run these from the root after installing the development dependencies. The first command enables offline mode in this PowerShell session.

```powershell
$env:ASLIRATE_OFFLINE = '1'
.\.venv\Scripts\python.exe -m asli_rate.cli check
.\.venv\Scripts\python.exe -m asli_rate.cli analyze fixtures/offers/02_nbfc_flat_insured.json
.\.venv\Scripts\python.exe -m pytest -q
```

- **Fixture check** compares the outcome for every bundled TXT file with [fixtures/meta.json](fixtures/meta.json). Expected counts are `fixtures_ok = 11` and `fixtures_needs_review = 2`. Samples 04 and 11 deliberately require review. The check writes analysis records to the configured SQLite database.
- **CLI analysis** prints the engine result for a structured offer. The CLI also accepts TXT and text PDF paths through the offline document route. The structured JSON route goes straight to the engine.
- **Test suite** covers [calculation vectors](tests/test_engine_vectors.py), [sample outcomes](tests/test_golden.py), [ingestion and reconciliation](tests/test_ingest_reconcile.py), [storage and API behavior](tests/test_storage_service_api.py), [feature checks](tests/test_features_f01_f20.py) and [UI navigation](tests/test_ui_smoke.py). [tests/conftest.py](tests/conftest.py) isolates the test database.

For maintenance, `.\.venv\Scripts\python.exe -m asli_rate.cli purge` removes expired rows from the currently configured database. Check `ASLIRATE_DB` before running it.

## How the code fits together

The sample picker reads structured offers. Upload and paste first resolve text against the cache. Manual entry builds an offer from the form. Each route passes through validation and reconciliation. If the terms are consistent and supported, the engine constructs the schedule, solves the monthly rate and generates flags. The UI displays the resulting figures and explanations.

| Location | Responsibility |
| --- | --- |
| [ui/app.py](ui/app.py), [ui/views.py](ui/views.py), [ui/theme.py](ui/theme.py) | Streamlit navigation, demo login, forms, review, results, history and appearance |
| [api/main.py](api/main.py) | FastAPI request models, routes and errors |
| [asli_rate/domain/](asli_rate/domain/) | Pydantic data models, enums and validation rules |
| [asli_rate/extract/](asli_rate/extract/) | Document reading, cache matching, extraction response parsing and reconciliation |
| [asli_rate/engine/](asli_rate/engine/) | Charges, schedules, APR, comparisons, flags, scenarios and verdicts |
| [asli_rate/services/](asli_rate/services/) | Analysis workflow, SQLite storage, explanations, Q&A and exports |
| [asli_rate/narrate/](asli_rate/narrate/) | Explanations of flags and questions for lenders |
| [fixtures/documents/](fixtures/documents/), [fixtures/offers/](fixtures/offers/) | Fictional source documents and matching structured offers |
| [tests/](tests/), [tests/reference.py](tests/reference.py) | Automated checks and independent reference calculations |
| [release_evidence/](release_evidence/) | Example reports, screenshots and a recorded verification summary |

The [project configuration](pyproject.toml) identifies version **2.9.1**. Runtime dependencies include Streamlit and Plotly for the interface, FastAPI and Uvicorn for HTTP, Pydantic for validation, pdfplumber for text PDFs and python-dotenv for configuration. See [requirements.txt](requirements.txt) for the pinned versions.

## Optional Gemini integration

The standard [demo launcher](start_demo.ps1) forces offline mode and removes `GEMINI_API_KEY` from the launching PowerShell session. The walkthrough above uses no external model.

The [optional extraction client](asli_rate/extract/gemini_client.py) requires the separate `google-genai` package, network access, a valid server-side `GEMINI_API_KEY` and an accessible model identifier in `GEMINI_MODEL`. The SDK is absent from the default requirements. Running the UI separately with `ASLIRATE_OFFLINE=0` and those settings makes the live option available. In **Upload document**, the user must allow document text to be sent to Google Gemini. Paste uses the same consent setting.

With consent, the app can send extracted text to an external service. The client requests structured data and retries once if the returned structure is invalid. The [assistant module](asli_rate/services/ai_assistant.py) also has optional explanation and Q&A paths. Financial calculations stay in Python. Live provider availability and extraction quality are unverified in the offline walkthrough. Keep keys out of source control and use synthetic examples for evaluation.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| PowerShell cannot find `start_demo.ps1` or `ui/app.py` | Run `Get-Location` and check that you are at the repository root on a revision containing the demo. See [step 1](#1-get-the-source). |
| The browser cannot connect | Wait briefly, then check `logs/demo_ui.log.err` and `logs/demo_api.log.err`. Confirm that the local virtual environment contains the dependencies. |
| A previous demo is still running | Run the stop script from its original folder. For occupied default ports, start with `.\start_demo.ps1 -UiPort 8502 -ApiPort 8001` and use the addresses it prints. |
| An upload misses the cache | Use the [bundled TXT](fixtures/documents/02_nbfc_flat_insured.txt) unchanged or select **Manual entry**. |
| The result needs review | Read the listed conflict or unsupported term. For a completed calculation, try sample 01 or 02. |
| A dialog has poor contrast in light mode | Close the dialog, switch to dark mode and reopen it. |
| History is empty after sign-in | Each demo login starts a separate session. Export anything you want to keep before signing out. |

## Scope and limitations

The engine models INR term loans with one disbursement and monthly repayments. The first payment interval must fall within the supported 25–40 day window. Staged disbursements, recurring charges and promotional step changes can block calculation. Floating-rate results show a snapshot. The full prepayment simulator is deferred. Late-payment and bounce scenarios illustrate possible extra costs separately from the contractual schedule.

The color verdict is an educational prompt for review. The estimate depends on the supplied terms and the stated monthly model. It does not replace a lender’s Key Facts Statement (KFS), establish regulatory compliance or provide financial or legal advice. For a real decision, confirm the lender’s computation sheet, repayment schedule and charge disclosures.

[Calculation code](asli_rate/engine/apr.py) · [Method references](docs/regulatory_sources.md) · [Illustration benchmark](tests/benchmarks/rbi_kfs_illustration.json)
