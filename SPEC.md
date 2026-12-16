# AsliRate: SPEC.md

**Version:** 1.0 (consolidated)
**Engine version:** 1.0.0
**APR convention:** `effective_annual_xirr_act365`
**Builder:** KeplerCrew (BYOM, Windows host, WSL2 Ubuntu)
**Run 1 goal:** deterministic engine complete, all 13 offers green under `pytest`, `--offline` demo working end to end.

This file is the single source of truth. It replaces Parts 1 to 6 and the Completion Pack. Where any earlier draft conflicts with this file, this file wins.

---

## Contents

1. Project Overview and Run 1 Exit Criteria
2. Repository, Environment, and Build Order
3. Strict Data Contracts (Pydantic)
4. Deterministic `engine/` Specifications
5. Golden Fixtures and `tests/golden.json`
6. LLM Extraction, Offline Mode, and Grounded Narration
7. Service, API, Storage, UI, and Run Commands
8. Test Plan and Exit-Criteria Mapping
9. Runs 2 to 4 and the 2-Minute Demo
- Appendix A. The 13 Offer Files
- Appendix B. Run 1 Checklist

---

## 1. Project Overview and Run 1 Exit Criteria

### 1.1 What It Does

AsliRate takes one Indian loan offer (pasted text, `.txt`, or `.pdf`) and returns:

- the true annual cost of the loan (APR),
- the rupee cost of every term outside the headline rate,
- a verdict (GREEN, AMBER, or RED) with the flags behind it,
- three lines to negotiate before signing,
- a side-by-side ranking when two offers are compared.

**Tagline:** `12% advertised. 30% actual.` The `30` is `round(apr_pct)` of fixture `02_nbfc_flat_insured`. The test suite asserts this.

### 1.2 Non-Negotiable Principles

1. **All arithmetic is Python**, inside `asli_rate/engine/`. No LLM computes, converts, rounds, or invents a number.
2. **The LLM is optional** and does only two things: extracts JSON from a document, and rewrites template sentences. Every extracted value passes evidence, schema, and arithmetic checks. Every rewritten sentence passes a digit-level check.
3. **Offline is the proof mode.** All 13 offers must analyze with no API key and no network.
4. **Engine first.** The engine and its golden tests are green before any LLM code is written.
5. **Stress is a user scenario, never an extracted fact.** No document states bounce counts or prepayment months.

### 1.3 Binding Definitions

| Term | Definition |
|---|---|
| **Advertised rate** | `rate.headline_pct`, exactly as printed. |
| **Baseline APR** | XIRR of the advertised schedule: `+principal_rs` at t0, then the advertised EMIs. Measures what a clean reducing-balance loan costs under the same convention. |
| **True APR** | XIRR of the borrower's dated cash flows on the analysed credit path: `+net_disbursal_rs` at t0, then every EMI and event outflow. |
| **Gap (pp)** | `apr_pct − advertised_pct`. Display only. |
| **Excess (pp)** | `apr_pct − baseline_apr_pct`. Drives the verdict. |
| **Cost of credit** | Sum of all outflows minus `net_disbursal_rs`. |
| **Cost advertised** | Sum of advertised EMIs minus `principal_rs`. |
| **Cost structure** | Sum of structure-path EMIs minus `principal_rs`. Includes flat conversion, moratorium, and cliff rate, but no add-ons. |
| **Structure effect** | `cost_structure − cost_advertised`. |
| **Add-on effect** | `cost_of_credit − cost_structure`. Covers fees, GST, financed insurance, interest on financed items, and charges. |
| **Hidden cost** | `cost_of_credit − cost_advertised`, which equals structure effect plus add-on effect. This is the headline rupee figure. |

### 1.4 APR Convention and Regulatory Caveat

- The convention is `effective_annual_xirr_act365`. Monthly schedules are compounded per period, and the APR is the annual effective rate from XIRR using actual days divided by 365.
- A clean 11.5% reducing loan has an effective annual XIRR of about 12.07%, because monthly compounding adds about 0.57 pp. This is why verdicts use `excess_pp` against the baseline and not the headline.
- The convention is a single constant, `APR_CONVENTION`, in `asli_rate/constants.py`. The UI footnote is generated from it.
- RBI's Key Fact Statement norms require lenders to disclose an APR. Verify the convention against current RBI directions before the demo.
- Every UI screen carries this footer: *"Estimate from the document you provided. Not financial advice. Confirm terms against the lender's Key Fact Statement."*

### 1.5 Scope

**IN (Run 1):**
- Text paste, `.txt` upload, and `.pdf` upload (local `pdfplumber`, no network). Upload is UI-only (§7.1).
- Extraction JSON with evidence quotes, Pydantic validation, arithmetic reconciliation, and an editable correction form.
- Deterministic engine: XIRR, flat-to-reducing conversion, fees, GST, financed insurance, moratorium, cliff promo paths, prepayment simulator, penalty APR, flags, verdict, two-offer ranker, cumulative cost curve.
- Template narration, with optional Gemini rewrite gated by a digit check.
- FastAPI service layer, single-page Streamlit UI, SQLite audit log.
- 13 offer files covering 12 fixtures (fixture 12 is a two-offer comparison).
- `--offline` mode.

**OUT (deliberately):** auth, accounts, multi-user, cloud deploy, live rate feeds, non-English output, comparison of more than two offers, mobile app, property-based tests (Run 2), FOIR check (Run 2), Hindi, Marathi, and Tamil output (Run 3), print-to-PDF (Run 3), scanned-PDF OCR (never in Run 1), Chart.js (charts are Plotly).

### 1.6 Stack

FastAPI service layer over an importable `engine/` package · SQLite audit log · Streamlit UI · pytest and `hypothesis` (Run 2) · Gemini via BYOM (optional) · Plotly · local only, on WSL2.

### 1.7 Run 1 Exit Criteria

All items must be true before Run 1 is declared complete.

- [ ] `pytest` reports 0 failed, 0 errors, and 0 skipped.
- [ ] With `ASLIRATE_OFFLINE=1` and sockets blocked by `tests/conftest.py`, all 13 offers analyze. All 12 fixtures match `tests/golden.json` within tolerance and fall inside the §5.3 bands.
- [ ] All 13 bundled documents extract from cache and reconcile to `pass`.
- [ ] Text-mode and fixture-mode analyses match on `apr_pct`, `verdict`, and `flag_codes` for all 13 documents.
- [ ] `uvicorn api.main:app --host 127.0.0.1 --port 8000` serves `GET /api/health` with 200, and `POST /api/analyze` with 200 for all 13 fixtures.
- [ ] `streamlit run ui/streamlit_app.py --server.headless true --server.port 8501 -- --offline` serves `GET /_stcore/health` with 200, and the sidebar lists all 13 offers.
- [ ] Every number shown in the UI comes from a `fmt_*` function applied to an engine output. `ui/` contains no numeric literals except layout constants on the allowlist in `test_ui_smoke.py`.
- [ ] `tests/golden.json` is committed. `tests/build_golden.py` is not re-run after Run 1 unless `ENGINE_VERSION` changes.
- [ ] Cold start (import plus first analyze) completes in under 3 seconds on WSL2.
- [ ] `README.md` contains the commands in §7.5 and the golden summary table from §5.3.
- [ ] `asli_rate.engine` imports with sockets, environment, and filesystem access disabled.

---

## 2. Repository, Environment, and Build Order

### 2.1 Environment

- Windows host with WSL2 running Ubuntu. The repository lives at `~/asli-rate` on the Linux filesystem, **not** under `/mnt/c`, because cross-filesystem I/O is much slower.
- Python 3.11 or 3.12. No Docker, no database server.
- WSL2 forwards `localhost` to Windows, so the demo runs at `http://localhost:8501` (Streamlit) and `http://localhost:8000` (FastAPI).

### 2.2 Dependency and Config Files

**`requirements.txt`**
```
pydantic==2.9.2
fastapi==0.115.0
uvicorn==0.30.6
httpx==0.27.2
streamlit==1.38.0
plotly==5.24.1
pdfplumber==0.11.4
google-genai>=1.0,<2.0
```

**`requirements-dev.txt`**
```
-r requirements.txt
pytest==8.3.3
hypothesis==6.112.1
reportlab==4.2.5
```

**`pytest.ini`**
```
[pytest]
testpaths = tests
pythonpath = .
addopts = -q
```

**`.env.example`**
```
ASLIRATE_OFFLINE=1
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
ASLIRATE_DB=data/asli_rate.db
```

### 2.3 Repository File Tree

Every file below must exist when Run 1 ends. No other source files may be created, except `__pycache__/` and `.venv/`.

```
asli-rate/
├── README.md
├── requirements.txt
├── requirements-dev.txt
├── pytest.ini
├── .env.example
├── asli_rate/
│   ├── __init__.py
│   ├── constants.py            # every threshold and convention
│   ├── schemas.py              # Pydantic models and type aliases
│   ├── service.py              # in-process facade used by API and UI
│   ├── storage.py              # SQLite audit log
│   ├── engine/                 # deterministic math, no I/O
│   │   ├── __init__.py
│   │   ├── money.py            # q2, q4, Indian-grouping formatters
│   │   ├── dates.py            # add_months, installment dates, year fractions
│   │   ├── xirr.py             # bisection + Newton XIRR with guards
│   │   ├── flat_convert.py     # flat → reducing nominal rate
│   │   ├── schedule.py         # schedules for all rate paths, path_metrics
│   │   ├── fees.py             # fee, GST, insurance treatment
│   │   ├── penalty.py          # bounce, late fee, penalty APR
│   │   ├── prepay.py           # prepayment simulator and breakeven
│   │   ├── cost_curve.py       # cumulative cost series
│   │   ├── flags.py            # flag evaluation
│   │   ├── verdict.py          # GREEN / AMBER / RED
│   │   ├── analyze.py          # analyze_offer(): orchestration
│   │   └── compare.py          # two-offer ranker
│   ├── extract/                # the only package that may touch files or the LLM SDK
│   │   ├── __init__.py
│   │   ├── ingest.py           # txt / pdf bytes → text, normalization, hashing
│   │   ├── reconcile.py        # evidence, schema, arithmetic checks
│   │   ├── offline_cache.py    # normalized-text hash → cached envelope
│   │   └── gemini_client.py    # optional live extraction; only SDK importer
│   └── narrate/
│       ├── __init__.py
│       ├── templates.py        # flag → sentence template; negotiation lines
│       ├── polish.py           # optional Gemini rewrite of templates
│       └── digit_check.py      # digit-level verification
├── api/
│   ├── __init__.py
│   └── main.py                 # FastAPI app
├── ui/
│   └── streamlit_app.py        # single-page UI
├── tools/
│   └── render_fixtures.py      # adds stated figures, writes documents and cache
├── tests/
│   ├── conftest.py             # offline env, socket guard
│   ├── reference.py            # independent Decimal oracle (no asli_rate imports)
│   ├── build_golden.py         # writes tests/golden.json (run once)
│   ├── golden.json             # frozen expected values
│   ├── test_money_dates.py
│   ├── test_xirr.py
│   ├── test_flat_convert.py
│   ├── test_schedule.py
│   ├── test_fees.py
│   ├── test_penalty_prepay.py
│   ├── test_flags_verdict.py
│   ├── test_golden.py          # parametrized over 13 offers + comparison
│   ├── test_compare.py
│   ├── test_schemas.py
│   ├── test_reconcile.py
│   ├── test_extract_offline.py
│   ├── test_narrate.py
│   ├── test_ingest.py
│   ├── test_storage.py
│   ├── test_service.py
│   ├── test_api.py
│   └── test_ui_smoke.py
├── fixtures/
│   ├── offers/                 # 13 offer JSON files (Appendix A)
│   ├── documents/              # 13 .txt documents, generated
│   └── cache/
│       └── extraction_cache.json   # normalized-text hash → envelope, generated
└── data/
    └── .gitkeep
```

### 2.4 Run 1 Build Order (Critical Path)

KeplerCrew writes everything in one session, in this order. Each file is complete when written. No `TODO`, no placeholder bodies, no stubs.

1. `asli_rate/constants.py`, `asli_rate/engine/money.py`, `asli_rate/engine/dates.py`, `asli_rate/schemas.py`
2. All other `asli_rate/engine/*.py`, plus `tests/test_money_dates.py` through `tests/test_compare.py`
3. `fixtures/offers/*.json` (13 files, Appendix A)
4. `tests/reference.py` (independent oracle)
5. `tools/render_fixtures.py`, which adds the `stated` block, writes `fixtures/documents/*.txt`, and writes `fixtures/cache/extraction_cache.json`
6. `tests/build_golden.py`, which writes `tests/golden.json`. Run once. It must exit 0.
7. `pytest tests/test_money_dates.py tests/test_xirr.py tests/test_flat_convert.py tests/test_schedule.py tests/test_fees.py tests/test_penalty_prepay.py tests/test_flags_verdict.py tests/test_golden.py tests/test_compare.py`. Must be green before step 8.
8. `asli_rate/extract/*`, `asli_rate/narrate/*`, `asli_rate/storage.py`, `asli_rate/service.py`, and their tests
9. `api/main.py`, `ui/streamlit_app.py`, `tests/test_api.py`, `tests/test_ui_smoke.py`
10. Full `pytest` with sockets blocked, then the smoke checks in §8.2

**Run 1 finishes in one pass.** Any red test after step 10 is fixed in code. Golden values are never regenerated in Run 1. If `build_golden.py` fails a band, the engine or the reference is wrong, and the fix belongs in the code, not in the band.

---

## 3. Strict Data Contracts (Pydantic)

This section is normative. `schemas.py`, `constants.py`, and `extract/reconcile.py` must match it exactly.

### 3.1 Conventions

- **Base class.** Every model inherits `StrictModel`: `extra="forbid"`, `frozen=True`, `str_strip_whitespace=True`, `validate_default=True`.
- **Money (`Rs`).** `Decimal`, quantized to 0.01 with `ROUND_HALF_UP`, `>= 0`. Never a float.
- **Percent (`Pct`).** `Decimal`, quantized to 0.01, between 0 and 100. Percentages are in percent units: `12` means 12%.
- **APR output (`Apr4`).** `Decimal`, quantized to 0.0001. Used only in outputs.
- **Floats.** Rejected on input. The API accepts decimal strings only.
- **Dates.** `datetime.date`, ISO-8601 in JSON.
- **JSON.** `Decimal` values serialize as strings. Enum values are lowercase snake_case strings, except verdicts, severities, and codes, which are uppercase as listed.

### 3.2 `asli_rate/constants.py`

Every threshold lives here. Names are binding.

```python
from decimal import Decimal

GST_RATE = Decimal("0.18")
RS_TOLERANCE = Decimal("1.00")
STATED_APR_TOLERANCE_PP = Decimal("2.00")
PRINCIPAL_MIN_RS = Decimal("1000.00")
PRINCIPAL_MAX_RS = Decimal("100000000.00")
TENURE_MIN_MONTHS = 1
TENURE_MAX_MONTHS = 360
MORATORIUM_MAX_MONTHS = 12
DATE_MAX_GAP_DAYS = 90
MAX_CHARGES = 20
MAX_CHARGE_SHARE = Decimal("0.50")
EVIDENCE_MAX_CHARS = 240
CONF_HIGH = 0.80
CONF_MEDIUM = 0.50
MAX_TEXT_CHARS = 60000
MAX_UPLOAD_BYTES = 5_000_000
MAX_PDF_PAGES = 30
APR_CONVENTION = "effective_annual_xirr_act365"
ENGINE_VERSION = "1.0.0"

# verdict and flag thresholds
EXCESS_AMBER_PP = Decimal("2.00")          # apr − baseline ≥ this → AMBER
EXCESS_RED_PP = Decimal("4.00")            # apr − baseline ≥ this → RED
PENALTY_APR_HIGH_PP = Decimal("1.00")      # penalty_apr − apr ≥ this → PENALTY_APR_HIGH      
LATE_FEE_PCT_HIGH = Decimal("2.00")        # late_fee_pct_per_month ≥ this → LATE_FEE_HIGH
PROCESSING_INFO_MAX_PCT = Decimal("1.00")
PROCESSING_AMBER_MAX_PCT = Decimal("2.00")
UPFRONT_INFO_MAX_PCT = Decimal("1.50")
UPFRONT_AMBER_MAX_PCT = Decimal("3.00")
STATED_APR_UNDERSTATED_PP = Decimal("2.00")
COMPARE_TIE_RS = Decimal("0.01")
```

### 3.3 Type Aliases (`schemas.py`)

```python
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated
from pydantic import AfterValidator, BeforeValidator, Field

def _reject_float(v):
    if isinstance(v, float):
        raise ValueError("floats are not accepted; send decimal strings")
    return v

def _q2(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def _q4(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

Rs        = Annotated[Decimal, BeforeValidator(_reject_float), AfterValidator(_q2), Field(ge=0)]
Principal = Annotated[Decimal, BeforeValidator(_reject_float), AfterValidator(_q2),
                      Field(ge=Decimal("1000.00"), le=Decimal("100000000.00"))]
Pct       = Annotated[Decimal, BeforeValidator(_reject_float), AfterValidator(_q2), Field(ge=0, le=100)]
Apr4      = Annotated[Decimal, BeforeValidator(_reject_float), AfterValidator(_q4), Field(ge=-100)]
```

### 3.4 Enums

```python
from enum import StrEnum

class Basis(StrEnum):
    REDUCING = "reducing"    # EMI on declining balance
    FLAT = "flat"            # headline applied to original principal for full tenure
    BULLET = "bullet"        # monthly interest only; principal at maturity

class ProductType(StrEnum):
    PERSONAL_LOAN = "personal_loan"
    NBFC_PERSONAL = "nbfc_personal"
    GOLD_LOAN = "gold_loan"
    BNPL = "bnpl"
    CARD_EMI = "card_emi"
    HOME_LOAN = "home_loan"
    OTHER = "other"

class ChargeKind(StrEnum):
    PROCESSING_FEE = "processing_fee"
    DOCUMENTATION_FEE = "documentation_fee"
    INSURANCE = "insurance"
    OTHER_FEE = "other_fee"

class ChargeTiming(StrEnum):
    UPFRONT_DEDUCTED = "upfront_deducted"    # reduces net disbursal
    FINANCED = "financed"                    # added to amortized principal

class MoratoriumTreatment(StrEnum):
    CAPITALIZE = "capitalize"                # unpaid interest added to principal
    PAY = "pay"                              # interest paid monthly
    WAIVED = "waived"                        # no interest charged

class SourceKind(StrEnum):
    PASTE = "paste"
    TXT = "txt"
    PDF = "pdf"
    FIXTURE = "fixture"
    USER_CORRECTED = "user_corrected"

class Verdict(StrEnum):
    GREEN = "GREEN"
    AMBER = "AMBER"
    RED = "RED"

class Severity(StrEnum):
    RED = "red"
    AMBER = "amber"
    INFO = "info"

class ReconStatus(StrEnum):
    PASS = "pass"
    NEEDS_REVIEW = "needs_review"

class ReconSeverity(StrEnum):
    BLOCKING = "blocking"
    WARNING = "warning"

class ReconCode(StrEnum):
    SCHEMA_INVALID = "SCHEMA_INVALID"
    UNKNOWN_FIELD_DROPPED = "UNKNOWN_FIELD_DROPPED"
    EVIDENCE_MISSING = "EVIDENCE_MISSING"
    EVIDENCE_NOT_IN_SOURCE = "EVIDENCE_NOT_IN_SOURCE"
    EVIDENCE_VALUE_MISMATCH = "EVIDENCE_VALUE_MISMATCH"
    NET_DISBURSAL_MISMATCH = "NET_DISBURSAL_MISMATCH"
    GST_MISMATCH = "GST_MISMATCH"
    EMI_TOTAL_MISMATCH = "EMI_TOTAL_MISMATCH"
    SIMPLE_INTEREST_MISMATCH = "SIMPLE_INTEREST_MISMATCH"
    TOTAL_REPAYABLE_MISMATCH = "TOTAL_REPAYABLE_MISMATCH"

class FlagCode(StrEnum):
    REDUCING_BALANCE_CLEAN = "REDUCING_BALANCE_CLEAN"
    FLAT_RATE_QUOTE = "FLAT_RATE_QUOTE"
    PROCESSING_FEE = "PROCESSING_FEE"
    GST_ON_FEE = "GST_ON_FEE"
    BUNDLED_INSURANCE = "BUNDLED_INSURANCE"
    UPFRONT_DEDUCTION = "UPFRONT_DEDUCTION"
    ZERO_EMI_CLIFF = "ZERO_EMI_CLIFF"
    MORATORIUM_CAPITALIZED = "MORATORIUM_CAPITALIZED"
    PREPAYMENT_PENALTY = "PREPAYMENT_PENALTY"
    PENALTY_APR_HIGH = "PENALTY_APR_HIGH"
    LATE_FEE_HIGH = "LATE_FEE_HIGH"
    BOUNCE_CHARGE = "BOUNCE_CHARGE"
    GOLD_AUCTION_CLAUSE = "GOLD_AUCTION_CLAUSE"
    BULLET_REPAYMENT = "BULLET_REPAYMENT"
    STATED_APR_UNDERSTATED = "STATED_APR_UNDERSTATED"
```

Flag trigger logic is in §4.8. Verdict logic is in §4.9.

### 3.5 Input Model: `Offer`

The engine consumes only this shape. Fixture files, cache entries, API bodies, and corrected user input all validate against it.

```python
from datetime import date
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True,
                              str_strip_whitespace=True, validate_default=True)

class Rate(StrictModel):
    headline_pct: Pct
    basis: Basis

class Charge(StrictModel):
    kind: ChargeKind
    timing: ChargeTiming
    amount_rs: Rs | None = None          # exactly one of amount_rs / amount_pct
    amount_pct: Pct | None = None        # percent of principal_rs (sanctioned)
    gst_applicable: bool = False

    @model_validator(mode="after")
    def _exactly_one_amount(self) -> "Charge":
        if (self.amount_rs is None) == (self.amount_pct is None):
            raise ValueError("exactly one of amount_rs or amount_pct is required")
        return self

class Moratorium(StrictModel):
    months: int = Field(0, ge=0, le=12)
    treatment: MoratoriumTreatment = MoratoriumTreatment.PAY

class Cliff(StrictModel):
    free_until_month: int = Field(ge=1, le=360)   # F: last month of the 0% promo
    cliff_rate_pct: Pct                            # rate after the promo ends
    retroactive: bool = True
    # retroactive=True:  analysed path is cliff_applied (rate from month 1 on original principal).
    # retroactive=False: analysed path is promo_held (0% for months 1..F, then cliff rate).
    # The other path's APR is always reported in the ZERO_EMI_CLIFF flag params.

class Penalties(StrictModel):
    bounce_charge_rs: Rs = Decimal("0.00")
    late_fee_rs: Rs = Decimal("0.00")
    late_fee_pct_per_month: Pct | None = None
    prepayment_penalty_pct: Pct = Decimal("0.00")
    prepayment_lockin_months: int = Field(0, ge=0, le=60)

class Stress(StrictModel):
    """User scenario. Never extracted from a document (see §6.4)."""
    bounces: int = Field(0, ge=0, le=12)
    late_months: int = Field(0, ge=0, le=12)
    prepay_month: int | None = Field(None, ge=1, le=360)
    prepay_amount_rs: Rs | None = None

    @model_validator(mode="after")
    def _prepay_pair(self) -> "Stress":
        if (self.prepay_month is None) != (self.prepay_amount_rs is None):
            raise ValueError("prepay_month and prepay_amount_rs must both be set or both be null")
        return self

class StatedFigures(StrictModel):
    """Figures printed in the document. Used only for reconciliation, never as engine input."""
    emi_rs: Rs | None = None
    total_interest_rs: Rs | None = None
    total_repayable_rs: Rs | None = None
    net_disbursal_rs: Rs | None = None
    gst_rs: Rs | None = None
    apr_pct: Pct | None = None

class SourceMeta(StrictModel):
    kind: SourceKind
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

class Offer(StrictModel):
    offer_id: str = Field(pattern=r"^[a-z0-9_]{3,40}$")
    lender_name: str = Field(min_length=1, max_length=120)
    product_type: ProductType
    principal_rs: Principal
    tenure_months: int = Field(ge=1, le=360)
    sanction_date: date
    first_emi_date: date
    rate: Rate
    charges: list[Charge] = Field(default_factory=list, max_length=20)
    moratorium: Moratorium = Field(default_factory=Moratorium)
    cliff: Cliff | None = None
    penalties: Penalties = Field(default_factory=Penalties)
    stress: Stress = Field(default_factory=Stress)
    auction_on_default: bool = False
    stated: StatedFigures | None = None
    source: SourceMeta | None = None

    @model_validator(mode="after")
    def _structural_rules(self) -> "Offer":
        gap = (self.first_emi_date - self.sanction_date).days
        if not (1 <= gap <= 90):
            raise ValueError("first_emi_date must be 1..90 days after sanction_date")
        if self.moratorium.months >= self.tenure_months:
            raise ValueError("moratorium.months must be less than tenure_months")
        if self.cliff is not None and self.cliff.free_until_month >= self.tenure_months:
            raise ValueError("cliff.free_until_month must be less than tenure_months")
        if self.stress.prepay_month is not None and self.stress.prepay_month > self.tenure_months:
            raise ValueError("stress.prepay_month must be <= tenure_months")
        if self.stress.prepay_amount_rs is not None and self.stress.prepay_amount_rs > self.principal_rs:
            raise ValueError("stress.prepay_amount_rs must be <= principal_rs")
        raw_total = sum(
            (c.amount_rs if c.amount_rs is not None else c.amount_pct * self.principal_rs / 100)
            for c in self.charges
        )
        if raw_total > self.principal_rs * Decimal("0.50"):
            raise ValueError("sum of charge amounts (excluding GST) must be <= 50% of principal_rs")
        return self
```

### 3.6 Derived Quantities (shared definitions)

Defined once, in `asli_rate/engine/fees.py`. `reconcile.py` imports them. No second implementation may exist. Each step is quantized with `q2`.

| Name | Definition |
|---|---|
| `amount_rs(c, P)` | `c.amount_rs` if set, else `q2(c.amount_pct × P / 100)`. `P` is `principal_rs`. |
| `gst_rs(c, P)` | `q2(GST_RATE × amount_rs(c, P))` if `c.gst_applicable`, else `0.00`. |
| `charge_total_rs(c, P)` | `amount_rs + gst_rs` |
| `upfront_total_rs` | Σ `charge_total_rs` over `UPFRONT_DEDUCTED` charges |
| `financed_total_rs` | Σ `charge_total_rs` over `FINANCED` charges |
| `net_disbursal_rs` | `principal_rs − upfront_total_rs` |
| `amortized_principal_rs` | `principal_rs + financed_total_rs` |

**Conventions:**
- All interest, EMI, and flat-rate arithmetic on the credit path uses `amortized_principal_rs`. The advertised and structure paths use `principal_rs`.
- `amount_pct` is always a percentage of the sanctioned `principal_rs`, never of the amortized amount.

### 3.7 Extraction Envelope and Evidence Rules

The LLM returns one JSON object. It is the only thing extraction may use.

```python
class ExtractionEnvelope(StrictModel):
    schema_version: Literal["1"]
    offer: dict[str, Any]
    evidence: dict[str, str] = Field(default_factory=dict)      # dotted path → verbatim quote
    confidence: dict[str, float] = Field(default_factory=dict)  # dotted path → 0.0..1.0
```

**Path format:** dotted paths with integer list indices, for example `principal_rs`, `rate.headline_pct`, `charges.0.amount_rs`, `stated.emi_rs`.

**Processing steps** (`extract/reconcile.py`, in order):

1. Parse the model output as JSON. If the top level is not an object, emit `SCHEMA_INVALID`.
2. Recursively strip keys not in the schema. Keys under `stress`, and the keys `offer_id` and `source`, are stripped here too. Emit one `UNKNOWN_FIELD_DROPPED` warning per stripped path.
3. Validate with `ExtractionEnvelope`. On failure, emit `SCHEMA_INVALID`.
> Note: Steps 4–5 read `envelope.evidence` and apply to an `ExtractionEnvelope`. A bare `Offer` with no evidence map skips R2/R3/R3b and must arrive via §3.10.

4. Compute the **evidence-required leaves**: every scalar leaf in `offer` whose value differs from its schema default. `stated.*` leaves are included. `stress.*`, `offer_id`, and `source` are exempt.
5. For each required leaf:
   - No evidence path → `EVIDENCE_MISSING` (blocking).
   - Quote not a substring of the normalized source text → `EVIDENCE_NOT_IN_SOURCE` (blocking).
   - Normalization is NFKC, then casefold, then collapse runs of whitespace to one space. Commas, `₹`, and `Rs` are **not** removed, so a quote must match exactly.
   - For numeric leaves only, rule R3b (§3.8) applies.
6. Assign `offer_id = "ext_" + text_sha256[:12]` and `source = {kind, text_sha256}`. Validate as `Offer`. On failure, emit `SCHEMA_INVALID`.
7. Run arithmetic checks R4 to R8.
8. Set each leaf's badge from its confidence: high if ≥ 0.80, medium if ≥ 0.50, otherwise low. A leaf whose evidence failed is set to 0.0 regardless of what the model reported.

The envelope's `offer` is never trusted as a value. Every number reaches the engine only after it passes steps 4 to 7.

### 3.8 Reconciliation Rules

`reconcile(envelope_or_offer, source_text) -> Reconciliation`. All checks run, so every issue is reported. A check is skipped when the stated figure it needs is absent. A missing stated figure never blocks.

| # | Code | Severity | Applies when | Rule |
|---|---|---|---|---|
| R0 | `SCHEMA_INVALID` | blocking | Envelope or Offer validation fails | Message is the first Pydantic error. |
| R1 | `UNKNOWN_FIELD_DROPPED` | warning | Keys stripped in step 2 | Always a warning. |
| R2 | `EVIDENCE_MISSING` | blocking | Required leaf has no evidence | Step 4 and 5. |
| R3 | `EVIDENCE_NOT_IN_SOURCE` | blocking | Quote is not a substring of the normalized source | Step 5. |
| R3b | `EVIDENCE_VALUE_MISMATCH` | blocking | Numeric leaf whose quote does not contain its value | Extract tokens with `\d[\d,]*(\.\d+)?` from the quote, remove commas, parse as `Decimal`. At least one token must equal the leaf value, after both are quantized to the field's precision. Dates, enums, strings, and booleans are exempt from R3b but still need evidence. |
| R4 | `NET_DISBURSAL_MISMATCH` | blocking | `stated.net_disbursal_rs` set and `abs(net_disbursal_rs − stated) > RS_TOLERANCE` | Uses derived `net_disbursal_rs`. |
| R5 | `GST_MISMATCH` | blocking | `stated.gst_rs` set and `abs(Σ gst_rs − stated) > RS_TOLERANCE` | Sum over all charges. |
| R6 | `EMI_TOTAL_MISMATCH` | blocking | Basis reducing or flat, moratorium 0, no cliff, `stated.emi_rs` set, and a target exists | Target is `stated.total_repayable_rs` if set, else `amortized_principal_rs + stated.total_interest_rs` if interest is set. Mismatch when `abs(emi × n − target) > RS_TOLERANCE + n / 2`. |
| R7 | `SIMPLE_INTEREST_MISMATCH` | blocking | Basis flat or bullet, `moratorium.months == 0`, and `stated.total_interest_rs` set | Expected `q2(amortized_principal_rs × headline_pct / 100 × tenure_months / 12)`. Mismatch when the difference exceeds `RS_TOLERANCE`. |
| R8 | `TOTAL_REPAYABLE_MISMATCH` | blocking | `stated.total_repayable_rs` and `stated.total_interest_rs` both set | Mismatch when `abs(total − (amortized_principal_rs + interest)) > RS_TOLERANCE`. |

**Why R6 has `n / 2`:** lenders round the EMI to the rupee, so each instalment can be off by up to ₹0.50. Over `n` instalments the total can drift by up to `n / 2`.

**Status:** `pass` if and only if no blocking issue exists. Warnings never change status.

```python
class ReconIssue(StrictModel):
    code: ReconCode
    severity: ReconSeverity
    path: str            # dotted path, or "" for whole-document issues
    message: str         # plain English; states the stated and computed rupee figures for R4 to R8

class Reconciliation(StrictModel):
    status: ReconStatus
    issues: list[ReconIssue]
    draft: dict[str, Any] | None   # stripped payload, present whenever the envelope parsed
    offer: Offer | None            # present whenever the Offer validated
```

### 3.9 Output Contracts

```python
class Flag(StrictModel):
    code: FlagCode
    severity: Severity
    rupee_impact_rs: Rs | None = None
    apr_impact_pp: Apr4 | None = None
    params: dict[str, str] = Field(default_factory=dict)   # pre-formatted; narration does no arithmetic

class ScheduleRow(StrictModel):
    month: int = Field(ge=0, le=360)                 # month 0 is disbursal
    due_date: date
    opening_rs: Rs
    interest_rs: Rs
    principal_rs: Rs
    emi_rs: Rs
    event_outflow_rs: Rs = Decimal("0.00")
    closing_rs: Rs

class CurvePoint(StrictModel):
    month: int = Field(ge=0, le=360)
    due_date: date
    cum_advertised_rs: Decimal     # signed; negative at month 0
    cum_structure_rs: Decimal
    cum_credit_rs: Decimal

class Analysis(StrictModel):
    offer_id: str
    engine_version: str
    apr_convention: str
    advertised_pct: Pct
    apr_pct: Apr4
    baseline_apr_pct: Apr4
    gap_pp: Apr4                    # apr_pct − advertised_pct
    stated_apr_pct: Pct | None
    net_disbursal_rs: Rs
    total_repayable_rs: Rs
    cost_advertised_rs: Rs
    cost_structure_rs: Rs
    cost_of_credit_rs: Rs
    structure_effect_rs: Rs
    addon_effect_rs: Rs
    hidden_cost_rs: Rs
    penalty_apr_pct: Apr4 | None
    prepay_breakeven_month: int | None
    prepay_net_saving_rs: Decimal | None
    verdict: Verdict
    flags: list[Flag]
    cost_curve: list[CurvePoint]
    schedule: list[ScheduleRow]

    @model_validator(mode="after")
    def _identities(self) -> "Analysis":
        tol = Decimal("0.01")
        if abs(self.structure_effect_rs - (self.cost_structure_rs - self.cost_advertised_rs)) > tol:
            raise ValueError("identity: structure_effect_rs")
        if abs(self.addon_effect_rs - (self.cost_of_credit_rs - self.cost_structure_rs)) > tol:
            raise ValueError("identity: addon_effect_rs")
        if abs(self.hidden_cost_rs - (self.structure_effect_rs + self.addon_effect_rs)) > tol:
            raise ValueError("identity: hidden_cost_rs")
        return self

class RankedOffer(StrictModel):
    rank: int = Field(ge=1, le=2)
    offer_id: str
    cost_of_credit_rs: Rs
    apr_pct: Apr4
    tie: bool

class Comparison(StrictModel):
    ranking: list[RankedOffer]         # length 2, ascending by cost_of_credit_rs
    basis: Literal["cost_of_credit_rs"]
    cheaper_offer_id: str | None       # null when tied
    saving_rs: Rs

class AnalyzeResponse(StrictModel):
    status: Literal["ok", "needs_review"]
    reconciliation: Reconciliation
    analysis: Analysis | None

class ErrorBody(StrictModel):
    error: Literal["BAD_REQUEST", "UNSUPPORTED_FILE", "TOO_LARGE", "NOT_CACHED",
                   "EXTRACTION_FAILED", "NEEDS_REVIEW", "INTERNAL"]
    message: str
```

**Invariant:** `status == "ok"` if and only if `reconciliation.status == PASS` if and only if `analysis is not None`. The service enforces it, and `test_api.py` asserts it on every fixture.

### 3.10 Review State Machine

```
Source text (paste / txt / pdf / fixture)
   │
   ├─ offline : cache lookup by text_sha256 → envelope (miss → NOT_CACHED, HTTP 404)
   ├─ live    : Gemini extraction → envelope (failure → EXTRACTION_FAILED, HTTP 502)
   ▼
Envelope → §3.7 steps 1–6 → Offer + Reconciliation
   ├─ pass ────────────► analyze_offer() → AnalyzeResponse(status="ok")
   └─ needs_review ───► AnalyzeResponse(status="needs_review", analysis=null)
          ▼
     Correction form (pre-filled from draft or offer)
          │ user submits corrected Offer, source.kind = "user_corrected"
          ▼
     reconcile again (same rules, no LLM call) → pass or needs_review
```

Fixture loading (`run_fixture(stem)`): load `fixtures/offers/<stem>.json`, render its document via `render_fixtures`, hash it (SHA-256), load the matching `ExtractionEnvelope` from `fixtures/cache/extraction_cache.json`, and run `reconcile(envelope, document_text)` identically to text mode. Merge `stress` from the offer file after reconciliation and before analysis, and set `source.kind = "fixture"` and `offer_id` via `offer.model_copy(update=...)` (since `Offer` is `frozen=True`).

### 3.11 Schema Test Requirements

- `test_reconcile.py` has at least one passing and one failing case for every `ReconCode`, including `EVIDENCE_VALUE_MISMATCH`. Stated-figure mutations of ±₹500 must trigger R4 through R8. Each message must state the stated and computed rupee figures.
- `test_schemas.py` covers: float input rejected; `Charge` with zero or two amounts rejected; `first_emi_date` at 0 or 91 days rejected; partial stress pair rejected; broken `Analysis` identity rejected; `Decimal` serialized as a string.

---

## 4. Deterministic `engine/` Specifications

### 4.0 Rules for the Whole Engine

- **Pure.** No I/O, no environment variables, no network, no global state.
- **No floats.** Every rupee amount and percentage is `Decimal`. The engine divides by `1200` to get a monthly fraction.
- **Quantize at each step.** Rupee amounts pass through `q2` (ROUND_HALF_UP). Decimal precision is 50 inside a `with localcontext() as ctx:` block in `xirr.py` and `flat_convert.py` (never mutate global `getcontext()`).
- **Time.** `t0 = sanction_date`. Installment `k` falls due on `installment_due_date(first_emi_date, k)`. Schedules are monthly; XIRR uses actual days divided by 365.
- **Determinism.** The same `Offer` in gives a byte-identical `Analysis` out.

### 4.1 Module Surface

```python
# money.py
def q2(x: Decimal) -> Decimal
def q4(x: Decimal) -> Decimal
def fmt_inr(x: Decimal) -> str              # "₹1,23,456"; negatives "−₹…"
def fmt_pct(x: Decimal, dp: int = 2) -> str

# dates.py
def add_months(d: date, n: int) -> date     # clamps to month end
def installment_due_date(first_emi_date: date, k: int) -> date   # k ≥ 1
def years_between(d0: date, d1: date) -> Decimal

# xirr.py
class XirrError(ValueError): ...
def xirr(flows: Sequence[tuple[date, Decimal]]) -> Decimal      # decimal, 0.3012 = 30.12%

# flat_convert.py
def flat_equivalent_reducing_nominal_pct(flat_pct: Decimal, months: int) -> Decimal

# fees.py
def amount_rs(c: Charge, principal_rs: Decimal) -> Decimal
def gst_rs(c: Charge, principal_rs: Decimal) -> Decimal
def charge_total_rs(c: Charge, principal_rs: Decimal) -> Decimal
def upfront_total_rs(offer: Offer) -> Decimal
def financed_total_rs(offer: Offer) -> Decimal
def net_disbursal_rs(offer: Offer) -> Decimal
def amortized_principal_rs(offer: Offer) -> Decimal
def without_charge(offer: Offer, index: int) -> Offer           # re-validated
def without_moratorium(offer: Offer) -> Offer                   # months=0, treatment=PAY

# schedule.py
RatePath = Literal["advertised", "structure", "credit", "promo_held", "cliff_applied"]
class ScheduleError(ValueError): ...
class UnsupportedStructure(ValueError): ...
def build_schedule(offer: Offer, path: RatePath) -> list[ScheduleRow]
def cashflows(offer: Offer, rows: list[ScheduleRow], *, base_rs: Decimal) -> list[tuple[date, Decimal]]
def path_metrics(offer: Offer, path: RatePath) -> tuple[Decimal, Decimal]   # (cost_rs, apr_pct)

# penalty.py
def penalty_apr_pct(offer: Offer, credit_rows: list[ScheduleRow]) -> Decimal | None

# prepay.py
def prepay_simulation(offer: Offer, credit_rows: list[ScheduleRow]) \
        -> tuple[int | None, Decimal | None, Decimal | None]
#   (breakeven_month, net_saving_rs_at_stress_month, penalty_rs_at_stress_month)

# cost_curve.py
def build_cost_curve(offer: Offer, adv: list[ScheduleRow], struct: list[ScheduleRow],
                     credit: list[ScheduleRow]) -> list[CurvePoint]

# flags.py
@dataclass(frozen=True)
class CoreFigures:
    apr_pct: Decimal
    baseline_apr_pct: Decimal
    cost_advertised: Decimal
    cost_structure: Decimal
    cost_credit: Decimal
    net_disbursal: Decimal
    cliff_applied_apr_pct: Decimal | None
    promo_held_apr_pct: Decimal | None
    cliff_applied_cost: Decimal | None
    promo_held_cost: Decimal | None
    prepay_penalty_rs: Decimal | None
    prepay_breakeven_month: int | None

def evaluate_flags(offer: Offer, core: CoreFigures) -> list[Flag]

# verdict.py
def classify(flags: list[Flag], excess_pp: Decimal) -> Verdict

# analyze.py
def analyze_offer(offer: Offer) -> Analysis

# compare.py
def compare(a: Analysis, b: Analysis) -> Comparison
```

### 4.2 Money and Dates

- `add_months(d, n)`: computes year and month from `d.month − 1 + n`, then clamps the day to the last day of the target month. For example, 31 Jan + 1 month gives 28 or 29 Feb.
- `installment_due_date(first, k) = add_months(first, k − 1)`.
- `years_between(d0, d1) = Decimal((d1 − d0).days) / Decimal(365)`.
- `fmt_inr` uses Indian digit grouping with no decimals: `123456 → "1,23,456"`, `-5000 → "−₹5,000"`.

### 4.3 XIRR Solver (`xirr.py`)

**Input:** `(date, amount)` pairs from the borrower's perspective: disbursal is positive, each payment is negative.

**Guards, in order.** Each raises `XirrError` with the named code in the message.

1. Drop zero amounts. Fewer than two remaining flows → `TOO_FEW_FLOWS`.
2. Sort by date. Duplicate dates are allowed and kept as separate flows.
3. The first remaining flow must be positive → `BAD_ORDER`.
4. At least one positive and one negative flow must remain → `NO_SIGN_CHANGE`.

**Solver.** `NPV(r) = Σ aᵢ · exp(−tᵢ · ln(1 + r))`, evaluated in Decimal with `exp` and `ln` at precision 50.

1. Bracket: `lo = −0.9999`, `hi = 10`. If NPV(lo) and NPV(hi) share a sign, double `hi` up to `1000`. No sign change → `NO_BRACKET`.
2. Bisection, up to 200 iterations, until `hi − lo < 1e-14`.
3. Newton polish from the bisection midpoint, up to 25 iterations. Accept a Newton step only if it stays inside `(lo, hi)` and reduces `|NPV|`. Otherwise keep the bisection result.
4. Convergence check: `|NPV(r)| ≤ 0.001` rupees. Failure → `NO_CONVERGENCE`.
5. Return `r` quantized to 10 decimal places.

**Edge cases.** A 0% loan (flows sum to zero) returns `0`. Rates down to −99.99% are allowed. Rates above 1000% raise `NO_BRACKET`.

`apr_pct = q4(r × 100)` is computed in `analyze.py`, not in `xirr.py`.

### 4.4 Flat-to-Reducing Conversion (`flat_convert.py`)

The flat EMI on a unit principal is `E = (1 + flat · n / 1200) / n`. The reducing monthly rate `i` solves `annuity(i, n) = 1 / E`, where `annuity(i, n) = (1 − (1 + i)^−n) / i` and `annuity(0, n) = n`.

- Bisection on `i ∈ [0, 0.5]` to 1e-14, at most 200 iterations.
- Return `q4(i × 1200)`.
- Test vector: flat 12%, 24 months gives about 21.56 (monthly 1.797%).
- If `flat_pct = 0`, return `0`. If `months = 1`, the result must be within 1e-6 of the closed form `flat_pct + 100 × (…)`, which the test computes independently.

### 4.5 Schedules (`schedule.py`)

`build_schedule` returns one `ScheduleRow` per month, month 0 first. Month 0 has `due_date = sanction_date`, `opening_rs = closing_rs = base`, and zero flows.

**Paths.** Every cliff offer builds both `promo_held` and `cliff_applied`. Non-cliff offers building either raises `UnsupportedStructure`.

| Path | Base | Rate vector | Moratorium | Use |
|---|---|---|---|---|
| `advertised` | `principal_rs` | headline, reducing (bullet if basis is bullet); cliff ignored | none | baseline and advertised cost |
| `structure` | `principal_rs` | same as `credit` | applied | structure cost |
| `credit` | `amortized_principal_rs` | `cliff_applied` if `cliff.retroactive`, else `promo_held`; for non-cliff offers, the basis rate | applied | analysed credit path |
| `promo_held` | `amortized_principal_rs` | 0% for months 1..F, then cliff rate | applied | cliff only |
| `cliff_applied` | `amortized_principal_rs` | cliff rate from month 1 | applied | cliff only |

**Monthly rate vector `ρ_k`** (fraction per month, for k = 1..n):

- **reducing:** `ρ_k = headline / 1200`.
- **flat:** `ρ_k = flat_equivalent_reducing_nominal_pct(headline, n − m) / 1200`, where `m` is the moratorium length.
- **bullet:** `ρ_k = headline / 1200`, with the bullet rules below.
- **cliff_applied:** `ρ_k = cliff_rate / 1200` for all k.
- **promo_held:** `ρ_k = 0` for k ≤ F, and `cliff_rate / 1200` for k > F.

**Moratorium** (months k = 1..m, `B` is the base):

- **PAY:** `interest_k = q2(opening_k × ρ_k)`, `emi_k = interest_k`, balance unchanged.
- **WAIVED:** `interest_k = 0`, `emi_k = 0`.
- **CAPITALIZE:** `interest_k = q2(opening_k × ρ_k)`, added to the balance; `emi_k = 0`.

**Amortizing phase** (k = m+1..n, `L = n − m` periods, from the post-moratorium balance):

1. Solve the level EMI `E`. For a constant non-zero rate `i`, `E = q2(B·i / (1 − (1+i)^−L))`. For a zero rate, `E = q2(B / L)`. For a varying rate (promo_held), solve by bisection so that the simulated balance after `L` periods is within ±0.005 of zero.
2. Each period: `interest = q2(opening × ρ_k)`, `principal = E − interest`.
3. Final period: `principal = opening`, `emi = interest + opening`. Require `|emi_final − E| ≤ 1 + L/2`, else raise `ScheduleError`.

**Bullet** (basis bullet, no moratorium, no cliff):

- Months 1 to n−1: `interest = q2(B × headline / 1200)`, `emi = interest`.
- Month n: `interest` as above plus `principal = B`, so `emi = interest + B`.
- Bullet with moratorium or cliff raises `UnsupportedStructure`.

**Flat with a cliff** raises `UnsupportedStructure`.

**Cashflows.** `cashflows(offer, rows, base_rs)` returns `[(sanction_date, +base_rs)] + [(due_date_k, −(emi_k + event_outflow_k)) for each k with a nonzero outflow]`. The credit path uses `base_rs = net_disbursal_rs(offer)`. The advertised and structure paths use `principal_rs`.

**`path_metrics(offer, path)`** returns `(cost_rs, apr_pct)`:
- Principal-based paths: `cost = Σ emi − principal_rs`.
- Credit-based paths: `cost = Σ(emi + event) − net_disbursal_rs`.
- `apr_pct = q4(xirr(cashflows(...)) × 100)`.
- Stress is never included.

### 4.6 Fees, GST, Insurance, and Add-ons (`fees.py`)

- Definitions are those in §3.6, with `q2` at each step.
- The marginal cost of charge `i` is `cost_credit(offer) − cost_credit(without_charge(offer, i))`, computed through `path_metrics(…, "credit")`. This includes interest on financed items.
- `without_moratorium` returns the same offer with `moratorium.months = 0` and `treatment = PAY`.
- Counterfactual offers are built with `Offer.model_validate(...)`, so validators run on them.

### 4.7 Penalties and Prepayment

**`penalty_apr_pct(offer, credit_rows)`**

- Returns `None` if `stress.bounces == 0` and `stress.late_months == 0`.
- Otherwise adds event outflows to the credit cashflows:
  - For k = 1..`bounces`: `+bounce_charge_rs` at installment k's due date. No GST.
  - At installment 1: `late_months × late_fee_rs + late_months × (late_fee_pct_per_month / 100) × emi_1`.
  - Event outflows are applied to the credit path's own schedule, not to a separate schedule.
- Returns `q4(xirr(stressed_flows) × 100)`.

**`prepay_simulation(offer, credit_rows)`**

- Returns `(None, None, None)` if `stress.prepay_month` is `None`, the basis is bullet, or a cliff is present.
- Lock-in: prepayment is allowed only at months `> prepayment_lockin_months`. The search starts at `lockin + 1`.
- Penalty at month k: `q2(prepayment_penalty_pct / 100 × A)`, where `A = min(stress.prepay_amount_rs, balance_k)`.
- Prepaid path: the balance drops by `A` and the EMI is kept, so the tenure shortens. Simulate to zero with the same rates and sum the interest.
- `interest_saved_k = remaining_interest_base(k) − remaining_interest_prepaid(k)`.
- `net_k = interest_saved_k − penalty_k`.
- `breakeven_month` is the smallest k in `[lockin + 1, n − 1]` with `net_k ≥ 0`, or `None`.
- Returns `(breakeven_month, net_k at stress.prepay_month, penalty_k at stress.prepay_month)`. The last two are `None` if that month is not permitted.

### 4.8 Flags (`flags.py`)

Each flag is emitted at most once. Params are pre-formatted with `fmt_inr` and `fmt_pct`.

| Code | Severity | Trigger | rupee_impact_rs | apr_impact_pp | Params |
|---|---|---|---|---|---|
| `REDUCING_BALANCE_CLEAN` | info | basis reducing, no charges, moratorium 0, no cliff, prepayment_penalty_pct 0, bounces 0, late_months 0, no auction | — | — | — |
| `FLAT_RATE_QUOTE` | red | basis flat | `structure_effect_rs` | — | `flat_pct`, `equivalent_reducing_pct` |
| `PROCESSING_FEE` | info if share ≤ 1.00%; amber if ≤ 2.00%; red above | each processing_fee charge; share = `amount_rs / principal_rs` in % | marginal cost of charge | marginal APR effect | `share_pct` |
| `GST_ON_FEE` | info | any charge with GST > 0 | Σ GST | — | `gst_rs` |
| `BUNDLED_INSURANCE` | red | insurance charge, timing financed | marginal cost of charge (includes interest) | marginal APR effect | `amount_rs` |
| `UPFRONT_DEDUCTION` | info if share ≤ 1.50%; amber if ≤ 3.00%; red above | `upfront_total_rs > 0`; share = upfront / principal in % | `upfront_total_rs` | — | `share_pct` |
| `ZERO_EMI_CLIFF` | red | cliff present | cliff_applied cost − promo_held cost (0 if no promo path) | — | `promo_held_apr_pct`, `cliff_applied_apr_pct` |
| `MORATORIUM_CAPITALIZED` | red | months > 0 and treatment capitalize | `cost_credit − cost_credit(without_moratorium)` | 0 (by design: capitalizing at contract rate is IRR-neutral; carried by `rupee_impact_rs`) | `months`, `capitalized_rs` |
| `PREPAYMENT_PENALTY` | amber | prepayment_penalty_pct > 0 | penalty at stress prepay, if set | — | `penalty_pct`, `breakeven_month` |
| `PENALTY_APR_HIGH` | red | penalty_apr − apr ≥ 1.00 pp (`PENALTY_APR_HIGH_PP`) | — | `penalty_apr − apr` | `penalty_apr_pct` |
| `LATE_FEE_HIGH` | red | late_fee_pct_per_month ≥ 2.00 | late cost at stress | — | `late_fee_pct` |
| `BOUNCE_CHARGE` | amber | bounce_charge_rs > 0 | `bounce_charge_rs × bounces` | — | `bounce_rs` |
| `GOLD_AUCTION_CLAUSE` | amber | auction_on_default | — | — | — |
| `BULLET_REPAYMENT` | amber | basis bullet | — | — | — |
| `STATED_APR_UNDERSTATED` | red | stated.apr_pct set and apr − stated > 2.00 | — | apr − stated | `stated_pct`, `computed_pct` |

**Rules that apply to every flag:**
- The flag list is emitted in `FlagCode` enum order, so output is deterministic.
- `REDUCING_BALANCE_CLEAN` is emitted only when no other flag is emitted, except `STATED_APR_UNDERSTATED`.
- Penalty-dependent flags (`PENALTY_APR_HIGH`, `LATE_FEE_HIGH`, `BOUNCE_CHARGE`) fire from the offer's penalty terms, not only from stress. `PENALTY_APR_HIGH` requires a non-null `penalty_apr_pct`.

### 4.9 Verdict (`verdict.py`)

```
excess_pp = apr_pct − baseline_apr_pct

RED    if excess_pp ≥ 4.00  OR  any flag has severity red
AMBER  if excess_pp ≥ 2.00  OR  any flag has severity amber
GREEN  otherwise
```

`classify` raises `ValueError("verdict unexplained")` if the verdict is RED or AMBER and no triggering flag or excess exists.

### 4.10 Cost Curve (`cost_curve.py`)

- Month 0: `cum_advertised = −principal_rs`, `cum_structure = −principal_rs`, `cum_credit = −net_disbursal_rs`.
- Month k ≥ 1: `cum_x(k) = cum_x(k−1) + outflow_x(k)`, where `outflow_x(k) = emi_k + event_outflow_k` from that path's schedule.
- The final values equal `cost_advertised_rs`, `cost_structure_rs`, and `cost_credit_rs`.
- Curves are signed, so a borrower who has received money starts negative.

### 4.11 Analysis Pipeline (`analyze.py`)

`analyze_offer(offer)` runs these steps in order. Any failing step raises a typed error, which the service maps to `needs_review`.

1. `P = principal_rs`, `N = net_disbursal_rs`.
2. Build schedules: `adv`, `struct`, and `credit` (which is `cliff_applied` or `promo_held` for cliffs, per §4.5). For cliffs, also build the other cliff path, so both APRs are available for the flag params.
3. Costs: `cost_advertised = Σ adv.emi − P`, `cost_structure = Σ struct.emi − P`, `cost_credit = Σ(credit.emi + credit.event) − N`.
4. `apr = xirr(cashflows(offer, credit, base_rs=N))`, `baseline = xirr(cashflows(offer, adv, base_rs=P))`.
5. `penalty_apr = penalty_apr_pct(offer, credit)`.
6. `(breakeven, saving, penalty_at_stress) = prepay_simulation(offer, credit)`.
7. Build `CoreFigures` and call `evaluate_flags`.
8. `excess_pp = q4(apr_pct − baseline_apr_pct)`; `verdict = classify(flags, excess_pp)`.
9. `curve = build_cost_curve(offer, adv, struct, credit)`.
10. Build `Analysis`: `apr_pct = q4(apr×100)`, `baseline_apr_pct = q4(baseline×100)`, `gap_pp = q4(apr_pct − advertised_pct)`, and the identities in §3.9.

**Guards.**
- `apr_pct` must be finite and between −100 and 10000, or raise `XirrError`.
- `total_repayable_rs` is the sum of credit EMIs plus event outflows.
- `hidden_cost_rs = cost_credit − cost_advertised`.
- `structure_effect_rs = cost_structure − cost_advertised`.
- `addon_effect_rs = cost_credit − cost_structure`.

### 4.12 Two-Offer Ranker (`compare.py`)

- Sort by `cost_of_credit_rs` ascending.
- If `|cost_a − cost_b| < 0.01`, both entries get `tie = true`, `cheaper_offer_id = null`, `saving_rs = 0.00`, and ties are ordered by `offer_id`.
- Otherwise `saving_rs = |cost_a − cost_b|`, and `cheaper_offer_id` is the cheaper offer.
- Ranking uses cost of credit, not APR. Fixture 12 depends on this.

---

## 5. Golden Fixtures and `tests/golden.json`

### 5.1 Fixture Summary

Every offer shares sanction date 2026-01-10 and first EMI date 2026-02-10. `offer_id` equals the file stem. Full JSON is in Appendix A.

| # | Stem | Product | Principal ₹ | n | Headline | Basis | Features |
|---|---|---|---|---|---|---|---|
| 01 | `01_bank_pl_reducing_fee` | personal_loan | 5,00,000 | 24 | 11.50 | reducing | processing 1.00% upfront + GST |
| 02 | `02_nbfc_flat_insured` | nbfc_personal | 5,00,000 | 24 | 12.00 | flat | processing 2.00% upfront + GST; insurance ₹12,000 financed |
| 03 | `03_gold_bullet_auction` | gold_loan | 2,00,000 | 12 | 18.00 | bullet | processing 0.50% upfront + GST; auction clause |
| 04 | `04_bnpl_zero_cliff` | bnpl | 60,000 | 12 | 0.00 | reducing | cliff F=3, rate 36.00, retroactive |
| 05 | `05_card_emi_fee` | card_emi | 1,00,000 | 12 | 13.00 | reducing | processing 3.00% upfront + GST |
| 06 | `06_home_loan_baseline` | home_loan | 40,00,000 | 240 | 8.60 | reducing | none |
| 07 | `07_prepay_penalty` | personal_loan | 5,00,000 | 36 | 12.00 | reducing | prepayment penalty 4.00%, lock-in 6; stress prepay month 12, amount 2,00,000 |
| 08 | `08_credit_shield_insurance` | personal_loan | 3,00,000 | 24 | 13.00 | reducing | insurance 1.20% of principal, financed, no GST |
| 09 | `09_bounce_late_penalty` | personal_loan | 2,00,000 | 24 | 14.00 | reducing | bounce ₹750; late 3.00% per month; stress bounces 3, late months 3 |
| 10 | `10_moratorium_capitalized` | personal_loan | 8,00,000 | 60 | 12.00 | reducing | processing 1.50% upfront + GST; moratorium 3 months, capitalized |
| 11 | `11_net_disbursal_trap` | personal_loan | 5,00,000 | 36 | 13.00 | reducing | processing 2.00% upfront + GST; stated net disbursal ₹4,88,200 |
| 12a | `12a_lender_reducing_fee` | personal_loan | 5,00,000 | 36 | 12.00 | reducing | processing 1.00% upfront + GST |
| 12b | `12b_lender_flat_low_headline` | personal_loan | 5,00,000 | 36 | 10.50 | flat | none |

Fixture 12 is a pair, and `tests/golden.json` holds one comparison record for it.

### 5.2 `tests/golden.json` Contract

Values are Decimal strings. Flag lists are sorted alphabetically and compared as **sets**. The file is written by `build_golden.py` with sorted keys and two-space indentation.

Top level: `engine_version`, `apr_convention`, `tolerance` (`{"apr_pct_abs": "0.01", "rs_abs": "1.00"}`), `fixtures` (13 entries), `comparison` (one entry, `12a_vs_12b`).

Each fixture entry has exactly these keys: `advertised_pct`, `apr_pct`, `baseline_apr_pct`, `gap_pp`, `net_disbursal_rs`, `cost_advertised_rs`, `cost_structure_rs`, `cost_of_credit_rs`, `structure_effect_rs`, `addon_effect_rs`, `hidden_cost_rs`, `penalty_apr_pct`, `prepay_breakeven_month`, `prepay_net_saving_rs`, `promo_held_apr_pct`, `cliff_applied_apr_pct`, `verdict`, `flag_codes`, `red_flag_codes`. Null is used where a stress or cliff does not apply.

Example for `02_nbfc_flat_insured` (exact arithmetic values):

```json
{
  "engine_version": "1.0.0",
  "apr_convention": "effective_annual_xirr_act365",
  "tolerance": {"apr_pct_abs": "0.01", "rs_abs": "1.00"},
  "fixtures": {
    "02_nbfc_flat_insured": {
      "advertised_pct": "12.00",
      "apr_pct": "30.1300",
      "baseline_apr_pct": "12.6800",
      "gap_pp": "18.1300",
      "net_disbursal_rs": "488200.00",
      "cost_advertised_rs": "64886.90",
      "cost_structure_rs": "119999.90",
      "cost_of_credit_rs": "146679.90",
      "structure_effect_rs": "55113.00",
      "addon_effect_rs": "26680.00",
      "hidden_cost_rs": "81793.00",
      "penalty_apr_pct": null,
      "prepay_breakeven_month": null,
      "prepay_net_saving_rs": null,
      "promo_held_apr_pct": null,
      "cliff_applied_apr_pct": null,
      "verdict": "RED",
      "flag_codes": ["BUNDLED_INSURANCE", "FLAT_RATE_QUOTE", "GST_ON_FEE", "PROCESSING_FEE",
                     "STATED_APR_UNDERSTATED", "UPFRONT_DEDUCTION"],
      "red_flag_codes": ["BUNDLED_INSURANCE", "FLAT_RATE_QUOTE", "STATED_APR_UNDERSTATED"]
    }
  },
  "comparison": {
    "12a_vs_12b": {
      "cheaper_offer_id": "12a_lender_reducing_fee",
      "saving_rs": "53743.00",
      "ranking": ["12a_lender_reducing_fee", "12b_lender_flat_low_headline"]
    }
  }
}
```

Hand-checked check on fixture 02: the cost structure is `24 × 26,453.33 ≈ 6,34,880` on the flat conversion. The reference oracle recomputes it. The 12% flat is equivalent to about 21.56% reducing, and the structure effect is about ₹55,118. Exact values always come from `build_golden.py`, never from this table.

### 5.3 Expected Bands, Verdicts, and Flags

Bands are the acceptance gate. The golden values must fall inside them. Figures marked "hand" are closed-form sanity estimates only.

| # | APR band (%) | Verdict | Red flags (set) | All flags (set) | Other checks |
|---|---|---|---|---|---|
| 01 | 13.10 to 13.60 | GREEN | none | GST_ON_FEE, PROCESSING_FEE, UPFRONT_DEDUCTION | net 4,94,100.00; hand ≈ 13.4 |
| 02 | 29.80 to 30.40 | RED | BUNDLED_INSURANCE, FLAT_RATE_QUOTE, STATED_APR_UNDERSTATED | BUNDLED_INSURANCE, FLAT_RATE_QUOTE, GST_ON_FEE, PROCESSING_FEE, STATED_APR_UNDERSTATED, UPFRONT_DEDUCTION | net 4,88,200.00; cost_advertised 64,887 ±15; structure_effect 55,113 ±15; addon 26,680 ±15; hidden 81,793 ±15; baseline 12.68 |
| 03 | 19.90 to 20.60 | AMBER | none | BULLET_REPAYMENT, GOLD_AUCTION_CLAUSE, GST_ON_FEE, PROCESSING_FEE, UPFRONT_DEDUCTION | net 1,98,820.00; cost_credit 37,180 ±1; addon 1,180 ±1; structure 0.00 |
| 04 | 42.40 to 42.80 (cliff_applied) | RED | ZERO_EMI_CLIFF | ZERO_EMI_CLIFF | cost_advertised 0.00; cost_structure 12,300 to 12,380; promo_held APR is in flag params and lower than cliff_applied; penalty null |
| 05 | 21.50 to 22.30 | RED | PROCESSING_FEE, UPFRONT_DEDUCTION | GST_ON_FEE, PROCESSING_FEE, UPFRONT_DEDUCTION | net 96,460.00; hand ≈ 21.7 |
| 06 | 8.92 to 8.98 | GREEN | none | REDUCING_BALANCE_CLEAN | addon 0.00; structure 0.00 |
| 07 | 12.60 to 12.75 | AMBER | none | PREPAYMENT_PENALTY | breakeven month 7; net saving at month 12 in 25,000 to 34,000 (hand ≈ 29,400) |
| 08 | 14.90 to 15.50 | RED | BUNDLED_INSURANCE | BUNDLED_INSURANCE | financed 3,600.00; insurance marginal cost 4,000 to 4,200 (hand ≈ 4,108) |
| 09 | base 14.85 to 15.00; penalty 16.50 to 17.00 | RED | LATE_FEE_HIGH, PENALTY_APR_HIGH | BOUNCE_CHARGE, LATE_FEE_HIGH, PENALTY_APR_HIGH | penalty_apr in band |
| 10 | 13.30 to 13.85 | RED | MORATORIUM_CAPITALIZED | GST_ON_FEE, MORATORIUM_CAPITALIZED, PROCESSING_FEE, UPFRONT_DEDUCTION | moratorium rupee impact 17,400 to 17,800 (hand ≈ 17,488); PROCESSING_FEE amber (1.50%); UPFRONT_DEDUCTION **amber** (1.77%) |
| 11 | 15.20 to 16.00 | AMBER | none | GST_ON_FEE, PROCESSING_FEE, UPFRONT_DEDUCTION | net 4,88,200.00; PROCESSING_FEE amber (2.00%); UPFRONT_DEDUCTION amber (2.36%) |
| 12a | 13.30 to 13.90 | GREEN | none | GST_ON_FEE, PROCESSING_FEE, UPFRONT_DEDUCTION | net 4,94,100.00; cost_credit 1,03,500 to 1,04,000 (hand ≈ 1,03,757) |
| 12b | 20.10 to 20.70 | RED | FLAT_RATE_QUOTE | FLAT_RATE_QUOTE | cost_credit 1,57,500.00 exact; baseline 11.00 to 11.05 (hand ≈ 11.02) |

**Comparison (`12a_vs_12b`):** ranking `[12a_lender_reducing_fee, 12b_lender_flat_low_headline]`, `cheaper_offer_id = 12a_lender_reducing_fee`, `saving_rs` in 53,500.00 to 54,000.00.

**Flag-band verification notes:**
- 02: processing share 2.00% is amber (≤ 2.00). Upfront share 2.36% is amber.
- 05: processing share 3.00% is red (above 2.00). Upfront share 3.54% is red (above 3.00).
- 10: processing share 1.50% is amber. Upfront share 1.77% is amber (above 1.50, at most 3.00).
- 01: processing 1.00% is info (≤ 1.00). Upfront 1.00% is info (≤ 1.50).

### 5.4 Generation Rule (`tests/build_golden.py`)

Run once, at build step 6. It exits with code 1 and writes nothing if any check fails.

1. For each of the 13 offer files, compute `ref_figures` from `tests/reference.py` and check every value against its band. A failure exits.
2. Compute `ref_comparison(12a, 12b)` and check the band.
3. Run `analyze_offer` on each offer. Compare its numeric figures with the reference: 0.01 pp for APR, ₹1.00 for rupee amounts. Any disagreement is an engine bug and exits.
4. Check engine flag codes, red flags, and verdict against §5.3 as sets. Any mismatch exits.
5. Write `tests/golden.json`.

This prevents the golden file from simply copying the engine's output. Numbers come from the independent oracle. Flags come from the engine and are checked against explicit sets.

### 5.5 Independent Oracle (`tests/reference.py`)

- Must not import anything from `asli_rate/`. A test greps its imports to enforce this.
- Works on raw offer JSON with plain `Decimal`.
- Closed-form EMIs. Monthly rates are solved by plain bisection. APR is XIRR on actual dates by bisection, using `Decimal` `exp` and `ln`. This is a separate implementation from `engine/xirr.py`.

```python
def ref_figures(offer_json: dict) -> dict:
    """apr_pct, baseline_apr_pct, net_disbursal_rs, cost_advertised_rs, cost_structure_rs,
    cost_credit_rs, structure_effect_rs, addon_effect_rs, hidden_cost_rs, penalty_apr_pct (or None),
    prepay_breakeven_month (or None), prepay_net_saving_rs (or None),
    promo_held_apr_pct (or None), cliff_applied_apr_pct (or None)."""

def ref_comparison(a_json: dict, b_json: dict) -> dict:
    """ranking (offer_ids ascending by cost), cheaper_offer_id, saving_rs."""
```

---

## 6. LLM Extraction, Offline Mode, and Grounded Narration

### 6.1 Modes

- **OFFLINE** is active when `ASLIRATE_OFFLINE=1` or Streamlit is started with `-- --offline`. The Gemini client is never constructed, and extraction uses only the cache.
- **LIVE** is active when `ASLIRATE_OFFLINE` is not `1` and `GEMINI_API_KEY` is set.
- If neither holds, the app runs in OFFLINE mode and shows a banner.
- Tests always run OFFLINE (§B5 in the test contract, implemented in `conftest.py`).

### 6.2 Extraction Prompt (LIVE only)

System instruction, sent verbatim:

```
You extract loan terms from one Indian lending document into a single JSON object.
Rules:
1. Output one JSON object only. No prose, no markdown, no code fences.
2. Use exactly these top-level keys: schema_version ("1"), offer, evidence, confidence.
3. Put only fields defined by the Offer schema under offer. Omit any field the document does not state.
4. Do not compute, convert, sum, round, or infer any number. Copy the printed figure.
5. Percentages are plain numbers: 11.5 means 11.5%. Amounts are plain decimal strings in rupees, with no ₹ sign and no commas. Dates are ISO YYYY-MM-DD.
6. For every offer leaf you set, add evidence[<dotted path>] = a verbatim substring copied from the document, at most 240 characters, with exact spelling and punctuation.
7. Add confidence[<dotted path>] = a number from 0 to 1 for each evidence entry.
8. If a value is absent or ambiguous, omit it. Never guess.
9. Do not output scenario, stress, offer_id, or source fields.
```

Gemini configuration: `response_mime_type="application/json"`, `temperature=0`, and `response_json_schema=ExtractionEnvelope.model_json_schema()` when the SDK supports it. Timeout 20 seconds.

**Failure handling.** If the output is not valid JSON or does not validate, retry once with the validation error appended. A second failure raises `EXTRACTION_FAILED` (HTTP 502).

**Call site.** `extract/gemini_client.py` exposes `extract_live(text: str) -> ExtractionEnvelope`. It is the only module that imports the Gemini SDK.

### 6.3 Ingest, Normalization, and Hashing (`extract/ingest.py`)

```python
def normalize_text(raw: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", raw).casefold().split())

def text_sha256(raw: str) -> str:
    return hashlib.sha256(normalize_text(raw).encode("utf-8")).hexdigest()

def ingest_txt(data: bytes) -> str       # UTF-8 decode; failure or empty → UnsupportedFile
def ingest_pdf(data: bytes) -> str       # pdfplumber; pages > MAX_PDF_PAGES → TooLarge;
                                         # pages joined with "\n"; no text → UnsupportedFile
                                         # ("Scanned PDFs are not supported in Run 1.")
```

- Upload size is checked before decoding (`MAX_UPLOAD_BYTES`).
- File type is chosen by extension (`.txt`, `.pdf`). Anything else is `UNSUPPORTED_FILE`.
- Text longer than `MAX_TEXT_CHARS` is `TOO_LARGE`.

### 6.4 Offline Cache and Document Rendering (`tools/render_fixtures.py`)

**Documents.** Each offer leaf maps to exactly one line template. Several leaves may share a line. The generator walks the offer and asserts every non-exempt, non-default leaf has a line. A gap is a build error.

| Leaf path(s) | Line template |
|---|---|
| `lender_name` | `Lender: {lender_name}` |
| `product_type` | `Product type: {label}` (personal_loan → "Personal loan", nbfc_personal → "Non-bank personal loan", gold_loan → "Gold loan", bnpl → "Buy now, pay later", card_emi → "Card EMI", home_loan → "Home loan") |
| `principal_rs` | `Sanctioned loan amount: Rs {amt}` |
| `tenure_months` | `Tenure: {n} months` |
| `sanction_date` | `Sanction date: {iso}` |
| `first_emi_date` | `First EMI date: {iso}` |
| `rate.headline_pct`, `rate.basis` | `Interest rate: {pct}% p.a., {basis}` (reducing → "reducing balance", flat → "flat rate on original principal", bullet → "interest-only, principal repaid at maturity") |
| `charges[i].*` | `Charge {i+1}: {kind}, {amount}, {timing}{gst}` (amount is "{pct}% of loan amount" or "Rs {amt}"; timing is "deducted from disbursal" or "added to loan amount"; gst is ", plus GST at 18%" when applicable) |
| `moratorium.months`, `.treatment` | `Moratorium: first {m} months, interest {treat}` (capitalize → "added to the loan balance", pay → "paid monthly", waived → "waived") |
| `cliff.*` | Retroactive: `Promotional 0% period: first {F} months; if the promotion is breached, {rate}% p.a. applies from month 1`. Otherwise: `Promotional 0% period: first {F} months, then {rate}% p.a. on the outstanding balance` |
| `penalties.bounce_charge_rs` | `Bounce charge: Rs {amt} per bounced instalment` |
| `penalties.late_fee_pct_per_month` | `Late payment fee: {pct}% per month on the overdue instalment` |
| `penalties.prepayment_penalty_pct` | `Prepayment penalty: {pct}% of the amount prepaid` |
| `penalties.prepayment_lockin_months` | `Prepayment lock-in: {m} months` |
| `auction_on_default` | `Gold auction clause: pledged gold may be auctioned on default` |
| `stated.emi_rs` | `Monthly EMI: Rs {amt}` |
| `stated.total_interest_rs` | `Total interest payable: Rs {amt}` |
| `stated.total_repayable_rs` | `Total amount payable: Rs {amt}` |
| `stated.net_disbursal_rs` | `Net amount disbursed: Rs {amt}` |
| `stated.gst_rs` | `GST on fees and charges: Rs {amt}` |
| `stated.apr_pct` | `Annual percentage rate (APR) printed: {pct}% p.a.` |

Amounts use Indian grouping with two decimals (`4,88,200.00`). Percentages use two decimals.

**Stated figures.** Added in render step 5:
- Every offer gets `net_disbursal_rs`, `total_repayable_rs` (sum of credit-path EMIs), and `total_interest_rs` (`total_repayable_rs − amortized_principal_rs`). `gst_rs` is set when any charge has GST. `emi_rs` is set only for reducing or flat basis without a moratorium.
- Cliff offers (04) get only `emi_rs = 5000.00`.
- Offer 02 gets `apr_pct = 18.00`, which is the understated APR that triggers `STATED_APR_UNDERSTATED`.

Stated figures are generated from the engine, so reconciliation is exercised but cannot disagree with the engine by construction. Negative tests mutate them to prove the R-rules fire.

**Sample document: fixture 02.**

```
LOAN OFFER SUMMARY
Lender: Demo NBFC Flat Plus
Product type: Non-bank personal loan
Sanctioned loan amount: Rs 5,00,000.00
Tenure: 24 months
Sanction date: 2026-01-10
First EMI date: 2026-02-10
Interest rate: 12.00% p.a., flat rate on original principal
Charge 1: Processing fee, 2.00% of loan amount, deducted from disbursal, plus GST at 18%
Charge 2: Insurance, Rs 12,000.00, added to loan amount
Monthly EMI: Rs 26,453.33
Total interest payable: Rs 1,22,880.00
Total amount payable: Rs 6,34,880.00
Net amount disbursed: Rs 4,88,200.00
GST on fees and charges: Rs 1,800.00
Annual percentage rate (APR) printed: 18.00% p.a.
```

**Cache.** `fixtures/cache/extraction_cache.json` maps `text_sha256` to `{"fixture": stem, "envelope": {...}, "generated_by": "render_fixtures"}`. The envelope's `offer` is the offer minus `offer_id`, `source`, and `stress`. Each leaf's evidence is its line, truncated to 240 characters. Confidence is 0.95 for every leaf. Because quotes come from the same lines, they are always substrings of the document.

**Loader.** `load_cached(text) -> ExtractionEnvelope | None`. A miss returns `NOT_CACHED`.

**Paste in OFFLINE mode.** Pasted text not in the cache returns `NOT_CACHED`. The UI shows "Offline demo: this text is not in the sample set. Pick a sample or enter the terms in the correction form," and opens the correction form. Free-text extraction is LIVE-only.

**Consistency test.** For each document, text mode (with the fixture's `stress` passed as `scenario`) must match fixture mode on `apr_pct`, `verdict`, and `flag_codes`.

### 6.5 Verification

Reconciliation (§3.7 and §3.8) runs after every envelope, in both modes. The LLM is never trusted for a number. Confidence badges come from the envelope. A leaf whose evidence fails gets confidence 0.0.

### 6.6 Stress Input

Stress is user input, never extracted (A8).
- Text mode accepts an optional `scenario` (a `Stress` object). The service merges it into the offer after reconciliation and before analysis. If absent, no stress applies.
- Fixtures 07 and 09 carry their stress in their offer files.

### 6.7 Grounded Narration (`narrate/`)

**Templates (`narrate/templates.py`).** Each `FlagCode` has one template with `{placeholders}`, each a key from `Flag.params`. Templates contain no arithmetic.

**Negotiation lines.** Pick up to three flags in this order: red before amber, then `rupee_impact_rs` descending, then `FlagCode` enum order. Each flag maps to one fixed line:

| Flag | Negotiation line |
|---|---|
| BUNDLED_INSURANCE | "Remove the insurance from the loan amount, or quote the premium separately." |
| PROCESSING_FEE | "Cap the processing fee at 1% of the sanctioned amount, including GST." |
| FLAT_RATE_QUOTE | "Give me the reducing-balance rate and the APR in writing." |
| UPFRONT_DEDUCTION | "Disburse the full sanctioned amount, and collect the fee separately." |
| MORATORIUM_CAPITALIZED | "Pay the moratorium interest as it accrues, not added to principal." |
| ZERO_EMI_CLIFF | "Confirm in writing that the promotional rate does not change retroactively." |
| LATE_FEE_HIGH | "Lower the late fee and cap it at a flat amount." |
| PENALTY_APR_HIGH | "Lower the late and bounce charges so the penalty rate stays close to the loan rate." |
| PREPAYMENT_PENALTY | "Waive the prepayment penalty after the first 12 months." |
| GOLD_AUCTION_CLAUSE | "Remove the auction-on-default clause, or give 30 days' notice before auction." |

The script always ends with: "Check the APR printed in the Key Fact Statement against the figure in this summary before you sign."

**Optional polish (`narrate/polish.py`, LIVE only).** Gemini rewrites the paragraph for fluency. The result is kept only if `digit_check` passes. Otherwise the template output is used.

**Digit check (`narrate/digit_check.py`):**
1. Extract number tokens with `\d[\d,]*(\.\d+)?`, strip commas.
2. Compare the multisets of tokens (as Decimal) from the polished and template texts. They must be equal.
3. The polished text must be at most 600 characters.
4. Any failure returns the template text.

---

## 7. Service, API, Storage, UI, and Run Commands

### 7.1 Service Layer (`asli_rate/service.py`)

```python
class UnknownFixture(ValueError): ...
class NotCached(ValueError): ...
class ExtractionFailed(RuntimeError): ...
class UnsupportedFile(ValueError): ...
class TooLarge(ValueError): ...
class NeedsReview(ValueError): ...

def list_fixtures() -> list[FixtureInfo]               # 13 entries: stem, lender_name, product_type
def load_fixture_offer(stem: str) -> Offer
def run_fixture(stem: str) -> AnalyzeResponse
def run_text(text: str, *, offline: bool, scenario: Stress | None = None) -> AnalyzeResponse
def run_corrected(offer: Offer) -> AnalyzeResponse     # sets source.kind = "user_corrected"
def run_compare(a: Offer, b: Offer) -> Comparison      # raises NeedsReview if either fails reconciliation
```

Every call that returns an `AnalyzeResponse` (either status) writes one audit row.

**Upload is UI-only.** PDF and TXT upload happens in Streamlit, which calls `service.py` in-process. The API has no upload endpoint.

### 7.2 API (`api/main.py`)

| Method | Path | Request | Response | Errors |
|---|---|---|---|---|
| GET | `/api/health` | — | `{"status":"ok","engine_version","apr_convention","offline":bool}` | — |
| GET | `/api/fixtures` | — | list of `{"stem","lender_name","product_type"}` (13) | — |
| POST | `/api/analyze` | `AnalyzeRequest` | `AnalyzeResponse` | 400, 404, 413, 415, 422, 502, 500 |
| POST | `/api/compare` | `CompareRequest` | `Comparison` | 400, 404, 422 |

**Request models** (discriminated on `mode`):

```python
class FixtureRequest(StrictModel):
    mode: Literal["fixture"]
    fixture_id: str

class TextRequest(StrictModel):
    mode: Literal["text"]
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    scenario: Stress | None = None

class CorrectedRequest(StrictModel):
    mode: Literal["corrected"]
    offer: Offer

AnalyzeRequest = Annotated[FixtureRequest | TextRequest | CorrectedRequest,
                           Field(discriminator="mode")]

class CompareRequest(StrictModel):
    fixture_ids: list[str] | None = Field(None, min_length=2, max_length=2)
    offers: list[Offer] | None = Field(None, min_length=2, max_length=2)
    # exactly one must be set; otherwise 400 BAD_REQUEST
```

**Error mapping:**

| Condition | Code | HTTP |
|---|---|---|
| Malformed body, float input, unknown fixture ID | `BAD_REQUEST` | 400 |
| Offline cache miss | `NOT_CACHED` | 404 |
| Upload over 5 MB, text over limit, PDF over 30 pages | `TOO_LARGE` | 413 |
| Unsupported file type, or scanned PDF | `UNSUPPORTED_FILE` | 415 |
| Compare on an offer that does not reconcile | `NEEDS_REVIEW` | 422 |
| LLM failure | `EXTRACTION_FAILED` | 502 |
| Anything else | `INTERNAL` | 500 |

Unsupported structures (bullet with moratorium or cliff, flat with cliff) return `needs_review` with `SCHEMA_INVALID`, not an HTTP error.

### 7.3 SQLite Audit Log (`asli_rate/storage.py`)

Database path: `ASLIRATE_DB`, default `data/asli_rate.db`. Tests use a temporary path.

```sql
CREATE TABLE IF NOT EXISTS audit_log (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at      TEXT    NOT NULL,            -- ISO-8601 UTC
  offer_id        TEXT    NOT NULL,
  text_sha256     TEXT    NOT NULL,
  source_kind     TEXT    NOT NULL CHECK (source_kind IN ('paste','txt','pdf','fixture','user_corrected')),
  engine_version  TEXT    NOT NULL,
  apr_convention  TEXT    NOT NULL,
  status          TEXT    NOT NULL CHECK (status IN ('ok','needs_review')),
  verdict         TEXT,                        -- NULL when needs_review
  apr_pct         TEXT,
  hidden_cost_rs  TEXT,
  input_json      TEXT    NOT NULL,            -- canonical JSON
  result_json     TEXT    NOT NULL             -- canonical JSON
);
CREATE INDEX IF NOT EXISTS ix_audit_sha ON audit_log (text_sha256);
```

```python
def init_db(path: str | None = None) -> None
def log_analysis(*, offer_id: str, text_sha256: str, source_kind: SourceKind, status: str,
                 verdict: str | None, apr_pct: str | None, hidden_cost_rs: str | None,
                 input_obj: dict, result_obj: dict, path: str | None = None) -> int
def recent(limit: int = 20, path: str | None = None) -> list[dict]
```

Each write is one transaction. `path=None` resolves to `ASLIRATE_DB`.

### 7.4 Streamlit UI (`ui/streamlit_app.py`)

**Startup.** The app reads `--offline` from `sys.argv` and `ASLIRATE_OFFLINE` from the environment. Either sets OFFLINE mode and shows a banner.

**Components, top to bottom:**

1. **Sidebar.** Mode selector (Sample, Paste, Upload, Correct), a sample selectbox with 13 entries, a second sample selectbox for comparison, and a mode badge.
2. **Header.** Tagline `12% advertised. {round(apr)}% actual.`, with values from an engine call on fixture 02.
3. **Confidence table.** One row per extracted field, with a high, medium, or low badge.
4. **Reconciliation panel.** Green success on `pass`. On `needs_review`, the issue list, then the correction form.
5. **KPI row.** APR (`fmt_pct`), gap in pp, hidden cost (`fmt_inr`), and the structure and add-on split.
6. **APR gauge.** Plotly Indicator from 0 to 40, with markers at the baseline APR and the APR. Colour matches the verdict.
7. **Cumulative cost curve.** Three Plotly lines (advertised, structure, credit) over months 0 to n.
8. **Red-flag chips.** Markdown with `:red[...]`, `:orange[...]`, and `:green[...]` for red, amber, and info flags. Each chip shows the label and rupee impact.
9. **Negotiation script.** Numbered list of up to three lines from §6.7, then the closing line.
10. **Comparison view.** Two columns with the ranking banner and `saving_rs`.
11. **Footer.** The disclaimer from §1.4, generated from `APR_CONVENTION`.

**Number rule.** Every number on screen comes from a `fmt_*` function applied to an engine output. `ui/` contains no numeric literals except layout constants on the allowlist in `test_ui_smoke.py` (for example, the gauge range 0 to 40).

### 7.5 Local Run Commands (WSL2, from `~/asli-rate`)

```bash
# one-time setup
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env

# full test suite (offline; sockets blocked by tests/conftest.py)
ASLIRATE_OFFLINE=1 pytest

# golden check only
ASLIRATE_OFFLINE=1 pytest tests/test_golden.py -q

# regenerate documents, cache, and golden (only if ENGINE_VERSION changes; never in Run 1)
python -m tools.render_fixtures
python -m tests.build_golden

# API
uvicorn api.main:app --host 127.0.0.1 --port 8000

# UI (offline demo)
streamlit run ui/streamlit_app.py --server.headless true --server.port 8501 -- --offline
```

Demo URLs: `http://localhost:8501` (UI) and `http://localhost:8000/api/health` (API).

---

## 8. Test Plan and Exit-Criteria Mapping

### 8.1 Test Environment (`tests/conftest.py`)

```python
@pytest.fixture(scope="session", autouse=True)
def _offline_env(tmp_path_factory):
    os.environ["ASLIRATE_OFFLINE"] = "1"
    os.environ["ASLIRATE_DB"] = str(tmp_path_factory.mktemp("db") / "test.db")
    yield

@pytest.fixture(autouse=True)
def _block_sockets(monkeypatch):
    def _deny(*args, **kwargs):
        raise RuntimeError("network disabled in tests")
    monkeypatch.setattr(socket.socket, "connect", _deny)
    monkeypatch.setattr(socket, "create_connection", _deny)
```

### 8.2 Exit Criteria to Tests

| Exit criterion (§1.7) | Verified by | Assertion |
|---|---|---|
| `pytest` 0 failed, 0 errors, 0 skipped | all | exit code 0 |
| 13 offers analyze offline; golden match; bands | `test_golden.py` (13 parametrized + comparison) | status `ok`; values within tolerance; verdict and flag sets equal §5.3 |
| Tagline equals `round(F02.apr_pct)` | `test_golden.py` | `str(round(apr)) == "30"` |
| Each document reconciles to pass from cache | `test_extract_offline.py` | 13 cache hits; status `pass`; text and fixture modes match |
| Every reconcile code has pass and fail cases | `test_reconcile.py` | one case per `ReconCode`, including R3b |
| Schema rules | `test_schemas.py` | §3.11 list |
| Ingest rules | `test_ingest.py` | scanned PDF → UNSUPPORTED_FILE; oversize → TOO_LARGE; bad extension → UNSUPPORTED_FILE |
| API health and analyze for 13 | `test_api.py` | `/api/health` 200; `/api/analyze` 200 for all 13; invariant `ok` ⇔ `pass` ⇔ analysis not null |
| API error mapping | `test_api.py` | 400, 404, 413, 415, 422, 502 each reproduced |
| Service behaviour | `test_service.py` | each call writes one audit row; compare raises `NeedsReview` on a non-reconciling offer |
| UI sidebar lists 13 offers | `test_ui_smoke.py` (`streamlit.testing.v1.AppTest`) | sidebar selectbox has 13 options |
| Every UI number from `fmt_*` | `test_ui_smoke.py` | regex scan of `ui/streamlit_app.py`; only allowlisted literals |
| Offline mode never touches the network | `conftest.py` | socket guard raises on any connect |
| Golden committed, not regenerated | manual | `tests/golden.json` exists; `engine_version` equals `ENGINE_VERSION` |
| Engine has no I/O | `test_money_dates.py` | `asli_rate.engine` imports with sockets, env, and filesystem access disabled |
| Oracle independence | `test_golden.py` | `tests/reference.py` contains no `asli_rate` import |
| Cold start under 3 seconds | manual | `time python -c "from asli_rate.service import run_fixture; run_fixture('02_nbfc_flat_insured')"` under 3 seconds on WSL2 |
| README contents | manual | §7.5 commands and §5.3 summary present |

### 8.3 Demo Smoke Checks (Step 10)

1. `pytest` exits 0.
2. `ASLIRATE_OFFLINE=1 python -c "from asli_rate.service import run_fixture; print(run_fixture('02_nbfc_flat_insured').analysis.apr_pct)"` prints a value in the 29.80 to 30.40 band.
3. `curl http://127.0.0.1:8000/api/health` returns 200.
4. `curl -X POST http://127.0.0.1:8000/api/analyze -H "Content-Type: application/json" -d '{"mode":"fixture","fixture_id":"02_nbfc_flat_insured"}'` returns 200 with `status: "ok"`.
5. `curl http://localhost:8501/_stcore/health` returns 200 after Streamlit starts.

---

## 9. Runs 2 to 4 and the 2-Minute Demo

### 9.1 Run 2: Correctness Hardening

- `hypothesis` tests for monotonicity: raising any fee never lowers APR, and adding a prepayment never raises total cost.
- Edge cases: 0% nominal, 1-month tenure, moratorium with PAY and WAIVED, rounding to paise, and EMI above income (FOIR check, out of scope for Run 1).
- Cross-validate the engine against the reference oracle on clean cases.
- Drift self-check that fails the build if any recomputed fixture value moves from the golden file.

### 9.2 Run 3: Clarity and Reach

- Negotiation script variants per red-flag class.
- Hindi, Marathi, and Tamil output as a toggle, using templates only.
- Comparison view polish.
- Print-to-PDF one-pager using ReportLab (`requirements-dev.txt`).
- Mobile breakpoints.
- Two-minute screen recording, captured from the offline build.

### 9.3 Run 4: Freeze and Verify

- Full regression run.
- Offline demo lock.
- Cold-start timing under 3 seconds.
- README with the architecture diagram and the golden summary table.
- LinkedIn post with the flagship before-and-after screenshot.
- Frozen demo script, so the live run cannot drift.

### 9.4 Architecture Diagram

```mermaid
flowchart LR
  A[Paste / TXT / PDF] --> B[Ingest and normalize]
  B --> C{Offline?}
  C -- yes --> D[Cache lookup]
  C -- no --> E[Gemini extract]
  D --> F[Envelope]
  E --> F
  F --> G[Reconcile R0 to R8]
  G -- fail --> H[Correction form]
  H --> G
  G -- pass --> I[Deterministic engine]
  I --> J[XIRR, schedules, fees, flags, verdict]
  J --> K[Templates and negotiation lines]
  K --> L[UI: gauge, cost curve, chips, script]
  M[(Golden key)] -. pytest .-> I
```

### 9.5 Two-Minute Demo Script

Every number is read from the UI after an engine call on the same fixture. The presenter types no figures. If a live figure differs from `golden.json`, the build is broken and the demo is not presented.

| Time | Action | Line |
|---|---|---|
| 0:00 to 0:15 | Show the sample list | "This is a real ₹5 lakh loan offer. The agent said twelve percent. Watch what twelve percent actually costs." |
| 0:15 to 0:35 | Load fixture 02. Reconciliation goes green | "The numbers in the document add up, so the analysis can run." |
| 0:35 to 0:55 | Gauge reads the APR. KPI shows hidden cost | "Processing fee, GST on the fee, and ₹12,000 of insurance added to the loan. None of that was in the pitch." |
| 0:55 to 1:20 | Cost curve, advertised and credit lines | "Same lender, same rate. The gap between the two lines is the hidden cost on screen." |
| 1:20 to 1:40 | Load comparison 12a and 12b | "Lender B advertises 10.5%. Lender A costs less overall. The lower headline is the more expensive loan." |
| 1:40 to 2:00 | Red-flag chips and negotiation script | "Remove the insurance, cap the processing fee at 1%, and give me reducing balance." Close: "Every Indian loan offer is one paste away from the truth. AsliRate does the math they hoped you'd skip." |

---

## Appendix A. The 13 Offer Files

Each block is the full content of `fixtures/offers/<stem>.json`. Files contain no `stated` block; `render_fixtures` adds it.

**01_bank_pl_reducing_fee.json**
```json
{"offer_id":"01_bank_pl_reducing_fee","lender_name":"Demo Bank Personal Loan","product_type":"personal_loan","principal_rs":"500000.00","tenure_months":24,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"11.50","basis":"reducing"},"charges":[{"kind":"processing_fee","timing":"upfront_deducted","amount_pct":"1.00","gst_applicable":true}]}
```

**02_nbfc_flat_insured.json**
```json
{"offer_id":"02_nbfc_flat_insured","lender_name":"Demo NBFC Flat Plus","product_type":"nbfc_personal","principal_rs":"500000.00","tenure_months":24,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"12.00","basis":"flat"},"charges":[{"kind":"processing_fee","timing":"upfront_deducted","amount_pct":"2.00","gst_applicable":true},{"kind":"insurance","timing":"financed","amount_rs":"12000.00","gst_applicable":false}]}
```

**03_gold_bullet_auction.json**
```json
{"offer_id":"03_gold_bullet_auction","lender_name":"Demo Gold Finance","product_type":"gold_loan","principal_rs":"200000.00","tenure_months":12,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"18.00","basis":"bullet"},"charges":[{"kind":"processing_fee","timing":"upfront_deducted","amount_pct":"0.50","gst_applicable":true}],"auction_on_default":true}
```

**04_bnpl_zero_cliff.json**
```json
{"offer_id":"04_bnpl_zero_cliff","lender_name":"Demo Pay Later","product_type":"bnpl","principal_rs":"60000.00","tenure_months":12,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"0.00","basis":"reducing"},"cliff":{"free_until_month":3,"cliff_rate_pct":"36.00","retroactive":true}}
```

**05_card_emi_fee.json**
```json
{"offer_id":"05_card_emi_fee","lender_name":"Demo Card EMI","product_type":"card_emi","principal_rs":"100000.00","tenure_months":12,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"13.00","basis":"reducing"},"charges":[{"kind":"processing_fee","timing":"upfront_deducted","amount_pct":"3.00","gst_applicable":true}]}
```

**06_home_loan_baseline.json**
```json
{"offer_id":"06_home_loan_baseline","lender_name":"Demo Housing Finance","product_type":"home_loan","principal_rs":"4000000.00","tenure_months":240,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"8.60","basis":"reducing"}}
```

**07_prepay_penalty.json**
```json
{"offer_id":"07_prepay_penalty","lender_name":"Demo Bank Personal Loan","product_type":"personal_loan","principal_rs":"500000.00","tenure_months":36,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"12.00","basis":"reducing"},"penalties":{"prepayment_penalty_pct":"4.00","prepayment_lockin_months":6},"stress":{"prepay_month":12,"prepay_amount_rs":"200000.00"}}
```

**08_credit_shield_insurance.json**
```json
{"offer_id":"08_credit_shield_insurance","lender_name":"Demo Bank Personal Loan","product_type":"personal_loan","principal_rs":"300000.00","tenure_months":24,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"13.00","basis":"reducing"},"charges":[{"kind":"insurance","timing":"financed","amount_pct":"1.20","gst_applicable":false}]}
```

**09_bounce_late_penalty.json**
```json
{"offer_id":"09_bounce_late_penalty","lender_name":"Demo Instant Loan","product_type":"personal_loan","principal_rs":"200000.00","tenure_months":24,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"14.00","basis":"reducing"},"penalties":{"bounce_charge_rs":"750.00","late_fee_pct_per_month":"3.00"},"stress":{"bounces":3,"late_months":3}}
```

**10_moratorium_capitalized.json**
```json
{"offer_id":"10_moratorium_capitalized","lender_name":"Demo Bank Personal Loan","product_type":"personal_loan","principal_rs":"800000.00","tenure_months":60,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"12.00","basis":"reducing"},"charges":[{"kind":"processing_fee","timing":"upfront_deducted","amount_pct":"1.50","gst_applicable":true}],"moratorium":{"months":3,"treatment":"capitalize"}}
```

**11_net_disbursal_trap.json**
```json
{"offer_id":"11_net_disbursal_trap","lender_name":"Demo Bank Personal Loan","product_type":"personal_loan","principal_rs":"500000.00","tenure_months":36,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"13.00","basis":"reducing"},"charges":[{"kind":"processing_fee","timing":"upfront_deducted","amount_pct":"2.00","gst_applicable":true}]}
```

**12a_lender_reducing_fee.json**
```json
{"offer_id":"12a_lender_reducing_fee","lender_name":"Demo Lender A","product_type":"personal_loan","principal_rs":"500000.00","tenure_months":36,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"12.00","basis":"reducing"},"charges":[{"kind":"processing_fee","timing":"upfront_deducted","amount_pct":"1.00","gst_applicable":true}]}
```

**12b_lender_flat_low_headline.json**
```json
{"offer_id":"12b_lender_flat_low_headline","lender_name":"Demo Lender B","product_type":"personal_loan","principal_rs":"500000.00","tenure_months":36,"sanction_date":"2026-01-10","first_emi_date":"2026-02-10","rate":{"headline_pct":"10.50","basis":"flat"}}
```

---

## Appendix B. Run 1 Checklist

- [ ] Step 1: `constants.py`, `money.py`, `dates.py`, `schemas.py` written (§3.2 to §3.4).
- [ ] Step 2: all remaining `engine/*` written, including the five-path schedule set (§4.5), `path_metrics`, and the triple return from `prepay_simulation` (§4.7).
- [ ] Step 3: 13 offer files written exactly as Appendix A.
- [ ] Step 4: `tests/reference.py` written, with no `asli_rate` imports (§5.5).
- [ ] Step 5: `tools/render_fixtures.py` writes documents, stated figures, and the cache, and asserts line coverage and the consistency rule (§6.4).
- [ ] Step 6: `tests/build_golden.py` runs once and exits 0 (§5.4).
- [ ] Step 7: engine and golden tests green before any LLM code is written.
- [ ] Step 8: `extract/*` (including R3b), `narrate/*`, `storage.py`, and `service.py` written (§6, §7.1, §7.3).
- [ ] Step 9: `api/main.py`, `ui/streamlit_app.py`, and their tests written (§7.2, §7.4).
- [ ] Step 10: full `pytest` with sockets blocked, then the smoke checks in §8.3.

**Stop conditions.** Fix red tests in code. Never regenerate golden values in Run 1. If `build_golden.py` fails a band, the engine or the reference is wrong, and the fix goes in the code.

**Demo lock.** Every number on stage is read from the UI after an engine call on the same fixture. If a live figure differs from `golden.json`, the build is broken.

---

*End of SPEC.md.*