"""Centralized Light/Dark theme tokens, dotted canvas, and shared UI markup."""

from __future__ import annotations

from pathlib import Path

from ui.helpers import esc

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

TOKENS: dict[str, dict[str, str]] = {
    "light": {
        "canvas": "#FBFAFD",
        "card": "#FFFFFF",
        "surface2": "#F5F2FC",
        "border": "#DFDBEB",
        "text": "#171629",
        "muted": "#545268",
        "active": "#6035C9",
        "primary": "#6638D6",
        "primary_hover": "#552CC0",
        "primary_text": "#FFFFFF",
        "apr": "#036B89",
        "apr_bg": "#E4F5FA",
        "review_text": "#854600",
        "review_bg": "#FFF1CE",
        "review_border": "#E8C984",
        "ok_text": "#0F6E4A",
        "ok_bg": "#E5F7EF",
        "err_text": "#AD2039",
        "err_bg": "#FDECEF",
        "dot_color": "rgba(102, 56, 214, 0.10)",
        "wash_tl": "rgba(102, 56, 214, 0.085)",
        "wash_br": "rgba(3, 107, 137, 0.06)",
        "shadow": "0 1px 2px rgba(23, 22, 41, 0.04), 0 8px 24px rgba(96, 53, 201, 0.05)",
    },
    "dark": {
        "canvas": "#0B0C10",
        "card": "#15161B",
        "surface2": "#1C1D24",
        "border": "#30313B",
        "text": "#F5F5FA",
        "muted": "#B4B5C4",
        "active": "#AB98FF",
        "primary": "#9278FF",
        "primary_hover": "#A58FFF",
        "primary_text": "#100D20",
        "apr": "#56D5FA",
        "apr_bg": "rgba(86, 213, 250, 0.13)",
        "review_text": "#FFD07A",
        "review_bg": "#392B18",
        "review_border": "#5D4625",
        "ok_text": "#5FE0B0",
        "ok_bg": "rgba(95, 224, 176, 0.13)",
        "err_text": "#FF99AA",
        "err_bg": "rgba(255, 153, 170, 0.12)",
        "dot_color": "rgba(171, 152, 255, 0.10)",
        "wash_tl": "rgba(146, 120, 255, 0.12)",
        "wash_br": "rgba(86, 213, 250, 0.06)",
        "shadow": "0 1px 3px rgba(0, 0, 0, 0.45), 0 10px 30px rgba(0, 0, 0, 0.28)",
    },
}


def load_logo_svg() -> str:
    p = ASSETS_DIR / "logo_mark.svg"
    if p.exists():
        return p.read_text(encoding="utf-8")
    return ""


def build_theme_css(theme: str) -> str:
    """Return centralized stylesheet matching the Light/Dark reference images."""
    t = TOKENS["dark" if theme == "dark" else "light"]
    return f"""
<style>
:root {{
  --ar-canvas: {t['canvas']};
  --ar-card: {t['card']};
  --ar-surface2: {t['surface2']};
  --ar-border: {t['border']};
  --ar-text: {t['text']};
  --ar-muted: {t['muted']};
  --ar-active: {t['active']};
  --ar-primary: {t['primary']};
  --ar-primary-hover: {t['primary_hover']};
  --ar-primary-text: {t['primary_text']};
  --ar-apr: {t['apr']};
  --ar-apr-bg: {t['apr_bg']};
  --ar-review-text: {t['review_text']};
  --ar-review-bg: {t['review_bg']};
  --ar-review-border: {t['review_border']};
  --ar-ok-text: {t['ok_text']};
  --ar-ok-bg: {t['ok_bg']};
  --ar-err-text: {t['err_text']};
  --ar-err-bg: {t['err_bg']};
  --ar-shadow: {t['shadow']};
}}

/* Remove sidebar chrome completely — top navigation replaces it */
[data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {{
  display: none !important;
  width: 0 !important;
}}

/* Canvas: subtle dot field + soft lavender/violet wash */
html, body {{
  color-scheme: {"dark" if theme == "dark" else "light"};
}}
.stApp {{
  color-scheme: {"dark" if theme == "dark" else "light"};
  background-color: var(--ar-canvas) !important;
  background-image:
    radial-gradient(62rem 34rem at 8% -4%, {t['wash_tl']}, transparent 60%),
    radial-gradient(48rem 30rem at 96% 100%, {t['wash_br']}, transparent 58%),
    radial-gradient({t['dot_color']} 1px, transparent 1px) !important;
  background-size: auto, auto, 18px 18px !important;
  color: var(--ar-text) !important;
  font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif !important;
  font-size: 16px;
}}

/* Hide Streamlit top decoration bar so our full-width nav sits cleanly at top */
header[data-testid="stHeader"] {{
  background: transparent !important;
  height: 0.5rem !important;
  min-height: 0 !important;
  border: none !important;
}}
header[data-testid="stHeader"] [data-testid="stToolbar"] {{
  display: none !important;
}}

/* Centered content width around 1260px with fluid margins */
.main .block-container,
[data-testid="stMainBlockContainer"] {{
  max-width: 1280px !important;
  padding-top: 0.65rem !important;
  padding-bottom: 2.5rem !important;
  padding-left: clamp(0.85rem, 2.2vw, 1.5rem) !important;
  padding-right: clamp(0.85rem, 2.2vw, 1.5rem) !important;
  margin-left: auto !important;
  margin-right: auto !important;
}}

/* Typography & tabular numbers */
h1, h2, h3, h4, p, label, span, li, td, th {{
  color: var(--ar-text);
  font-variant-numeric: tabular-nums;
}}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {{
  color: var(--ar-muted) !important;
}}

/* Code blocks, inline code & copyable credential boxes — force theme consistency */
[data-testid="stCode"],
[data-testid="stCode"] pre,
[data-testid="stCode"] code,
.stCodeBlock,
.stCodeBlock pre,
.stCodeBlock code {{
  background-color: var(--ar-card) !important;
  color: var(--ar-text) !important;
  border-color: var(--ar-border) !important;
}}
[data-testid="stCode"] {{
  border: 1px solid var(--ar-border) !important;
  border-radius: 10px !important;
}}
[data-testid="stCode"] button {{
  color: var(--ar-muted) !important;
}}
code {{
  background-color: var(--ar-surface2) !important;
  color: var(--ar-active) !important;
  border: 1px solid var(--ar-border) !important;
  border-radius: 5px !important;
  padding: 0.08rem 0.35rem !important;
}}
pre code {{
  background: transparent !important;
  border: none !important;
  color: var(--ar-text) !important;
  padding: 0 !important;
}}

/* Top header shell wrapper */
.st-key-ar_topbar {{
  background: var(--ar-card) !important;
  border: 1px solid var(--ar-border) !important;
  border-radius: 14px !important;
  padding: 0.42rem 0.85rem !important;
  margin-bottom: 1.1rem !important;
  box-shadow: var(--ar-shadow) !important;
}}
.st-key-ar_topbar button {{
  background: transparent !important;
  border: 1px solid transparent !important;
  border-bottom: 2.5px solid transparent !important;
  color: var(--ar-muted) !important;
  font-size: 0.835rem !important;
  font-weight: 500 !important;
  padding: 0.35rem 0.5rem !important;
  border-radius: 7px 7px 2px 2px !important;
  white-space: nowrap !important;
  min-height: 2.15rem !important;
  height: auto !important;
  box-shadow: none !important;
  transition: color 0.15s ease, background-color 0.15s ease, border-color 0.15s ease;
}}
.st-key-ar_topbar button:hover {{
  color: var(--ar-text) !important;
  background: var(--ar-surface2) !important;
}}
.st-key-ar_topbar button:focus-visible {{
  outline: 2px solid var(--ar-active) !important;
  outline-offset: 2px !important;
}}

/* Sleek borderless nav links matching reference header */
.stApp .st-key-ar_topbar [class*="st-key-nav_btn_"] button,
.stApp .st-key-ar_topbar [class*="st-key-nav_active_"] button {{
  background: transparent !important;
  border: none !important;
  border-bottom: 2.5px solid transparent !important;
  box-shadow: none !important;
}}
.stApp .st-key-ar_topbar [class*="st-key-nav_btn_"] button:hover {{
  background: var(--ar-surface2) !important;
  color: var(--ar-text) !important;
}}
/* Active nav item — high specificity violet underline + stronger text */
.stApp .st-key-ar_topbar [class*="st-key-nav_active_"] button,
.stApp .st-key-ar_topbar [class*="st-key-nav_active_"] button p,
.stApp .st-key-ar_topbar [class*="st-key-nav_active_"] button span {{
  color: var(--ar-active) !important;
  font-weight: 700 !important;
}}
.stApp .st-key-ar_topbar [class*="st-key-nav_active_"] button {{
  border-bottom: 2.5px solid var(--ar-active) !important;
  border-radius: 6px 6px 0 0 !important;
}}

/* Right-side compact header utility buttons */
.st-key-ar_topbar [class*="st-key-hdr_util_"] button {{
  background: var(--ar-surface2) !important;
  border: 1px solid var(--ar-border) !important;
  color: var(--ar-text) !important;
  font-size: 0.8rem !important;
  padding: 0.32rem 0.58rem !important;
  border-radius: 9px !important;
}}
.st-key-ar_topbar [class*="st-key-hdr_util_"] button:hover {{
  border-color: var(--ar-active) !important;
}}
.st-key-ar_topbar [data-testid="stPopover"] > button {{
  background: var(--ar-surface2) !important;
  border: 1px solid var(--ar-border) !important;
  color: var(--ar-text) !important;
  font-size: 0.8rem !important;
  padding: 0.32rem 0.55rem !important;
  border-radius: 9px !important;
}}
.st-key-ar_topbar [data-testid="stHorizontalBlock"] {{
  gap: 0.35rem !important;
  flex-wrap: nowrap !important;
}}
@media (max-width: 960px) {{
  .st-key-ar_topbar [data-testid="stHorizontalBlock"] {{
    flex-wrap: wrap !important;
    row-gap: 0.45rem !important;
  }}
  .st-key-ar_topbar [data-testid="stColumn"] {{
    flex: 1 1 100% !important;
    min-width: 0 !important;
    width: 100% !important;
  }}
  .ar-brand {{
    margin-bottom: 0.2rem !important;
  }}
}}

/* Cards & bordered containers */
[data-testid="stVerticalBlockBorderWrapper"] {{
  background: var(--ar-card) !important;
  border-color: var(--ar-border) !important;
  border-radius: 12px !important;
  box-shadow: var(--ar-shadow) !important;
}}

/* Primary buttons */
button[kind="primary"],
button[data-testid="stBaseButton-primary"],
button[data-testid="stBaseButton-primaryFormSubmit"] {{
  background: var(--ar-primary) !important;
  color: var(--ar-primary-text) !important;
  border: 1px solid var(--ar-primary) !important;
  border-radius: 10px !important;
  font-weight: 600 !important;
}}
button[kind="primary"] *,
button[data-testid="stBaseButton-primary"] *,
button[data-testid="stBaseButton-primaryFormSubmit"] * {{
  color: var(--ar-primary-text) !important;
}}
button[kind="primary"]:hover,
button[data-testid="stBaseButton-primary"]:hover,
button[data-testid="stBaseButton-primaryFormSubmit"]:hover {{
  background: var(--ar-primary-hover) !important;
  border-color: var(--ar-primary-hover) !important;
}}

/* Secondary buttons */
button[kind="secondary"],
button[data-testid="stBaseButton-secondary"],
button[data-testid="stBaseButton-secondaryFormSubmit"] {{
  background: var(--ar-card) !important;
  color: var(--ar-text) !important;
  border: 1px solid var(--ar-border) !important;
  border-radius: 10px !important;
  font-weight: 500 !important;
}}
button[kind="secondary"]:hover,
button[data-testid="stBaseButton-secondary"]:hover {{
  border-color: var(--ar-active) !important;
  background: var(--ar-surface2) !important;
}}

/* Accessible focus rings */
button:focus-visible,
input:focus-visible,
textarea:focus-visible,
select:focus-visible,
[tabindex]:focus-visible {{
  outline: 2px solid var(--ar-active) !important;
  outline-offset: 2px !important;
}}

/* Inputs, selects, textareas, toggles — guaranteed contrast in both themes */
.stApp [data-testid="stTextInputRootElement"],
.stApp [data-testid="stTextInputRootElement"] > div,
.stApp [data-testid="stNumberInputContainer"],
.stApp [data-testid="stNumberInputContainer"] > div,
.stApp [data-baseweb="input"],
.stApp [data-baseweb="input"] > div,
.stApp [data-baseweb="base-input"],
.stApp [data-baseweb="textarea"],
.stApp [data-baseweb="textarea"] > div,
.stApp [data-baseweb="select"] > div,
.stApp [data-baseweb="select"] > div > div {{
  background-color: var(--ar-surface2) !important;
  border-color: var(--ar-border) !important;
  color: var(--ar-text) !important;
  border-radius: 10px !important;
}}
.stApp [data-baseweb="select"] span,
.stApp [data-baseweb="select"] input,
.stApp [data-baseweb="select"] svg {{
  color: var(--ar-text) !important;
  fill: var(--ar-muted) !important;
}}
.stApp [data-testid="stTextInputRootElement"] input,
.stApp [data-baseweb="input"] input,
.stApp [data-baseweb="base-input"] input,
.stApp [data-baseweb="textarea"] textarea,
.stApp [data-testid="stTextInput"] input,
.stApp [data-testid="stNumberInput"] input {{
  color: var(--ar-text) !important;
  -webkit-text-fill-color: var(--ar-text) !important;
  background-color: transparent !important;
  caret-color: var(--ar-active) !important;
}}
[data-baseweb="input"] input::placeholder,
[data-baseweb="textarea"] textarea::placeholder {{
  color: var(--ar-muted) !important;
  -webkit-text-fill-color: var(--ar-muted) !important;
  opacity: 0.85 !important;
}}
[data-baseweb="input"] button,
[data-testid="stTextInput"] button {{
  color: var(--ar-muted) !important;
  background: transparent !important;
}}
/* Toggle track visible in both Light & Dark modes */
[data-baseweb="checkbox"] > div:first-child {{
  background-color: var(--ar-border) !important;
  border: 1px solid var(--ar-muted) !important;
}}
[data-baseweb="checkbox"] input:checked + div {{
  background-color: var(--ar-primary) !important;
  border-color: var(--ar-primary) !important;
}}
[data-baseweb="popover"] {{
  background-color: var(--ar-card) !important;
  border: 1px solid var(--ar-border) !important;
  color: var(--ar-text) !important;
}}
[data-baseweb="menu"] li,
ul[role="listbox"] li {{
  background-color: var(--ar-card) !important;
  color: var(--ar-text) !important;
}}
ul[role="listbox"] li:hover,
ul[role="listbox"] li[aria-selected="true"] {{
  background-color: var(--ar-surface2) !important;
  color: var(--ar-active) !important;
}}

/* Streamlit alert boxes — force readable foreground/background per theme */
[data-testid="stAlert"] {{
  border-radius: 10px !important;
  border: 1px solid var(--ar-border) !important;
}}
[data-testid="stAlert"] * {{
  color: var(--ar-text) !important;
}}

/* Expanders & form cards */
[data-testid="stExpander"] details {{
  background: var(--ar-card) !important;
  border: 1px solid var(--ar-border) !important;
  border-radius: 10px !important;
}}
[data-testid="stForm"] {{
  background: var(--ar-card) !important;
  border: 1px solid var(--ar-border) !important;
  border-radius: 12px !important;
}}

/* Tabs */
[data-baseweb="tab-list"] {{
  border-bottom: 1px solid var(--ar-border) !important;
  gap: 0.35rem;
}}
[data-baseweb="tab"] {{
  color: var(--ar-muted) !important;
  font-weight: 500 !important;
  padding: 0.5rem 0.9rem !important;
}}
[data-baseweb="tab"][aria-selected="true"] {{
  color: var(--ar-active) !important;
  font-weight: 700 !important;
}}

/* Brand mark block */
.ar-brand {{
  display: flex;
  align-items: center;
  gap: 0.55rem;
  line-height: 1.1;
  padding: 0.1rem 0;
}}
.ar-brand svg {{
  width: 32px;
  height: 32px;
  flex-shrink: 0;
}}
.ar-brand-name {{
  font-weight: 750;
  font-size: 1.05rem;
  color: var(--ar-text);
  letter-spacing: -0.02em;
}}
.ar-brand-tag {{
  font-size: 0.68rem;
  color: var(--ar-muted);
  white-space: nowrap;
}}

/* Mode & version pills */
.ar-pill {{
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  padding: 0.25rem 0.6rem;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 600;
  border: 1px solid var(--ar-border);
  background: var(--ar-surface2);
  color: var(--ar-text);
  white-space: nowrap;
}}
.ar-pill-offline {{
  color: var(--ar-active);
  border-color: var(--ar-border);
}}
.ar-pill-live {{
  color: var(--ar-ok-text);
  background: var(--ar-ok-bg);
  border-color: var(--ar-ok-text);
}}
.ar-pill-apr {{
  color: var(--ar-apr);
  background: var(--ar-apr-bg);
  border-color: transparent;
}}
.ar-pill-review {{
  color: var(--ar-review-text);
  background: var(--ar-review-bg);
  border-color: var(--ar-review-border);
}}
.ar-pill-ok {{
  color: var(--ar-ok-text);
  background: var(--ar-ok-bg);
  border-color: transparent;
}}
.ar-pill-err {{
  color: var(--ar-err-text);
  background: var(--ar-err-bg);
  border-color: transparent;
}}

/* Page title & stepper */
.ar-page-head {{
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 1rem;
  margin-bottom: 1rem;
}}
.ar-page-title {{
  font-size: clamp(1.65rem, 2.6vw, 2.15rem);
  font-weight: 750;
  letter-spacing: -0.025em;
  color: var(--ar-text);
  margin: 0;
  line-height: 1.15;
}}
.ar-page-sub {{
  font-size: 0.9rem;
  color: var(--ar-muted);
  margin-top: 0.25rem;
}}
.ar-stepper {{
  display: flex;
  align-items: center;
  gap: 0.4rem;
  flex-wrap: wrap;
  padding-top: 0.25rem;
}}
.ar-step {{
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.18rem;
  min-width: 56px;
}}
.ar-step-dot {{
  width: 28px;
  height: 28px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 0.78rem;
  font-weight: 700;
  border: 1.5px solid var(--ar-border);
  background: var(--ar-card);
  color: var(--ar-muted);
}}
.ar-step-done .ar-step-dot {{
  background: var(--ar-surface2);
  border-color: var(--ar-active);
  color: var(--ar-active);
}}
.ar-step-active .ar-step-dot {{
  background: var(--ar-primary);
  border-color: var(--ar-primary);
  color: var(--ar-primary-text);
  box-shadow: 0 0 0 3px {t['wash_tl']};
}}
.ar-step-label {{
  font-size: 0.7rem;
  color: var(--ar-muted);
  font-weight: 500;
}}
.ar-step-active .ar-step-label,
.ar-step-done .ar-step-label {{
  color: var(--ar-active);
  font-weight: 700;
}}
.ar-step-line {{
  width: 24px;
  height: 1.5px;
  background: var(--ar-border);
  margin-bottom: 14px;
}}
.ar-step-line-done {{
  background: var(--ar-active);
}}

/* Verdict hero banner */
.ar-verdict-card {{
  background: var(--ar-card);
  border: 1px solid var(--ar-border);
  border-left: 4px solid var(--ar-active);
  border-radius: 14px;
  padding: 1.15rem 1.35rem;
  box-shadow: var(--ar-shadow);
  margin-bottom: 0.9rem;
}}
.ar-verdict-card.tone-amber {{
  border-left-color: var(--ar-review-text);
}}
.ar-verdict-card.tone-red {{
  border-left-color: var(--ar-err-text);
}}
.ar-verdict-card.tone-green {{
  border-left-color: var(--ar-ok-text);
}}
.ar-verdict-title {{
  font-size: clamp(1.15rem, 1.9vw, 1.4rem);
  font-weight: 750;
  letter-spacing: -0.015em;
  color: var(--ar-text);
  margin: 0.55rem 0 0.35rem 0;
  line-height: 1.25;
}}
.ar-verdict-body {{
  font-size: 0.92rem;
  color: var(--ar-muted);
  line-height: 1.45;
  margin: 0;
}}
.ar-rate-bar-wrap {{
  display: flex;
  align-items: center;
  gap: 0.75rem;
  flex-wrap: wrap;
  margin-top: 0.75rem;
}}
.ar-rate-bar {{
  flex: 1 1 200px;
  max-width: 340px;
  height: 7px;
  border-radius: 999px;
  background: var(--ar-surface2);
  border: 1px solid var(--ar-border);
  overflow: hidden;
  display: flex;
}}
.ar-rate-bar-stated {{
  background: var(--ar-primary);
  height: 100%;
}}
.ar-rate-bar-gap {{
  background: var(--ar-apr);
  height: 100%;
}}

/* Four-column KPI cards (matches reference) */
.ar-kpi-grid {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 1rem;
}}
@media (max-width: 960px) {{
  .ar-kpi-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (max-width: 520px) {{
  .ar-kpi-grid {{
    grid-template-columns: 1fr;
  }}
}}
.ar-kpi-card {{
  background: var(--ar-card);
  border: 1px solid var(--ar-border);
  border-radius: 12px;
  padding: 1rem 1.1rem;
  box-shadow: var(--ar-shadow);
  min-width: 0;
}}
.ar-kpi-label {{
  font-size: 0.78rem;
  color: var(--ar-muted);
  font-weight: 500;
  margin-bottom: 0.35rem;
}}
.ar-kpi-value {{
  font-size: clamp(1.3rem, 2vw, 1.65rem);
  font-weight: 760;
  color: var(--ar-text);
  letter-spacing: -0.02em;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
  word-break: keep-all;
}}
.ar-kpi-value.apr {{
  color: var(--ar-apr);
}}
.ar-kpi-sub {{
  font-size: 0.78rem;
  color: var(--ar-muted);
  margin-top: 0.32rem;
}}

/* Subtle scrollable tables */
.ar-table-wrap {{
  overflow-x: auto;
  border: 1px solid var(--ar-border);
  border-radius: 10px;
  background: var(--ar-card);
  margin: 0.5rem 0 0.75rem 0;
}}
.ar-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.875rem;
}}
.ar-table th {{
  text-align: left;
  padding: 0.6rem 0.8rem;
  background: var(--ar-surface2);
  color: var(--ar-muted);
  font-weight: 600;
  border-bottom: 1px solid var(--ar-border);
  white-space: nowrap;
}}
.ar-table td {{
  padding: 0.58rem 0.8rem;
  color: var(--ar-text);
  border-bottom: 1px solid var(--ar-border);
  font-variant-numeric: tabular-nums;
}}
.ar-table tr:last-child td {{
  border-bottom: none;
}}

/* Login credential box */
.ar-demo-card {{
  background: var(--ar-surface2);
  border: 1px solid var(--ar-border);
  border-radius: 12px;
  padding: 1.15rem 1.25rem;
}}
.ar-demo-kv {{
  background: var(--ar-card);
  border: 1px solid var(--ar-border);
  border-radius: 8px;
  padding: 0.55rem 0.8rem;
  margin-top: 0.45rem;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.88rem;
  color: var(--ar-text);
  word-break: break-all;
}}

/* Footer */
.ar-footer {{
  margin-top: 2rem;
  padding-top: 1rem;
  border-top: 1px solid var(--ar-border);
  font-size: 0.76rem;
  color: var(--ar-muted);
  line-height: 1.5;
}}

/* Responsive header tightening */
@media (max-width: 900px) {{
  .ar-brand-tag {{
    display: none;
  }}
}}
@media (prefers-reduced-motion: reduce) {{
  * {{
    transition: none !important;
    animation: none !important;
  }}
}}

/* Prevent whole-page horizontal scrolling */
html, body, .stApp {{
  overflow-x: hidden;
}}
</style>
"""


def render_brand_html(*, show_tagline: bool = True) -> str:
    svg = load_logo_svg()
    tagline = '<div class="ar-brand-tag">Understand · Compare · Decide</div>' if show_tagline else ""
    return (
        f'<div class="ar-brand">{svg}'
        f'<div><div class="ar-brand-name">AsliRate</div>{tagline}</div></div>'
    )


def render_stepper_html(active_stage: str) -> str:
    """Render Input -> Extract -> Validate -> Calculate -> Results stepper accurately.

    active_stage: 'input' | 'extract' | 'validate' | 'calculate' | 'results' | 'review'
    """
    steps = [
        ("input", "1", "Input"),
        ("extract", "2", "Extract"),
        ("validate", "3", "Validate"),
        ("calculate", "4", "Calculate"),
        ("results", "5", "Results"),
    ]
    order = {"input": 0, "extract": 1, "validate": 2, "review": 2, "calculate": 3, "results": 4}
    cur = order.get(active_stage, 0)
    parts: list[str] = ['<div class="ar-stepper" role="list" aria-label="Analysis progress">']
    for idx, (key, num, label) in enumerate(steps):
        if idx > 0:
            l_cls = "ar-step-line ar-step-line-done" if idx <= cur else "ar-step-line"
            parts.append(f'<div class="{l_cls}" aria-hidden="true"></div>')
        if active_stage == "results" and key == "results":
            cls = "ar-step ar-step-active"
            aria = ' aria-current="step"'
            glyph = "✓"
        elif idx < cur:
            cls = "ar-step ar-step-done"
            aria = ""
            glyph = "✓"
        elif idx == cur:
            cls = "ar-step ar-step-active"
            aria = ' aria-current="step"'
            glyph = num
        else:
            cls = "ar-step"
            aria = ""
            glyph = num
        parts.append(
            f'<div class="{cls}" role="listitem"{aria}>'
            f'<div class="ar-step-dot">{glyph}</div>'
            f'<div class="ar-step-label">{esc(label)}</div></div>'
        )
    parts.append("</div>")
    return "".join(parts)


def render_page_header_html(title: str, subtitle: str, *, active_stage: str | None = None) -> str:
    stepper = render_stepper_html(active_stage) if active_stage else ""
    return (
        f'<div class="ar-page-head">'
        f'<div><h1 class="ar-page-title">{esc(title)}</h1>'
        f'<div class="ar-page-sub">{esc(subtitle)}</div></div>'
        f"{stepper}</div>"
    )


def render_kpi_grid_html(cards: list[dict[str, str]]) -> str:
    parts = ['<div class="ar-kpi-grid">']
    for c in cards:
        val_cls = "ar-kpi-value apr" if c.get("accent") == "apr" else "ar-kpi-value"
        parts.append(
            f'<div class="ar-kpi-card">'
            f'<div class="ar-kpi-label">{esc(c["label"])}</div>'
            f'<div class="{val_cls}">{esc(c["value"])}</div>'
            f'<div class="ar-kpi-sub">{esc(c.get("sub", ""))}</div>'
            f"</div>"
        )
    parts.append("</div>")
    return "".join(parts)


def render_html_table(headers: list[str], rows: list[list[str]]) -> str:
    th = "".join(f"<th>{esc(h)}</th>" for h in headers)
    tr_list = []
    for r in rows:
        tds = "".join(f"<td>{esc(cell)}</td>" for cell in r)
        tr_list.append(f"<tr>{tds}</tr>")
    return (
        f'<div class="ar-table-wrap"><table class="ar-table">'
        f"<thead><tr>{th}</tr></thead><tbody>{''.join(tr_list)}</tbody></table></div>"
    )
