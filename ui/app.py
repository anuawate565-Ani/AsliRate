"""AsliRate — Streamlit Borrower-Facing Product UI (§14.1–§14.9)."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from asli_rate.config import (
    APR_CONVENTION,
    ENGINE_VERSION,
    get_retention_days,
    is_gemini_key_present,
    resolve_mode,
)
from asli_rate.domain.enums import (
    Basis,
    BorrowerType,
    ChargeKind,
    ChargeTiming,
    DisbursementMode,
    LenderCategory,
    LoanPurpose,
    MoratoriumTreatment,
    ProductType,
    RateStatusAtPrepayment,
    RateType,
    RenewalStatus,
    RepaymentFrequency,
    TaxStatus,
)
from asli_rate.domain.schemas import AnalyzeResponse, Offer, Stress
from asli_rate.narrate.templates import (
    FIXED_FINAL_QUESTION,
    footer_text,
    render_flag_explanation,
    retention_disclosure,
    select_questions,
)
from asli_rate.services import service, storage
from ui.charts import build_cost_breakdown_figure, build_cost_curve_figure
from ui.helpers import (
    CARD_EMI_LABEL,
    CHECKLIST_DISCLAIMER,
    COMPARE_REASON_LABELS,
    EVIDENCE_STATUS_META,
    ISSUE_GUIDANCE,
    KFS_APPLICABILITY_MATRIX,
    MAX_PDF_PAGES_LABEL,
    MAX_TEXT_CHARS_LABEL,
    MAX_UPLOAD_MB_LABEL,
    OPEN_AUDIT_ITEMS,
    P1_DEFERRED_TEXT,
    SAMPLE_02_TAGLINE,
    SEVERITY_META,
    SYNTHETIC_BANNER,
    SYNTHETIC_COMPARE_LABEL,
    TAGLINE,
    VERDICT_META,
    VERDICT_NOTE,
    build_kfs_checklist,
    comparison_banner_text,
    cost_breakdown_components,
    describe_prepay_regime,
    fmt_money,
    fmt_pp,
    fmt_rate,
    format_sample_label,
    json_safe_export_payload,
)

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
LOGO_MARK_PATH = ASSETS_DIR / "logo_mark.svg"
LOGO_WORDMARK_LIGHT = ASSETS_DIR / "logo_wordmark_light.svg"
LOGO_WORDMARK_DARK = ASSETS_DIR / "logo_wordmark_dark.svg"

NAV_PAGES = [
    "Analyze Loan",
    "Compare Loans",
    "Sample Documents",
    "My Analyses",
    "How It Works",
    "Regulatory & Method References",
]

INPUT_MODES = ["Sample", "Upload", "Paste", "Manual"]

FORCE_OFFLINE_FLAG = "--offline" in sys.argv
APP_MODE = resolve_mode(force_offline=FORCE_OFFLINE_FLAG)


def _init_state() -> None:
    defaults: dict[str, Any] = {
        "nav_page": "Analyze Loan",
        "input_mode": "Sample",
        "current_response": None,
        "current_source_kind_label": "",
        "current_is_synthetic": False,
        "current_sample_stem": None,
        "current_evidence_rows": [],
        "current_pipeline_stage": "idle",  # idle | ok | needs_review | error
        "current_pipeline_error": None,
        "selected_sample_stem": "02_nbfc_flat_insured",
        "fallback_to_manual_notice": None,
        "show_correction_form": False,
        "confirm_delete_all": False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


@st.cache_data(ttl=300)
def _cached_fixtures() -> list[dict[str, Any]]:
    return [f.model_dump(mode="python") for f in service.list_fixtures()]


def _clear_analysis() -> None:
    st.session_state["current_response"] = None
    st.session_state["current_source_kind_label"] = ""
    st.session_state["current_is_synthetic"] = False
    st.session_state["current_sample_stem"] = None
    st.session_state["current_evidence_rows"] = []
    st.session_state["current_pipeline_stage"] = "idle"
    st.session_state["current_pipeline_error"] = None
    st.session_state["fallback_to_manual_notice"] = None
    st.session_state["show_correction_form"] = False


def _store_result(
    resp: AnalyzeResponse,
    *,
    source_label: str,
    is_synthetic: bool,
    sample_stem: str | None,
    evidence_rows: list[dict[str, Any]],
) -> None:
    st.session_state["current_response"] = resp
    st.session_state["current_source_kind_label"] = source_label
    st.session_state["current_is_synthetic"] = is_synthetic
    st.session_state["current_sample_stem"] = sample_stem
    st.session_state["current_evidence_rows"] = evidence_rows
    st.session_state["current_pipeline_stage"] = "ok" if resp.status == "ok" else "needs_review"
    st.session_state["current_pipeline_error"] = None
    st.session_state["fallback_to_manual_notice"] = None
    st.session_state["show_correction_form"] = False


def _render_brand_logo(in_sidebar: bool = False) -> None:
    theme_type = getattr(getattr(st.context, "theme", None), "type", "light")
    if in_sidebar:
        st.image(str(LOGO_WORDMARK_DARK), width=230)
        return
    logo_path = LOGO_WORDMARK_DARK if theme_type == "dark" else LOGO_WORDMARK_LIGHT
    st.image(str(logo_path), width=240)


def _render_processing_strip(stage: str) -> None:
    steps = ["Input", "Extract", "Validate", "Calculate", "Results"]
    if stage == "idle":
        labels = [f":gray[○ {s}]" for s in steps]
    elif stage == "ok":
        labels = [f":green[● {s}]" for s in steps]
    elif stage == "needs_review":
        labels = [
            f":green[● {steps[0]}]",
            f":green[● {steps[1]}]",
            f":orange[▲ {steps[2]} — review]",
            f":gray[○ {steps[3]}]",
            f":gray[○ {steps[4]}]",
        ]
    else:
        labels = [
            f":green[● {steps[0]}]",
            f":red[■ {steps[1]} — stopped]",
            f":gray[○ {steps[2]}]",
            f":gray[○ {steps[3]}]",
            f":gray[○ {steps[4]}]",
        ]
    cols = st.columns(len(labels))
    for col, text in zip(cols, labels):
        col.caption(text)


def _render_footer() -> None:
    st.divider()
    st.caption(footer_text())
    st.caption(
        f"AsliRate engine {ENGINE_VERSION} · {retention_disclosure(get_retention_days())}"
    )


def _run_and_store_fixture(
    stem: str,
    *,
    scenario: Stress | None = None,
    dual_rate_status: RateStatusAtPrepayment | None = None,
) -> None:
    with st.spinner("Checking sample terms and calculating"):
        try:
            if dual_rate_status is not None and dual_rate_status != RateStatusAtPrepayment.UNKNOWN:
                base_offer = service.load_fixture_offer_with_overrides(stem, stress=scenario)
                if base_offer.rate.rate_type == RateType.DUAL:
                    raw = base_offer.model_dump(mode="python")
                    raw["rate"]["prepay_rate_status_at_event"] = dual_rate_status.value
                    # Rebuild via manual-free direct reconciliation for synthetic display only
                    from asli_rate.engine.analyze import analyze_offer
                    from asli_rate.engine.errors import IrrError, UnsupportedStructure
                    from asli_rate.extract.reconcile import reconcile_offer
                    from asli_rate.domain.schemas import Reconciliation
                    from asli_rate.domain.enums import ReconCode, ReconSeverity, ReconStatus
                    from asli_rate.domain.schemas import ReconIssue

                    updated = Offer.model_validate(raw)
                    rmeta = reconcile_offer(updated)
                    recon = rmeta.reconciliation
                    analysis = None
                    status = "needs_review"
                    reason = None
                    if recon.status == ReconStatus.PASS:
                        try:
                            analysis = analyze_offer(updated)
                            status = "ok"
                        except (UnsupportedStructure, IrrError) as exc:
                            code = getattr(exc, "reason_code", ReconCode.UNSUPPORTED_STRUCTURE)
                            recon = Reconciliation(
                                status=ReconStatus.NEEDS_REVIEW,
                                issues=[*recon.issues, ReconIssue(code=code, severity=ReconSeverity.BLOCKING, path="", message=str(exc))],
                                draft=recon.draft,
                                offer=updated,
                            )
                            reason = ReconCode.UNSUPPORTED_STRUCTURE
                    resp = AnalyzeResponse(status=status, reason_code=reason, reconciliation=recon, analysis=analysis)
                else:
                    resp = service.run_fixture(stem, scenario=scenario)
            else:
                resp = service.run_fixture(stem, scenario=scenario)
            doc_text = service.get_fixture_text(stem)
            ev_rows = (
                service.get_transient_evidence_rows(resp.reconciliation.offer, source_text=doc_text)
                if resp.reconciliation.offer is not None
                else []
            )
            _store_result(
                resp,
                source_label="Synthetic sample",
                is_synthetic=True,
                sample_stem=stem,
                evidence_rows=ev_rows,
            )
        except service.InvalidScenario:
            st.error("Scenario bounce count exceeds the offer's tenure.", title="Scenario invalid")
        except service.UnknownFixture:
            st.error("Selected sample could not be found.", title="Sample unavailable")
        except Exception:
            st.session_state["current_pipeline_stage"] = "error"
            st.error("Something went wrong. Nothing was saved from this request.", title="Analysis failed")


def _render_scenario_inputs(prefix: str) -> tuple[int, int]:
    with st.expander("Scenario inputs (optional stress test — not part of stated loan terms)"):
        st.caption("Scenario inputs. Not part of the loan's stated terms.")
        c1, c2 = st.columns(2)
        bounces = c1.number_input(
            "Simulated bounced payments (0–12)",
            min_value=0,
            max_value=12,
            value=0,
            step=1,
            key=f"{prefix}_bounces",
        )
        late_months = c2.number_input(
            "Late-payment accrual months (0–12)",
            min_value=0,
            max_value=12,
            value=0,
            step=1,
            key=f"{prefix}_late_months",
        )
    return int(bounces), int(late_months)


def _render_manual_form() -> None:
    if st.session_state.get("fallback_to_manual_notice"):
        st.info(st.session_state["fallback_to_manual_notice"], title="Manual entry opened")

    st.caption(
        "Enter the complete loan terms from your offer. Printed stated figures remain labelled as "
        "'entered by you' and are not source-verified."
    )
    with st.form("manual_entry_form"):
        c1, c2, c3 = st.columns(3)
        lender_name = c1.text_input("Lender name", value="Not stated in document")
        principal_str = c2.text_input("Principal amount (INR)", value="20000.00")
        tenure_months = c3.number_input("Tenure (months)", min_value=1, max_value=360, value=24, step=1)

        d1, d2, d3 = st.columns(3)
        sanction_date = d1.date_input("Sanction date", value=date(2026, 1, 1))
        include_disb = d2.checkbox("State actual disbursement date", value=False)
        disbursement_date = d2.date_input("Disbursement date", value=date(2026, 1, 1), disabled=not include_disb)
        first_emi_date = d3.date_input("First EMI due date", value=date(2026, 2, 1))

        r1, r2, r3 = st.columns(3)
        headline_pct = r1.text_input("Advertised rate (% p.a.)", value="15.00")
        rate_basis = r2.selectbox("Rate basis", [b.value for b in Basis if b != Basis.UNKNOWN])
        rate_type = r3.selectbox("Rate type", [rt.value for rt in RateType])

        m1, m2, m3 = st.columns(3)
        lender_category = m1.selectbox("Lender category", [lc.value for lc in LenderCategory], index=0)
        product_type = m2.selectbox("Product type", [pt.value for pt in ProductType], index=0)
        facility_type = m3.selectbox("Facility type", ["term_loan", "cash_credit", "overdraft", "unknown"], index=0)

        b1, b2, b3 = st.columns(3)
        borrower_type = b1.selectbox("Borrower type", [bt.value for bt in BorrowerType], index=0)
        loan_purpose = b2.selectbox("Loan purpose", [lp.value for lp in LoanPurpose], index=1)
        renewal_status = b3.selectbox("Renewal status", [rs.value for rs in RenewalStatus], index=0)

        o1, o2, o3 = st.columns(3)
        disb_mode = o1.selectbox("Disbursement mode", [dm.value for dm in DisbursementMode], index=0)
        repay_freq = o2.selectbox("Repayment frequency", [rf.value for rf in RepaymentFrequency], index=0)
        mora_months = o3.number_input("Moratorium months", min_value=0, max_value=36, value=0, step=1)
        mora_treatment = st.selectbox("Moratorium treatment", [mt.value for mt in MoratoriumTreatment], index=0)

        st.markdown("**Optional single fee / charge**")
        ch1, ch2, ch3, ch4 = st.columns(4)
        add_charge = ch1.checkbox("Include a fee", value=False)
        charge_kind = ch1.selectbox("Fee kind", [ck.value for ck in ChargeKind], index=0)
        charge_timing = ch2.selectbox("Fee timing", [ct.value for ct in ChargeTiming if ct != ChargeTiming.RECURRING], index=0)
        charge_amt_mode = ch3.selectbox("Amount type", ["percent", "rupees"])
        charge_amt_val = ch3.text_input("Fee value", value="2.00")
        charge_tax_status = ch4.selectbox("Tax status", [ts.value for ts in TaxStatus], index=3)
        charge_tax_pct = ch4.text_input("Tax rate (% if rate_stated)", value="")

        st.markdown("**Optional printed figures (for reconciliation)**")
        p1, p2, p3 = st.columns(3)
        stated_emi = p1.text_input(
            "Printed EMI (raw literal preserved)",
            value="",
            help="Leave as typed, e.g. 970 vs 970.00. Precision controls R6 EMI rounding tolerance.",
        )
        emi_prec_choice = p2.selectbox(
            "Printed EMI precision (R6)",
            ["Auto from entered digits", "d=0 (whole rupee)", "d=1 (10 paise)", "d=2 (paise)"],
        )
        stated_net = p3.text_input("Printed net disbursal (INR)", value="")

        dual_event_status = RateStatusAtPrepayment.UNKNOWN.value
        if rate_type == RateType.DUAL.value:
            dual_event_status = st.selectbox(
                "Dual-rate status at prepayment event",
                [rs.value for rs in RateStatusAtPrepayment],
            )

        confirmed = st.checkbox(
            "I confirm these terms were entered by me and are not source-verified.",
            value=False,
        )
        submitted = st.form_submit_button(
            "Calculate from manual terms",
            type="primary",
            icon=":material/calculate:",
            width="stretch",
        )

    if submitted:
        if not confirmed:
            st.error("Check the confirmation box before calculating from manual entry.", title="Confirmation required")
            return
        raw_offer: dict[str, Any] = {
            "lender_name": lender_name.strip() or "Not stated in document",
            "lender_category": lender_category,
            "product_type": product_type,
            "borrower_type": borrower_type,
            "loan_purpose": loan_purpose,
            "facility_type": facility_type,
            "principal_rs": principal_str.strip(),
            "tenure_months": int(tenure_months),
            "sanction_date": sanction_date.isoformat(),
            "first_emi_date": first_emi_date.isoformat(),
            "renewal_status": renewal_status,
            "disbursement_mode": disb_mode,
            "repayment_frequency": repay_freq,
            "rate": {
                "headline_pct": headline_pct.strip(),
                "basis": rate_basis,
                "rate_type": rate_type,
                "prepay_rate_status_at_event": dual_event_status,
            },
            "moratorium": {
                "months": int(mora_months),
                "treatment": mora_treatment if int(mora_months) > 0 else MoratoriumTreatment.UNKNOWN.value,
            },
        }
        if include_disb:
            raw_offer["disbursement_date"] = disbursement_date.isoformat()
        if add_charge:
            tax_obj: dict[str, Any] = {"status": charge_tax_status}
            if charge_tax_status == TaxStatus.RATE_STATED.value:
                tax_obj["rate_pct"] = charge_tax_pct.strip()
            ch_obj: dict[str, Any] = {"kind": charge_kind, "timing": charge_timing, "tax": tax_obj}
            if charge_amt_mode == "percent":
                ch_obj["amount_pct"] = charge_amt_val.strip()
            else:
                ch_obj["amount_rs"] = charge_amt_val.strip()
            raw_offer["charges"] = [ch_obj]

        stated_obj: dict[str, Any] = {}
        if stated_emi.strip():
            # Preserve exact user-typed string for C-05 precision rules
            stated_obj["emi_rs"] = stated_emi.strip()
        if stated_net.strip():
            stated_obj["net_disbursal_rs"] = stated_net.strip()
        if stated_obj:
            raw_offer["stated"] = stated_obj

        prec_map = {
            "Auto from entered digits": None,
            "d=0 (whole rupee)": 0,
            "d=1 (10 paise)": 1,
            "d=2 (paise)": 2,
        }
        prec_d = prec_map[emi_prec_choice]
        with st.spinner("Validating and calculating manual offer"):
            try:
                resp = service.run_manual(
                    raw_offer,
                    confirmed_manual_entry=True,
                    stated_emi_precision_d=prec_d,
                )
                ev_rows = (
                    service.get_transient_evidence_rows(resp.reconciliation.offer, manual_mode=True)
                    if resp.reconciliation.offer is not None
                    else []
                )
                _store_result(
                    resp,
                    source_label="Entered by you (not source-verified)",
                    is_synthetic=False,
                    sample_stem=None,
                    evidence_rows=ev_rows,
                )
                st.rerun()
            except service.InvalidManualOffer:
                st.error(
                    "One or more manual fields are invalid (use decimal strings such as 20000.00 and check dates/rate fields).",
                    title="Invalid manual entry",
                )
            except Exception:
                st.error("Something went wrong. Nothing was saved from this request.", title="Error")


def _render_correction_form(resp: AnalyzeResponse) -> None:
    offer = resp.reconciliation.offer
    if offer is None:
        st.warning(
            "This draft could not be validated into a structured offer. Use Manual entry to enter complete terms.",
            title="Full correction unavailable",
        )
        return

    st.subheader("Correct non-stated details")
    st.caption(
        "Printed stated figures (EMI, interest, total repayable, net disbursal, GST, stated APR) "
        "are immutable. If a printed figure is wrong, re-submit a corrected source document."
    )
    with st.form("correction_form"):
        if offer.stated is not None:
            st.markdown("**Read-only printed figures**")
            rc1, rc2, rc3 = st.columns(3)
            rc1.text_input("Printed net disbursal", value=fmt_money(offer.stated.net_disbursal_rs), disabled=True)
            rc2.text_input("Printed EMI", value=fmt_money(offer.stated.emi_rs), disabled=True)
            rc3.text_input("Printed APR", value=fmt_rate(offer.stated.apr_pct), disabled=True)

        c1, c2 = st.columns(2)
        new_basis = c1.selectbox(
            "Rate basis",
            [b.value for b in Basis],
            index=[b.value for b in Basis].index(offer.rate.basis.value),
        )
        new_rate_type = c2.selectbox(
            "Rate type",
            [rt.value for rt in RateType],
            index=[rt.value for rt in RateType].index(offer.rate.rate_type.value),
        )
        new_facility = c1.selectbox(
            "Facility type",
            ["term_loan", "cash_credit", "overdraft", "unknown"],
            index=["term_loan", "cash_credit", "overdraft", "unknown"].index(offer.facility_type),
        )
        new_promo = c2.checkbox("Contains promotional/step-up cliff", value=offer.rate.promo_or_step_clause)
        confirm_edit = st.checkbox("I confirm my changes above match the lender document.", value=False)
        submit_corr = st.form_submit_button("Re-run reconciliation", type="primary")

    if submit_corr:
        if not confirm_edit:
            st.error("Confirm your edits before re-running reconciliation.", title="Confirmation required")
            return
        data = offer.model_dump(mode="python")
        changed_paths: list[str] = []
        if new_basis != offer.rate.basis.value:
            data["rate"]["basis"] = new_basis
            changed_paths.append("rate.basis")
        if new_rate_type != offer.rate.rate_type.value:
            data["rate"]["rate_type"] = new_rate_type
            changed_paths.append("rate.rate_type")
        if new_facility != offer.facility_type:
            data["facility_type"] = new_facility
            changed_paths.append("facility_type")
        if new_promo != offer.rate.promo_or_step_clause:
            data["rate"]["promo_or_step_clause"] = new_promo
            changed_paths.append("rate.promo_or_step_clause")

        try:
            updated = Offer.model_validate(data)
            corr_resp = service.run_corrected(updated, confirmed_paths=changed_paths)
            ev_rows = (
                service.get_transient_evidence_rows(corr_resp.reconciliation.offer, manual_mode=False)
                if corr_resp.reconciliation.offer is not None
                else []
            )
            _store_result(
                corr_resp,
                source_label="User-corrected",
                is_synthetic=st.session_state["current_is_synthetic"],
                sample_stem=st.session_state["current_sample_stem"],
                evidence_rows=ev_rows,
            )
            st.rerun()
        except service.CorrectionConflict:
            st.error(
                "The original correction record is unavailable or protected values changed. Re-submit the source document.",
                title="Correction conflict",
            )
        except Exception:
            st.error("Correction could not be applied. Check field values and retry.", title="Correction failed")


def _render_needs_review(resp: AnalyzeResponse) -> None:
    st.warning(
        f"Reason code: `{resp.reason_code.value if resp.reason_code else 'NEEDS_REVIEW'}`. "
        "AsliRate stops without calculating an APR estimate or verdict when terms conflict or fall outside the supported model.",
        title="Needs review — no APR estimate calculated",
    )
    if st.session_state.get("current_is_synthetic"):
        st.info(SYNTHETIC_BANNER, icon=":material/science:")

    with st.card("Issues found", caption="Blocking and informational reconciliation checks"):
        for issue in resp.reconciliation.issues:
            code_val = issue.code.value if hasattr(issue.code, "value") else str(issue.code)
            guidance = ISSUE_GUIDANCE.get(code_val, "")
            with st.container(border=True):
                c1, c2 = st.columns([3, 1])
                c1.markdown(f"**`{code_val}`** · `{issue.path or 'document'}`")
                c2.badge(issue.severity.value.upper(), color="red" if issue.severity.value == "blocking" else "orange")
                st.write(issue.message)
                if guidance:
                    st.caption(guidance)

    c_left, c_right = st.columns(2)
    if c_left.button("Correct details", icon=":material/edit:", width="stretch"):
        st.session_state["show_correction_form"] = True
    if c_right.button("Start new analysis", icon=":material/refresh:", width="stretch"):
        _clear_analysis()
        st.rerun()

    if st.session_state.get("show_correction_form"):
        _render_correction_form(resp)


def _render_analysis_result(resp: AnalyzeResponse) -> None:
    an = resp.analysis
    offer = resp.reconciliation.offer
    if an is None or offer is None:
        _render_needs_review(resp)
        return

    is_syn = bool(st.session_state.get("current_is_synthetic"))
    sample_stem = st.session_state.get("current_sample_stem")
    src_label = st.session_state.get("current_source_kind_label") or "Calculated"

    if is_syn:
        st.info(SYNTHETIC_BANNER, icon=":material/science:")

    # Header + New Analysis
    hdr_l, hdr_r = st.columns([4, 1], vertical_alignment="bottom")
    with hdr_l:
        if sample_stem == "02_nbfc_flat_insured":
            st.subheader(SAMPLE_02_TAGLINE)
            st.caption(f"{offer.lender_name} · {src_label}")
        else:
            st.subheader(offer.lender_name or "Your loan")
            st.caption(f"{src_label} · {offer.product_type.value.replace('_', ' ').title()}")
    if hdr_r.button("New analysis", icon=":material/add:", width="stretch"):
        _clear_analysis()
        st.rerun()

    # Verdict card (§14.2 item 3)
    vmeta = VERDICT_META[an.verdict]
    with st.card(
        f"{vmeta['icon']} {vmeta['label']}",
        caption=f"Educational heuristic · Offer ID: {an.offer_id}",
        elevated=True,
    ):
        v_badge_color = {"green": "green", "amber": "orange", "red": "red"}[vmeta["tone"]]
        st.badge(f"{vmeta['icon']} {vmeta['short']}", color=v_badge_color)
        st.write(vmeta["reason"])
        st.caption(VERDICT_NOTE)

    # Money in and out (§14.2 item 4)
    st.markdown("#### Money in and out")
    m1, m2, m3, m4 = st.columns(4)
    fees_tax_financed = an.upfront_charges_rs + an.financed_charges_rs
    with m1.card("Net received", caption="Calculated from document"):
        st.metric("Amount credited", fmt_money(an.net_disbursal_rs))
        st.caption(f"Sanctioned principal: {fmt_money(an.principal_rs)}")
    with m2.card("Total repaid", caption="Calculated"):
        st.metric("All instalments", fmt_money(an.total_repayable_rs))
        st.caption(f"Over {offer.tenure_months} months")
    with m3.card("Interest", caption="Calculated"):
        st.metric("Total interest", fmt_money(an.interest_rs))
        st.caption(f"All-in cost: {fmt_money(an.all_in_cost_rs)}")
    with m4.card("Fees, tax & financed", caption="Calculated"):
        st.metric("Non-interest charges", fmt_money(fees_tax_financed))
        st.caption(f"Includes disclosed GST: {fmt_money(an.gst_rs)}")

    # Rates panel (§14.2 item 5 + AUD-02 + C-02)
    st.markdown("#### Rates and timing")
    r_col1, r_col2, r_col3, r_col4 = st.columns(4)
    with r_col1.card("Advertised rate", caption="Printed"):
        st.metric(offer.rate.basis.value.title(), fmt_rate(an.advertised_rate_pct))
    with r_col2.card("AsliRate APR estimate", caption="Calculated · Primary"):
        st.metric("Nominal 12 × IRR", fmt_rate(an.asli_rate_apr_estimate_pct, decimals=4))
        if offer.product_type == ProductType.CARD_EMI:
            st.caption(CARD_EMI_LABEL)
        elif an.apr_estimate_note == "excludes_undisclosed_tax":
            st.caption("Excludes undisclosed tax.")
    with r_col3.card("Clean-loan reference", caption="Calculated · Nominal"):
        st.metric("Reference rate", fmt_rate(an.clean_loan_rate_reference_pct, decimals=4))
    with r_col4.card("Effective annual rate", caption="Diagnostic only"):
        st.metric("(1 + r)¹² − 1", fmt_rate(an.effective_annual_pct, decimals=4))

    st.caption(
        "Nominal vs effective note: AsliRate's primary APR estimate uses nominal 12 × monthly IRR "
        "(matching the published 17.07% RBI KFS illustration), whereas the effective annual rate uses "
        "compound (1 + r)¹² − 1 (e.g. 18.47% on the same benchmark). Do not compare a nominal figure "
        "directly against a compound effective-annual figure without checking the lender's KFS computation sheet."
    )
    if an.t0_date_source == "sanction_date_fallback":
        st.warning(
            f"Assumed disbursement date: sanction date ({an.t0_date.isoformat()}) used because actual disbursement date was not stated.",
            title="Cash-flow start date (t0)",
        )
    else:
        st.caption(f"Cash-flow start date (t0): {an.t0_date.isoformat()} (evidenced/confirmed disbursement date).")

    # Tabs for detailed analysis sections
    tab_cost, tab_sched, tab_ev, tab_flags, tab_check = st.tabs(
        [
            ":material/pie_chart: Cost breakdown",
            ":material/show_chart: Cost curve & schedule",
            ":material/fact_check: Evidence",
            ":material/flag: Flags & questions",
            ":material/checklist: Checklist & prepayment",
        ]
    )

    with tab_cost:
        st.markdown("##### Where the extra cost comes from")
        ec1, ec2, ec3 = st.columns(3)
        ec1.metric("Structure effect (calculated)", fmt_money(an.structure_effect_rs, signed=True))
        ec2.metric("Add-on effect (calculated)", fmt_money(an.addon_effect_rs, signed=True))
        ec3.metric("Extra cost vs advertised", fmt_money(an.extra_cost_vs_advertised_rs, signed=True))

        parts = cost_breakdown_components(offer, an)
        st.plotly_chart(
            build_cost_breakdown_figure(offer, an),
            width="stretch",
            theme="streamlit",
            alt="Horizontal stacked breakdown of all-in loan cost reconciling to interest, ex-tax upfront fees, ex-tax financed charges, and disclosed tax",
        )
        bd_df = pd.DataFrame(
            [
                {"Component": "Interest", "Amount": fmt_money(parts["interest_rs"]), "Label": "Calculated"},
                {"Component": "Upfront fees (ex-tax)", "Amount": fmt_money(parts["upfront_ex_tax_rs"]), "Label": "Calculated"},
                {"Component": "Financed charges (ex-tax)", "Amount": fmt_money(parts["financed_ex_tax_rs"]), "Label": "Calculated"},
                {"Component": "Disclosed tax (GST)", "Amount": fmt_money(parts["gst_rs"]), "Label": "Calculated (shown once)"},
                {"Component": "All-in cost total", "Amount": fmt_money(parts["all_in_cost_rs"]), "Label": "Calculated"},
            ]
        )
        st.dataframe(bd_df, hide_index=True, width="stretch", alt="Tabular breakdown of all-in loan cost")

        # Scenario panel (§14.2 item 12)
        if an.scenario_status != "not_requested":
            st.markdown("##### Scenario stress results (separate from contractual APR)")
            if an.scenario_status == "needs_inputs":
                missing = ", ".join(an.scenario_missing_inputs)
                st.warning(
                    f"Scenario event charges are unstated: `{missing}`. Enter them or confirm as zero in the source/manual form before calculating scenario cost.",
                    title="Scenario needs inputs",
                )
            elif an.scenario_status == "computed":
                sc1, sc2 = st.columns(2)
                sc1.metric("Scenario cost (scenario only)", fmt_money(an.scenario_cost_rs))
                sc2.metric("Scenario fee-load APR index (scenario only)", fmt_rate(an.scenario_apr_pct, decimals=4))
                st.caption(
                    "Simplified fee-load index reflecting user-entered bounce/late events only. "
                    "Never combined with the contractual AsliRate APR estimate."
                )
            else:
                st.warning(
                    f"Scenario cost: {fmt_money(an.scenario_cost_rs)}. Scenario APR index lies outside the supported 0%–1,000% estimate range.",
                    title="Scenario APR out of supported range",
                )

    with tab_sched:
        st.markdown("##### Cumulative cost over time")
        st.plotly_chart(
            build_cost_curve_figure(an),
            width="stretch",
            theme="streamlit",
            alt="Cumulative cash flow over loan tenure comparing advertised schedule, structure path, and credit all-in path",
        )
        curve_df = pd.DataFrame(
            [
                {
                    "Month": pt.month,
                    "Due date": pt.due_date.isoformat() if pt.due_date else "—",
                    "Advertised": fmt_money(pt.cum_advertised_rs, signed=True),
                    "Structure": fmt_money(pt.cum_structure_rs, signed=True),
                    "Credit (all-in)": fmt_money(pt.cum_credit_rs, signed=True),
                }
                for pt in an.cost_curve
            ]
        )
        st.dataframe(curve_df, hide_index=True, width="stretch", height=240, alt="Cumulative cost curve data table")

        st.markdown("##### Repayment schedule (credit path)")
        sched_df = pd.DataFrame(
            [
                {
                    "Month": r.month,
                    "Due date": r.due_date.isoformat() if r.due_date else "—",
                    "Opening": fmt_money(r.opening_rs),
                    "Interest": fmt_money(r.interest_rs),
                    "Principal": fmt_money(r.principal_rs),
                    "Payment": fmt_money(r.pay_rs),
                    "Closing": fmt_money(r.closing_rs),
                }
                for r in an.schedule
            ]
        )
        st.dataframe(sched_df, hide_index=True, width="stretch", height=320, alt="Month-by-month repayment schedule")

    with tab_ev:
        st.markdown("##### Extracted loan details and evidence")
        st.caption("Quotes are displayed transiently in memory and are never saved to local SQLite history or logs.")
        ev_rows = st.session_state.get("current_evidence_rows") or []
        if ev_rows:
            ev_table = []
            for er in ev_rows:
                meta = EVIDENCE_STATUS_META.get(er["status"], {"icon": "•", "label": er["status"]})
                ev_table.append(
                    {
                        "Field": er["path"],
                        "Value": er["value"],
                        "Label": er["source_label"],
                        "Status": f"{meta['icon']} {meta['label']}",
                        "Page": str(er["page"]) if er.get("page") else "—",
                        "Quote": er.get("quote") or "—",
                    }
                )
            st.dataframe(
                pd.DataFrame(ev_table),
                hide_index=True,
                width="stretch",
                alt="Extracted loan fields linked to evidence status and source quotes",
            )
        else:
            st.info("No transient evidence quotes available for this session input.")

    with tab_flags:
        st.markdown("##### Flags")
        if not an.flags:
            st.success("No risk or informational flags triggered.")
        for flag in an.flags:
            smeta = SEVERITY_META[flag.severity]
            bcolor = {"red": "red", "amber": "orange", "info": "blue", "scenario": "violet"}[smeta["tone"]]
            with st.container(border=True):
                fc1, fc2 = st.columns([4, 1])
                fc1.markdown(f"**{smeta['icon']} {smeta['label']} · `{flag.code.value}`**")
                fc2.badge(smeta["label"], color=bcolor)
                st.write(render_flag_explanation(flag))
                impacts: list[str] = []
                if flag.rupee_impact_rs is not None:
                    impacts.append(f"Rupee effect: {fmt_money(flag.rupee_impact_rs, signed=True)}")
                if flag.apr_impact_pp is not None:
                    impacts.append(f"APR effect: {fmt_pp(flag.apr_impact_pp, signed=True)}")
                if impacts:
                    st.caption(" · ".join(impacts))

        st.markdown("##### Questions to ask the lender")
        for idx, q in enumerate(select_questions(an.flags), start=1):
            st.write(f"{idx}. {q}")
        if not an.flags:
            st.caption(FIXED_FINAL_QUESTION)

    with tab_check:
        st.markdown("##### Terms to verify")
        st.caption(CHECKLIST_DISCLAIMER)
        chk_df = pd.DataFrame(
            [
                {
                    "Checklist item": row["item"],
                    "Scope": row["applicability"],
                    "Reference": row["reference"],
                    "Note": row["note"],
                }
                for row in build_kfs_checklist(offer)
            ]
        )
        st.dataframe(chk_df, hide_index=True, width="stretch", alt="Scoped educational borrower disclosure checklist")

        st.markdown("##### Prepayment regime")
        pinfo = describe_prepay_regime(offer, an)
        pcolor = {"green": "green", "amber": "orange", "info": "blue"}[pinfo["tone"]]
        with st.container(border=True):
            pc1, pc2 = st.columns([3, 1])
            pc1.markdown(f"**{pinfo['title']}** (`{pinfo['regime_code']}`)")
            pc2.badge(pinfo["effective_date"], color=pcolor)
            st.write(pinfo["summary"])
            st.caption(f"Entity category: `{pinfo['lender_category']}` · {pinfo['fee_note']}")
            if an.prepay_simulator_status == "deferred":
                st.info(P1_DEFERRED_TEXT, icon=":material/info:")
            elif an.prepay_simulator_status == "needs_review":
                st.warning(f"Prepayment simulation review: `{an.prepay_simulator_reason}`.")
            else:
                st.caption(P1_DEFERRED_TEXT)


def _page_analyze() -> None:
    fixtures = _cached_fixtures()
    st.title("Analyze loan offer")
    st.caption(f"{TAGLINE} · Financial calculations by deterministic engine ({APR_CONVENTION}).")

    _render_processing_strip(st.session_state["current_pipeline_stage"])

    mode_choice = st.segmented_control(
        "Input method",
        INPUT_MODES,
        default=st.session_state["input_mode"],
        key="input_mode_ctrl",
    )
    if mode_choice and mode_choice != st.session_state["input_mode"]:
        st.session_state["input_mode"] = mode_choice
        st.session_state["fallback_to_manual_notice"] = None

    active_mode = st.session_state["input_mode"]

    if active_mode == "Sample":
        options = [f["stem"] for f in fixtures]
        label_map = {f["stem"]: format_sample_label(f["stem"], f["lender_name"]) for f in fixtures}
        default_idx = options.index(st.session_state["selected_sample_stem"]) if st.session_state["selected_sample_stem"] in options else 0
        chosen_stem = st.selectbox(
            "Select a synthetic sample offer",
            options,
            index=default_idx,
            format_func=lambda s: label_map[s],
            key="sample_selector",
        )
        st.session_state["selected_sample_stem"] = chosen_stem
        bounces, late_months = _render_scenario_inputs("sample")
        if st.button("Analyze synthetic sample", type="primary", icon=":material/analytics:", key="btn_analyze_sample"):
            stress = Stress(bounces=bounces, late_months=late_months) if (bounces or late_months) else None
            _run_and_store_fixture(chosen_stem, scenario=stress)
            st.rerun()

    elif active_mode == "Upload":
        st.caption(
            f"Supported: UTF-8 `.txt` or text-based `.pdf` · Max {MAX_UPLOAD_MB_LABEL}, "
            f"{MAX_PDF_PAGES_LABEL} pages · Read in memory only, never saved to disk."
        )
        live_consent = False
        if APP_MODE == "live":
            live_consent = st.checkbox("I consent to sending the extracted document text to Google Gemini for structured term extraction.")
        uploaded = st.file_uploader("Upload offer document", type=["txt", "pdf"], key="offer_file_uploader")
        bounces, late_months = _render_scenario_inputs("upload")
        if st.button("Analyze uploaded file", type="primary", icon=":material/upload_file:", disabled=uploaded is None):
            assert uploaded is not None
            raw_bytes = uploaded.getvalue()
            stress = Stress(bounces=bounces, late_months=late_months) if (bounces or late_months) else None
            with st.spinner("Checking file and extracting terms"):
                try:
                    resp = service.run_file(
                        raw_bytes,
                        uploaded.name,
                        mode=APP_MODE,  # type: ignore[arg-type]
                        live_consent=live_consent,
                        scenario=stress,
                    )
                    ev_rows = []
                    if resp.reconciliation.offer is not None and uploaded.name.lower().endswith(".txt"):
                        ev_rows = service.get_transient_evidence_rows(
                            resp.reconciliation.offer,
                            source_text=raw_bytes.decode("utf-8", errors="ignore"),
                        )
                    _store_result(
                        resp,
                        source_label="Uploaded file",
                        is_synthetic=(APP_MODE == "offline"),
                        sample_stem=None,
                        evidence_rows=ev_rows,
                    )
                    st.rerun()
                except service.NotCached:
                    st.session_state["current_pipeline_stage"] = "error"
                    st.session_state["fallback_to_manual_notice"] = (
                        "This document is not in the bundled synthetic cache. Enter the terms manually below."
                    )
                    st.session_state["input_mode"] = "Manual"
                    st.rerun()
                except service.ExtractionFailed:
                    st.session_state["current_pipeline_stage"] = "error"
                    st.session_state["fallback_to_manual_notice"] = (
                        "Live extraction did not work. Enter the terms manually below."
                    )
                    st.session_state["input_mode"] = "Manual"
                    st.rerun()
                except service.ConsentRequired:
                    st.error("Check the consent box before running live extraction.", title="Consent required")
                except service.UnsupportedFile as exc:
                    st.session_state["current_pipeline_stage"] = "error"
                    st.error(str(exc), title="Unsupported file")
                except service.TooLarge as exc:
                    st.session_state["current_pipeline_stage"] = "error"
                    st.error(str(exc), title="File too large")

    elif active_mode == "Paste":
        st.caption(f"Paste offer text (max {MAX_TEXT_CHARS_LABEL} characters). Offline mode checks the bundled synthetic sample cache.")
        live_consent = False
        if APP_MODE == "live":
            live_consent = st.checkbox("I consent to sending this pasted text to Google Gemini for structured extraction.")
        pasted = st.text_area("Loan offer text", height=180, placeholder="Paste the text of a loan offer or synthetic sample...")
        bounces, late_months = _render_scenario_inputs("paste")
        if st.button("Analyze pasted text", type="primary", icon=":material/subject:", disabled=not pasted.strip()):
            stress = Stress(bounces=bounces, late_months=late_months) if (bounces or late_months) else None
            with st.spinner("Checking the text"):
                try:
                    resp = service.run_text(
                        pasted,
                        mode=APP_MODE,  # type: ignore[arg-type]
                        live_consent=live_consent,
                        scenario=stress,
                    )
                    ev_rows = (
                        service.get_transient_evidence_rows(resp.reconciliation.offer, source_text=pasted)
                        if resp.reconciliation.offer is not None
                        else []
                    )
                    _store_result(
                        resp,
                        source_label="Pasted text",
                        is_synthetic=(APP_MODE == "offline"),
                        sample_stem=None,
                        evidence_rows=ev_rows,
                    )
                    st.rerun()
                except service.NotCached:
                    st.session_state["current_pipeline_stage"] = "error"
                    st.session_state["fallback_to_manual_notice"] = (
                        "This text is not in the bundled sample set. Enter the terms manually."
                    )
                    st.session_state["input_mode"] = "Manual"
                    st.rerun()
                except service.ExtractionFailed:
                    st.session_state["current_pipeline_stage"] = "error"
                    st.session_state["fallback_to_manual_notice"] = (
                        "Live extraction did not work. Enter the terms manually."
                    )
                    st.session_state["input_mode"] = "Manual"
                    st.rerun()
                except service.ConsentRequired:
                    st.error("Check the consent box before running live extraction.", title="Consent required")
                except service.TooLarge as exc:
                    st.error(str(exc), title="Text too long")

    elif active_mode == "Manual":
        _render_manual_form()

    st.divider()
    current_resp = st.session_state.get("current_response")
    if current_resp is None:
        with st.card("Ready to inspect a loan offer", caption="Start with a synthetic demo or your own document"):
            st.write(
                "Pick one of the 13 bundled synthetic samples, upload a UTF-8 `.txt` or text-based `.pdf`, "
                "paste offer text, or enter terms manually. AsliRate checks internal consistency before calculating any APR estimate."
            )
            q1, q2, q3 = st.columns(3)
            if q1.button("Try Demo 02 (12% flat)", icon=":material/play_arrow:", width="stretch"):
                _run_and_store_fixture("02_nbfc_flat_insured")
                st.rerun()
            if q2.button("Try Demo 11 (Needs review)", icon=":material/warning:", width="stretch"):
                _run_and_store_fixture("11_net_disbursal_mismatch")
                st.rerun()
            if q3.button("Try Demo 09 (Bounce stress)", icon=":material/bolt:", width="stretch"):
                _run_and_store_fixture("09_bounce_late_penalty")
                st.rerun()
    else:
        _render_analysis_result(current_resp)


def _page_compare() -> None:
    st.title("Compare loans")
    st.caption(SYNTHETIC_COMPARE_LABEL)
    fixtures = _cached_fixtures()
    stems = [f["stem"] for f in fixtures]
    names = {f["stem"]: f["lender_name"] for f in fixtures}
    labels = {f["stem"]: format_sample_label(f["stem"], f["lender_name"]) for f in fixtures}

    idx_a = stems.index("12a_lender_reducing_fee") if "12a_lender_reducing_fee" in stems else 0
    idx_b = stems.index("12b_lender_flat_low_headline") if "12b_lender_flat_low_headline" in stems else 1

    c1, c2 = st.columns(2)
    stem_a = c1.selectbox("Offer A", stems, index=idx_a, format_func=lambda s: labels[s], key="cmp_offer_a")
    stem_b = c2.selectbox("Offer B", stems, index=idx_b, format_func=lambda s: labels[s], key="cmp_offer_b")

    try:
        offer_a = service.load_fixture_offer_with_overrides(stem_a)
        offer_b = service.load_fixture_offer_with_overrides(stem_b)
        cmp = service.run_compare(offer_a, offer_b)
    except service.NeedsReview as exc:
        st.warning(
            f"{exc} Resolve blocking reconciliation issues before comparing these two offers.",
            title="Comparison blocked — needs review",
        )
        return

    headline, body = comparison_banner_text(cmp, names)
    if cmp.outcome.value == "WINNER":
        st.success(body, title=headline)
    elif cmp.outcome.value == "NOT_COMPARABLE":
        st.warning(body, title=headline)
    else:
        st.info(body, title=headline)

    if cmp.reasons:
        for reason in cmp.reasons:
            st.caption(f"• {COMPARE_REASON_LABELS.get(reason, reason.value)}")

    r0, r1 = cmp.rows[0], cmp.rows[1]
    col_a, col_b = st.columns(2)
    for col, row in ((col_a, r0), (col_b, r1)):
        with col.card(names.get(row.offer_id, row.offer_id), caption=f"Synthetic sample · {row.offer_id}"):
            st.metric("AsliRate APR estimate", fmt_rate(row.asli_rate_apr_estimate_pct, decimals=4))
            st.metric("All-in cost", fmt_money(row.all_in_cost_rs))
            st.write(f"Principal: {fmt_money(row.principal_rs)}")
            st.write(f"Tenure: {row.tenure_months} months")
            st.write(f"Rate basis / type: {row.basis.value} · {row.rate_type.value}")
            st.write(f"Net received: {fmt_money(row.net_disbursal_rs)}")
            st.write(f"Extra cost vs advertised: {fmt_money(row.extra_cost_vs_advertised_rs, signed=True)}")
            st.write(f"Red-flag count: {row.red_flag_count}")

    cmp_df = pd.DataFrame(
        [
            {
                "Metric": "Principal (printed)",
                names.get(r0.offer_id, r0.offer_id): fmt_money(r0.principal_rs),
                names.get(r1.offer_id, r1.offer_id): fmt_money(r1.principal_rs),
            },
            {
                "Metric": "Tenure",
                names.get(r0.offer_id, r0.offer_id): f"{r0.tenure_months} mo",
                names.get(r1.offer_id, r1.offer_id): f"{r1.tenure_months} mo",
            },
            {
                "Metric": "Rate basis / type",
                names.get(r0.offer_id, r0.offer_id): f"{r0.basis.value} / {r0.rate_type.value}",
                names.get(r1.offer_id, r1.offer_id): f"{r1.basis.value} / {r1.rate_type.value}",
            },
            {
                "Metric": "Net received (calculated)",
                names.get(r0.offer_id, r0.offer_id): fmt_money(r0.net_disbursal_rs),
                names.get(r1.offer_id, r1.offer_id): fmt_money(r1.net_disbursal_rs),
            },
            {
                "Metric": "All-in cost (calculated)",
                names.get(r0.offer_id, r0.offer_id): fmt_money(r0.all_in_cost_rs),
                names.get(r1.offer_id, r1.offer_id): fmt_money(r1.all_in_cost_rs),
            },
            {
                "Metric": "Extra cost vs advertised",
                names.get(r0.offer_id, r0.offer_id): fmt_money(r0.extra_cost_vs_advertised_rs, signed=True),
                names.get(r1.offer_id, r1.offer_id): fmt_money(r1.extra_cost_vs_advertised_rs, signed=True),
            },
            {
                "Metric": "AsliRate APR estimate",
                names.get(r0.offer_id, r0.offer_id): fmt_rate(r0.asli_rate_apr_estimate_pct, decimals=4),
                names.get(r1.offer_id, r1.offer_id): fmt_rate(r1.asli_rate_apr_estimate_pct, decimals=4),
            },
            {
                "Metric": "Red flags",
                names.get(r0.offer_id, r0.offer_id): str(r0.red_flag_count),
                names.get(r1.offer_id, r1.offer_id): str(r1.red_flag_count),
            },
        ]
    )
    st.dataframe(cmp_df, hide_index=True, width="stretch", alt="Side-by-side comparison of both loan offers")


def _page_samples() -> None:
    st.title("Sample documents")
    st.info(SYNTHETIC_BANNER, icon=":material/science:")
    fixtures = _cached_fixtures()
    rows = []
    for f in fixtures:
        meta = service.get_fixture_meta(f["stem"])
        rows.append(
            {
                "Sample": f["stem"],
                "Label": "Synthetic sample",
                "Lender": f["lender_name"],
                "Product": f["product_type"].value,
                "Expected status": meta.get("expected_status", ""),
                "Expected verdict": meta.get("expected_verdict") or "—",
                "Notes": ", ".join(meta.get("planted_defects") or meta.get("observations") or []) or "—",
            }
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", alt="List of 13 bundled synthetic loan offers")

    selected = st.selectbox(
        "Preview synthetic document text",
        [f["stem"] for f in fixtures],
        format_func=lambda s: f"Synthetic sample — {s}",
    )
    st.code(service.get_fixture_text(selected), language="text")
    if st.button("Open this sample in Analyze Loan", type="primary", icon=":material/open_in_new:"):
        st.session_state["selected_sample_stem"] = selected
        st.session_state["input_mode"] = "Sample"
        st.session_state["nav_page"] = "Analyze Loan"
        _run_and_store_fixture(selected)
        st.rerun()


def _page_history() -> None:
    st.title("My analyses (local history)")
    days = get_retention_days()
    st.caption(retention_disclosure(days))

    rows = storage.recent(limit=50)
    if not rows:
        st.info("No unexpired local analysis records found.")
        return

    table_df = pd.DataFrame(
        [
            {
                "ID": r["id"],
                "Created (UTC)": r["created_at"][:19],
                "Offer": r["offer_id"],
                "Label": "Synthetic" if r["is_synthetic"] else "User",
                "Source": r["source_kind"],
                "Status": r["status"],
                "Verdict": r["verdict"] or "—",
                "APR estimate": f"{r['asli_rate_apr_estimate_pct']}%" if r["asli_rate_apr_estimate_pct"] else "—",
            }
            for r in rows
        ]
    )
    st.dataframe(table_df, hide_index=True, width="stretch", alt="Unexpired local analysis history rows")

    sel_id = st.selectbox("Select record ID to export or delete", [r["id"] for r in rows])
    full_row = storage.get_unexpired_row(int(sel_id))
    hc1, hc2 = st.columns(2)
    if full_row is not None:
        payload = json.dumps(json_safe_export_payload(full_row), indent=2)
        hc1.download_button(
            "Export selected as JSON",
            data=payload,
            file_name=f"aslirate_{full_row['offer_id']}_{sel_id}.json",
            mime="application/json",
            width="stretch",
        )
    if hc2.button("Delete selected record", icon=":material/delete:", width="stretch"):
        storage.delete_row(int(sel_id))
        st.success(f"Deleted record {sel_id}.")
        st.rerun()

    st.divider()
    confirm_all = st.checkbox("Confirm permanent deletion of all local history records", key="chk_del_all")
    if st.button("Delete all history", icon=":material/delete_forever:", disabled=not confirm_all):
        removed = storage.delete_all()
        st.success(f"Deleted {removed} local history record(s) and vacuumed database.")
        st.rerun()


def _page_how_it_works() -> None:
    st.title("How it works")
    st.write(
        "AsliRate separates document understanding from numerical calculation. "
        "Source text or optional extraction produces structured terms with verbatim quotes; "
        "**financial calculations by deterministic engine** compute every rupee figure, schedule, cost identity, and APR estimate in exact Decimal arithmetic."
    )
    c1, c2, c3, c4 = st.columns(4)
    with c1.card("1. Input"):
        st.write("Choose a synthetic sample, upload `.txt`/text `.pdf`, paste text, or enter terms manually.")
    with c2.card("2. Evidence check"):
        st.write("Checks verbatim quotes, page references, numeric matches, and immutable printed totals (R0–R9).")
    with c3.card("3. Deterministic math"):
        st.write("50-digit Decimal schedules and bisection IRR solver with zero floating-point arithmetic.")
    with c4.card("4. Clear summary"):
        st.write("Shows money in/out, nominal APR estimate, cost breakdown, flags, and lender questions.")

    st.subheader("Nominal vs effective annual rate")
    st.write(
        "AsliRate's primary estimate (`asli_rate_nominal_monthly_irr_x12_v2`) multiplies the monthly IRR by 12. "
        "The effective annual diagnostic computes `(1 + monthly IRR)^12 − 1`. "
        "On the published RBI illustration benchmark, nominal `12 × monthly IRR` is `17.0705%` while compound effective annual is `18.4715%`. "
        "Always check which convention a lender's Key Facts Statement uses before comparing numbers."
    )

    st.subheader("Supported model boundaries")
    st.markdown(
        "- **Supported:** single-disbursement monthly term loans (reducing, flat-to-reducing, bullet), upfront/financed charges, optional pay/capitalised moratoriums, first-period gap of 25–40 days.\n"
        "- **Routed to `needs_review` (never approximated):** promotional/zero-rate cliffs, recurring fees, staged disbursements, non-monthly repayments, cash credit/overdraft, waived moratoriums, unstated charge amounts/timing, out-of-range APR, or mismatched printed totals."
    )


def _page_references() -> None:
    st.title("Regulatory & method references")
    st.caption("Educational reference summary only — not legal advice or a compliance certification.")

    st.subheader("Scoped KFS applicability matrix (§6.2.1)")
    st.dataframe(
        pd.DataFrame(KFS_APPLICABILITY_MATRIX),
        hide_index=True,
        width="stretch",
        alt="Scoped entity and product KFS applicability matrix",
    )

    st.subheader("Open audit items")
    st.dataframe(
        pd.DataFrame(OPEN_AUDIT_ITEMS),
        hide_index=True,
        width="stretch",
        alt="Open regulatory and methodological audit items",
    )

    st.subheader("Benchmark scope")
    st.info(
        "RBI illustration benchmark reproduced (17.0705% nominal estimate, ₹3,273.58 interest, ₹3,673.58 all-in cost, ₹240 RE / ₹160 third-party fee split). "
        "This reproduces the published HTML numerical example only and does not claim full standalone Annex B PDF procedural equivalence or regulatory compliance.",
        title="Narrow benchmark scope",
    )

    st.subheader("Privacy & retention")
    st.write(retention_disclosure(get_retention_days()))


def main() -> None:
    st.set_page_config(
        page_title="AsliRate — Understand • Compare • Decide",
        page_icon=str(LOGO_MARK_PATH),
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _init_state()

    with st.sidebar:
        _render_brand_logo(in_sidebar=True)
        if APP_MODE == "offline":
            st.info("Offline mode: bundled synthetic samples only.", icon=":material/cloud_off:")
        else:
            st.warning(
                "Live mode: pasted text is sent to Gemini after you consent.",
                icon=":material/cloud:",
            )

        selected_nav = st.radio(
            "Navigation",
            NAV_PAGES,
            index=NAV_PAGES.index(st.session_state["nav_page"]),
            key="sidebar_nav_radio",
        )
        if selected_nav != st.session_state["nav_page"]:
            st.session_state["nav_page"] = selected_nav

        st.divider()
        st.caption(
            "Appearance: Light mode is default. Switch Light / Dark in ⋮ → Settings → Choose app theme."
        )
        st.caption(
            f"Engine: `{ENGINE_VERSION}` · Key present: `{'yes' if is_gemini_key_present() else 'no'}`"
        )

    page = st.session_state["nav_page"]
    if page == "Analyze Loan":
        _page_analyze()
    elif page == "Compare Loans":
        _page_compare()
    elif page == "Sample Documents":
        _page_samples()
    elif page == "My Analyses":
        _page_history()
    elif page == "How It Works":
        _page_how_it_works()
    elif page == "Regulatory & Method References":
        _page_references()

    _render_footer()


if __name__ == "__main__":
    main()
