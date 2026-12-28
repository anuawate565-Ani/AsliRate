"""Centralized Light/Dark theme tokens, dotted canvas, and shared UI markup."""

from __future__ import annotations

from pathlib import Path

from ui.helpers import esc

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

TOKENS: dict[str, dict[str, str]] = {
    "light": {
        "canvas": "#FFFFFF",
        "card": "#FFFFFF",
        "surface2": "#F5F2FC",
        "hover": "#EFE9FB",
        "border": "#DFDBEB",
        "text": "#171629",
        "brand_ink": "#0C1C3B",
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
        "scrim": "rgba(12, 28, 59, 0.36)",
        "dot_color": "rgba(102, 56, 214, 0.10)",
        "wash_tl": "rgba(102, 56, 214, 0.04)",
        "wash_br": "rgba(3, 107, 137, 0.03)",
        "shadow": "0 1px 2px rgba(23, 22, 41, 0.04), 0 8px 24px rgba(96, 53, 201, 0.05)",
        "popover_shadow": "0 8px 28px rgba(12, 28, 59, 0.14), 0 1px 4px rgba(12, 28, 59, 0.08)",
    },
    "dark": {
        "canvas": "#0B0C10",
        "card": "#15161B",
        "surface2": "#1C1D24",
        "hover": "#262733",
        "border": "#30313B",
        "text": "#F5F5FA",
        "brand_ink": "#F5F5FA",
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
        "scrim": "rgba(5, 6, 10, 0.68)",
        "dot_color": "rgba(171, 152, 255, 0.10)",
        "wash_tl": "rgba(146, 120, 255, 0.12)",
        "wash_br": "rgba(86, 213, 250, 0.06)",
        "shadow": "0 1px 3px rgba(0, 0, 0, 0.45), 0 10px 30px rgba(0, 0, 0, 0.28)",
        "popover_shadow": "0 12px 36px rgba(0, 0, 0, 0.62), 0 2px 6px rgba(0, 0, 0, 0.42)",
    },
}


def load_logo_svg(theme: str = "light", *, tile: bool = False) -> str:
    if tile:
        p = ASSETS_DIR / "logo_mark.svg"
    elif theme == "dark":
        p = ASSETS_DIR / "logo_ar_dark.svg"
    else:
        p = ASSETS_DIR / "logo_mark_mono.svg"
    if p.exists():
        return p.read_text(encoding="utf-8")
    return ""


def build_theme_css(theme: str) -> str:
    """Return centralized stylesheet matching the Light/Dark reference images."""
    mode = "dark" if theme == "dark" else "light"
    t = TOKENS[mode]
    canvas_bg = (
        f"radial-gradient({t['dot_color']} 1px, transparent 1px)"
        if mode == "light"
        else (
            f"radial-gradient(62rem 34rem at 8% -4%, {t['wash_tl']}, transparent 60%),\n"
            f"    radial-gradient(48rem 30rem at 96% 100%, {t['wash_br']}, transparent 58%),\n"
            f"    radial-gradient({t['dot_color']} 1px, transparent 1px)"
        )
    )
    canvas_size = "18px 18px" if mode == "light" else "auto, auto, 18px 18px"
    return f"""
<style>
:root {{
  color-scheme: {mode} !important;
  --ar-canvas: {t['canvas']};
  --ar-card: {t['card']};
  --ar-surface2: {t['surface2']};
  --ar-hover: {t['hover']};
  --ar-border: {t['border']};
  --ar-text: {t['text']};
  --ar-brand-ink: {t['brand_ink']};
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
  --ar-scrim: {t['scrim']};
  --ar-shadow: {t['shadow']};
  --ar-popover-shadow: {t['popover_shadow']};
}}

/* Remove sidebar chrome completely — top navigation replaces it */
[data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {{
  display: none !important;
  width: 0 !important;
}}

/* Canvas: crisp white with faint lavender dots (light) or near-black with dots + violet glow (dark) */
html, body {{
  color-scheme: {mode} !important;
  background-color: var(--ar-canvas) !important;
  color: var(--ar-text) !important;
}}
.stApp,
[data-testid="stAppViewContainer"],
[data-testid="stMain"] {{
  color-scheme: {mode} !important;
  background-color: var(--ar-canvas) !important;
  background-image: {canvas_bg} !important;
  background-size: {canvas_size} !important;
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

/* Widget labels — guaranteed contrast across both themes regardless of OS color scheme */
[data-testid="stWidgetLabel"],
[data-testid="stWidgetLabel"] label,
[data-testid="stWidgetLabel"] p,
[data-testid="stWidgetLabel"] span {{
  color: var(--ar-text) !important;
}}

/* Streamlit 1.69 React Aria Selectbox / ComboBox / MultiSelect (closed field + search input + chevron/clear) */
[data-testid="stSelectbox"] .react-aria-ComboBox > [role="group"],
[data-testid="stMultiSelect"] .react-aria-ComboBox > [role="group"],
.react-aria-ComboBox > [role="group"],
.react-aria-Select > button,
[data-testid="stSelectbox"] [data-baseweb="select"] > div {{
  color-scheme: {mode} !important;
  background-color: var(--ar-surface2) !important;
  border: 1px solid var(--ar-border) !important;
  color: var(--ar-text) !important;
  border-radius: 10px !important;
  box-shadow: none !important;
}}
[data-testid="stSelectbox"] .react-aria-ComboBox > [role="group"]:hover,
[data-testid="stMultiSelect"] .react-aria-ComboBox > [role="group"]:hover,
.react-aria-ComboBox > [role="group"]:hover,
.react-aria-Select > button:hover {{
  border-color: var(--ar-active) !important;
}}
[data-testid="stSelectbox"] .react-aria-ComboBox > [role="group"]:focus-within,
[data-testid="stMultiSelect"] .react-aria-ComboBox > [role="group"]:focus-within,
.react-aria-ComboBox > [role="group"]:focus-within,
.react-aria-Select > button:focus-visible {{
  border-color: var(--ar-active) !important;
  box-shadow: 0 0 0 2px {t['wash_tl']} !important;
  outline: none !important;
}}
[data-testid="stSelectbox"] input[role="combobox"],
[data-testid="stMultiSelect"] input[role="combobox"],
.react-aria-ComboBox input[role="combobox"] {{
  color-scheme: {mode} !important;
  color: var(--ar-text) !important;
  -webkit-text-fill-color: var(--ar-text) !important;
  background-color: transparent !important;
  caret-color: var(--ar-active) !important;
}}
[data-testid="stSelectbox"] input[role="combobox"]::placeholder,
[data-testid="stMultiSelect"] input[role="combobox"]::placeholder,
.react-aria-ComboBox input[role="combobox"]::placeholder {{
  color: var(--ar-muted) !important;
  -webkit-text-fill-color: var(--ar-muted) !important;
  opacity: 0.9 !important;
}}
[data-testid="stSelectbox"] button,
[data-testid="stMultiSelect"] button,
.react-aria-ComboBox button {{
  color: var(--ar-muted) !important;
  background: transparent !important;
  border: none !important;
}}
[data-testid="stSelectbox"] button svg,
[data-testid="stMultiSelect"] button svg,
.react-aria-ComboBox button svg {{
  color: var(--ar-muted) !important;
  fill: var(--ar-muted) !important;
}}
[data-testid="stSelectbox"] button:hover,
[data-testid="stMultiSelect"] button:hover,
.react-aria-ComboBox button:hover {{
  color: var(--ar-text) !important;
  background-color: var(--ar-hover) !important;
}}
[data-testid="stSelectbox"] button:hover svg,
[data-testid="stMultiSelect"] button:hover svg,
.react-aria-ComboBox button:hover svg {{
  color: var(--ar-text) !important;
  fill: var(--ar-text) !important;
}}

/* Inputs, selects, textareas, toggles — guaranteed contrast in both themes (even when OS prefers opposite) */
[data-testid="stTextInputRootElement"],
[data-testid="stTextInputRootElement"] > div,
[data-testid="stNumberInputContainer"],
[data-testid="stNumberInputContainer"] > div,
[data-baseweb="input"],
[data-baseweb="input"] > div,
[data-baseweb="base-input"],
[data-baseweb="textarea"],
[data-baseweb="textarea"] > div,
[data-baseweb="select"] > div,
[data-baseweb="select"] > div > div {{
  color-scheme: {mode} !important;
  background-color: var(--ar-surface2) !important;
  border-color: var(--ar-border) !important;
  color: var(--ar-text) !important;
  border-radius: 10px !important;
}}
[data-baseweb="select"] > div:hover,
[data-baseweb="input"]:hover,
[data-baseweb="textarea"]:hover {{
  border-color: var(--ar-active) !important;
}}
[data-baseweb="select"] > div:focus-within,
[data-baseweb="input"]:focus-within,
[data-baseweb="textarea"]:focus-within {{
  border-color: var(--ar-active) !important;
  box-shadow: 0 0 0 2px {t['wash_tl']} !important;
}}
[data-baseweb="select"],
[data-baseweb="select"] *,
[data-baseweb="select"] span,
[data-baseweb="select"] div,
[data-baseweb="select"] input {{
  color: var(--ar-text) !important;
  -webkit-text-fill-color: var(--ar-text) !important;
  caret-color: var(--ar-active) !important;
}}
[data-baseweb="select"] input::placeholder {{
  color: var(--ar-muted) !important;
  -webkit-text-fill-color: var(--ar-muted) !important;
  opacity: 0.9 !important;
}}
[data-baseweb="select"] svg {{
  color: var(--ar-muted) !important;
  fill: var(--ar-muted) !important;
}}
[data-baseweb="select"] [data-baseweb="tag"],
[data-baseweb="select"] [data-baseweb="tag"] * {{
  background-color: var(--ar-hover) !important;
  color: var(--ar-text) !important;
  -webkit-text-fill-color: var(--ar-text) !important;
}}
[data-testid="stTextInputRootElement"] input,
[data-baseweb="input"] input,
[data-baseweb="base-input"] input,
[data-baseweb="textarea"] textarea,
[data-testid="stTextInput"] input,
[data-testid="stNumberInput"] input,
[role="dialog"] input,
[role="dialog"] textarea {{
  color-scheme: {mode} !important;
  color: var(--ar-text) !important;
  -webkit-text-fill-color: var(--ar-text) !important;
  background-color: transparent !important;
  caret-color: var(--ar-active) !important;
}}
[data-baseweb="input"] input::placeholder,
[data-baseweb="textarea"] textarea::placeholder,
[role="dialog"] input::placeholder,
[role="dialog"] textarea::placeholder {{
  color: var(--ar-muted) !important;
  -webkit-text-fill-color: var(--ar-muted) !important;
  opacity: 0.9 !important;
}}
/* Built-in password visibility eye button & input action buttons */
[data-baseweb="input"] button,
[data-testid="stTextInput"] button,
[data-testid="stTextInputRootElement"] button,
[data-testid="stNumberInputContainer"] button {{
  color: var(--ar-muted) !important;
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
  border-radius: 6px !important;
}}
[data-baseweb="input"] button svg,
[data-testid="stTextInput"] button svg,
[data-testid="stTextInputRootElement"] button svg,
[data-testid="stNumberInputContainer"] button svg {{
  color: var(--ar-muted) !important;
  fill: var(--ar-muted) !important;
}}
[data-baseweb="input"] button:hover,
[data-testid="stTextInput"] button:hover,
[data-testid="stTextInputRootElement"] button:hover,
[data-testid="stNumberInputContainer"] button:hover {{
  color: var(--ar-text) !important;
  background: var(--ar-hover) !important;
}}
[data-baseweb="input"] button:hover svg,
[data-testid="stTextInput"] button:hover svg {{
  color: var(--ar-text) !important;
  fill: var(--ar-text) !important;
}}
/* Toggle & checkbox tracks visible in both Light & Dark modes */
[data-baseweb="checkbox"] > div:first-child {{
  background-color: var(--ar-border) !important;
  border: 1px solid var(--ar-muted) !important;
}}
[data-baseweb="checkbox"] input:checked + div {{
  background-color: var(--ar-primary) !important;
  border-color: var(--ar-primary) !important;
}}
[data-baseweb="checkbox"] label,
[data-baseweb="checkbox"] span {{
  color: var(--ar-text) !important;
}}

/* Overlay portals (React Aria + Base Web dropdowns, popovers, listboxes, menus, tooltips, calendars, toasts) */
#stFloatingOverlayPortal,
[data-st-overlay-root="true"],
.react-aria-Popover,
[data-baseweb="layer"],
[data-baseweb="popover"],
[data-baseweb="popover"] > div,
[data-baseweb="popover"] > div > div,
[data-testid="stPopoverBody"],
[data-testid="stPopoverBody"] > div,
[data-baseweb="menu"],
[data-baseweb="select-popover"],
ul[role="listbox"],
div[role="listbox"],
[data-baseweb="calendar"],
[data-baseweb="datepicker"],
[role="tooltip"] {{
  color-scheme: {mode} !important;
}}
.react-aria-Popover,
[data-baseweb="popover"],
[data-baseweb="popover"] > div,
[data-baseweb="popover"] > div > div,
[data-testid="stPopoverBody"],
[data-testid="stPopoverBody"] > div,
[data-baseweb="menu"],
[data-baseweb="select-popover"],
ul[role="listbox"],
div[role="listbox"],
[data-baseweb="calendar"],
[data-baseweb="datepicker"],
[role="tooltip"] {{
  background-color: var(--ar-card) !important;
  color: var(--ar-text) !important;
  border-color: var(--ar-border) !important;
}}
/* React Aria dropdown listbox container + scrollbar */
[data-react-aria-top-layer="true"] > div,
div[role="listbox"],
ul[role="listbox"] {{
  background-color: var(--ar-card) !important;
  color: var(--ar-text) !important;
  border-radius: 12px !important;
}}
[data-react-aria-top-layer="true"] > div:has([role="listbox"]) {{
  border: 1px solid var(--ar-border) !important;
  box-shadow: var(--ar-popover-shadow) !important;
  overflow: hidden !important;
}}
[data-baseweb="popover"],
[data-testid="stPopoverBody"],
.react-aria-Popover {{
  border: 1px solid var(--ar-border) !important;
  border-radius: 12px !important;
  box-shadow: var(--ar-popover-shadow) !important;
  overflow: hidden !important;
}}
[data-baseweb="menu"],
ul[role="listbox"],
div[role="listbox"] {{
  background-color: var(--ar-card) !important;
  color: var(--ar-text) !important;
  border: none !important;
  padding: 0.25rem !important;
  scrollbar-color: var(--ar-border) var(--ar-card) !important;
}}
[data-baseweb="menu"] li,
ul[role="listbox"] li,
div[role="listbox"] [role="option"],
[data-baseweb="menu"] [role="option"] {{
  background-color: var(--ar-card) !important;
  color: var(--ar-text) !important;
  border-radius: 8px !important;
}}
[data-baseweb="menu"] li *,
ul[role="listbox"] li *,
div[role="listbox"] [role="option"] *,
[data-baseweb="menu"] [role="option"] * {{
  color: var(--ar-text) !important;
}}
[data-baseweb="menu"] li:hover,
ul[role="listbox"] li:hover,
ul[role="listbox"] li[aria-highlighted="true"],
div[role="listbox"] [role="option"]:hover,
div[role="listbox"] [role="option"][aria-highlighted="true"],
div[role="listbox"] [role="option"][data-hovered="true"],
div[role="listbox"] [role="option"][data-focused="true"],
[data-baseweb="menu"] [role="option"]:hover,
[data-baseweb="menu"] [role="option"][aria-highlighted="true"] {{
  background-color: var(--ar-hover) !important;
  color: var(--ar-text) !important;
}}
ul[role="listbox"] li[aria-selected="true"],
div[role="listbox"] [role="option"][aria-selected="true"],
div[role="listbox"] [role="option"][data-selected="true"],
[data-baseweb="menu"] [role="option"][aria-selected="true"] {{
  background-color: var(--ar-surface2) !important;
  color: var(--ar-active) !important;
  font-weight: 600 !important;
}}
ul[role="listbox"] li[aria-selected="true"] *,
div[role="listbox"] [role="option"][aria-selected="true"] *,
div[role="listbox"] [role="option"][data-selected="true"] *,
[data-baseweb="menu"] [role="option"][aria-selected="true"] * {{
  color: var(--ar-active) !important;
}}
[data-baseweb="menu"] [aria-disabled="true"],
ul[role="listbox"] li[aria-disabled="true"],
div[role="listbox"] [role="option"][aria-disabled="true"] {{
  color: var(--ar-muted) !important;
  background-color: var(--ar-card) !important;
}}
div[role="listbox"] [data-rac][data-empty="true"],
[data-react-aria-top-layer="true"] [role="presentation"] {{
  color: var(--ar-muted) !important;
  background-color: var(--ar-card) !important;
}}
/* Streamlit Toast notifications — follow active app theme regardless of OS preference */
[data-testid="stToastContainer"] [data-testid="stToast"],
[data-testid="stToast"] {{
  color-scheme: {mode} !important;
  background-color: var(--ar-card) !important;
  color: var(--ar-text) !important;
  border: 1px solid var(--ar-border) !important;
  border-radius: 12px !important;
  box-shadow: var(--ar-popover-shadow) !important;
}}
[data-testid="stToast"] p,
[data-testid="stToast"] span,
[data-testid="stToast"] div,
[data-testid="stToast"] [data-testid="stToastText"] * {{
  color: var(--ar-text) !important;
}}
[data-testid="stToast"] button {{
  color: var(--ar-muted) !important;
  background: transparent !important;
}}
[data-testid="stToast"] button:hover {{
  color: var(--ar-text) !important;
  background: var(--ar-hover) !important;
}}
[data-testid="stToast"] button svg {{
  color: var(--ar-muted) !important;
  fill: var(--ar-muted) !important;
}}
[data-baseweb="menu"]::-webkit-scrollbar,
ul[role="listbox"]::-webkit-scrollbar,
div[role="listbox"]::-webkit-scrollbar {{
  width: 8px;
  height: 8px;
}}
[data-baseweb="menu"]::-webkit-scrollbar-track,
ul[role="listbox"]::-webkit-scrollbar-track,
div[role="listbox"]::-webkit-scrollbar-track {{
  background: var(--ar-card);
}}
[data-baseweb="menu"]::-webkit-scrollbar-thumb,
ul[role="listbox"]::-webkit-scrollbar-thumb,
div[role="listbox"]::-webkit-scrollbar-thumb {{
  background: var(--ar-border);
  border-radius: 999px;
}}
/* Account popover content & buttons */
[data-testid="stPopoverBody"] p,
[data-testid="stPopoverBody"] span,
[data-testid="stPopoverBody"] label,
[data-testid="stPopoverBody"] div {{
  color: var(--ar-text);
}}
[data-testid="stPopoverBody"] [data-testid="stCaptionContainer"],
[data-testid="stPopoverBody"] [data-testid="stCaptionContainer"] * {{
  color: var(--ar-muted) !important;
}}
[data-testid="stPopoverBody"] button[kind="secondary"],
[data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondary"] {{
  background-color: var(--ar-surface2) !important;
  color: var(--ar-text) !important;
  border: 1px solid var(--ar-border) !important;
}}
[data-testid="stPopoverBody"] button[kind="secondary"]:hover,
[data-testid="stPopoverBody"] button[data-testid="stBaseButton-secondary"]:hover {{
  background-color: var(--ar-hover) !important;
  border-color: var(--ar-active) !important;
}}

/* File uploader dropzone follows active app theme */
[data-testid="stFileUploaderDropzone"] {{
  background-color: var(--ar-surface2) !important;
  border: 1.5px dashed var(--ar-border) !important;
  border-radius: 12px !important;
  color: var(--ar-text) !important;
}}
[data-testid="stFileUploaderDropzone"] * {{
  color: var(--ar-text) !important;
}}
[data-testid="stFileUploaderDropzone"] small,
[data-testid="stFileUploaderDropzone"] [data-testid="stFileUploaderDropzoneInstructions"] span:last-child {{
  color: var(--ar-muted) !important;
}}

/* Dialogs & modals (Ask about this offer, Confirm deletion, Clear session history) */
[data-baseweb="modal"],
[data-testid="stDialog"] {{
  color-scheme: {mode} !important;
}}
[data-baseweb="modal"] > div:first-child,
dialog::backdrop,
[data-testid="stDialog"]::backdrop {{
  background-color: var(--ar-scrim) !important;
}}
[role="dialog"],
[data-baseweb="modal"] [role="dialog"],
[data-testid="stDialog"] [role="dialog"] {{
  color-scheme: {mode} !important;
  background-color: var(--ar-card) !important;
  color: var(--ar-text) !important;
  border: 1px solid var(--ar-border) !important;
  border-radius: 14px !important;
  box-shadow: var(--ar-popover-shadow) !important;
}}
[role="dialog"] h1,
[role="dialog"] h2,
[role="dialog"] h3,
[role="dialog"] h4,
[role="dialog"] p,
[role="dialog"] label,
[role="dialog"] li,
[role="dialog"] [data-testid="stMarkdownContainer"],
[role="dialog"] [data-testid="stMarkdownContainer"] * {{
  color: var(--ar-text);
}}
[role="dialog"] [data-testid="stDialogHeader"],
[role="dialog"] header {{
  background-color: var(--ar-card) !important;
  color: var(--ar-text) !important;
  border-bottom: 1px solid var(--ar-border) !important;
}}
[role="dialog"] [data-testid="stCaptionContainer"],
[role="dialog"] [data-testid="stCaptionContainer"] * {{
  color: var(--ar-muted) !important;
}}
/* Dialog close button */
[role="dialog"] button[aria-label="Close"],
[role="dialog"] button[aria-label="close"],
[role="dialog"] [data-testid="stDialogCloseButton"] button,
[data-baseweb="modal"] button[aria-label="Close"] {{
  background: transparent !important;
  color: var(--ar-muted) !important;
  border: 1px solid transparent !important;
  border-radius: 8px !important;
}}
[role="dialog"] button[aria-label="Close"] svg,
[role="dialog"] button[aria-label="close"] svg,
[data-baseweb="modal"] button[aria-label="Close"] svg {{
  color: var(--ar-muted) !important;
  fill: var(--ar-muted) !important;
}}
[role="dialog"] button[aria-label="Close"]:hover,
[role="dialog"] button[aria-label="close"]:hover,
[data-baseweb="modal"] button[aria-label="Close"]:hover {{
  background: var(--ar-hover) !important;
  color: var(--ar-text) !important;
  border-color: var(--ar-border) !important;
}}
[role="dialog"] button[aria-label="Close"]:hover svg,
[data-baseweb="modal"] button[aria-label="Close"]:hover svg {{
  color: var(--ar-text) !important;
  fill: var(--ar-text) !important;
}}
/* Dialog chat messages & suggested question buttons */
[data-testid="stChatMessage"],
[role="dialog"] [data-testid="stChatMessage"] {{
  background-color: var(--ar-surface2) !important;
  border: 1px solid var(--ar-border) !important;
  border-radius: 12px !important;
  color: var(--ar-text) !important;
}}
[role="dialog"] button[kind="secondary"],
[role="dialog"] button[data-testid="stBaseButton-secondary"],
[role="dialog"] button[data-testid="stBaseButton-secondaryFormSubmit"] {{
  background-color: var(--ar-surface2) !important;
  color: var(--ar-text) !important;
  border: 1px solid var(--ar-border) !important;
}}
[role="dialog"] button[kind="secondary"]:hover,
[role="dialog"] button[data-testid="stBaseButton-secondary"]:hover,
[role="dialog"] button[data-testid="stBaseButton-secondaryFormSubmit"]:hover {{
  background-color: var(--ar-hover) !important;
  border-color: var(--ar-active) !important;
  color: var(--ar-text) !important;
}}
[role="dialog"] [data-testid="stForm"] {{
  background-color: var(--ar-card) !important;
  border-color: var(--ar-border) !important;
}}
/* Keep dialog alerts distinct & high-contrast */
[role="dialog"] [data-testid="stAlert"] {{
  background-color: var(--ar-surface2) !important;
  border-color: var(--ar-border) !important;
}}

/* Streamlit alert boxes — force readable foreground/background per theme */
[data-testid="stAlert"] {{
  border-radius: 10px !important;
  border: 1px solid var(--ar-border) !important;
}}
[data-testid="stAlert"] * {{
  color: var(--ar-text) !important;
}}

/* Expanders (incl. Rename analysis) — keep title & chevron visible in rest, hover, focus, open */
[data-testid="stExpander"] details {{
  color-scheme: {mode} !important;
  background-color: var(--ar-card) !important;
  border: 1px solid var(--ar-border) !important;
  border-radius: 10px !important;
  overflow: hidden;
}}
[data-testid="stExpander"] details > summary {{
  background-color: var(--ar-surface2) !important;
  color: var(--ar-text) !important;
  padding: 0.55rem 0.85rem !important;
  border-radius: 9px !important;
  transition: background-color 0.14s ease, color 0.14s ease;
}}
[data-testid="stExpander"] details > summary:hover {{
  background-color: var(--ar-hover) !important;
  color: var(--ar-text) !important;
}}
[data-testid="stExpander"] details > summary:focus-visible {{
  outline: 2px solid var(--ar-active) !important;
  outline-offset: -2px !important;
  background-color: var(--ar-hover) !important;
}}
[data-testid="stExpander"] details[open] > summary {{
  background-color: var(--ar-surface2) !important;
  color: var(--ar-active) !important;
  border-bottom: 1px solid var(--ar-border) !important;
  border-radius: 9px 9px 0 0 !important;
}}
[data-testid="stExpander"] details > summary p,
[data-testid="stExpander"] details > summary span,
[data-testid="stExpander"] details > summary div {{
  color: var(--ar-text) !important;
}}
[data-testid="stExpander"] details[open] > summary p,
[data-testid="stExpander"] details[open] > summary span {{
  color: var(--ar-active) !important;
  font-weight: 600 !important;
}}
[data-testid="stExpander"] details > summary svg,
[data-testid="stExpander"] details > summary [data-testid="stIconMaterial"] {{
  color: var(--ar-text) !important;
  fill: var(--ar-text) !important;
}}
[data-testid="stExpander"] details[open] > summary svg,
[data-testid="stExpander"] details[open] > summary [data-testid="stIconMaterial"] {{
  color: var(--ar-active) !important;
  fill: var(--ar-active) !important;
}}
[data-testid="stExpanderDetails"] {{
  background-color: var(--ar-card) !important;
  color: var(--ar-text) !important;
  padding: 0.75rem 0.9rem !important;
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

/* Brand mark block — Option 01 AR monogram + single AsliRate wordmark */
.ar-brand {{
  display: flex;
  align-items: center;
  gap: 0.55rem;
  line-height: 1.05;
  padding: 0.1rem 0;
  min-width: 0;
}}
.ar-brand svg {{
  width: 44px;
  height: 28px;
  flex-shrink: 0;
  display: block;
}}
.ar-brand-name {{
  font-weight: 650;
  font-size: 1.12rem;
  color: var(--ar-brand-ink);
  letter-spacing: -0.025em;
  white-space: nowrap;
}}
.ar-brand-tag {{
  font-size: 0.66rem;
  color: var(--ar-muted);
  white-space: nowrap;
  margin-top: 0.08rem;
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

/* Responsive header & stepper tightening */
@media (max-width: 900px) {{
  .ar-brand-tag {{
    display: none;
  }}
}}
@media (max-width: 560px) {{
  .ar-stepper {{
    gap: 0.25rem;
    flex-wrap: nowrap;
    width: 100%;
    justify-content: space-between;
  }}
  .ar-step {{
    min-width: 44px;
  }}
  .ar-step-line {{
    flex: 1 1 auto;
    width: auto;
    min-width: 6px;
  }}
  .ar-step-label {{
    font-size: 0.64rem;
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


def render_brand_html(*, show_tagline: bool = True, theme: str = "light") -> str:
    svg = load_logo_svg(theme="dark" if theme == "dark" else "light")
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
