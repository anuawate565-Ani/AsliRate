"""AsliRate Streamlit entrypoint — shared top navigation, Light/Dark themes, demo gate."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from asli_rate.config import (
    APR_CONVENTION,
    ENGINE_VERSION,
    get_retention_days,
    is_gemini_key_present,
    resolve_mode,
)
from ui.helpers import DEMO_EMAIL, esc
from ui.theme import ASSETS_DIR, build_theme_css, render_brand_html
from ui import views

_FAVICON_PATH = ASSETS_DIR / "favicon.png"

st.set_page_config(
    page_title="AsliRate — Understand · Compare · Decide",
    page_icon=str(_FAVICON_PATH) if _FAVICON_PATH.exists() else ":material/analytics:",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --- One-time session initialization ------------------------------------------
if "theme" not in st.session_state:
    qp_theme = st.query_params.get("theme", "light")
    st.session_state["theme"] = qp_theme if qp_theme in ("light", "dark") else "light"

if "authenticated" not in st.session_state:
    st.session_state["authenticated"] = False

if "nav_page" not in st.session_state:
    qp_page = st.query_params.get("page", "analyze")
    valid = {"analyze", "compare", "samples", "history", "how", "docs", "settings"}
    st.session_state["nav_page"] = qp_page if qp_page in valid else "analyze"

if "db_path_override" not in st.session_state and os.environ.get("ASLIRATE_DB"):
    st.session_state["db_path_override"] = os.environ["ASLIRATE_DB"]

if st.session_state.pop("clear_login_secrets", False):
    st.session_state.pop("login_pass_val", None)
    st.session_state.pop("login_email_val", None)

# Apply centralized theme CSS immediately
theme_now = st.session_state["theme"]
st.html(build_theme_css(theme_now))

# Sync theme preference to browser localStorage safely (graceful fallback if unavailable)
st.html(
    f"""
    <script>
    (function() {{
      try {{
        var current = {repr(theme_now)};
        var params = new URLSearchParams(window.location.search);
        if (!params.get('theme')) {{
          var saved = window.localStorage.getItem('aslirate_theme');
          if ((saved === 'light' || saved === 'dark') && saved !== current) {{
            params.set('theme', saved);
            window.location.replace(window.location.pathname + '?' + params.toString());
            return;
          }}
        }}
        window.localStorage.setItem('aslirate_theme', current);
      }} catch (e) {{}}
    }})();
    </script>
    """,
    unsafe_allow_javascript=True,
)


def _toggle_theme() -> None:
    nxt = "dark" if st.session_state.get("theme", "light") == "light" else "light"
    st.session_state["theme"] = nxt
    try:
        st.query_params["theme"] = nxt
    except Exception:
        pass
    st.rerun()


def _render_top_header(*, authenticated: bool) -> None:
    active_page = st.session_state.get("nav_page", "analyze")
    mode = resolve_mode()
    key_ok = is_gemini_key_present()
    mode_label = "Live AI Ready" if (mode == "live" and key_ok) else "Offline Mode"
    mode_cls = "ar-pill-live" if (mode == "live" and key_ok) else "ar-pill-offline"
    theme_btn_label = "Dark" if theme_now == "light" else "Light"
    theme_icon = ":material/dark_mode:" if theme_now == "light" else ":material/light_mode:"

    with st.container(key="ar_topbar"):
        if not authenticated:
            c_brand, c_spacer, c_mode, c_theme = st.columns([2.2, 3.8, 1.8, 1.1], vertical_alignment="center")
            c_brand.markdown(render_brand_html(show_tagline=True, theme=theme_now), unsafe_allow_html=True)
            c_spacer.empty()
            c_mode.markdown(
                f'<span class="ar-pill {mode_cls}">⚡ {esc(mode_label)}</span> '
                f'<span class="ar-pill">v{esc(ENGINE_VERSION)}</span>',
                unsafe_allow_html=True,
            )
            with c_theme:
                if st.button(theme_btn_label, key="hdr_util_theme", icon=theme_icon, width="stretch", help="Switch Light / Dark theme"):
                    _toggle_theme()
            return

        # Authenticated sleek header: Brand | 6 nav links (horizontal wrap on mobile) | Mode/Version + Theme + Settings + Demo
        c_brand, c_nav, c_right = st.columns([1.85, 6.2, 3.15], gap="small", vertical_alignment="center")
        c_brand.markdown(render_brand_html(show_tagline=True, theme=theme_now), unsafe_allow_html=True)

        nav_items = [
            ("analyze", "Analyze Loan"),
            ("compare", "Compare Loans"),
            ("samples", "Sample Docs"),
            ("history", "My Analyses"),
            ("how", "How It Works"),
            ("docs", "Documentation"),
        ]
        with c_nav:
            with st.container(horizontal=True, gap="xsmall", vertical_alignment="center"):
                for pkey, plabel in nav_items:
                    is_act = active_page == pkey
                    btn_key = f"nav_active_{pkey}" if is_act else f"nav_btn_{pkey}"
                    if st.button(plabel, key=btn_key, width="content"):
                        views.navigate(pkey)

        with c_right:
            with st.container(horizontal=True, gap="xsmall", horizontal_alignment="right", vertical_alignment="center"):
                short_mode = "Live AI" if (mode == "live" and key_ok) else "Offline"
                st.markdown(
                    f'<span class="ar-pill {mode_cls}">{esc(short_mode)}</span> '
                    f'<span class="ar-pill">v{esc(ENGINE_VERSION)}</span>',
                    unsafe_allow_html=True,
                )
                if st.button(theme_btn_label, key="hdr_util_theme", icon=theme_icon, width="content", help="Switch Light / Dark theme"):
                    _toggle_theme()
                if st.button("", key="hdr_util_settings", icon=":material/settings:", width="content", help="Settings & privacy"):
                    views.navigate("settings")
                with st.popover("Demo", icon=":material/account_circle:", width="content"):
                    st.caption(f"Demo account\n`{DEMO_EMAIL}`")
                    st.caption(f"Mode: {mode_label}")
                    if st.button("Settings", key="pop_settings", width="stretch", icon=":material/settings:"):
                        views.navigate("settings")
                    if st.button("Sign out", key="pop_signout", type="primary", width="stretch", icon=":material/logout:"):
                        views.sign_out_demo()


# --- Render shell + active route ---------------------------------------------
is_authed = bool(st.session_state.get("authenticated", False))
_render_top_header(authenticated=is_authed)

if not is_authed:
    views.render_login_screen()
else:
    route = st.session_state.get("nav_page", "analyze")
    if route == "compare":
        views.render_compare_screen()
    elif route == "samples":
        views.render_samples_screen()
    elif route == "history":
        views.render_history_screen()
    elif route == "how":
        views.render_how_it_works_screen()
    elif route == "docs":
        views.render_docs_screen()
    elif route == "settings":
        views.render_settings_screen()
    else:
        views.render_analyze_screen()

# Shared footer on every route
st.markdown(
    f'<div class="ar-footer">'
    f'Estimate from provided terms only. Not financial advice, a Key Facts Statement, lender APR, '
    f'regulatory certification, or legal opinion. Confirm the lender\'s APR computation sheet before signing. '
    f'AsliRate APR estimate method: <code>{esc(APR_CONVENTION)}</code> (nominal 12 × monthly IRR; '
    f'distinct from effective annual yield) · Engine <code>v{esc(ENGINE_VERSION)}</code> · '
    f'Retention: {get_retention_days()} days (synthetic local demo).'
    f"</div>",
    unsafe_allow_html=True,
)
