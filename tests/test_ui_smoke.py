"""Headless Streamlit AppTest smoke & workflow tests across all screens."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from ui.helpers import DEMO_EMAIL, DEMO_PASSWORD

APP_PATH = Path(__file__).resolve().parent.parent / "ui" / "app.py"


def _login_app(tmp_path: Path) -> AppTest:
    at = AppTest.from_file(str(APP_PATH), default_timeout=20)
    at.session_state["db_path_override"] = str(tmp_path / "ui_test.db")
    at.run()
    assert not at.exception
    # Test wrong credentials inline error first
    at.text_input(key="login_email_val").input("wrong@example.com")
    at.text_input(key="login_pass_val").input("WrongPass")
    at.button[1].click()  # Sign in submit button
    at.run()
    assert not at.exception
    assert at.session_state["authenticated"] is False

    # Autofill demo credentials & submit
    at.button(key="btn_autofill_demo").click()
    at.run()
    assert not at.exception
    assert at.session_state["login_email_val"] == DEMO_EMAIL
    assert at.session_state["login_pass_val"] == DEMO_PASSWORD
    assert at.session_state["authenticated"] is False  # autofill does NOT auto-submit

    at.button[1].click()
    at.run()
    assert not at.exception
    assert at.session_state["authenticated"] is True
    return at


def test_full_navigation_theme_sandbox_compare_history_signout(tmp_path: Path) -> None:
    at = _login_app(tmp_path)

    # Toggle theme Light -> Dark and verify persistence without losing auth
    assert at.session_state["theme"] == "light"
    at.button(key="hdr_util_theme").click()
    at.run()
    assert not at.exception
    assert at.session_state["theme"] == "dark"
    assert at.session_state["authenticated"] is True

    # Run Quick Demo Sandbox 02 (12% flat -> ~26.62% APR estimate)
    at.button(key="qd_02").click()
    at.run()
    assert not at.exception
    resp = at.session_state["active_response"]
    assert resp is not None and resp.status == "ok"
    assert f"{resp.analysis.asli_rate_apr_estimate_pct:.2f}" == "26.62"

    # Navigate to Quick Demo 11 (needs review)
    at.button(key="qd_11").click()
    at.run()
    assert not at.exception
    assert at.session_state["active_response"].status == "needs_review"

    # Navigate across all routes
    for nav_key in ("compare", "samples", "history", "how", "docs", "settings", "analyze"):
        btn_key = f"nav_active_{nav_key}" if at.session_state["nav_page"] == nav_key else f"nav_btn_{nav_key}"
        if nav_key == "settings":
            at.button(key="hdr_util_settings").click()
        else:
            at.button(key=btn_key).click()
        at.run()
        assert not at.exception
        assert at.session_state["nav_page"] == nav_key

    # Compare swap works
    at.button(key="nav_btn_compare").click()
    at.run()
    before_a = at.session_state["cmp_offer_a"]
    before_b = at.session_state["cmp_offer_b"]
    at.button(key="btn_cmp_swap").click()
    at.run()
    assert not at.exception
    assert at.session_state["cmp_offer_a"] == before_b
    assert at.session_state["cmp_offer_b"] == before_a

    # Sign out clears transient state and keeps theme
    at.button(key="hdr_util_settings").click()
    at.run()
    signout_btn = [b for b in at.button if "Sign out" in b.label][0]
    signout_btn.click()
    at.run()
    assert not at.exception
    assert at.session_state["authenticated"] is False
    assert at.session_state["theme"] == "dark"
    assert "active_response" not in at.session_state
