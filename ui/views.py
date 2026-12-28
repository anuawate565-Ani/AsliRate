"""Page rendering functions for all AsliRate screens (F01–F20)."""

from __future__ import annotations

import json
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import streamlit as st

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
    LenderCategory,
    LoanPurpose,
    ProductType,
    RateType,
    RenewalStatus,
    RepaymentFrequency,
    TaxStatus,
    Verdict,
)
from asli_rate.domain.schemas import (
    AnalyzeResponse,
    Comparison,
    Offer,
    Stress,
)
from asli_rate.engine.money import fmt_inr, fmt_pct
from asli_rate.narrate.templates import (
    render_flag_explanation,
    retention_disclosure,
    select_questions,
)
from asli_rate.services import ai_assistant, explain, exports, service, storage
from ui.charts import build_cost_breakdown_figure, build_cost_curve_figure
from ui.helpers import (
    CARD_EMI_LABEL,
    CHECKLIST_DISCLAIMER,
    COMPARE_REASON_LABELS,
    DEMO_EMAIL,
    DEMO_PASSWORD,
    ISSUE_GUIDANCE,
    KFS_APPLICABILITY_MATRIX,
    MAX_PDF_PAGES_LABEL,
    MAX_TEXT_CHARS_LABEL,
    MAX_UPLOAD_MB_LABEL,
    OPEN_AUDIT_ITEMS,
    P1_DEFERRED_TEXT,
    SAMPLE_DESCRIPTIONS,
    SEVERITY_META,
    SYNTHETIC_BANNER,
    SYNTHETIC_COMPARE_LABEL,
    VERDICT_META,
    VERDICT_NOTE,
    build_kfs_checklist,
    comparison_banner_text,
    cost_breakdown_components,
    describe_prepay_regime,
    esc,
    fmt_money,
    fmt_pp,
    fmt_rate,
    format_sample_label,
    json_safe_export_payload,
    regular_emi_display,
    validate_manual_fields,
)
from ui.theme import (
    render_html_table,
    render_kpi_grid_html,
    render_page_header_html,
)


def _db_path() -> str | None:
    return st.session_state.get("db_path_override")


def _session_id() -> str:
    sid = st.session_state.get("demo_session_id")
    if not sid:
        sid = f"sess_{uuid.uuid4().hex[:16]}"
        st.session_state["demo_session_id"] = sid
    return sid


def _theme() -> str:
    return st.session_state.get("theme", "light")


def _mark_stale(reason: str = "Input changed since last calculation.") -> None:
    if st.session_state.get("active_response") is not None:
        st.session_state["analysis_stale"] = True
        st.session_state["stale_reason"] = reason
        # Clear AI outputs bound to old revision
        st.session_state["plain_ai_result"] = None
        st.session_state["chat_history"] = []


def _reset_offer_context() -> None:
    st.session_state["active_response"] = None
    st.session_state["active_offer_name"] = ""
    st.session_state["active_source_text"] = None
    st.session_state["active_evidence_rows"] = []
    st.session_state["active_is_synthetic"] = True
    st.session_state["active_is_saved"] = False
    st.session_state["active_fixture_stem"] = None
    st.session_state["analysis_stale"] = False
    st.session_state["stale_reason"] = ""
    st.session_state["plain_ai_result"] = None
    st.session_state["chat_history"] = []
    st.session_state["pending_extraction_response"] = None
    st.session_state["pending_extraction_text"] = None
    st.session_state["pending_extraction_name"] = ""
    st.session_state["pending_extraction_confirmed"] = False
    st.session_state["review_corrections"] = {}


def _swap_compare_offers() -> None:
    a = st.session_state.get("cmp_offer_a", "12a_lender_reducing_fee")
    b = st.session_state.get("cmp_offer_b", "12b_lender_flat_low_headline")
    st.session_state["cmp_offer_a"] = b
    st.session_state["cmp_offer_b"] = a


def _run_fixture_into_state(stem: str, *, scenario: Stress | None = None) -> None:
    if st.session_state.get("processing_submit"):
        return
    st.session_state["processing_submit"] = True
    try:
        resp = service.run_fixture(
            stem,
            scenario=scenario,
            db_path=_db_path(),
            session_id=_session_id(),
            display_name=SAMPLE_DESCRIPTIONS.get(stem, {}).get("title", stem),
        )
        src_text = service.get_fixture_text(stem)
        ev_rows: list[dict[str, Any]] = []
        if resp.reconciliation.offer is not None:
            ev_rows = service.get_transient_evidence_rows(
                resp.reconciliation.offer,
                source_text=src_text,
                manual_mode=False,
            )
        st.session_state["active_response"] = resp
        st.session_state["active_offer_name"] = SAMPLE_DESCRIPTIONS.get(stem, {}).get("title", stem)
        st.session_state["active_source_text"] = src_text
        st.session_state["active_evidence_rows"] = ev_rows
        st.session_state["active_is_synthetic"] = True
        st.session_state["active_is_saved"] = False
        st.session_state["active_fixture_stem"] = stem
        st.session_state["analysis_stale"] = False
        st.session_state["stale_reason"] = ""
        st.session_state["plain_ai_result"] = None
        st.session_state["chat_history"] = []
        st.session_state["pending_extraction_response"] = None
        st.session_state["review_corrections"] = {}
        st.session_state["pending_sample_select"] = stem
        st.session_state["last_error"] = None
    except Exception as exc:
        st.session_state["last_error"] = f"Could not analyze sample '{stem}': {exc}"
    finally:
        st.session_state["processing_submit"] = False


def navigate(page_key: str) -> None:
    st.session_state["nav_page"] = page_key
    try:
        st.query_params["page"] = page_key
    except Exception:
        pass
    st.rerun()


# --- Screen 1: Demo Login (F06) -----------------------------------------------


def render_login_screen() -> None:
    st.markdown(
        render_page_header_html(
            "Sign in to AsliRate demo",
            "Demo only · Use the sample credentials below",
        ),
        unsafe_allow_html=True,
    )
    st.info(
        "This workspace uses a **simulated local demo login** with synthetic loan data. "
        "It does not register accounts, store real passwords, or protect sensitive personal documents.",
        icon=":material/verified_user:",
        title="Demo only · Simulated access",
    )

    # On mobile, Streamlit columns stack left-to-right; render credential card cleanly side by side on desktop
    col_form, col_demo = st.columns([1.15, 0.85], gap="large")

    with col_demo:
        with st.container(border=True, key="login_demo_access_card"):
            st.subheader("Demo access", icon=":material/key:")
            st.caption("Public presentation credentials — safe to share for this synthetic demo.")
            st.markdown("**Email**")
            st.code(DEMO_EMAIL, language=None)
            st.markdown("**Password**")
            st.code(DEMO_PASSWORD, language=None)
            if st.button(
                "Use demo credentials",
                key="btn_autofill_demo",
                icon=":material/auto_fix_high:",
                width="stretch",
                help="Populates both fields without submitting automatically.",
            ):
                st.session_state["login_email_val"] = DEMO_EMAIL
                st.session_state["login_pass_val"] = DEMO_PASSWORD
                st.session_state["login_error"] = None
                st.toast("Demo credentials filled. Click Sign in to continue.")
                st.rerun()

    with col_form:
        with st.container(border=True, key="login_form_card"):
            st.subheader("Demo entry", icon=":material/login:")
            with st.form("demo_login_form", clear_on_submit=False):
                email = st.text_input(
                    "Email",
                    key="login_email_val",
                    placeholder="demo@aslirate.test",
                    autocomplete="username",
                )
                password = st.text_input(
                    "Password",
                    key="login_pass_val",
                    type="password",
                    placeholder="Enter demo password",
                    autocomplete="current-password",
                    help="Use the eye icon inside the field to show or hide the password.",
                )
                submitted = st.form_submit_button(
                    "Sign in",
                    type="primary",
                    width="stretch",
                    icon=":material/arrow_forward:",
                )

            if submitted:
                if email.strip() == DEMO_EMAIL and password == DEMO_PASSWORD:
                    st.session_state["authenticated"] = True
                    st.session_state["demo_user_email"] = DEMO_EMAIL
                    st.session_state["demo_session_id"] = f"sess_{uuid.uuid4().hex[:16]}"
                    st.session_state["login_error"] = None
                    st.session_state["clear_login_secrets"] = True
                    st.session_state["nav_page"] = "analyze"
                    try:
                        st.query_params["page"] = "analyze"
                    except Exception:
                        pass
                    st.rerun()
                else:
                    st.session_state["login_error"] = (
                        "Those credentials don't match the demo account. "
                        "Use demo@aslirate.test and AsliRateDemo@2026 (or click 'Use demo credentials')."
                    )

            err = st.session_state.get("login_error")
            if err:
                st.error(err, icon=":material/error:", title="Sign-in failed")


# --- Contextual AI Side Panel Dialog (F13, F20) -------------------------------


@st.dialog("Ask about this offer", width="large", position="right")
def _open_ask_offer_dialog() -> None:
    resp: AnalyzeResponse | None = st.session_state.get("active_response")
    if resp is None:
        st.info("Analyze or reopen a loan offer first to ask grounded questions about it.")
        return
    if st.session_state.get("analysis_stale"):
        st.warning(
            "Inputs were edited since the last calculation. Recalculate before asking about updated figures.",
            icon=":material/warning:",
        )
        return

    offer_name = st.session_state.get("active_offer_name", "Active offer")
    is_synth = bool(st.session_state.get("active_is_synthetic", True))
    src_text = st.session_state.get("active_source_text")
    ev_rows = st.session_state.get("active_evidence_rows", [])
    ai_mode = ai_assistant.available_ai_mode(user_consent=bool(st.session_state.get("live_ai_consent", False)))

    st.caption(
        f"**Offer:** {offer_name}  ·  **Mode:** "
        f"{'Live AI (Gemini, consented)' if ai_mode == 'live_gemini' else ('Synthetic offline demo' if is_synth else 'Deterministic offline lookup')}"
    )
    if src_text is None:
        st.info(
            "Original source document text is not retained for this saved or manual result. "
            "Answers are scoped to retained verified results only.",
            icon=":material/info:",
        )

    # Quick suggested starter questions
    st.markdown("**Suggested questions**")
    starters = ai_assistant.suggested_questions(resp)
    s_cols = st.columns(2)
    for idx, sq in enumerate(starters[:4]):
        if s_cols[idx % 2].button(sq, key=f"dlg_starter_{idx}", width="stretch"):
            ans = ai_assistant.answer_offer_question(
                sq,
                resp,
                source_text=src_text,
                evidence_rows=ev_rows,
                is_synthetic=is_synth,
                user_consent=bool(st.session_state.get("live_ai_consent", False)),
            )
            hist = list(st.session_state.get("chat_history", []))
            hist.append(ans)
            st.session_state["chat_history"] = hist

    # Conversation history
    chat_history: list[ai_assistant.GroundedAnswer] = st.session_state.get("chat_history", [])
    for idx, turn in enumerate(chat_history):
        with st.chat_message("user"):
            st.write(turn.question)
        with st.chat_message("assistant"):
            st.write(turn.answer)
            st.caption(f"Source: {turn.source_label}")
            if turn.warning:
                st.warning(turn.warning, icon=":material/warning:")
            if turn.citations:
                with st.expander(f"Evidence citation ({len(turn.citations)})", icon=":material/format_quote:"):
                    for c in turn.citations:
                        st.markdown(f"- **{c['field']}** ({c['location']}): “{c['excerpt']}”")
            if turn.suggested_lender_question:
                st.caption(f"Ask lender: {turn.suggested_lender_question}")

    with st.form("ask_offer_form", clear_on_submit=True):
        q_in = st.text_input(
            "Ask a question about this offer",
            placeholder="e.g., What is the processing fee and GST?",
            key="ask_offer_input",
        )
        b1, b2, b3 = st.columns([1.4, 1, 1])
        send = b1.form_submit_button("Ask", type="primary", width="stretch", icon=":material/send:")
        retry_btn = b2.form_submit_button("Retry last", width="stretch", icon=":material/refresh:")
        clear_btn = b3.form_submit_button("Clear chat", width="stretch", icon=":material/delete_sweep:")

    if clear_btn:
        st.session_state["chat_history"] = []
        st.rerun(scope="fragment")
    if retry_btn and chat_history:
        last_q = chat_history[-1].question
        ans = ai_assistant.answer_offer_question(
            last_q,
            resp,
            source_text=src_text,
            evidence_rows=ev_rows,
            is_synthetic=is_synth,
            user_consent=bool(st.session_state.get("live_ai_consent", False)),
        )
        st.session_state["chat_history"] = [*chat_history[:-1], ans]
        st.rerun(scope="fragment")
    if send and q_in.strip():
        ans = ai_assistant.answer_offer_question(
            q_in.strip(),
            resp,
            source_text=src_text,
            evidence_rows=ev_rows,
            is_synthetic=is_synth,
            user_consent=bool(st.session_state.get("live_ai_consent", False)),
        )
        st.session_state["chat_history"] = [*chat_history, ans]
        st.rerun(scope="fragment")


# --- Helper: Render verdict hero + 4 real KPI cards --------------------------


def _render_results_hero(resp: AnalyzeResponse, offer_name: str, is_synth: bool, is_saved: bool) -> None:
    if resp.status != "ok" or resp.analysis is None:
        reason = resp.reason_code.value if resp.reason_code else "NEEDS_REVIEW"
        guidance = ISSUE_GUIDANCE.get(reason, "Review the flagged terms below before calculating.")
        st.markdown(
            f'<div class="ar-verdict-card tone-amber">'
            f'<span class="ar-pill ar-pill-review">⚠ Needs review · {esc(reason)}</span> '
            f'<span class="ar-pill ar-pill-offline">No APR estimate produced</span>'
            f'<div class="ar-verdict-title">{esc(offer_name)} — Cannot calculate yet</div>'
            f'<p class="ar-verdict-body">{esc(guidance)}</p></div>',
            unsafe_allow_html=True,
        )
        return

    a = resp.analysis
    vmeta = VERDICT_META[a.verdict]
    offer = resp.reconciliation.offer
    basis = offer.rate.basis.value if offer else "unknown"
    gap_pp = a.asli_rate_apr_estimate_pct - a.advertised_rate_pct
    emi_val, emi_sub = regular_emi_display(a)
    saved_pill = '<span class="ar-pill">Saved result</span>' if is_saved else ""
    synth_pill = '<span class="ar-pill">Synthetic sample</span>' if is_synth else ""

    # Visual proportional rate bar (capped safely)
    max_bar = max(float(a.asli_rate_apr_estimate_pct), float(a.advertised_rate_pct), 1.0)
    stated_w = min(100.0, max(0.0, float(a.advertised_rate_pct) / max_bar * 100.0))
    gap_w = min(100.0 - stated_w, max(0.0, float(max(Decimal("0"), gap_pp)) / max_bar * 100.0))

    st.markdown(
        f'<div class="ar-verdict-card tone-{esc(vmeta["tone"])}">'
        f'<span class="ar-pill ar-pill-{"ok" if vmeta["tone"] == "green" else ("review" if vmeta["tone"] == "amber" else "err")}">'
        f'{esc(vmeta["icon"])} VERDICT: {esc(vmeta["short"])} ({esc(a.verdict.value)})</span> '
        f'<span class="ar-pill ar-pill-apr">APR estimate: {esc(fmt_pct(a.asli_rate_apr_estimate_pct))} vs stated {esc(fmt_pct(a.advertised_rate_pct))} ({esc(basis)})</span> '
        f"{saved_pill} {synth_pill}"
        f'<div class="ar-verdict-title">Stated {esc(fmt_pct(a.advertised_rate_pct))} ({esc(basis)}) translates to '
        f'{esc(fmt_pct(a.asli_rate_apr_estimate_pct))} AsliRate APR estimate</div>'
        f'<p class="ar-verdict-body">{esc(vmeta["reason"])} Nominal 12 × monthly IRR estimate '
        f'({esc(APR_CONVENTION)}). Separate effective annual rate (1 + r)^12 - 1: '
        f'<strong>{esc(fmt_pct(a.effective_annual_pct))}</strong>.</p>'
        f'<div class="ar-rate-bar-wrap">'
        f'<div class="ar-rate-bar" aria-label="Stated rate compared with APR estimate">'
        f'<div class="ar-rate-bar-stated" style="width:{stated_w:.1f}%"></div>'
        f'<div class="ar-rate-bar-gap" style="width:{gap_w:.1f}%"></div>'
        f"</div>"
        f'<span class="ar-pill ar-pill-apr">Gap: {esc(fmt_pp(gap_pp, decimals=2, signed=True))}</span>'
        f"</div></div>",
        unsafe_allow_html=True,
    )

    kpis = [
        {
            "label": "Loan principal",
            "value": fmt_inr(a.principal_rs, show_paise=False),
            "sub": f"Net disbursed: {fmt_inr(a.net_disbursal_rs, show_paise=False)}",
        },
        {
            "label": "Total repayment",
            "value": fmt_inr(a.total_repayable_rs, show_paise=False),
            "sub": f"Interest: {fmt_inr(a.interest_rs, show_paise=False)} · All-in: {fmt_inr(a.all_in_cost_rs, show_paise=False)}",
        },
        {
            "label": "Monthly EMI",
            "value": emi_val,
            "sub": emi_sub,
        },
        {
            "label": "AsliRate APR estimate",
            "value": fmt_pct(a.asli_rate_apr_estimate_pct),
            "sub": f"12 × monthly IRR · Eff. annual: {fmt_pct(a.effective_annual_pct)}",
            "accent": "apr",
        },
    ]
    st.markdown(render_kpi_grid_html(kpis), unsafe_allow_html=True)


# --- Helper: Full results detail tabs ----------------------------------------


def _render_results_details(resp: AnalyzeResponse, offer_name: str, is_synth: bool) -> None:
    offer = resp.reconciliation.offer
    src_text = st.session_state.get("active_source_text")
    ev_rows = st.session_state.get("active_evidence_rows", [])
    is_stale = bool(st.session_state.get("analysis_stale"))

    # Top action strip (Ask about this offer + Compare shortcut)
    ac1, ac2, ac3 = st.columns([1.3, 1, 1])
    with ac1:
        if st.button(
            "Ask about this offer",
            key="btn_open_ask_dialog",
            type="primary",
            icon=":material/chat:",
            width="stretch",
            disabled=is_stale,
        ):
            _open_ask_offer_dialog()
    with ac2:
        if st.button(
            "Compare with another offer",
            key="btn_res_compare",
            icon=":material/compare_arrows:",
            width="stretch",
        ):
            stem = st.session_state.get("active_fixture_stem")
            if stem:
                st.session_state["cmp_offer_a"] = stem
            navigate("compare")
    with ac3:
        if st.button(
            "View saved history",
            key="btn_res_history",
            icon=":material/history:",
            width="stretch",
        ):
            navigate("history")

    tabs = st.tabs([
        ":material/menu_book: Breakdown & explain",
        ":material/bar_chart: Charts & cost curve",
        ":material/table_rows: Schedule",
        ":material/flag: Flags, clauses & questions",
        ":material/fact_check: Evidence & missing",
        ":material/download: Export",
    ])

    # Tab 1: F04 deterministic offline explanation + F14 optional plain-language AI
    with tabs[0]:
        det = explain.explain_response(resp)
        st.markdown(f"#### {det.headline}")
        st.caption(det.source_label)
        for p in det.narrative_paragraphs:
            st.write(p)
        st.info(det.apr_convention_note, icon=":material/calculate:", title="Rate convention note")
        if det.components:
            st.markdown("**Cost attribution (no double counting)**")
            comp_rows = [[c.label, c.amount_rs, c.share_note, c.source_section] for c in det.components]
            st.markdown(
                render_html_table(["Component", "Amount", "Basis", "Linked section"], comp_rows),
                unsafe_allow_html=True,
            )

        st.divider(gap="small")
        ai_col1, ai_col2 = st.columns([1.2, 2.8], vertical_alignment="center")
        with ai_col1:
            explain_btn = st.button(
                "Explain in simple words",
                key="btn_plain_ai",
                icon=":material/auto_awesome:",
                width="stretch",
                disabled=is_stale,
            )
        with ai_col2:
            st.caption("Optional summary grounded strictly in engine numbers. Falls back automatically if offline or mismatched.")

        if explain_btn:
            nar = ai_assistant.generate_plain_explanation(
                resp,
                user_consent=bool(st.session_state.get("live_ai_consent", False)),
                is_synthetic=is_synth,
            )
            st.session_state["plain_ai_result"] = nar

        nar_res: ai_assistant.NarrativeResult | None = st.session_state.get("plain_ai_result")
        if nar_res is not None:
            with st.container(border=True):
                st.caption(f"Source: **{nar_res.source_label}** · {nar_res.verification_note}")
                st.write(nar_res.text)

    # Tab 2: Charts & cost curve
    with tabs[1]:
        if resp.analysis is None or offer is None:
            st.info("Charts are available once a valid APR estimate is calculated.")
        else:
            st.markdown("**All-in borrowing cost breakdown**")
            st.plotly_chart(
                build_cost_breakdown_figure(offer, resp.analysis, theme=_theme()),
                width="stretch",
                alt="Horizontal stacked bar breaking all-in borrowing cost into interest, upfront fees, financed charges, and disclosed GST.",
            )
            parts = cost_breakdown_components(offer, resp.analysis)
            st.caption(
                f"Text summary: Interest {fmt_inr(parts['interest_rs'])}, "
                f"Upfront ex-tax {fmt_inr(parts['upfront_ex_tax_rs'])}, "
                f"Financed ex-tax {fmt_inr(parts['financed_ex_tax_rs'])}, "
                f"Disclosed GST {fmt_inr(parts['gst_rs'])}. "
                f"Total all-in cost: {fmt_inr(parts['all_in_cost_rs'])}."
            )
            st.markdown("**Cumulative cash-flow curve**")
            st.plotly_chart(
                build_cost_curve_figure(resp.analysis, theme=_theme()),
                width="stretch",
                alt="Cumulative cash flow line chart comparing advertised reducing schedule, structure path, and all-in credit path over the loan tenure.",
            )
            if resp.analysis.cost_curve:
                last_pt = resp.analysis.cost_curve[-1]
                st.caption(
                    f"Month {last_pt.month} cumulative totals: Advertised {fmt_inr(last_pt.cum_advertised_rs, signed=True)}, "
                    f"Structure {fmt_inr(last_pt.cum_structure_rs, signed=True)}, "
                    f"Credit path {fmt_inr(last_pt.cum_credit_rs, signed=True)}."
                )

    # Tab 3: Schedule
    with tabs[2]:
        if resp.analysis is None or not resp.analysis.schedule:
            st.info("No repayment schedule generated for this result.")
        else:
            sched_rows = [
                [
                    str(r.month),
                    r.due_date.isoformat() if r.due_date else "—",
                    fmt_inr(r.opening_rs),
                    fmt_inr(r.interest_rs),
                    fmt_inr(r.principal_rs),
                    fmt_inr(r.pay_rs),
                    fmt_inr(r.event_rs),
                    fmt_inr(r.closing_rs),
                ]
                for r in resp.analysis.schedule
            ]
            st.markdown(
                render_html_table(
                    ["Month", "Due date", "Opening", "Interest", "Principal", "Payment", "Event", "Closing"],
                    sched_rows,
                ),
                unsafe_allow_html=True,
            )

    # Tab 4: Flags, clause review flags (F17), questions, KFS checklist & prepayment
    with tabs[3]:
        if resp.analysis is not None:
            if resp.analysis.apr_estimate_note == "card_emi_kfs_applicability_not_established":
                st.warning(CARD_EMI_LABEL, icon=":material/warning:")
            st.markdown("**Deterministic rule flags (engine output)**")
            if not resp.analysis.flags:
                st.success("No risk or cost flags triggered on disclosed terms.", icon=":material/check_circle:")
            for f in resp.analysis.flags:
                smeta = SEVERITY_META[f.severity]
                impact_bits: list[str] = []
                if f.rupee_impact_rs is not None:
                    impact_bits.append(f"Rupee impact: {fmt_money(f.rupee_impact_rs, signed=True)}")
                if f.apr_impact_pp is not None:
                    impact_bits.append(f"APR impact: {fmt_pp(f.apr_impact_pp, decimals=2, signed=True)}")
                with st.container(border=True):
                    st.markdown(f"**{smeta['icon']} {smeta['label']} · `{f.code.value}`**")
                    st.write(render_flag_explanation(f))
                    if impact_bits:
                        st.caption(" · ".join(impact_bits))

            st.markdown("**Clause review flags (evidence-backed — distinct from engine flags)**")
            c_flags = ai_assistant.build_clause_review_flags(
                resp, source_text=src_text, is_synthetic_demo=is_synth
            )
            if not c_flags:
                st.caption("No special clause observations for this offer.")
            else:
                for cf in c_flags:
                    with st.container(border=True):
                        st.markdown(f"**{cf.topic}** · `{cf.disclosure_state.replace('_', ' ')}` · _{cf.origin}_")
                        st.write(cf.reason)
                        st.caption(f"Evidence ({cf.location}): “{cf.source_snippet}”")
                        st.caption(f"Question for lender: {cf.lender_question}")

            st.markdown("**Questions to ask the lender**")
            for idx, q in enumerate(select_questions(resp.analysis.flags), start=1):
                st.markdown(f"{idx}. {q}")

            if offer is not None:
                with st.expander("Prepayment regime & KFS educational checklist", icon=":material/checklist:"):
                    reg = describe_prepay_regime(offer, resp.analysis)
                    st.markdown(f"**{reg['title']}** (`{reg['regime_code']}`)")
                    st.write(reg["summary"])
                    st.caption(f"Effective date basis: {reg['effective_date']} · {reg['fee_note']} · {P1_DEFERRED_TEXT}")
                    chk_rows = [
                        [item["item"], item["applicability"], item["reference"], item["note"]]
                        for item in build_kfs_checklist(offer)
                    ]
                    st.markdown(
                        render_html_table(["Checklist item", "Scope", "Reference", "Note"], chk_rows),
                        unsafe_allow_html=True,
                    )
                    st.caption(CHECKLIST_DISCLAIMER)
        else:
            st.markdown("**Blocking & warning issues**")
            for iss in resp.reconciliation.issues:
                st.warning(f"`{iss.code.value}` ({iss.path or 'offer'}): {iss.message}", icon=":material/warning:")

    # Tab 5: Evidence viewer (F18) & Missing-details finder (F15)
    with tabs[4]:
        st.markdown("**Missing-details finder (explicit zeros preserved separately)**")
        missing_items = ai_assistant.find_missing_details(resp, ev_rows)
        if not missing_items:
            st.success("No missing, ambiguous, or conflicting items detected.", icon=":material/check_circle:")
        else:
            m_rows = [
                [
                    m.field_name,
                    m.category.replace("_", " ").title(),
                    "Yes — blocks calculation" if m.blocks_calculation else "No",
                    m.why_it_matters,
                    m.where_to_supply,
                ]
                for m in missing_items
            ]
            st.markdown(
                render_html_table(["Field", "Category", "Blocks?", "Why it matters", "Where to supply"], m_rows),
                unsafe_allow_html=True,
            )

        st.markdown("**Confidence & evidence viewer**")
        efields = ai_assistant.build_evidence_fields(
            offer,
            ev_rows,
            source_text=src_text,
            document_ref=offer_name,
            corrections=st.session_state.get("review_corrections", {}),
        )
        if not efields:
            st.info("No field-level evidence records attached to this result.")
        else:
            e_rows = [
                [
                    ef.field_name,
                    ef.normalized_value,
                    ef.status,
                    ef.location,
                    ef.supporting_snippet,
                    ef.confidence_basis,
                ]
                for ef in efields[:40]
            ]
            st.markdown(
                render_html_table(
                    ["Field", "Value", "Label", "Location", "Excerpt", "Basis"],
                    e_rows,
                ),
                unsafe_allow_html=True,
            )

    # Tab 6: Exports (F03)
    with tabs[5]:
        if is_stale:
            st.warning(
                "Downloads are paused because inputs were edited after this calculation. "
                "Recalculate to export current figures.",
                icon=":material/warning:",
            )
        else:
            st.markdown("Download this verified result. Credentials, raw uploads, and unrelated history rows are never included.")
            safe_slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in offer_name.lower())[:40] or "aslirate_offer"
            pdf_bytes = exports.export_pdf_bytes(resp, offer_name=offer_name, is_synthetic=is_synth)
            csv_bytes = exports.export_csv_bytes(resp, offer_name=offer_name, is_synthetic=is_synth)
            json_bytes = exports.export_json_bytes(resp, offer_name=offer_name, is_synthetic=is_synth)

            ec1, ec2, ec3 = st.columns(3)
            with ec1:
                st.download_button(
                    "Download PDF report",
                    data=pdf_bytes,
                    file_name=f"{safe_slug}.pdf",
                    mime="application/pdf",
                    width="stretch",
                    type="primary",
                    icon=":material/picture_as_pdf:",
                    key="dl_res_pdf",
                )
            with ec2:
                st.download_button(
                    "Download CSV (formula-safe)",
                    data=csv_bytes,
                    file_name=f"{safe_slug}.csv",
                    mime="text/csv",
                    width="stretch",
                    icon=":material/table_chart:",
                    key="dl_res_csv",
                )
            with ec3:
                st.download_button(
                    "Download JSON",
                    data=json_bytes,
                    file_name=f"{safe_slug}.json",
                    mime="application/json",
                    width="stretch",
                    icon=":material/data_object:",
                    key="dl_res_json",
                )
            st.caption(
                f"Engine v{ENGINE_VERSION} · APR method `{APR_CONVENTION}` · "
                f"{'Synthetic sample marker included.' if is_synth else 'User-supplied terms.'} "
                "PDF embeds a Unicode TrueType font for ₹ when available on this host."
            )


# --- Helper: Extraction Review & Correction Gate (F12) -----------------------


def _render_extraction_review_gate() -> None:
    pending: AnalyzeResponse | None = st.session_state.get("pending_extraction_response")
    if pending is None:
        return
    p_name = st.session_state.get("pending_extraction_name", "Uploaded document")
    p_text = st.session_state.get("pending_extraction_text") or ""
    offer = pending.reconciliation.offer
    st.markdown("---")
    with st.container(border=True, key="extraction_review_gate"):
        st.subheader("Extraction review & confirmation required", icon=":material/rate_review:")
        st.caption(
            f"Document: **{p_name}** — unconfirmed extractions cannot trigger final calculation. "
            "Review proposed values, source excerpts, and confirm before proceeding."
        )
        ev_rows: list[dict[str, Any]] = []
        if offer is not None:
            ev_rows = service.get_transient_evidence_rows(offer, source_text=p_text, manual_mode=False)
            efields = ai_assistant.build_evidence_fields(
                offer, ev_rows, source_text=p_text, document_ref=p_name,
                corrections=st.session_state.get("review_corrections", {}),
            )
            r_rows = [
                [ef.field_name, ef.raw_value, ef.status, ef.location, ef.supporting_snippet]
                for ef in efields[:18]
            ]
            st.markdown(
                render_html_table(["Field", "Proposed value", "Status", "Location", "Supporting excerpt"], r_rows),
                unsafe_allow_html=True,
            )

            # Optional inline field note / correction preview
            corr_field = st.selectbox(
                "Optional: annotate or adjust a field label for review",
                options=["(none)"] + [ef.field_name for ef in efields[:18]],
                key="rev_corr_field",
            )
            if corr_field != "(none)":
                new_val = st.text_input("Proposed correction value", key="rev_corr_val")
                if st.button("Save review annotation", key="btn_save_rev_corr"):
                    corrs = dict(st.session_state.get("review_corrections", {}))
                    corrs[corr_field] = new_val
                    st.session_state["review_corrections"] = corrs
                    st.toast(f"Annotated {corr_field}. Source excerpt preserved.")

        if pending.reconciliation.issues:
            for iss in pending.reconciliation.issues:
                st.warning(f"`{iss.code.value}` ({iss.path or 'offer'}): {iss.message}", icon=":material/warning:")

        confirmed = st.checkbox(
            "I have reviewed the extracted values and supporting excerpts above",
            key="pending_extraction_confirmed",
        )
        c1, c2 = st.columns([1.4, 1])
        with c1:
            if st.button(
                "Confirm & view calculated result",
                type="primary",
                disabled=not confirmed,
                width="stretch",
                key="btn_confirm_extraction",
                icon=":material/check_circle:",
            ):
                st.session_state["active_response"] = pending
                st.session_state["active_offer_name"] = p_name
                st.session_state["active_source_text"] = p_text
                st.session_state["active_evidence_rows"] = ev_rows
                st.session_state["active_is_synthetic"] = True
                st.session_state["active_is_saved"] = False
                st.session_state["active_fixture_stem"] = None
                st.session_state["analysis_stale"] = False
                st.session_state["pending_extraction_response"] = None
                st.session_state["plain_ai_result"] = None
                st.session_state["chat_history"] = []
                st.rerun()
        with c2:
            if st.button("Discard & start over", width="stretch", key="btn_discard_extraction"):
                st.session_state["pending_extraction_response"] = None
                st.session_state["pending_extraction_confirmed"] = False
                st.session_state["review_corrections"] = {}
                st.rerun()


# --- Screen 2 & 3: Analyze Loan + Results ------------------------------------


def render_analyze_screen() -> None:
    resp: AnalyzeResponse | None = st.session_state.get("active_response")
    pending: AnalyzeResponse | None = st.session_state.get("pending_extraction_response")
    if pending is not None:
        stage = "review"
    elif resp is not None and not st.session_state.get("analysis_stale"):
        stage = "results" if resp.status == "ok" else "review"
    else:
        stage = "input"

    st.markdown(
        render_page_header_html(
            "Analyze loan offer",
            f"Deterministic financial calculation engine ({APR_CONVENTION})",
            active_stage=stage,
        ),
        unsafe_allow_html=True,
    )

    if st.session_state.get("last_error"):
        st.error(st.session_state["last_error"], icon=":material/error:")

    if st.session_state.get("analysis_stale") and resp is not None:
        st.warning(
            f"**Results may be stale:** {st.session_state.get('stale_reason', 'Inputs changed.')} "
            "Run analysis again to refresh metrics, summaries, exports, and chat context.",
            icon=":material/update:",
        )

    # Show verdict + 4 real metrics ABOVE the form when a result exists (Section 3.4)
    if resp is not None:
        _render_results_hero(
            resp,
            st.session_state.get("active_offer_name", "Loan offer"),
            bool(st.session_state.get("active_is_synthetic", True)),
            bool(st.session_state.get("active_is_saved", False)),
        )
        _render_results_details(
            resp,
            st.session_state.get("active_offer_name", "Loan offer"),
            bool(st.session_state.get("active_is_synthetic", True)),
        )
        st.markdown("---")

    # Extraction review gate (if pending)
    if pending is not None:
        _render_extraction_review_gate()

    # Input tabs
    fixtures = service.list_fixtures()
    fixture_map = {f.stem: f for f in fixtures}
    fixture_stems = [f.stem for f in fixtures]

    with st.container(border=True, key="analyze_input_panel"):
        in_tabs = st.tabs([
            ":material/description: Sample offer",
            ":material/upload_file: Upload document",
            ":material/content_paste: Paste text",
            ":material/keyboard: Manual entry",
        ])

        # Tab 1: Sample Offer
        with in_tabs[0]:
            pending_sel = st.session_state.pop("pending_sample_select", None)
            if pending_sel and pending_sel in fixture_stems:
                st.session_state["sample_select"] = pending_sel
            cur_stem = st.session_state.get("sample_select", "02_nbfc_flat_insured")
            if cur_stem not in fixture_stems:
                cur_stem = fixture_stems[0]
            selected_stem = st.selectbox(
                "Select a synthetic sample offer",
                options=fixture_stems,
                index=fixture_stems.index(cur_stem),
                format_func=lambda s: format_sample_label(s, fixture_map[s].lender_name),
                key="sample_select",
                on_change=_mark_stale,
                args=("Sample selection changed.",),
            )
            with st.expander("Scenario inputs (optional stress test — not part of stated loan terms)", icon=":material/tune:"):
                sc1, sc2 = st.columns(2)
                bounces = sc1.number_input("Bounce events (0–12)", min_value=0, max_value=12, value=0, step=1, key="sample_bounces")
                late_m = sc2.number_input("Late-payment months (0–12)", min_value=0, max_value=12, value=0, step=1, key="sample_late")

            if st.button(
                "Analyze loan",
                type="primary",
                key="btn_analyze_sample",
                icon=":material/bolt:",
                disabled=bool(st.session_state.get("processing_submit")),
            ):
                sc_obj = Stress(bounces=int(bounces), late_months=int(late_m)) if (bounces or late_m) else None
                _run_fixture_into_state(selected_stem, scenario=sc_obj)
                st.rerun()
            st.caption(SYNTHETIC_BANNER)

        # Tab 2: Upload Document
        with in_tabs[1]:
            st.caption(
                f"Upload a UTF-8 `.txt` or text-based `.pdf` (max {MAX_UPLOAD_MB_LABEL}, {MAX_PDF_PAGES_LABEL} pages). "
                "Read in memory only — raw files are never stored. Scanned image-only PDFs are rejected with manual fallback."
            )
            mode_live_avail = resolve_mode() == "live" and is_gemini_key_present()
            if mode_live_avail:
                st.checkbox(
                    "Allow sending this document text to Google Gemini for extraction (external AI)",
                    key="live_ai_consent",
                )
            else:
                st.info(
                    "Offline mode recognizes only the **unmodified bundled synthetic sample documents** "
                    "(see **Sample Docs** or `fixtures/documents/`). A newly written offer — even a fictional one — "
                    "will usually miss the offline cache. Use **Manual entry** to analyze custom terms.",
                    icon=":material/info:",
                    title="Offline synthetic cache only",
                )
            uploaded = st.file_uploader(
                "Choose a loan offer document (.txt or .pdf)",
                type=["txt", "pdf"],
                key="doc_uploader",
            )
            if st.button(
                "Extract & review document",
                key="btn_extract_upload",
                type="primary",
                icon=":material/document_scanner:",
                disabled=(uploaded is None or bool(st.session_state.get("processing_submit"))),
            ):
                assert uploaded is not None
                data = uploaded.getvalue()
                # Clear prior confirmation when switching documents (F12)
                st.session_state["pending_extraction_confirmed"] = False
                st.session_state["review_corrections"] = {}
                try:
                    use_live = bool(mode_live_avail and st.session_state.get("live_ai_consent", False))
                    p_resp = service.run_file(
                        data,
                        uploaded.name,
                        mode="live" if use_live else "offline",
                        live_consent=use_live,
                        db_path=_db_path(),
                        session_id=_session_id(),
                        display_name=uploaded.name,
                    )
                    decoded = data.decode("utf-8", errors="replace") if uploaded.name.lower().endswith(".txt") else ""
                    st.session_state["pending_extraction_response"] = p_resp
                    st.session_state["pending_extraction_text"] = decoded
                    st.session_state["pending_extraction_name"] = uploaded.name
                    st.session_state["last_error"] = None
                    st.rerun()
                except service.NotCached:
                    st.error(
                        "This document is not in the bundled synthetic offline cache. "
                        "Use the **Manual entry** tab or try one of the bundled `.txt` files from **Sample Documents**.",
                        icon=":material/info:",
                        title="Not found in offline cache",
                    )
                except service.UnsupportedFile as exc:
                    st.error(
                        f"{exc} Scanned image-only PDFs cannot be extracted in this build — please enter terms manually.",
                        icon=":material/error:",
                        title="Unsupported file",
                    )
                except service.TooLarge as exc:
                    st.error(str(exc), icon=":material/error:", title="File too large")
                except Exception as exc:
                    st.error(f"Extraction failed: {exc}. Your inputs are preserved — use manual entry as fallback.", icon=":material/error:")

        # Tab 3: Paste Text
        with in_tabs[2]:
            if not (resolve_mode() == "live" and is_gemini_key_present()):
                st.info(
                    "Offline mode matches only **unmodified bundled synthetic sample text** "
                    "(copy from **Sample Docs** or `fixtures/documents/`). Newly written or edited text — even fictional — "
                    "can miss the cache. Use **Manual entry** for custom terms.",
                    icon=":material/info:",
                    title="Offline synthetic cache only",
                )
            pasted = st.text_area(
                f"Paste loan offer / KFS text (max {MAX_TEXT_CHARS_LABEL} characters)",
                height=160,
                placeholder="Paste a synthetic sample document text from Sample Documents or your offer text...",
                key="paste_text_area",
                on_change=_mark_stale,
                args=("Pasted text changed.",),
            )
            if st.button(
                "Extract & review pasted text",
                key="btn_extract_paste",
                type="primary",
                icon=":material/document_scanner:",
                disabled=not bool(pasted.strip()),
            ):
                st.session_state["pending_extraction_confirmed"] = False
                st.session_state["review_corrections"] = {}
                try:
                    use_live = bool(resolve_mode() == "live" and is_gemini_key_present() and st.session_state.get("live_ai_consent", False))
                    p_resp = service.run_text(
                        pasted,
                        mode="live" if use_live else "offline",
                        live_consent=use_live,
                        db_path=_db_path(),
                        session_id=_session_id(),
                        display_name="Pasted offer text",
                    )
                    st.session_state["pending_extraction_response"] = p_resp
                    st.session_state["pending_extraction_text"] = pasted
                    st.session_state["pending_extraction_name"] = "Pasted offer text"
                    st.session_state["last_error"] = None
                    st.rerun()
                except service.NotCached:
                    st.error(
                        "Pasted text is not in the bundled synthetic offline cache. "
                        "Use the **Manual entry** tab or copy a text from **Sample Documents**.",
                        icon=":material/info:",
                        title="Not found in offline cache",
                    )
                except Exception as exc:
                    st.error(f"Could not extract pasted text: {exc}. Try Manual entry.", icon=":material/error:")

        # Tab 4: Manual Entry (F05 inline errors + accessible summary + recovery)
        with in_tabs[3]:
            st.caption("Enter contractual terms directly. Valid entries are retained if a validation error occurs.")
            with st.form("manual_offer_form"):
                mc1, mc2, mc3 = st.columns(3)
                m_lender = mc1.text_input("Lender / offer name", value="My Manual Offer", key="man_lender")
                m_currency = mc2.selectbox("Currency", options=["INR", "USD", "EUR"], index=0, key="man_currency")
                m_principal = mc3.text_input("Loan principal (₹)", value="500000.00", key="man_principal")

                mc4, mc5, mc6 = st.columns(3)
                m_tenure = mc4.number_input("Tenure (months)", min_value=0, max_value=400, value=24, step=1, key="man_tenure")
                m_rate = mc5.text_input("Stated annual rate (%)", value="12.00", key="man_rate")
                m_basis = mc6.selectbox("Rate basis", options=[Basis.REDUCING.value, Basis.FLAT.value, Basis.BULLET.value], key="man_basis")

                mc7, mc8, mc9 = st.columns(3)
                m_sanction = mc7.date_input("Sanction date", value=date(2026, 1, 10), key="man_sanction")
                m_first_emi = mc8.date_input("First EMI date", value=date(2026, 2, 10), key="man_first_emi")
                m_rate_type = mc9.selectbox("Rate type", options=[RateType.FIXED.value, RateType.FLOATING.value], key="man_rate_type")

                mc10, mc11, mc12 = st.columns(3)
                m_fee = mc10.text_input("Upfront processing fee (₹, 0 if none)", value="0.00", key="man_fee")
                m_tax = mc11.selectbox(
                    "Fee GST status",
                    options=[TaxStatus.NOT_APPLICABLE.value, TaxStatus.RATE_STATED.value, TaxStatus.NOT_STATED.value],
                    key="man_tax_status",
                )
                m_gst_pct = mc12.text_input("GST rate % (if stated)", value="18.00", key="man_gst_pct")

                m_confirm = st.checkbox(
                    "I confirm these manual terms are accurate and want AsliRate to calculate the estimate",
                    value=False,
                    key="man_confirm",
                )
                m_submit = st.form_submit_button("Calculate manual offer", type="primary", icon=":material/calculate:")

            if m_submit:
                val_errors = validate_manual_fields(
                    lender_name=m_lender,
                    principal_str=m_principal,
                    tenure_months=int(m_tenure),
                    headline_rate_str=m_rate,
                    sanction_date=m_sanction,
                    first_emi_date=m_first_emi,
                    currency=m_currency,
                    fee_amount_str=m_fee,
                )
                if not m_confirm:
                    val_errors.append({
                        "field": "Confirmation",
                        "anchor": "man_confirm",
                        "message": "Tick the confirmation box before running manual calculation.",
                    })
                if val_errors:
                    summary = " · ".join(f"**{e['field']}**: {e['message']}" for e in val_errors)
                    st.error(
                        f"Please fix {len(val_errors)} item(s) before calculation: {summary}",
                        icon=":material/error:",
                        title="Validation summary",
                    )
                else:
                    charges_list: list[dict[str, Any]] = []
                    fee_d = Decimal(m_fee.replace(",", "").strip() or "0")
                    if fee_d > Decimal("0"):
                        tax_obj: dict[str, Any] = {"status": m_tax}
                        if m_tax == TaxStatus.RATE_STATED.value:
                            tax_obj["rate_pct"] = m_gst_pct.strip() or "18.00"
                        charges_list.append({
                            "kind": ChargeKind.PROCESSING_FEE.value,
                            "timing": ChargeTiming.UPFRONT_DEDUCTED.value,
                            "amount_rs": f"{fee_d:.2f}",
                            "tax": tax_obj,
                        })
                    payload: dict[str, Any] = {
                        "lender_name": m_lender.strip(),
                        "lender_category": LenderCategory.COMMERCIAL_BANK.value,
                        "product_type": ProductType.PERSONAL_LOAN.value,
                        "borrower_type": BorrowerType.INDIVIDUAL.value,
                        "loan_purpose": LoanPurpose.NON_BUSINESS.value,
                        "facility_type": "term_loan",
                        "principal_rs": f"{Decimal(m_principal.replace(',', '').strip()):.2f}",
                        "tenure_months": int(m_tenure),
                        "sanction_date": m_sanction.isoformat(),
                        "first_emi_date": m_first_emi.isoformat(),
                        "disbursement_mode": "single",
                        "repayment_frequency": RepaymentFrequency.MONTHLY.value,
                        "renewal_status": RenewalStatus.NOT_RENEWED.value,
                        "rate": {
                            "headline_pct": f"{Decimal(m_rate.strip()):.2f}",
                            "basis": m_basis,
                            "rate_type": m_rate_type,
                        },
                        "charges": charges_list,
                    }
                    try:
                        m_resp = service.run_manual(
                            payload,
                            confirmed_manual_entry=True,
                            db_path=_db_path(),
                            session_id=_session_id(),
                            display_name=m_lender.strip(),
                        )
                        ev_rows = (
                            service.get_transient_evidence_rows(m_resp.reconciliation.offer, manual_mode=True)
                            if m_resp.reconciliation.offer
                            else []
                        )
                        st.session_state["active_response"] = m_resp
                        st.session_state["active_offer_name"] = m_lender.strip()
                        st.session_state["active_source_text"] = None
                        st.session_state["active_evidence_rows"] = ev_rows
                        st.session_state["active_is_synthetic"] = False
                        st.session_state["active_is_saved"] = False
                        st.session_state["active_fixture_stem"] = None
                        st.session_state["analysis_stale"] = False
                        st.session_state["plain_ai_result"] = None
                        st.session_state["chat_history"] = []
                        st.session_state["last_error"] = None
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Manual offer rejected by engine: {exc}", icon=":material/error:")

    # Quick Demo Sandbox (F08 — verified fixture IDs, zero hardcoded outcomes)
    with st.container(border=True, key="quick_demo_sandbox"):
        st.markdown("**Quick demo sandbox** · Load verified synthetic scenarios with one click")
        q1, q2, q3 = st.columns(3)
        if q1.button("Try Demo 02 (12% flat)", key="qd_02", icon=":material/play_arrow:", width="stretch"):
            _run_fixture_into_state("02_nbfc_flat_insured")
            st.rerun()
        if q2.button("Try Demo 11 (Needs review)", key="qd_11", icon=":material/warning:", width="stretch"):
            _run_fixture_into_state("11_net_disbursal_mismatch")
            st.rerun()
        if q3.button("Try Demo 09 (Bounce stress)", key="qd_09", icon=":material/bolt:", width="stretch"):
            _run_fixture_into_state("09_bounce_late_penalty")
            st.rerun()


# --- Screen 4: Compare Loans (F01, F16) --------------------------------------


def render_compare_screen() -> None:
    st.markdown(
        render_page_header_html(
            "Compare loans",
            "Side-by-side comparison using deterministic rules · no fabricated winners",
        ),
        unsafe_allow_html=True,
    )
    st.caption(SYNTHETIC_COMPARE_LABEL)

    fixtures = service.list_fixtures()
    fmap = {f.stem: f for f in fixtures}
    stems = [f.stem for f in fixtures]

    def_a = st.session_state.get("cmp_offer_a", "12a_lender_reducing_fee")
    def_b = st.session_state.get("cmp_offer_b", "12b_lender_flat_low_headline")
    if def_a not in stems:
        def_a = stems[0]
    if def_b not in stems:
        def_b = stems[1] if len(stems) > 1 else stems[0]

    with st.container(border=True, key="compare_selectors"):
        ca, cswap, cb = st.columns([2, 0.7, 2], vertical_alignment="bottom")
        sel_a = ca.selectbox(
            "Offer A",
            options=stems,
            index=stems.index(def_a),
            format_func=lambda s: f"{SAMPLE_DESCRIPTIONS.get(s, {}).get('title', fmap[s].lender_name)} ({s})",
            key="cmp_offer_a",
        )
        cswap.button(
            "Swap",
            key="btn_cmp_swap",
            icon=":material/swap_horiz:",
            width="stretch",
            help="Swap Offer A and Offer B",
            on_click=_swap_compare_offers,
        )
        sel_b = cb.selectbox(
            "Offer B",
            options=stems,
            index=stems.index(def_b),
            format_func=lambda s: f"{SAMPLE_DESCRIPTIONS.get(s, {}).get('title', fmap[s].lender_name)} ({s})",
            key="cmp_offer_b",
        )

    try:
        oa = service.load_fixture_offer_with_overrides(sel_a)
        ob = service.load_fixture_offer_with_overrides(sel_b)
        cmp: Comparison = service.run_compare(oa, ob)
        names = {
            oa.offer_id: SAMPLE_DESCRIPTIONS.get(sel_a, {}).get("title", oa.lender_name),
            ob.offer_id: SAMPLE_DESCRIPTIONS.get(sel_b, {}).get("title", ob.lender_name),
        }
        headline, body = comparison_banner_text(cmp, names)
        tone = "ok" if cmp.comparable and cmp.outcome.value == "WINNER" else "review"
        st.markdown(
            f'<div class="ar-verdict-card tone-{"green" if tone == "ok" else "amber"}">'
            f'<span class="ar-pill ar-pill-{tone}">{esc(cmp.outcome.value.replace("_", " "))}</span>'
            f'<div class="ar-verdict-title">{esc(headline)}</div>'
            f'<p class="ar-verdict-body">{esc(body)}</p></div>',
            unsafe_allow_html=True,
        )

        # Fetch full analyses for EMI / upfront / total repayment columns
        aa = service.run_fixture(sel_a, db_path=_db_path(), session_id=_session_id()).analysis
        ab = service.run_fixture(sel_b, db_path=_db_path(), session_id=_session_id()).analysis
        ra, rb = cmp.rows[0], cmp.rows[1]
        emi_a = regular_emi_display(aa)[0] if aa else "Unavailable"
        emi_b = regular_emi_display(ab)[0] if ab else "Unavailable"

        rows = [
            ["Principal", fmt_inr(ra.principal_rs), fmt_inr(rb.principal_rs), fmt_inr(rb.principal_rs - ra.principal_rs, signed=True)],
            ["Net disbursal", fmt_inr(ra.net_disbursal_rs), fmt_inr(rb.net_disbursal_rs), fmt_inr(rb.net_disbursal_rs - ra.net_disbursal_rs, signed=True)],
            ["Tenure", f"{ra.tenure_months} months", f"{rb.tenure_months} months", f"{rb.tenure_months - ra.tenure_months:+d} mo"],
            ["Rate type & basis", f"{ra.rate_type.value} · {ra.basis.value}", f"{rb.rate_type.value} · {rb.basis.value}", "—"],
            ["Stated annual rate", fmt_pct(oa.rate.headline_pct), fmt_pct(ob.rate.headline_pct), fmt_pp(ob.rate.headline_pct - oa.rate.headline_pct, decimals=2, signed=True)],
            ["AsliRate APR estimate (12×m IRR)", fmt_pct(ra.asli_rate_apr_estimate_pct), fmt_pct(rb.asli_rate_apr_estimate_pct), fmt_pp(rb.asli_rate_apr_estimate_pct - ra.asli_rate_apr_estimate_pct, decimals=2, signed=True)],
            ["Effective annual rate ((1+r)^12-1)", fmt_pct(aa.effective_annual_pct) if aa else "—", fmt_pct(ab.effective_annual_pct) if ab else "—", "Diagnostic"],
            ["Monthly EMI", emi_a, emi_b, "See schedule"],
            ["Upfront charges (incl. tax)", fmt_inr(aa.upfront_charges_rs) if aa else "—", fmt_inr(ab.upfront_charges_rs) if ab else "—", "—"],
            ["Total repayment", fmt_inr(aa.total_repayable_rs) if aa else "—", fmt_inr(ab.total_repayable_rs) if ab else "—", "—"],
            ["All-in borrowing cost", fmt_inr(ra.all_in_cost_rs), fmt_inr(rb.all_in_cost_rs), fmt_inr(rb.all_in_cost_rs - ra.all_in_cost_rs, signed=True)],
            ["Red flag count", str(ra.red_flag_count), str(rb.red_flag_count), f"{rb.red_flag_count - ra.red_flag_count:+d}"],
        ]
        st.markdown(
            render_html_table(["Metric", f"Offer A: {names[ra.offer_id]}", f"Offer B: {names[rb.offer_id]}", "B minus A"], rows),
            unsafe_allow_html=True,
        )

        if cmp.reasons:
            with st.expander("Comparability notes & rule reasons", icon=":material/info:"):
                for code in cmp.reasons:
                    st.write(f"- `{code.value}`: {COMPARE_REASON_LABELS.get(code, code.value)}")

        # F16 grounded comparison summary
        summary = ai_assistant.generate_comparison_summary(
            cmp, names[ra.offer_id], names[rb.offer_id], is_synthetic=True
        )
        with st.container(border=True):
            st.markdown("**Comparison summary**")
            st.caption(f"{summary.source_label} · {summary.verification_note}")
            st.write(summary.text)

    except service.NeedsReview as exc:
        st.warning(
            f"{exc} Offers with unresolved conflicts or unsupported structures cannot be ranked side by side.",
            icon=":material/warning:",
            title="Offer requires review before comparison",
        )


# --- Screen 5: Sample Documents (F08, F19) -----------------------------------


def render_samples_screen() -> None:
    st.markdown(
        render_page_header_html(
            "Sample documents",
            "13 synthetic demonstration offers covering baseline, flat-rate, conflict, and stress scenarios",
        ),
        unsafe_allow_html=True,
    )
    st.caption(SYNTHETIC_BANNER)

    fc1, fc2 = st.columns([2, 1], vertical_alignment="bottom")
    q = fc1.text_input("Search samples", placeholder="Search by lender, rate type, insurance, moratorium...", key="sample_search")
    cat_filter = fc2.selectbox(
        "Category",
        options=["All", "Baseline", "Review / Conflict", "Stress / Caution", "Compare pair"],
        key="sample_cat",
    )

    fixtures = service.list_fixtures()
    filtered = []
    for f in fixtures:
        meta = SAMPLE_DESCRIPTIONS.get(f.stem, {"title": f.lender_name, "category": "Synthetic", "summary": "", "learning": ""})
        hay = f"{f.stem} {f.lender_name} {meta['title']} {meta['category']} {meta['summary']} {meta['learning']}".lower()
        if q.strip() and q.strip().lower() not in hay:
            continue
        if cat_filter == "Baseline" and "baseline" not in meta["category"].lower():
            continue
        if cat_filter == "Review / Conflict" and not any(w in meta["category"].lower() for w in ("review", "conflict", "unsupported")):
            continue
        if cat_filter == "Stress / Caution" and not any(w in meta["category"].lower() for w in ("stress", "caution")):
            continue
        if cat_filter == "Compare pair" and "compare" not in meta["category"].lower():
            continue
        filtered.append((f, meta))

    if not filtered:
        st.info("No samples match your search filter. Try clearing the search box.")
        return

    with st.grid(2, gap="medium"):
        for f, meta in filtered:
            with st.card(meta["title"], border=True):
                st.markdown(
                    f'<span class="ar-pill ar-pill-offline">Synthetic</span> '
                    f'<span class="ar-pill">{esc(meta["category"])}</span>',
                    unsafe_allow_html=True,
                )
                st.write(meta["summary"])
                st.caption(f"**What it shows:** {meta['learning']}")
                with st.expander("Preview document text", icon=":material/visibility:"):
                    st.code(service.get_fixture_text(f.stem), language=None)
                if st.button(
                    "Try this sample",
                    key=f"try_sample_{f.stem}",
                    type="primary",
                    icon=":material/play_arrow:",
                    width="stretch",
                ):
                    _run_fixture_into_state(f.stem)
                    navigate("analyze")


# --- Screen 6: My Analyses & History (F02) -----------------------------------


@st.dialog("Confirm deletion", width="small")
def _confirm_delete_one(row_id: int, label: str) -> None:
    st.write(f"Permanently remove saved analysis **{label}** (record #{row_id}) from your isolated session history?")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", width="stretch", key=f"cancel_del_{row_id}"):
        st.rerun()
    if c2.button("Delete", type="primary", width="stretch", key=f"confirm_del_{row_id}"):
        storage.delete_row(row_id, path=_db_path(), session_id=_session_id())
        st.toast(f"Deleted '{label}'.")
        st.rerun()


@st.dialog("Clear session history", width="small")
def _confirm_clear_all(count: int) -> None:
    st.write(f"Remove all **{count}** saved analysis record(s) belonging to your current demo session?")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", width="stretch", key="cancel_clear_all"):
        st.rerun()
    if c2.button("Clear all", type="primary", width="stretch", key="confirm_clear_all"):
        deleted = storage.delete_all(path=_db_path(), session_id=_session_id())
        st.toast(f"Cleared {deleted} record(s).")
        st.rerun()


def render_history_screen() -> None:
    st.markdown(
        render_page_header_html(
            "My analyses",
            "Session-isolated local history · saved results are distinct from fresh calculations",
        ),
        unsafe_allow_html=True,
    )
    rows = storage.recent(limit=50, path=_db_path(), session_id=_session_id())
    h1, h2 = st.columns([2.5, 1], vertical_alignment="center")
    h1.caption(
        f"Showing **{len(rows)}** unexpired record(s) for this isolated demo session. "
        f"Local retention window: {get_retention_days()} days. Original source files and raw quotes are never stored."
    )
    if rows:
        if h2.button(
            "Clear session history",
            key="btn_open_clear_all",
            icon=":material/delete_sweep:",
            width="stretch",
        ):
            _confirm_clear_all(len(rows))

    if not rows:
        with st.container(border=True):
            st.info("No saved analyses in this session yet. Analyze a sample or manual offer to see it here.")
            if st.button("Go to Analyze Loan", type="primary", icon=":material/arrow_forward:"):
                navigate("analyze")
        return

    for r in rows:
        rid = int(r["id"])
        name = r.get("display_name") or r["offer_id"]
        apr_txt = f"{r['asli_rate_apr_estimate_pct']}%" if r.get("asli_rate_apr_estimate_pct") else "N/A"
        with st.container(border=True, key=f"hist_row_{rid}"):
            c_info, c_act = st.columns([2.2, 1.8], vertical_alignment="center")
            with c_info:
                synth_pill = (
                    '<span class="ar-pill ar-pill-offline">Synthetic</span>'
                    if r.get("is_synthetic")
                    else '<span class="ar-pill ar-pill-apr">Manual</span>'
                )
                st.markdown(
                    f'<strong>{esc(name)}</strong> {synth_pill} <span class="ar-pill">Saved result</span>',
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"{r['created_at'][:19].replace('T', ' ')} UTC · Status: `{r['status']}` · "
                    f"APR est: **{apr_txt}** · Engine v{r['engine_version']}"
                )
            with c_act:
                b1, b2, b3 = st.columns(3)
                if b1.button("Reopen", key=f"reopen_{rid}", width="stretch", icon=":material/open_in_new:"):
                    full = storage.get_unexpired_row(rid, path=_db_path(), session_id=_session_id())
                    if full:
                        parsed = AnalyzeResponse.model_validate_json(full["result_json"])
                        st.session_state["active_response"] = parsed
                        st.session_state["active_offer_name"] = full.get("display_name") or full["offer_id"]
                        st.session_state["active_source_text"] = None  # source never stored in SQLite
                        st.session_state["active_evidence_rows"] = []
                        st.session_state["active_is_synthetic"] = bool(full.get("is_synthetic"))
                        st.session_state["active_is_saved"] = True
                        st.session_state["active_fixture_stem"] = None
                        st.session_state["analysis_stale"] = False
                        st.session_state["chat_history"] = []
                        st.session_state["plain_ai_result"] = None
                        navigate("analyze")
                full_exp = storage.get_unexpired_row(rid, path=_db_path(), session_id=_session_id())
                if full_exp:
                    j_bytes = json.dumps(json_safe_export_payload(full_exp), indent=2, ensure_ascii=False).encode("utf-8")
                    b2.download_button(
                        "JSON",
                        data=j_bytes,
                        file_name=f"aslirate_saved_{rid}.json",
                        mime="application/json",
                        key=f"exp_json_{rid}",
                        width="stretch",
                        icon=":material/download:",
                    )
                if b3.button("Delete", key=f"del_{rid}", width="stretch", icon=":material/delete:"):
                    _confirm_delete_one(rid, name)

            with st.expander("Rename analysis", icon=":material/edit:"):
                with st.form(f"rename_form_{rid}"):
                    new_name = st.text_input("Display name (does not alter calculations)", value=name, key=f"rename_in_{rid}")
                    if st.form_submit_button("Save name"):
                        try:
                            storage.rename_row(rid, new_name, session_id=_session_id(), path=_db_path())
                            st.toast("Analysis renamed.")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))


# --- Screen 7: How It Works --------------------------------------------------


def render_how_it_works_screen() -> None:
    st.markdown(
        render_page_header_html(
            "How it works",
            "Every number is computed deterministically in Python — AI never does loan math",
        ),
        unsafe_allow_html=True,
    )
    steps = [
        ("1 · Input", "Choose a synthetic sample, upload a text-based PDF/TXT, paste offer text, or enter terms manually."),
        ("2 · Extract", "In offline mode, bundled synthetic hashes are matched locally. Live Gemini extraction requires explicit configuration and user consent."),
        ("3 · Validate", "R0–R9 reconciliation checks schema types, printed net disbursal, GST, EMI, and unsupported structures before calculating."),
        ("4 · Calculate", "Pure Decimal engine (50-digit context, zero floats) computes schedules, nominal 12 × monthly IRR APR estimate, and effective annual rate."),
        ("5 · Results", "View verdict, cost breakdown, flags, lender questions, grounded Q&A, comparisons, and Unicode PDF/CSV/JSON exports."),
    ]
    with st.grid(3, gap="medium"):
        for title, body in steps:
            with st.card(title, border=True):
                st.write(body)

    st.markdown("### Offline vs AI limits")
    st.markdown(
        render_html_table(
            ["Capability", "Offline mode", "Live AI mode (optional)"],
            [
                ["Financial math (IRR, EMI, fees, GST)", "Deterministic Python Decimal engine", "Deterministic Python Decimal engine (AI never calculates)"],
                ["Sample & manual offers", "Fully supported with zero API key", "Fully supported"],
                ["PDF / TXT extraction", "Synthetic cache lookup + manual fallback", "Consent-gated Gemini extraction with review gate"],
                ["Explanations & Q&A", "Grounded deterministic breakdown & synthetic demo", "Cross-checked against engine figures with automatic fallback"],
            ],
        ),
        unsafe_allow_html=True,
    )
    if st.button("Try synthetic flat-rate example (Demo 02)", type="primary", icon=":material/play_arrow:"):
        _run_fixture_into_state("02_nbfc_flat_insured")
        navigate("analyze")


# --- Screen 8: Documentation (Regulatory & Method References) ----------------


def render_docs_screen() -> None:
    st.markdown(
        render_page_header_html(
            "Documentation",
            f"Regulatory & Method References · Engine v{ENGINE_VERSION} · {APR_CONVENTION}",
        ),
        unsafe_allow_html=True,
    )
    with st.container(border=True):
        st.markdown("### Method assumptions & rate definitions")
        st.markdown(
            f"- **AsliRate APR estimate (`{APR_CONVENTION}`):** `12 × monthly IRR` of modelled equal-monthly cash flows with one disbursement.\n"
            "- **Effective annual rate (`(1 + r)^12 - 1`):** Displayed separately as a compound diagnostic. Never equated with nominal `12 × monthly IRR`.\n"
            "- **Zero floats:** All calculations use Python `Decimal` at 50-digit context with `ROUND_HALF_UP`.\n"
            "- **Not modelled / limitations:** Staged disbursements, recurring charges, promo/step-up cliffs, non-monthly repayment schedules, and fixed-rupee prepayment simulation."
        )

    st.markdown("### Scoped KFS applicability matrix")
    k_rows = [[x["category"], x["origin"], x["direction"], x["status"], x["handling"]] for x in KFS_APPLICABILITY_MATRIX]
    st.markdown(
        render_html_table(["Lender category", "Origin", "Reference", "Status", "AsliRate handling"], k_rows),
        unsafe_allow_html=True,
    )

    st.markdown("### Open audit & regulatory items")
    a_rows = [[x["id"], x["topic"], x["status"], x["note"]] for x in OPEN_AUDIT_ITEMS]
    st.markdown(
        render_html_table(["ID", "Topic", "Status", "Current handling"], a_rows),
        unsafe_allow_html=True,
    )
    st.caption(
        "Estimates from provided terms only. Not financial advice, a Key Facts Statement, lender APR, "
        "regulatory certification, or legal opinion."
    )


# --- Screen 9: Settings (F07, F10) -------------------------------------------


def render_settings_screen() -> None:
    st.markdown(
        render_page_header_html(
            "Settings",
            "Theme preference, processing destination, privacy disclosures, and session controls",
        ),
        unsafe_allow_html=True,
    )
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        with st.container(border=True):
            st.subheader("Appearance", icon=":material/palette:")
            cur = _theme()
            chosen = st.segmented_control(
                "Color theme",
                options=["light", "dark"],
                default=cur,
                format_func=lambda v: "Light mode" if v == "light" else "Dark mode",
                key="settings_theme_picker",
            )
            if chosen and chosen != cur:
                st.session_state["theme"] = chosen
                try:
                    st.query_params["theme"] = chosen
                except Exception:
                    pass
                st.rerun()
            st.caption("Theme preference persists across reloads and page navigation without resetting form values.")

    with c2:
        with st.container(border=True):
            st.subheader("Processing mode & privacy", icon=":material/shield:")
            mode = resolve_mode()
            key_present = is_gemini_key_present()
            st.markdown(f"- **Active engine:** `v{ENGINE_VERSION}`")
            st.markdown(f"- **Processing mode:** `{'External AI available (consent required)' if mode == 'live' and key_present else 'Offline / local deterministic processing'}`")
            st.markdown(f"- **Provider API key configured:** `{'Yes (hidden server-side)' if key_present else 'No'}`")
            st.markdown(f"- **Session account:** `Demo account ({DEMO_EMAIL})`")
            st.caption(retention_disclosure(get_retention_days()))

    with st.container(border=True):
        st.subheader("Session actions", icon=":material/manage_accounts:")
        rows = storage.recent(limit=50, path=_db_path(), session_id=_session_id())
        sc1, sc2 = st.columns(2)
        if sc1.button(f"Clear isolated history ({len(rows)})", icon=":material/delete_sweep:", width="stretch", disabled=not rows):
            _confirm_clear_all(len(rows))
        if sc2.button("Sign out of demo session", type="primary", icon=":material/logout:", width="stretch"):
            sign_out_demo()


def sign_out_demo() -> None:
    """Clear all transient documents, input, evidence, chat, and auth state; keep harmless theme preference."""
    saved_theme = st.session_state.get("theme", "light")
    db_override = st.session_state.get("db_path_override")
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    st.session_state["theme"] = saved_theme
    if db_override is not None:
        st.session_state["db_path_override"] = db_override
    st.session_state["authenticated"] = False
    st.session_state["nav_page"] = "login"
    try:
        st.query_params.clear()
        st.query_params["theme"] = saved_theme
    except Exception:
        pass
    st.rerun()
