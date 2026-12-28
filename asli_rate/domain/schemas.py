"""Normative Pydantic v2 data models and validation contracts (§8.1, §8.4–8.8)."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from asli_rate.constants import (
    EVIDENCE_MAX_CHARS,
    IDENTITY_TOLERANCE,
    MAX_ASLIRATE_APR_ESTIMATE_PCT,
    MAX_PDF_PAGES,
    PREPAY_LOCKIN_MAX_MONTHS,
    PRINCIPAL_MAX_RS,
    PRINCIPAL_MIN_RS,
    SCENARIO_EVENT_MAX,
    TENURE_MAX_MONTHS,
    TENURE_MIN_MONTHS,
)
from asli_rate.domain.enums import (
    Basis,
    BorrowerType,
    ChargeKind,
    ChargeTiming,
    CompareCode,
    ComparisonOutcome,
    DisbursementMode,
    EvidenceStatus,
    FlagCode,
    IngestCode,
    LenderCategory,
    LoanPurpose,
    MoratoriumTreatment,
    PrepaymentChargeBasis,
    PrepaymentInitiator,
    PrepayRegime,
    ProductType,
    RateStatusAtPrepayment,
    RateType,
    ReconCode,
    ReconSeverity,
    ReconStatus,
    RenewalStatus,
    RepaymentFrequency,
    Severity,
    SourceKind,
    TaxStatus,
    UnsupportedCode,
    Verdict,
)

_TWO_DP = Decimal("0.01")
_FOUR_DP = Decimal("0.0001")
_ZERO = Decimal("0")
_HUNDRED = Decimal("100")


def _no_float(v: object) -> object:
    if isinstance(v, (float, bool)):
        raise ValueError("floats and booleans are not accepted; send a decimal string")
    if isinstance(v, str):
        if v.strip() == "":
            raise ValueError("empty string is not a valid decimal")
        try:
            d = Decimal(v.strip())
        except InvalidOperation as exc:
            raise ValueError("invalid decimal string") from exc
        if not d.is_finite():
            raise ValueError("non-finite decimal is not accepted")
        return d
    if isinstance(v, Decimal) and not v.is_finite():
        raise ValueError("non-finite decimal is not accepted")
    return v


def q2_signed(value: Decimal) -> Decimal:
    return value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def q2_nonneg(value: Decimal) -> Decimal:
    q = value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    if q < _ZERO:
        raise ValueError("rupee amount must be non-negative")
    return q


def q2_0_100(value: Decimal) -> Decimal:
    q = value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    if q < _ZERO or q > _HUNDRED:
        raise ValueError("percentage must be between 0 and 100")
    return q


def q2_0_max_apr(value: Decimal) -> Decimal:
    q = value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)
    if q < _ZERO or q > MAX_ASLIRATE_APR_ESTIMATE_PCT:
        raise ValueError(f"stated apr_pct must be between 0 and {MAX_ASLIRATE_APR_ESTIMATE_PCT}")
    return q


def q4(value: Decimal) -> Decimal:
    return value.quantize(_FOUR_DP, rounding=ROUND_HALF_UP)


Rs = Annotated[Decimal, BeforeValidator(_no_float), AfterValidator(q2_nonneg)]
SignedRs = Annotated[Decimal, BeforeValidator(_no_float), AfterValidator(q2_signed)]
Pct = Annotated[Decimal, BeforeValidator(_no_float), AfterValidator(q2_0_100)]
StatedAprPct = Annotated[Decimal, BeforeValidator(_no_float), AfterValidator(q2_0_max_apr)]
Apr4 = Annotated[Decimal, BeforeValidator(_no_float), AfterValidator(q4)]
Principal = Annotated[Rs, Field(ge=PRINCIPAL_MIN_RS, le=PRINCIPAL_MAX_RS)]


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class Rate(StrictModel):
    headline_pct: Pct
    basis: Basis = Basis.UNKNOWN
    rate_type: RateType = RateType.UNKNOWN
    reset_clause_text: str | None = Field(None, max_length=EVIDENCE_MAX_CHARS)
    promo_or_step_clause: bool = False
    prepay_rate_status_at_event: RateStatusAtPrepayment = RateStatusAtPrepayment.UNKNOWN

    @model_validator(mode="after")
    def _prepayment_status_only_for_dual_rate(self) -> Rate:
        if (
            self.rate_type != RateType.DUAL
            and self.prepay_rate_status_at_event != RateStatusAtPrepayment.UNKNOWN
        ):
            raise ValueError("prepay_rate_status_at_event is valid only for a dual-rate loan")
        return self


class Tax(StrictModel):
    status: TaxStatus = TaxStatus.NOT_STATED
    rate_pct: Pct | None = None

    @model_validator(mode="after")
    def _tax_consistency(self) -> Tax:
        if (self.status == TaxStatus.RATE_STATED) != (self.rate_pct is not None):
            raise ValueError("rate_pct must be set exactly when tax.status is rate_stated")
        return self


class Charge(StrictModel):
    kind: ChargeKind
    timing: ChargeTiming | None = None
    amount_rs: Rs | None = None
    amount_pct: Pct | None = None
    recurrence_interval_months: int | None = Field(
        None, ge=TENURE_MIN_MONTHS, le=TENURE_MAX_MONTHS
    )
    tax: Tax = Field(default_factory=Tax)
    is_third_party: bool = False
    optional: bool | None = None
    label_text: str | None = Field(None, max_length=120)

    @model_validator(mode="after")
    def _charge_consistency(self) -> Charge:
        if self.amount_rs is not None and self.amount_pct is not None:
            raise ValueError("set at most one of amount_rs or amount_pct")
        if self.timing != ChargeTiming.RECURRING and self.recurrence_interval_months is not None:
            raise ValueError("recurrence_interval_months is only valid for recurring charges")
        return self


class Moratorium(StrictModel):
    months: int = Field(0, ge=0)
    treatment: MoratoriumTreatment = MoratoriumTreatment.UNKNOWN


class Penalties(StrictModel):
    bounce_charge_rs: Rs | None = None
    late_charge_rs: Rs | None = None
    late_charge_pct_per_month: Pct | None = None
    prepayment_charge_pct: Pct | None = None
    prepayment_charge_amount_rs: Rs | None = None
    prepayment_charge_basis: PrepaymentChargeBasis = PrepaymentChargeBasis.UNKNOWN
    prepayment_lockin_months: int | None = Field(None, ge=0, le=PREPAY_LOCKIN_MAX_MONTHS)


class Stress(StrictModel):
    """User scenario. Never extracted from a document (§9.8)."""

    bounces: int = Field(0, ge=0, le=SCENARIO_EVENT_MAX)
    late_months: int = Field(0, ge=0, le=SCENARIO_EVENT_MAX)
    prepay_month: int | None = Field(None, ge=TENURE_MIN_MONTHS, le=TENURE_MAX_MONTHS)
    prepay_amount_rs: Rs | None = None
    prepay_initiator: PrepaymentInitiator = PrepaymentInitiator.UNKNOWN

    @model_validator(mode="after")
    def _prepay_pair(self) -> Stress:
        if (self.prepay_month is None) != (self.prepay_amount_rs is None):
            raise ValueError("prepay_month and prepay_amount_rs must both be set or both be null")
        if self.prepay_month is None and self.prepay_initiator != PrepaymentInitiator.UNKNOWN:
            raise ValueError("prepay_initiator requires a prepayment month and amount")
        return self


class StatedFigures(StrictModel):
    """Figures printed in the document. Used only for reconciliation and flags."""

    emi_rs: Rs | None = None
    total_interest_rs: Rs | None = None
    total_repayable_rs: Rs | None = None
    net_disbursal_rs: Rs | None = None
    gst_rs: Rs | None = None
    apr_pct: StatedAprPct | None = None


class SourceMeta(StrictModel):
    kind: SourceKind
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Offer(StrictModel):
    offer_id: str = Field(pattern=r"^[a-z0-9_]{3,40}$")
    lender_name: str = Field(default="Not stated in document", min_length=1, max_length=120)
    lender_category: LenderCategory = LenderCategory.UNKNOWN
    product_type: ProductType = ProductType.UNKNOWN
    borrower_type: BorrowerType = BorrowerType.UNKNOWN
    loan_purpose: LoanPurpose = LoanPurpose.UNKNOWN
    facility_type: Literal["term_loan", "cash_credit", "overdraft", "unknown"] = "unknown"
    principal_rs: Principal
    tenure_months: int = Field(ge=TENURE_MIN_MONTHS, le=TENURE_MAX_MONTHS)
    sanction_date: date
    disbursement_date: date | None = None
    renewal_date: date | None = None
    renewal_status: RenewalStatus = RenewalStatus.UNKNOWN
    first_emi_date: date
    disbursement_mode: DisbursementMode = DisbursementMode.UNKNOWN
    repayment_frequency: RepaymentFrequency = RepaymentFrequency.UNKNOWN
    rate: Rate
    charges: list[Charge] = Field(default_factory=list)
    moratorium: Moratorium = Field(default_factory=Moratorium)
    penalties: Penalties = Field(default_factory=Penalties)
    auction_on_default: bool | None = None
    stated: StatedFigures | None = None
    stress: Stress = Field(default_factory=Stress)
    source: SourceMeta | None = None

    @model_validator(mode="after")
    def _structural_consistency(self) -> Offer:
        if self.moratorium.months >= self.tenure_months:
            raise ValueError("moratorium months must be less than tenure")
        if self.stress.prepay_month is not None and self.stress.prepay_month > self.tenure_months:
            raise ValueError("prepay_month cannot exceed tenure")
        if self.stress.prepay_amount_rs is not None and self.stress.prepay_amount_rs > self.principal_rs:
            raise ValueError("prepay_amount_rs cannot exceed principal_rs")
        if self.renewal_status == RenewalStatus.UNKNOWN and self.renewal_date is not None:
            raise ValueError("renewal_date requires renewal_status=renewed")
        if self.renewal_status == RenewalStatus.NOT_RENEWED and self.renewal_date is not None:
            raise ValueError("not_renewed status cannot carry renewal_date")
        if self.renewal_date is not None and self.renewal_date < self.sanction_date:
            raise ValueError("renewal_date cannot precede sanction_date")
        if self.disbursement_date is not None and self.disbursement_date < self.sanction_date:
            raise ValueError("disbursement_date cannot precede sanction_date")
        if self.disbursement_date is not None and self.disbursement_date > self.first_emi_date:
            raise ValueError("disbursement_date cannot follow first_emi_date")
        return self


class EvidenceItem(StrictModel):
    quote: str = Field(max_length=EVIDENCE_MAX_CHARS)
    page: int | None = Field(None, ge=1, le=MAX_PDF_PAGES)


class ExtractionEnvelope(StrictModel):
    schema_version: Literal["2.9.1"]
    offer: dict[str, Any]
    evidence: dict[str, EvidenceItem] = Field(default_factory=dict)
    model_confidence: dict[str, Annotated[Decimal, Field(ge=0, le=1)]] = Field(default_factory=dict)


class Flag(StrictModel):
    code: FlagCode
    severity: Severity
    rupee_impact_rs: SignedRs | None = None
    apr_impact_pp: Apr4 | None = None
    params: dict[str, str] = Field(default_factory=dict)


class ScheduleRow(StrictModel):
    month: int = Field(ge=0, le=TENURE_MAX_MONTHS)
    due_date: date | None
    opening_rs: Rs
    interest_rs: Rs
    principal_rs: Rs
    pay_rs: Rs
    event_rs: Rs = Decimal("0.00")
    closing_rs: Rs


class ScenarioResult(StrictModel):
    cost_rs: Rs | None
    apr_pct: Apr4 | None
    status: Literal["not_requested", "needs_inputs", "computed", "out_of_supported_range"]
    apr_reason: Literal["SCENARIO_CHARGE_UNKNOWN", "UNSUPPORTED_APR_RANGE"] | None
    missing_inputs: list[
        Literal[
            "penalties.bounce_charge_rs",
            "penalties.late_charge_rs",
            "penalties.late_charge_pct_per_month",
        ]
    ] = Field(default_factory=list)


class CurvePoint(StrictModel):
    month: int = Field(ge=0, le=TENURE_MAX_MONTHS)
    due_date: date | None
    cum_advertised_rs: SignedRs
    cum_structure_rs: SignedRs
    cum_credit_rs: SignedRs


class FixtureInfo(StrictModel):
    stem: str
    lender_name: str
    product_type: ProductType
    synthetic: Literal[True] = True


class PrepaySimulation(StrictModel):
    status: Literal["computed", "needs_review"]
    reason_code: str | None = None
    prepay_month: int | None = Field(None, ge=TENURE_MIN_MONTHS, le=TENURE_MAX_MONTHS)
    amount_prepaid_rs: Rs | None = None
    interest_saved_rs: Rs | None = None
    penalty_rs: Rs | None = None
    net_saving_rs: SignedRs | None = None
    breakeven_month: int | None = Field(None, ge=TENURE_MIN_MONTHS, le=TENURE_MAX_MONTHS)

    @model_validator(mode="after")
    def _status_payload(self) -> PrepaySimulation:
        numeric = (
            self.prepay_month,
            self.amount_prepaid_rs,
            self.interest_saved_rs,
            self.penalty_rs,
            self.net_saving_rs,
        )
        if self.status == "computed":
            if any(value is None for value in numeric) or self.reason_code is not None:
                raise ValueError("computed prepayment requires complete numeric output and no reason_code")
        elif (
            self.reason_code is None
            or any(value is not None for value in numeric)
            or self.breakeven_month is not None
        ):
            raise ValueError("needs_review prepayment requires a reason_code and null numeric output")
        return self


class Analysis(StrictModel):
    offer_id: str
    engine_version: str
    apr_convention: str
    # Timing basis (§7.2, C-02)
    t0_date: date
    t0_date_source: Literal["disbursement_date", "sanction_date_fallback"]
    # Measures (§7.1)
    advertised_rate_pct: Pct
    asli_rate_apr_estimate_pct: Apr4
    apr_estimate_note: Literal[
        "nominal_monthly_irr_x12_estimate",
        "excludes_undisclosed_tax",
        "card_emi_kfs_applicability_not_established",
    ]
    clean_loan_rate_reference_pct: Apr4
    effective_annual_pct: Apr4
    asli_rate_apr_estimate_without_moratorium_pct: Apr4 | None
    # Rupees (§7.6)
    principal_rs: Rs
    net_disbursal_rs: Rs
    total_repayable_rs: Rs
    interest_rs: Rs
    upfront_charges_rs: Rs
    financed_charges_rs: Rs
    gst_rs: Rs
    insurance_rs: Rs
    all_in_cost_rs: Rs
    cost_advertised_rs: Rs
    cost_structure_rs: Rs
    structure_effect_rs: SignedRs
    addon_effect_rs: SignedRs
    extra_cost_vs_advertised_rs: SignedRs
    # Scenario (§7.4)
    scenario_cost_rs: Rs | None
    scenario_apr_pct: Apr4 | None
    scenario_status: Literal["not_requested", "needs_inputs", "computed", "out_of_supported_range"]
    scenario_apr_reason: Literal["SCENARIO_CHARGE_UNKNOWN", "UNSUPPORTED_APR_RANGE"] | None
    scenario_missing_inputs: list[
        Literal[
            "penalties.bounce_charge_rs",
            "penalties.late_charge_rs",
            "penalties.late_charge_pct_per_month",
        ]
    ] = Field(default_factory=list)
    # Prepayment (§6.3, §7.8)
    prepay_regime: PrepayRegime
    prepay_simulator_status: Literal["not_requested", "computed", "needs_review", "deferred"]
    prepay_simulator_reason: str | None
    prepay_breakeven_month: int | None
    prepay_net_saving_rs: SignedRs | None
    # Output
    verdict: Verdict
    flags: list[Flag]
    schedule: list[ScheduleRow]
    cost_curve: list[CurvePoint]

    @model_validator(mode="after")
    def _identities(self) -> Analysis:
        tol = IDENTITY_TOLERANCE
        if abs(self.all_in_cost_rs - (self.interest_rs + self.upfront_charges_rs + self.financed_charges_rs)) > tol:
            raise ValueError("identity: all_in_cost")
        if abs(self.structure_effect_rs - (self.cost_structure_rs - self.cost_advertised_rs)) > tol:
            raise ValueError("identity: structure_effect")
        if abs(self.addon_effect_rs - (self.all_in_cost_rs - self.cost_structure_rs)) > tol:
            raise ValueError("identity: addon_effect")
        if abs(self.extra_cost_vs_advertised_rs - (self.structure_effect_rs + self.addon_effect_rs)) > tol:
            raise ValueError("identity: extra_cost")
        return self


class ReconIssue(StrictModel):
    code: ReconCode | UnsupportedCode | IngestCode
    severity: ReconSeverity
    path: str
    message: str


class Reconciliation(StrictModel):
    status: ReconStatus
    issues: list[ReconIssue]
    draft: dict[str, Any] | None
    offer: Offer | None


class AnalyzeResponse(StrictModel):
    status: Literal["ok", "needs_review"]
    reason_code: ReconCode | None
    reconciliation: Reconciliation
    analysis: Analysis | None


class ComparisonRow(StrictModel):
    offer_id: str
    principal_rs: Rs
    tenure_months: int
    basis: Basis
    rate_type: RateType
    asli_rate_apr_estimate_pct: Apr4
    all_in_cost_rs: Rs
    extra_cost_vs_advertised_rs: SignedRs
    net_disbursal_rs: Rs
    red_flag_count: int


class Comparison(StrictModel):
    comparable: bool
    outcome: ComparisonOutcome
    reasons: list[CompareCode]
    winner_offer_id: str | None
    winner_basis: Literal["both", "apr", "all_in_cost"] | None = None
    saving_rs: Rs | None
    apr_gap_pp: Apr4 | None
    rows: list[ComparisonRow]


class ErrorBody(StrictModel):
    error: Literal[
        "BAD_REQUEST",
        "TOO_LARGE",
        "NOT_CACHED",
        "EXTRACTION_FAILED",
        "NEEDS_REVIEW",
        "CORRECTION_CONFLICT",
        "RATE_LIMITED",
        "INTERNAL",
    ]
    message: str
