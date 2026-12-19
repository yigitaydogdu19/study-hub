"""Babader-inspired dark/light theme tokens and comprehensive high-contrast Streamlit CSS."""

from __future__ import annotations

import streamlit as st

PALETTES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#0D1117",
        "sidebar_bg": "#111827",
        "surface": "#161E2E",
        "surface_alt": "#1E293B",
        "input_bg": "#1E293B",
        "input_bg_alt": "#273449",
        "input_text": "#F8FAFC",
        "placeholder": "#94A3B8",
        "input_border": "#334155",
        "border": "#293548",
        "border_strong": "#475569",
        "option_hover": "#273449",
        "option_selected": "#334155",
        "chip_bg": "#334155",
        "chip_text": "#F8FAFC",
        "text": "#F8FAFC",
        "text_muted": "#94A3B8",
        "accent": "#E6A844",
        "accent_soft": "rgba(230, 168, 68, 0.16)",
        "accent_text": "#F7C97B",
        "again": "#EF5350",
        "again_soft": "rgba(239, 83, 80, 0.16)",
        "hard": "#F59E0B",
        "hard_soft": "rgba(245, 158, 11, 0.16)",
        "good": "#22C55E",
        "good_soft": "rgba(34, 197, 94, 0.16)",
        "easy": "#3B82F6",
        "easy_soft": "rgba(59, 130, 246, 0.16)",
        "pill_bg": "#1E293B",
        "shadow": "0 10px 30px rgba(0, 0, 0, 0.35)",
    },
    "light": {
        "bg": "#F6F5F0",
        "sidebar_bg": "#EFECE5",
        "surface": "#FFFFFF",
        "surface_alt": "#F8FAFC",
        "input_bg": "#FFFFFF",
        "input_bg_alt": "#F8FAFC",
        "input_text": "#111827",
        "placeholder": "#6B7280",
        "input_border": "#CBD5E1",
        "border": "#DCE0E6",
        "border_strong": "#94A3B8",
        "option_hover": "#F1F5F9",
        "option_selected": "#E2E8F0",
        "chip_bg": "#E2E8F0",
        "chip_text": "#111827",
        "text": "#111827",
        "text_muted": "#4B5563",
        "accent": "#B7791F",
        "accent_soft": "rgba(183, 121, 31, 0.12)",
        "accent_text": "#8C5A12",
        "again": "#DC2626",
        "again_soft": "rgba(220, 38, 38, 0.10)",
        "hard": "#D97706",
        "hard_soft": "rgba(217, 119, 6, 0.12)",
        "good": "#16A34A",
        "good_soft": "rgba(22, 163, 74, 0.12)",
        "easy": "#2563EB",
        "easy_soft": "rgba(37, 99, 235, 0.12)",
        "pill_bg": "#F1F5F9",
        "shadow": "0 8px 24px rgba(17, 24, 39, 0.07)",
    },
}


def get_palette(theme_name: str) -> dict[str, str]:
    """Return palette tokens for 'dark' or 'light' theme."""
    return PALETTES["light"] if theme_name == "light" else PALETTES["dark"]


def apply_theme(theme_name: str) -> dict[str, str]:
    """Inject babader-inspired dark/light CSS with strict button, input & selectbox contrast."""
    p = get_palette(theme_name)
    color_scheme = "light" if theme_name == "light" else "dark"
    css = f"""
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

      :root {{
        color-scheme: {color_scheme};
        --sh-bg: {p['bg']};
        --sh-sidebar: {p['sidebar_bg']};
        --sh-surface: {p['surface']};
        --sh-surface-alt: {p['surface_alt']};
        --sh-input-bg: {p['input_bg']};
        --sh-input-bg-alt: {p['input_bg_alt']};
        --sh-input-text: {p['input_text']};
        --sh-placeholder: {p['placeholder']};
        --sh-input-border: {p['input_border']};
        --sh-border: {p['border']};
        --sh-border-strong: {p['border_strong']};
        --sh-option-hover: {p['option_hover']};
        --sh-option-selected: {p['option_selected']};
        --sh-chip-bg: {p['chip_bg']};
        --sh-chip-text: {p['chip_text']};
        --sh-text: {p['text']};
        --sh-muted: {p['text_muted']};
        --sh-accent: {p['accent']};
        --sh-accent-soft: {p['accent_soft']};
        --sh-accent-text: {p['accent_text']};
        --sh-again: {p['again']};
        --sh-again-soft: {p['again_soft']};
        --sh-hard: {p['hard']};
        --sh-hard-soft: {p['hard_soft']};
        --sh-good: {p['good']};
        --sh-good-soft: {p['good_soft']};
        --sh-easy: {p['easy']};
        --sh-easy-soft: {p['easy_soft']};
        --sh-pill-bg: {p['pill_bg']};
        --sh-shadow: {p['shadow']};
      }}

      html, body, [data-testid="stAppViewContainer"], .stApp, [data-testid="stMain"] {{
        background-color: var(--sh-bg) !important;
        color: var(--sh-text) !important;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
      }}

      [data-testid="stHeader"], [data-testid="stToolbar"] {{
        background-color: transparent !important;
        color: var(--sh-text) !important;
      }}

      [data-testid="stBottom"], [data-testid="stBottomBlockContainer"] {{
        background-color: var(--sh-bg) !important;
        color: var(--sh-text) !important;
      }}

      [data-testid="stSidebar"] {{
        background-color: var(--sh-sidebar) !important;
        border-right: 1px solid var(--sh-border) !important;
      }}
      [data-testid="stSidebarContent"],
      [data-testid="stSidebarUserContent"] {{
        padding-top: 0.75rem !important;
        padding-bottom: 0.85rem !important;
      }}
      [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{
        gap: 0.38rem !important;
      }}
      [data-testid="stSidebar"] hr {{
        margin: 0.28rem 0 !important;
        border-color: var(--sh-border) !important;
      }}
      [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {{
        margin-bottom: 0 !important;
      }}

      [data-testid="stSidebar"] p,
      [data-testid="stSidebar"] label,
      [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {{
        color: var(--sh-text) !important;
      }}

      .block-container {{
        padding-top: 2.2rem !important;
        padding-bottom: 1.2rem !important;
        padding-left: 1.5rem !important;
        padding-right: 1.5rem !important;
        max-width: 1080px !important;
        margin-left: auto !important;
        margin-right: auto !important;
      }}
      [data-testid="stMain"] [data-testid="stVerticalBlock"] {{
        gap: 0.48rem !important;
      }}
      [data-testid="stWidgetLabel"] {{
        margin-bottom: 0.12rem !important;
        min-height: 0 !important;
      }}

      h1, h2, h3, h4, h5, h6 {{
        color: var(--sh-text) !important;
        letter-spacing: -0.02em;
      }}

      p, li, label, .stMarkdown, [data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label {{
        color: var(--sh-text) !important;
      }}

      [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p, small {{
        color: var(--sh-muted) !important;
      }}

      /* Compact brand header in sidebar */
      .sh-brand {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 0.15rem 0 0.45rem 0;
        border-bottom: 1px solid var(--sh-border);
        margin-bottom: 0.15rem;
      }}
      .sh-brand-title {{
        font-size: 1.04rem;
        font-weight: 700;
        letter-spacing: -0.02em;
        color: var(--sh-text);
      }}
      .sh-brand-sub {{
        font-size: 0.7rem;
        color: var(--sh-muted);
        font-family: 'JetBrains Mono', monospace;
        margin-top: 1px;
      }}

      /* Page header */
      .sh-page-header {{
        display: flex;
        align-items: flex-end;
        justify-content: space-between;
        gap: 0.75rem;
        margin-bottom: 0.35rem;
        padding-bottom: 0.42rem;
        border-bottom: 1px solid var(--sh-border);
      }}
      .sh-page-title {{
        font-size: 1.32rem;
        font-weight: 700;
        margin: 0;
        line-height: 1.18;
        color: var(--sh-text);
      }}
      .sh-page-sub {{
        font-size: 0.82rem;
        color: var(--sh-muted);
        margin: 0.15rem 0 0 0;
      }}

      /* Compact KPI Metric Strip */
      .sh-kpi-grid {{
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 0.55rem;
        margin-bottom: 0.35rem;
      }}
      @media (max-width: 768px) {{
        .sh-kpi-grid {{
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }}
      }}
      .sh-kpi-card {{
        background: var(--sh-surface);
        border: 1px solid var(--sh-border);
        border-radius: 9px;
        padding: 0.48rem 0.75rem;
      }}
      .sh-kpi-label {{
        font-size: 0.68rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: var(--sh-muted);
      }}
      .sh-kpi-value {{
        font-size: 1.22rem;
        font-weight: 700;
        color: var(--sh-text);
        margin-top: 0.08rem;
        font-variant-numeric: tabular-nums;
      }}
      .sh-kpi-sub {{
        font-size: 0.71rem;
        color: var(--sh-muted);
        margin-top: 0.04rem;
      }}

      /* High-contrast Flashcard Stage */
      .sh-flashcard {{
        background: var(--sh-surface);
        border: 1px solid var(--sh-border-strong);
        border-radius: 13px;
        padding: 1rem 1.3rem;
        min-height: 200px;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        box-shadow: var(--sh-shadow);
        cursor: pointer;
        transition: border-color 140ms ease, transform 140ms ease;
        user-select: text;
        margin-bottom: 0.25rem;
      }}
      .sh-flashcard:hover {{
        border-color: var(--sh-accent);
      }}
      .sh-card-top {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 0.4rem;
        margin-bottom: 0.55rem;
      }}
      .sh-pill-row {{
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.38rem;
      }}
      .sh-pill {{
        display: inline-flex;
        align-items: center;
        padding: 0.18rem 0.56rem;
        border-radius: 999px;
        font-size: 0.73rem;
        font-weight: 600;
        font-family: 'JetBrains Mono', monospace;
        background: var(--sh-pill-bg);
        color: var(--sh-text);
        border: 1px solid var(--sh-border);
      }}
      .sh-pill-accent {{
        background: var(--sh-accent-soft);
        color: var(--sh-accent-text);
        border-color: transparent;
      }}
      .sh-pill-again {{
        background: var(--sh-again-soft);
        color: var(--sh-again);
        border-color: transparent;
      }}
      .sh-pill-hard {{
        background: var(--sh-hard-soft);
        color: var(--sh-hard);
        border-color: transparent;
      }}
      .sh-pill-good {{
        background: var(--sh-good-soft);
        color: var(--sh-good);
        border-color: transparent;
      }}
      .sh-counter {{
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.76rem;
        color: var(--sh-muted);
      }}

      .sh-card-center {{
        text-align: center;
        padding: 0.85rem 0.5rem;
      }}
      .sh-term {{
        font-size: 2rem;
        font-weight: 700;
        letter-spacing: -0.03em;
        color: var(--sh-text);
        line-height: 1.18;
        margin-bottom: 0.45rem;
      }}
      .sh-front-meaning {{
        font-size: 1rem;
        color: var(--sh-muted);
        max-width: 720px;
        margin: 0 auto 0.75rem auto;
        line-height: 1.48;
      }}
      .sh-tr-meaning {{
        font-size: 1.24rem;
        font-weight: 700;
        color: var(--sh-accent-text);
        margin-bottom: 0.6rem;
        line-height: 1.32;
      }}
      .sh-term-course {{
        font-size: 1.32rem;
        font-weight: 600;
        color: var(--sh-text);
        line-height: 1.38;
      }}
      .sh-flip-hint {{
        margin-top: 0.55rem;
        font-size: 0.8rem;
        color: var(--sh-muted);
      }}

      .sh-back-body {{
        padding: 0.15rem 0 0.35rem 0;
      }}
      .sh-back-term {{
        font-size: 1.25rem;
        font-weight: 700;
        color: var(--sh-text);
        margin-bottom: 0.35rem;
      }}
      .sh-section-label {{
        font-size: 0.68rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: var(--sh-muted);
        margin-top: 0.5rem;
        margin-bottom: 0.18rem;
      }}
      .sh-meaning {{
        font-size: 1.02rem;
        line-height: 1.45;
        color: var(--sh-text);
        font-weight: 500;
      }}
      .sh-example-box {{
        margin-top: 0.3rem;
        padding: 0.52rem 0.78rem;
        border-left: 3px solid var(--sh-accent);
        background: var(--sh-surface-alt);
        border-radius: 0 8px 8px 0;
        font-size: 0.92rem;
        line-height: 1.45;
        color: var(--sh-text);
      }}
      .sh-notes-text {{
        font-size: 0.84rem;
        color: var(--sh-muted);
        line-height: 1.42;
      }}

      .sh-card-footer {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 0.45rem;
        padding-top: 0.55rem;
        border-top: 1px solid var(--sh-border);
        margin-top: 0.55rem;
        font-size: 0.74rem;
        color: var(--sh-muted);
      }}
      .sh-kbd {{
        display: inline-block;
        padding: 0.08rem 0.36rem;
        border: 1px solid var(--sh-border-strong);
        border-radius: 4px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.7rem;
        color: var(--sh-text);
        background: var(--sh-surface-alt);
      }}

      .sh-panel {{
        background: var(--sh-surface);
        border: 1px solid var(--sh-border);
        border-radius: 10px;
        padding: 1rem 1.15rem;
        margin-bottom: 0.85rem;
      }}
      .sh-account-email {{
        background: var(--sh-surface-alt);
        border: 1px solid var(--sh-border);
        border-radius: 7px;
        padding: 0.38rem 0.55rem;
        font-size: 0.78rem;
        font-weight: 500;
        color: var(--sh-text);
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        margin-bottom: 0.3rem;
      }}
      .sh-auth-header {{
        text-align: center;
        padding: 0.25rem 0 0.75rem 0;
        border-bottom: 1px solid var(--sh-border);
        margin-bottom: 0.65rem;
      }}
      .sh-auth-title {{
        font-size: 1.4rem;
        font-weight: 700;
        letter-spacing: -0.02em;
        color: var(--sh-text);
        margin: 0;
      }}
      .sh-auth-sub {{
        font-size: 0.84rem;
        color: var(--sh-muted);
        margin: 0.28rem 0 0 0;
      }}
      .sh-col-spacer {{
        height: 1.48rem;
        line-height: 1.48rem;
        margin: 0;
        padding: 0;
        user-select: none;
      }}

      /* ================================================================
         ALL BUTTONS (Main + Sidebar + Tooltip-Wrapped + Download + Form)
         High-contrast override for Streamlit 1.50+ data-testid structure
         ================================================================ */
      [data-testid="stButton"] button,
      [data-testid="stDownloadButton"] button,
      [data-testid="stFormSubmitButton"] button,
      [data-testid="stTooltipHoverTarget"] button,
      button[data-testid="stBaseButton-secondary"],
      button[data-testid="stBaseButton-secondaryFormSubmit"],
      [data-testid="stBaseButton-secondary"],
      [data-testid="stBaseButton-secondaryFormSubmit"],
      .stButton button,
      .stDownloadButton button,
      .stFormSubmitButton button {{
        background-color: var(--sh-input-bg) !important;
        background-image: none !important;
        color: var(--sh-input-text) !important;
        border: 1px solid var(--sh-border-strong) !important;
        border-radius: 8px !important;
        font-weight: 600 !important;
        font-size: 0.84rem !important;
        padding: 0.42rem 0.72rem !important;
        transition: border-color 120ms ease, background-color 120ms ease !important;
      }}
      [data-testid="stButton"] button *,
      [data-testid="stDownloadButton"] button *,
      [data-testid="stFormSubmitButton"] button *,
      [data-testid="stTooltipHoverTarget"] button *,
      button[data-testid="stBaseButton-secondary"] *,
      button[data-testid="stBaseButton-secondaryFormSubmit"] *,
      [data-testid="stBaseButton-secondary"] *,
      [data-testid="stBaseButton-secondaryFormSubmit"] * {{
        color: var(--sh-input-text) !important;
        fill: var(--sh-input-text) !important;
      }}
      [data-testid="stButton"] button:hover,
      [data-testid="stDownloadButton"] button:hover,
      [data-testid="stFormSubmitButton"] button:hover,
      [data-testid="stTooltipHoverTarget"] button:hover,
      button[data-testid="stBaseButton-secondary"]:hover,
      button[data-testid="stBaseButton-secondaryFormSubmit"]:hover {{
        border-color: var(--sh-accent) !important;
        background-color: var(--sh-input-bg-alt) !important;
        color: var(--sh-input-text) !important;
      }}

      /* Primary Buttons (including tooltip-wrapped primary buttons) */
      [data-testid="stTooltipHoverTarget"] button[data-testid="stBaseButton-primary"],
      [data-testid="stTooltipHoverTarget"] button[kind="primary"],
      button[data-testid="stBaseButton-primary"],
      button[data-testid="stBaseButton-primaryFormSubmit"],
      [data-testid="stBaseButton-primary"],
      [data-testid="stBaseButton-primaryFormSubmit"],
      [data-testid="stButton"] button[kind="primary"],
      [data-testid="stDownloadButton"] button[kind="primary"],
      [data-testid="stFormSubmitButton"] button[kind="primary"] {{
        background-color: var(--sh-accent) !important;
        background-image: none !important;
        color: #111827 !important;
        border: 1px solid var(--sh-accent) !important;
      }}
      [data-testid="stTooltipHoverTarget"] button[data-testid="stBaseButton-primary"] *,
      [data-testid="stTooltipHoverTarget"] button[kind="primary"] *,
      button[data-testid="stBaseButton-primary"] *,
      button[data-testid="stBaseButton-primaryFormSubmit"] *,
      [data-testid="stBaseButton-primary"] *,
      [data-testid="stBaseButton-primaryFormSubmit"] *,
      [data-testid="stButton"] button[kind="primary"] *,
      [data-testid="stDownloadButton"] button[kind="primary"] *,
      [data-testid="stFormSubmitButton"] button[kind="primary"] * {{
        color: #111827 !important;
        fill: #111827 !important;
      }}
      button[data-testid="stBaseButton-primary"]:hover,
      button[data-testid="stBaseButton-primaryFormSubmit"]:hover {{
        filter: brightness(1.06);
      }}

      /* ================================================================
         SIDEBAR LANGUAGE (TR / EN) & THEME (KOYU / AÇIK) FIXED COLORS
         Overrides global button & hover styles with higher specificity
         ================================================================ */
      /* TR: Red background (#D32F2F), White text (#FFFFFF), Red border */
      section[data-testid="stSidebar"] .st-key-btn_lang_tr button,
      section[data-testid="stSidebar"] .st-key-btn_lang_tr [data-testid="stTooltipHoverTarget"] button,
      section[data-testid="stSidebar"] .st-key-btn_lang_tr button[data-testid="stBaseButton-secondary"] {{
        background-color: #D32F2F !important;
        color: #FFFFFF !important;
        border: 1.5px solid #D32F2F !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_lang_tr button p,
      section[data-testid="stSidebar"] .st-key-btn_lang_tr button span,
      section[data-testid="stSidebar"] .st-key-btn_lang_tr button * {{
        color: #FFFFFF !important;
        fill: #FFFFFF !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_lang_tr button:hover,
      section[data-testid="stSidebar"] .st-key-btn_lang_tr button:focus,
      section[data-testid="stSidebar"] .st-key-btn_lang_tr button:active {{
        background-color: #B71C1C !important;
        color: #FFFFFF !important;
        border: 1.5px solid #B71C1C !important;
        box-shadow: none !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_lang_tr button:hover *,
      section[data-testid="stSidebar"] .st-key-btn_lang_tr button:focus * {{
        color: #FFFFFF !important;
      }}

      /* EN: White background (#FFFFFF), Red text (#D32F2F), Red border */
      section[data-testid="stSidebar"] .st-key-btn_lang_en button,
      section[data-testid="stSidebar"] .st-key-btn_lang_en [data-testid="stTooltipHoverTarget"] button,
      section[data-testid="stSidebar"] .st-key-btn_lang_en button[data-testid="stBaseButton-secondary"] {{
        background-color: #FFFFFF !important;
        color: #D32F2F !important;
        border: 1.5px solid #D32F2F !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_lang_en button p,
      section[data-testid="stSidebar"] .st-key-btn_lang_en button span,
      section[data-testid="stSidebar"] .st-key-btn_lang_en button * {{
        color: #D32F2F !important;
        fill: #D32F2F !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_lang_en button:hover,
      section[data-testid="stSidebar"] .st-key-btn_lang_en button:focus,
      section[data-testid="stSidebar"] .st-key-btn_lang_en button:active {{
        background-color: #FEE2E2 !important;
        color: #D32F2F !important;
        border: 1.5px solid #D32F2F !important;
        box-shadow: none !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_lang_en button:hover *,
      section[data-testid="stSidebar"] .st-key-btn_lang_en button:focus * {{
        color: #D32F2F !important;
      }}

      /* Koyu / Dark: Black background (#111111), White text (#FFFFFF), Black border */
      section[data-testid="stSidebar"] .st-key-btn_theme_dark button,
      section[data-testid="stSidebar"] .st-key-btn_theme_dark button[data-testid="stBaseButton-secondary"] {{
        background-color: #111111 !important;
        color: #FFFFFF !important;
        border: 1.5px solid #111111 !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_theme_dark button p,
      section[data-testid="stSidebar"] .st-key-btn_theme_dark button span,
      section[data-testid="stSidebar"] .st-key-btn_theme_dark button * {{
        color: #FFFFFF !important;
        fill: #FFFFFF !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_theme_dark button:hover,
      section[data-testid="stSidebar"] .st-key-btn_theme_dark button:focus,
      section[data-testid="stSidebar"] .st-key-btn_theme_dark button:active {{
        background-color: #262626 !important;
        color: #FFFFFF !important;
        border: 1.5px solid #111111 !important;
        box-shadow: none !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_theme_dark button:hover *,
      section[data-testid="stSidebar"] .st-key-btn_theme_dark button:focus * {{
        color: #FFFFFF !important;
      }}

      /* Açık / Light: White background (#FFFFFF), Black text (#111111), Black border */
      section[data-testid="stSidebar"] .st-key-btn_theme_light button,
      section[data-testid="stSidebar"] .st-key-btn_theme_light button[data-testid="stBaseButton-secondary"] {{
        background-color: #FFFFFF !important;
        color: #111111 !important;
        border: 1.5px solid #111111 !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_theme_light button p,
      section[data-testid="stSidebar"] .st-key-btn_theme_light button span,
      section[data-testid="stSidebar"] .st-key-btn_theme_light button * {{
        color: #111111 !important;
        fill: #111111 !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_theme_light button:hover,
      section[data-testid="stSidebar"] .st-key-btn_theme_light button:focus,
      section[data-testid="stSidebar"] .st-key-btn_theme_light button:active {{
        background-color: #F3F4F6 !important;
        color: #111111 !important;
        border: 1.5px solid #111111 !important;
        box-shadow: none !important;
      }}
      section[data-testid="stSidebar"] .st-key-btn_theme_light button:hover *,
      section[data-testid="stSidebar"] .st-key-btn_theme_light button:focus * {{
        color: #111111 !important;
      }}

      /* ================================================================
         TEXT INPUT, NUMBER INPUT, TEXT AREA (Main + Sidebar)
         ================================================================ */
      [data-testid="stTextInput"] div[data-baseweb="input"],
      [data-testid="stTextInput"] div[data-baseweb="base-input"],
      [data-testid="stNumberInput"] div[data-baseweb="input"],
      [data-testid="stNumberInput"] div[data-baseweb="base-input"],
      [data-testid="stTextArea"] div[data-baseweb="textarea"],
      [data-testid="stTextArea"] div[data-baseweb="base-input"],
      div[data-baseweb="input"],
      div[data-baseweb="input"] > div,
      div[data-baseweb="base-input"],
      div[data-baseweb="textarea"],
      div[data-baseweb="textarea"] > div {{
        background-color: var(--sh-input-bg) !important;
        border-color: var(--sh-input-border) !important;
        color: var(--sh-input-text) !important;
        border-radius: 8px !important;
      }}

      div[data-baseweb="input"] input,
      div[data-baseweb="base-input"] input,
      div[data-baseweb="textarea"] textarea,
      [data-testid="stTextInput"] input,
      [data-testid="stTextArea"] textarea,
      [data-testid="stNumberInput"] input {{
        background-color: var(--sh-input-bg) !important;
        color: var(--sh-input-text) !important;
        -webkit-text-fill-color: var(--sh-input-text) !important;
        caret-color: var(--sh-input-text) !important;
      }}

      input::placeholder,
      textarea::placeholder,
      [data-testid="stTextInput"] input::placeholder,
      [data-testid="stTextArea"] textarea::placeholder {{
        color: var(--sh-placeholder) !important;
        -webkit-text-fill-color: var(--sh-placeholder) !important;
        opacity: 1 !important;
      }}

      [data-testid="stTextInput"] button,
      [data-testid="stNumberInput"] button {{
        background-color: var(--sh-input-bg-alt) !important;
        color: var(--sh-input-text) !important;
        border-color: var(--sh-input-border) !important;
      }}
      [data-testid="stTextInput"] button svg,
      [data-testid="stNumberInput"] button svg {{
        fill: var(--sh-input-text) !important;
        color: var(--sh-input-text) !important;
      }}

      /* ================================================================
         SELECTBOX & MULTISELECT (React Aria ComboBox in Streamlit 1.68+
         + BaseWeb fallback for older Streamlit 1.x runtimes)
         ================================================================ */
      [data-testid="stSelectbox"] div.react-aria-ComboBox,
      [data-testid="stMultiSelect"] div.react-aria-ComboBox,
      div.react-aria-ComboBox[data-rac] {{
        background-color: transparent !important;
        color: var(--sh-input-text) !important;
      }}
      [data-testid="stSelectbox"] div[role="group"],
      [data-testid="stMultiSelect"] div[role="group"],
      div.react-aria-ComboBox[data-rac] > div[role="group"] {{
        background-color: var(--sh-input-bg) !important;
        border: 1px solid var(--sh-input-border) !important;
        color: var(--sh-input-text) !important;
        border-radius: 8px !important;
      }}
      [data-testid="stSelectbox"] div[role="group"]:focus-within,
      [data-testid="stMultiSelect"] div[role="group"]:focus-within,
      div.react-aria-ComboBox[data-rac] > div[role="group"]:focus-within {{
        border-color: var(--sh-accent) !important;
        box-shadow: 0 0 0 1px var(--sh-accent) !important;
      }}
      [data-testid="stSelectbox"] div[role="group"] input,
      [data-testid="stMultiSelect"] div[role="group"] input,
      div.react-aria-ComboBox[data-rac] input {{
        background-color: transparent !important;
        color: var(--sh-input-text) !important;
        -webkit-text-fill-color: var(--sh-input-text) !important;
        caret-color: var(--sh-input-text) !important;
      }}
      [data-testid="stSelectbox"] div[role="group"] input::placeholder,
      [data-testid="stMultiSelect"] div[role="group"] input::placeholder,
      div.react-aria-ComboBox[data-rac] input::placeholder {{
        color: var(--sh-placeholder) !important;
        -webkit-text-fill-color: var(--sh-placeholder) !important;
        opacity: 1 !important;
      }}
      [data-testid="stSelectbox"] div[role="group"] button,
      [data-testid="stMultiSelect"] div[role="group"] button,
      div.react-aria-ComboBox[data-rac] button {{
        background-color: transparent !important;
        border: none !important;
        color: var(--sh-input-text) !important;
        box-shadow: none !important;
      }}
      [data-testid="stSelectbox"] div[role="group"] svg,
      [data-testid="stMultiSelect"] div[role="group"] svg,
      div.react-aria-ComboBox[data-rac] svg {{
        fill: var(--sh-input-text) !important;
        color: var(--sh-input-text) !important;
      }}
      [data-testid="stMultiSelectTagsContainer"],
      [data-testid="stMultiSelectTagsContainer"] > div {{
        background-color: transparent !important;
        color: var(--sh-input-text) !important;
      }}
      [data-testid="stMultiSelectTagsContainer"] [role="gridcell"],
      [data-testid="stMultiSelect"] .react-aria-Tag,
      [data-testid="stMultiSelect"] [data-testid="stMultiSelectTag"] {{
        background-color: var(--sh-chip-bg) !important;
        color: var(--sh-chip-text) !important;
        border: 1px solid var(--sh-input-border) !important;
        border-radius: 6px !important;
      }}
      [data-testid="stMultiSelect"] .react-aria-Tag *,
      [data-testid="stMultiSelect"] [data-testid="stMultiSelectTag"] * {{
        color: var(--sh-chip-text) !important;
        fill: var(--sh-chip-text) !important;
      }}

      /* BaseWeb fallback selectors */
      [data-testid="stSelectbox"] div[data-baseweb="select"],
      [data-testid="stMultiSelect"] div[data-baseweb="select"],
      div[data-baseweb="select"] {{
        background-color: var(--sh-input-bg) !important;
        color: var(--sh-input-text) !important;
        border-radius: 8px !important;
      }}
      [data-testid="stSelectbox"] div[data-baseweb="select"] > div,
      [data-testid="stMultiSelect"] div[data-baseweb="select"] > div,
      div[data-baseweb="select"] > div {{
        background-color: var(--sh-input-bg) !important;
        border: 1px solid var(--sh-input-border) !important;
        color: var(--sh-input-text) !important;
        border-radius: 8px !important;
      }}
      [data-testid="stSelectbox"] div[data-baseweb="select"] > div > div,
      [data-testid="stMultiSelect"] div[data-baseweb="select"] > div > div,
      div[data-baseweb="select"] > div > div,
      div[data-baseweb="select"] > div > div > div {{
        background-color: transparent !important;
        color: var(--sh-input-text) !important;
      }}
      div[data-baseweb="select"] > div:focus-within {{
        border-color: var(--sh-accent) !important;
      }}
      div[data-baseweb="select"] span,
      div[data-baseweb="select"] div,
      div[data-baseweb="select"] input {{
        color: var(--sh-input-text) !important;
        -webkit-text-fill-color: var(--sh-input-text) !important;
        caret-color: var(--sh-input-text) !important;
      }}
      div[data-baseweb="select"] input::placeholder {{
        color: var(--sh-placeholder) !important;
        -webkit-text-fill-color: var(--sh-placeholder) !important;
        opacity: 1 !important;
      }}
      div[data-baseweb="select"] svg {{
        fill: var(--sh-input-text) !important;
        color: var(--sh-input-text) !important;
      }}

      /* Multiselect selected chips (BaseWeb) */
      span[data-baseweb="tag"] {{
        background-color: var(--sh-chip-bg) !important;
        color: var(--sh-chip-text) !important;
        border: 1px solid var(--sh-input-border) !important;
      }}
      span[data-baseweb="tag"] span,
      span[data-baseweb="tag"] svg {{
        color: var(--sh-chip-text) !important;
        fill: var(--sh-chip-text) !important;
      }}

      /* Dropdown Menus & Popovers (React Aria + BaseWeb Portal Overlays) */
      div.react-aria-Popover[data-rac],
      div.react-aria-ListBox[data-rac],
      div[data-baseweb="popover"],
      div[data-baseweb="popover"] > div,
      [data-testid="stSelectboxVirtualDropdown"],
      ul[data-baseweb="menu"],
      ul[role="listbox"],
      div[role="listbox"] {{
        background-color: var(--sh-input-bg) !important;
        color: var(--sh-input-text) !important;
        border: 1px solid var(--sh-input-border) !important;
        border-radius: 8px !important;
        box-shadow: var(--sh-shadow) !important;
      }}
      div.react-aria-ListBoxItem[data-rac],
      [data-testid="stSelectboxVirtualDropdown"] li,
      [role="option"],
      li[role="option"],
      ul[data-baseweb="menu"] li,
      div[data-baseweb="popover"] li {{
        background-color: var(--sh-input-bg) !important;
        color: var(--sh-input-text) !important;
      }}
      div.react-aria-ListBoxItem[data-rac] *,
      [data-testid="stSelectboxVirtualDropdown"] li *,
      [role="option"] *,
      li[role="option"] *,
      ul[data-baseweb="menu"] li * {{
        color: var(--sh-input-text) !important;
      }}
      div.react-aria-ListBoxItem[data-rac][data-focused="true"],
      div.react-aria-ListBoxItem[data-rac][data-hovered="true"],
      div.react-aria-ListBoxItem[data-rac]:hover,
      [data-testid="stSelectboxVirtualDropdown"] li:hover,
      [role="option"]:hover,
      li[role="option"]:hover,
      ul[data-baseweb="menu"] li:hover {{
        background-color: var(--sh-option-hover) !important;
        color: var(--sh-input-text) !important;
      }}
      div.react-aria-ListBoxItem[data-rac][aria-selected="true"],
      [data-testid="stSelectboxVirtualDropdown"] li[aria-selected="true"],
      [role="option"][aria-selected="true"],
      li[role="option"][aria-selected="true"] {{
        background-color: var(--sh-option-selected) !important;
        color: var(--sh-input-text) !important;
        font-weight: 600 !important;
      }}

      /* Expander Headers & Content (Main + Sidebar) */
      [data-testid="stExpander"] {{
        background-color: var(--sh-input-bg) !important;
        border: 1px solid var(--sh-input-border) !important;
        border-radius: 10px !important;
        overflow: hidden;
      }}
      [data-testid="stExpander"] details {{
        background-color: var(--sh-input-bg) !important;
        border-color: var(--sh-input-border) !important;
      }}
      [data-testid="stExpander"] summary,
      [data-testid="stExpander"] details > summary {{
        background-color: var(--sh-input-bg-alt) !important;
        color: var(--sh-input-text) !important;
        padding: 0.65rem 0.9rem !important;
      }}
      [data-testid="stExpander"] summary:hover {{
        background-color: var(--sh-option-hover) !important;
      }}
      [data-testid="stExpander"] summary p,
      [data-testid="stExpander"] summary span,
      [data-testid="stExpander"] summary div {{
        color: var(--sh-input-text) !important;
        font-weight: 600 !important;
      }}
      [data-testid="stExpander"] summary svg {{
        fill: var(--sh-input-text) !important;
        color: var(--sh-input-text) !important;
      }}
      [data-testid="stExpanderDetails"] {{
        background-color: var(--sh-input-bg) !important;
        color: var(--sh-input-text) !important;
        border-top: 1px solid var(--sh-border) !important;
      }}

      /* Tabs, Radio, Checkbox, Toggle */
      button[role="tab"] {{
        color: var(--sh-muted) !important;
        background-color: transparent !important;
      }}
      button[role="tab"][aria-selected="true"] {{
        color: var(--sh-text) !important;
        font-weight: 700 !important;
      }}
      [data-testid="stRadio"] label,
      [data-testid="stCheckbox"] label {{
        color: var(--sh-text) !important;
      }}
      [data-testid="stRadio"] [role="radiogroup"] label > div:first-child {{
        background-color: var(--sh-input-bg) !important;
        border: 2px solid var(--sh-border-strong) !important;
      }}
      [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) > div:first-child {{
        border-color: var(--sh-accent) !important;
        background-color: var(--sh-accent) !important;
      }}

      /* Chat Messages & Chat Input */
      [data-testid="stChatMessage"] {{
        background-color: var(--sh-surface) !important;
        border: 1px solid var(--sh-border) !important;
        border-radius: 12px !important;
        padding: 0.85rem 1rem !important;
        color: var(--sh-text) !important;
      }}
      [data-testid="stChatInput"] {{
        background-color: var(--sh-input-bg) !important;
        border: 1px solid var(--sh-border-strong) !important;
        border-radius: 12px !important;
      }}
      [data-testid="stChatInput"] > div,
      [data-testid="stChatInput"] textarea,
      [data-testid="stChatInputTextArea"] {{
        background-color: var(--sh-input-bg) !important;
        color: var(--sh-input-text) !important;
        -webkit-text-fill-color: var(--sh-input-text) !important;
        caret-color: var(--sh-input-text) !important;
      }}
      [data-testid="stChatInput"] textarea::placeholder {{
        color: var(--sh-placeholder) !important;
        -webkit-text-fill-color: var(--sh-placeholder) !important;
      }}
      [data-testid="stChatInputSubmitButton"] {{
        color: var(--sh-input-text) !important;
      }}
      [data-testid="stChatInputSubmitButton"] svg {{
        fill: var(--sh-input-text) !important;
      }}

      /* File Uploader & No-Horizontal-Scroll DataFrame Guard */
      [data-testid="stFileUploaderDropzone"] {{
        background-color: var(--sh-input-bg) !important;
        border: 1px dashed var(--sh-border-strong) !important;
        color: var(--sh-input-text) !important;
      }}
      [data-testid="stFileUploaderDropzone"] * {{
        color: var(--sh-input-text) !important;
      }}
      [data-testid="stSidebar"] [data-testid="stExpander"] summary {{
        padding: 0.45rem 0.65rem !important;
      }}
      [data-testid="stSidebar"] [data-testid="stExpanderDetails"] {{
        padding: 0.45rem 0.5rem !important;
      }}
      [data-testid="stSidebar"] [data-testid="stExpanderDetails"] [data-testid="stVerticalBlock"] {{
        gap: 0.3rem !important;
      }}
      [data-testid="stSidebar"] [data-testid="stForm"] {{
        padding: 0 !important;
        border: none !important;
        background: transparent !important;
        box-shadow: none !important;
      }}
      [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] {{
        gap: 0.26rem !important;
      }}
      [data-testid="stSidebar"] [data-testid="stRadio"] label p {{
        white-space: nowrap !important;
        word-break: normal !important;
      }}
      [data-testid="stSidebar"] button {{
        padding: 0.36rem 0.5rem !important;
        font-size: 0.82rem !important;
      }}
      [data-testid="stSidebar"] button p {{
        white-space: nowrap !important;
        word-break: normal !important;
      }}
      [data-testid="stDataFrame"] {{
        width: 100% !important;
        max-width: 100% !important;
        overflow-x: hidden !important;
      }}

      /* ================================================================
         SM-2 COUNTERS, PROGRESS BAR, 3D FLIP CARD, 4-RATING BUTTONS,
         ACTIVE RECALL DIFF, QUIZ & ANALYTICS (ADDITIVE)
         ================================================================ */
      .sh-due-strip {{
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 0.5rem;
        margin: 0.15rem 0 0.3rem 0;
      }}
      .sh-due-strip.has-leech {{
        grid-template-columns: repeat(4, minmax(0, 1fr));
      }}
      .sh-due-card {{
        background: var(--sh-surface);
        border: 1px solid var(--sh-border);
        border-radius: 10px;
        padding: 0.45rem 0.72rem;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.4rem;
      }}
      .sh-due-label {{
        font-size: 0.74rem;
        font-weight: 600;
        color: var(--sh-muted);
      }}
      .sh-due-num {{
        font-size: 1.18rem;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
      }}
      .sh-due-new {{ border-left: 3px solid var(--sh-easy); }}
      .sh-due-new .sh-due-num {{ color: var(--sh-easy); }}
      .sh-due-learn {{ border-left: 3px solid var(--sh-hard); }}
      .sh-due-learn .sh-due-num {{ color: var(--sh-hard); }}
      .sh-due-today {{ border-left: 3px solid var(--sh-good); }}
      .sh-due-today .sh-due-num {{ color: var(--sh-good); }}
      .sh-due-leech {{ border-left: 3px solid var(--sh-again); background: var(--sh-again-soft); }}
      .sh-due-leech .sh-due-num {{ color: var(--sh-again); }}

      /* Thin Session Progress Bar */
      .sh-progress-wrap {{
        margin: 0.12rem 0 0.32rem 0;
      }}
      .sh-progress-meta {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        font-size: 0.74rem;
        color: var(--sh-muted);
        margin-bottom: 0.22rem;
        font-variant-numeric: tabular-nums;
      }}
      .sh-progress-meta strong {{
        color: var(--sh-text);
        font-weight: 600;
      }}
      .sh-progress-track {{
        width: 100%;
        height: 6px;
        border-radius: 999px;
        background: var(--sh-surface-alt);
        border: 1px solid var(--sh-border);
        overflow: hidden;
      }}
      .sh-progress-fill {{
        height: 100%;
        border-radius: 999px;
        background: linear-gradient(90deg, var(--sh-easy), var(--sh-good));
        transition: width 260ms ease;
      }}

      /* 3D Flashcard Flip Stage */
      .sh-card-scene {{
        perspective: 1200px;
        width: 100%;
      }}
      @keyframes shFlipInFront {{
        0% {{ opacity: 0.45; transform: rotateY(-18deg) scale(0.985); }}
        100% {{ opacity: 1; transform: rotateY(0deg) scale(1); }}
      }}
      @keyframes shFlipInBack {{
        0% {{ opacity: 0.45; transform: rotateY(18deg) scale(0.985); }}
        100% {{ opacity: 1; transform: rotateY(0deg) scale(1); }}
      }}
      .sh-flashcard-3d {{
        transform-style: preserve-3d;
        backface-visibility: hidden;
        transition: border-color 140ms ease, transform 220ms cubic-bezier(0.22, 1, 0.36, 1), opacity 180ms ease;
      }}
      .sh-face-front {{
        animation: shFlipInFront 260ms cubic-bezier(0.22, 1, 0.36, 1);
      }}
      .sh-face-back {{
        animation: shFlipInBack 280ms cubic-bezier(0.22, 1, 0.36, 1);
      }}
      .sh-flipping-out {{
        transform: rotateY(75deg) scale(0.97) !important;
        opacity: 0.45 !important;
      }}
      .sh-back-scroll {{
        max-height: 330px;
        overflow-y: auto;
        padding-right: 0.35rem;
        overscroll-behavior: contain;
      }}
      .sh-back-scroll::-webkit-scrollbar {{
        width: 6px;
      }}
      .sh-back-scroll::-webkit-scrollbar-thumb {{
        background: var(--sh-border-strong);
        border-radius: 999px;
      }}
      .sh-pill-easy {{
        background: var(--sh-easy-soft);
        color: var(--sh-easy);
        border-color: transparent;
      }}
      .sh-pill-leech {{
        background: var(--sh-again-soft);
        color: var(--sh-again);
        border: 1px solid var(--sh-again);
      }}
      .sh-front-inline-row {{
        display: inline-flex;
        align-items: center;
        justify-content: center;
        flex-wrap: wrap;
        gap: 0.5rem;
        margin: 0.1rem 0 0.45rem 0;
      }}
      .sh-ipa-badge {{
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.84rem;
        color: var(--sh-muted);
        background: var(--sh-surface-alt);
        border: 1px solid var(--sh-border);
        border-radius: 999px;
        padding: 0.16rem 0.62rem;
      }}
      .sh-tts-btn {{
        display: inline-flex;
        align-items: center;
        gap: 0.28rem;
        background: var(--sh-input-bg);
        color: var(--sh-input-text);
        border: 1px solid var(--sh-border-strong);
        border-radius: 999px;
        padding: 0.2rem 0.68rem;
        font-size: 0.78rem;
        font-weight: 600;
        cursor: pointer;
        transition: border-color 120ms ease, background-color 120ms ease, transform 80ms ease;
      }}
      .sh-tts-btn:hover {{
        border-color: var(--sh-accent);
        background: var(--sh-input-bg-alt);
      }}
      .sh-tts-btn:active {{
        transform: scale(0.96);
      }}
      .sh-tts-mini {{
        padding: 0.12rem 0.45rem;
        font-size: 0.72rem;
        margin-left: 0.45rem;
        vertical-align: middle;
      }}
      .sh-hint-box {{
        margin: 0.45rem auto 0.2rem auto;
        max-width: 640px;
        border: 1px dashed var(--sh-border-strong);
        border-radius: 9px;
        background: var(--sh-surface-alt);
        text-align: left;
        overflow: hidden;
      }}
      .sh-hint-box summary {{
        cursor: pointer;
        padding: 0.36rem 0.75rem;
        font-size: 0.78rem;
        font-weight: 600;
        color: var(--sh-muted);
        user-select: none;
        list-style: none;
      }}
      .sh-hint-box summary::-webkit-details-marker {{
        display: none;
      }}
      .sh-hint-box summary:hover {{
        color: var(--sh-text);
      }}
      .sh-hint-body {{
        padding: 0 0.75rem 0.52rem 0.75rem;
        font-size: 0.9rem;
        line-height: 1.44;
        color: var(--sh-text);
      }}
      .sh-back-head {{
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.48rem;
        margin-bottom: 0.3rem;
      }}
      .sh-en-def-box {{
        font-size: 0.92rem;
        line-height: 1.44;
        color: var(--sh-text);
        background: var(--sh-surface-alt);
        border: 1px solid var(--sh-border);
        border-radius: 8px;
        padding: 0.44rem 0.7rem;
      }}
      .sh-example-row {{
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: 0.55rem;
      }}
      .sh-example-row .sh-example-text {{
        flex: 1;
        min-width: 0;
      }}
      .sh-hl-term {{
        color: var(--sh-accent-text);
        font-weight: 700;
      }}
      .sh-rel-group {{
        display: flex;
        flex-wrap: wrap;
        gap: 0.32rem;
        margin-top: 0.16rem;
      }}
      .sh-rel-chip {{
        font-size: 0.74rem;
        padding: 0.14rem 0.52rem;
        border-radius: 6px;
        background: var(--sh-pill-bg);
        border: 1px solid var(--sh-border);
        color: var(--sh-text);
      }}

      /* 4-Button Color-Coded SM-2 Rating Bar */
      .st-key-btn_rate_again button,
      .st-key-btn_rate_again [data-testid="stBaseButton-secondary"] {{
        background-color: var(--sh-again-soft) !important;
        border: 1.5px solid var(--sh-again) !important;
        color: var(--sh-again) !important;
      }}
      .st-key-btn_rate_again button * {{
        color: var(--sh-again) !important;
        fill: var(--sh-again) !important;
      }}
      .st-key-btn_rate_again button:hover {{
        background-color: var(--sh-again) !important;
        color: #FFFFFF !important;
      }}
      .st-key-btn_rate_again button:hover * {{
        color: #FFFFFF !important;
      }}

      .st-key-btn_rate_hard button,
      .st-key-btn_rate_hard [data-testid="stBaseButton-secondary"] {{
        background-color: var(--sh-hard-soft) !important;
        border: 1.5px solid var(--sh-hard) !important;
        color: var(--sh-hard) !important;
      }}
      .st-key-btn_rate_hard button * {{
        color: var(--sh-hard) !important;
        fill: var(--sh-hard) !important;
      }}
      .st-key-btn_rate_hard button:hover {{
        background-color: var(--sh-hard) !important;
        color: #111827 !important;
      }}
      .st-key-btn_rate_hard button:hover * {{
        color: #111827 !important;
      }}

      .st-key-btn_rate_good button,
      .st-key-btn_rate_good [data-testid="stBaseButton-secondary"] {{
        background-color: var(--sh-good-soft) !important;
        border: 1.5px solid var(--sh-good) !important;
        color: var(--sh-good) !important;
      }}
      .st-key-btn_rate_good button * {{
        color: var(--sh-good) !important;
        fill: var(--sh-good) !important;
      }}
      .st-key-btn_rate_good button:hover {{
        background-color: var(--sh-good) !important;
        color: #FFFFFF !important;
      }}
      .st-key-btn_rate_good button:hover * {{
        color: #FFFFFF !important;
      }}

      .st-key-btn_rate_easy button,
      .st-key-btn_rate_easy [data-testid="stBaseButton-secondary"] {{
        background-color: var(--sh-easy-soft) !important;
        border: 1.5px solid var(--sh-easy) !important;
        color: var(--sh-easy) !important;
      }}
      .st-key-btn_rate_easy button * {{
        color: var(--sh-easy) !important;
        fill: var(--sh-easy) !important;
      }}
      .st-key-btn_rate_easy button:hover {{
        background-color: var(--sh-easy) !important;
        color: #FFFFFF !important;
      }}
      .st-key-btn_rate_easy button:hover * {{
        color: #FFFFFF !important;
      }}

      /* Active Recall Typing Diff & Quiz */
      .sh-diff-box {{
        background: var(--sh-surface-alt);
        border: 1px solid var(--sh-border-strong);
        border-radius: 10px;
        padding: 0.65rem 0.9rem;
        font-family: 'JetBrains Mono', monospace;
        font-size: 1.08rem;
        letter-spacing: 0.04em;
        margin: 0.35rem 0;
        line-height: 1.55;
      }}
      .sh-diff-ok {{
        color: var(--sh-good);
        font-weight: 700;
      }}
      .sh-diff-bad {{
        color: var(--sh-again);
        background: var(--sh-again-soft);
        text-decoration: line-through;
        padding: 0 2px;
        border-radius: 3px;
        font-weight: 700;
      }}
      .sh-diff-miss {{
        color: var(--sh-easy);
        background: var(--sh-easy-soft);
        padding: 0 2px;
        border-radius: 3px;
        font-weight: 700;
        text-decoration: underline;
      }}

      /* Motivation & Analytics Panel */
      .sh-analytics-grid {{
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr)) 1.6fr;
        gap: 0.6rem;
        align-items: stretch;
      }}
      .sh-stat-tile {{
        background: var(--sh-surface);
        border: 1px solid var(--sh-border);
        border-radius: 10px;
        padding: 0.6rem 0.78rem;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
      }}
      .sh-stat-k {{
        font-size: 0.69rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: var(--sh-muted);
        font-weight: 600;
      }}
      .sh-stat-v {{
        font-size: 1.45rem;
        font-weight: 700;
        color: var(--sh-text);
        font-variant-numeric: tabular-nums;
        margin: 0.14rem 0 0.08rem 0;
      }}
      .sh-stat-s {{
        font-size: 0.74rem;
        color: var(--sh-muted);
      }}
      .sh-mastery-bar {{
        display: flex;
        width: 100%;
        height: 8px;
        border-radius: 999px;
        overflow: hidden;
        background: var(--sh-surface-alt);
        border: 1px solid var(--sh-border);
        margin-top: 0.35rem;
      }}
      .sh-seg-mastered {{ background: var(--sh-good); height: 100%; }}
      .sh-seg-reviewing {{ background: var(--sh-easy); height: 100%; }}
      .sh-seg-learning {{ background: var(--sh-hard); height: 100%; }}
      .sh-seg-new {{ background: transparent; height: 100%; }}
      .sh-chart-7d {{
        display: flex;
        align-items: flex-end;
        justify-content: space-between;
        gap: 0.32rem;
        height: 76px;
        margin-top: 0.35rem;
        padding-top: 0.35rem;
      }}
      .sh-bar-col {{
        flex: 1;
        min-width: 0;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 0.16rem;
        height: 100%;
        justify-content: flex-end;
      }}
      .sh-bar-val {{
        font-size: 0.65rem;
        color: var(--sh-muted);
        font-variant-numeric: tabular-nums;
      }}
      .sh-bar-rect {{
        width: 100%;
        max-width: 26px;
        min-height: 4px;
        border-radius: 5px 5px 2px 2px;
        background: var(--sh-easy);
        opacity: 0.78;
        transition: height 220ms ease;
      }}
      .sh-bar-rect.is-today {{
        background: var(--sh-accent);
        opacity: 1;
      }}
      .sh-bar-rect.is-zero {{
        background: var(--sh-border);
        opacity: 0.45;
      }}
      .sh-bar-lbl {{
        font-size: 0.67rem;
        color: var(--sh-muted);
        font-weight: 600;
      }}
      .sh-bar-lbl.is-today {{
        color: var(--sh-accent-text);
      }}

      /* Mnemonic, Cloze, Resume Banner & Limit Chips */
      .sh-mnemonic-box {{
        margin-top: 0.52rem;
        padding: 0.48rem 0.72rem;
        border-left: 3px solid var(--sh-easy);
        background: var(--sh-easy-soft);
        border-radius: 0 8px 8px 0;
        font-size: 0.88rem;
        line-height: 1.42;
        color: var(--sh-text);
      }}
      .sh-cloze-sentence {{
        font-size: 1.2rem;
        line-height: 1.55;
        color: var(--sh-text);
        text-align: center;
        padding: 0.65rem 0.4rem;
        font-weight: 500;
      }}
      .sh-cloze-blank {{
        display: inline-block;
        padding: 0.04rem 0.7rem;
        margin: 0 0.14rem;
        border-bottom: 2.5px solid var(--sh-accent);
        background: var(--sh-accent-soft);
        color: var(--sh-accent-text);
        font-family: 'JetBrains Mono', monospace;
        font-weight: 700;
        border-radius: 4px 4px 0 0;
      }}
      .sh-resume-banner {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.5rem;
        background: var(--sh-easy-soft);
        border: 1px solid var(--sh-easy);
        color: var(--sh-text);
        border-radius: 9px;
        padding: 0.42rem 0.78rem;
        font-size: 0.82rem;
        font-weight: 500;
        margin-bottom: 0.28rem;
      }}
      .sh-limit-row {{
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.4rem;
        margin-top: 0.08rem;
      }}
      .sh-limit-chip {{
        display: inline-flex;
        align-items: center;
        padding: 0.14rem 0.54rem;
        border-radius: 999px;
        font-size: 0.72rem;
        font-weight: 600;
        background: var(--sh-surface-alt);
        border: 1px solid var(--sh-border);
        color: var(--sh-muted);
        font-variant-numeric: tabular-nums;
      }}

      /* GitHub-Style 90-Day Study Activity Heatmap */
      .sh-hm-wrap {{
        background: var(--sh-surface);
        border: 1px solid var(--sh-border);
        border-radius: 10px;
        padding: 0.65rem 0.8rem;
        margin-top: 0.55rem;
        overflow-x: auto;
      }}
      .sh-hm-head {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 0.45rem;
        margin-bottom: 0.45rem;
        font-size: 0.74rem;
        color: var(--sh-muted);
      }}
      .sh-hm-head strong {{
        color: var(--sh-text);
        font-weight: 600;
      }}
      .sh-hm-grid {{
        display: grid;
        grid-template-rows: repeat(7, 13px);
        grid-auto-flow: column;
        grid-auto-columns: 13px;
        gap: 3px;
        width: max-content;
      }}
      .sh-hm-cell {{
        width: 13px;
        height: 13px;
        border-radius: 3px;
        border: 1px solid rgba(128, 128, 128, 0.16);
      }}
      .sh-hm-cell.is-today {{
        outline: 1.5px solid var(--sh-accent);
        outline-offset: 0.5px;
      }}
      .sh-hm-lv0 {{ background: var(--sh-surface-alt); }}
      .sh-hm-lv1 {{ background: #9BE9A8; }}
      .sh-hm-lv2 {{ background: #40C463; }}
      .sh-hm-lv3 {{ background: #30A14E; }}
      .sh-hm-lv4 {{ background: #216E39; }}
      .sh-hm-legend {{
        display: flex;
        align-items: center;
        gap: 3px;
        font-size: 0.68rem;
        color: var(--sh-muted);
        margin-top: 0.42rem;
        justify-content: flex-end;
      }}

      /* Target Date Planner */
      .sh-plan-box {{
        background: var(--sh-surface-alt);
        border: 1px solid var(--sh-border);
        border-radius: 10px;
        padding: 0.6rem 0.8rem;
        margin-top: 0.35rem;
      }}
      .sh-plan-grid {{
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 0.5rem;
        margin-top: 0.2rem;
      }}
      .sh-plan-metric {{
        background: var(--sh-surface);
        border: 1px solid var(--sh-border);
        border-radius: 8px;
        padding: 0.42rem 0.6rem;
        text-align: center;
      }}
      .sh-plan-metric .k {{
        font-size: 0.68rem;
        color: var(--sh-muted);
        font-weight: 600;
        text-transform: uppercase;
      }}
      .sh-plan-metric .v {{
        font-size: 1.18rem;
        font-weight: 700;
        color: var(--sh-accent-text);
        font-variant-numeric: tabular-nums;
      }}

      /* Inline Cloze Card & Input */
      .st-key-cloze_inline_card {{
        background: var(--sh-surface) !important;
        border: 1px solid var(--sh-border-strong) !important;
        border-radius: 13px !important;
        padding: 0.95rem 1.2rem !important;
        box-shadow: var(--sh-shadow) !important;
      }}
      .st-key-cloze_inline_row {{
        margin: 0.55rem 0 0.4rem 0 !important;
      }}
      .sh-cloze-inline-txt {{
        font-size: 1.22rem;
        font-weight: 600;
        color: var(--sh-text);
        line-height: 1.45;
      }}
      .sh-cloze-before {{
        text-align: right;
      }}
      .sh-cloze-after {{
        text-align: left;
      }}
      .st-key-cloze_inline_row [data-testid="stTextInput"] input {{
        text-align: center !important;
        font-size: 1.1rem !important;
        font-weight: 700 !important;
        border-bottom: 2.5px solid var(--sh-accent) !important;
        border-radius: 8px !important;
        padding: 0.34rem 0.5rem !important;
      }}
      @media (max-width: 768px) {{
        .sh-plan-grid {{
          grid-template-columns: repeat(1, minmax(0, 1fr)) !important;
        }}
        .sh-cloze-before,
        .sh-cloze-after {{
          text-align: center;
          font-size: 1.06rem;
        }}
      }}

      /* ================================================================
         MOBILE RESPONSIVE RULES (<= 768px) — Zero Horizontal Scroll
         ================================================================ */
      @media (max-width: 768px) {{
        .st-key-sm2_rate_bar [data-testid="stHorizontalBlock"] {{
          display: grid !important;
          grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
          gap: 0.5rem !important;
        }}
        .st-key-sm2_rate_bar [data-testid="column"],
        .st-key-sm2_rate_bar [data-testid="stColumn"] {{
          width: 100% !important;
          flex: none !important;
          min-width: 0 !important;
        }}
        .st-key-sm2_rate_bar button {{
          min-height: 54px !important;
          font-size: 0.92rem !important;
          font-weight: 700 !important;
          padding: 0.62rem 0.5rem !important;
          border-radius: 12px !important;
          width: 100% !important;
        }}
        .st-key-study_mode_bar [data-testid="stHorizontalBlock"] {{
          display: grid !important;
          grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
          gap: 0.42rem !important;
        }}
        .st-key-study_mode_bar [data-testid="column"],
        .st-key-study_mode_bar [data-testid="stColumn"] {{
          width: 100% !important;
          flex: none !important;
          min-width: 0 !important;
        }}
        .st-key-study_mode_bar button {{
          min-height: 44px !important;
          font-size: 0.84rem !important;
          width: 100% !important;
        }}
        .st-key-btn_flip_card button {{
          min-height: 48px !important;
          font-size: 0.94rem !important;
        }}
        .sh-due-strip,
        .sh-due-strip.has-leech {{
          grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
          gap: 0.4rem !important;
        }}
        .sh-analytics-grid {{
          grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        }}
        .sh-analytics-grid .sh-stat-chart {{
          grid-column: span 2;
        }}
        .sh-back-scroll {{
          max-height: 280px;
        }}
        html, body, [data-testid="stAppViewContainer"], .stApp, [data-testid="stMain"] {{
          overflow-x: hidden !important;
          max-width: 100vw !important;
        }}
        .block-container {{
          max-width: 100% !important;
          padding-top: 2.8rem !important;
          padding-left: 0.75rem !important;
          padding-right: 0.75rem !important;
          padding-bottom: 1.25rem !important;
        }}
        [data-testid="stMain"] [data-testid="stVerticalBlock"] {{
          gap: 0.42rem !important;
        }}
        .sh-col-spacer {{
          display: none !important;
        }}
        .sh-page-header {{
          flex-direction: column;
          align-items: flex-start;
          gap: 0.35rem;
          padding-bottom: 0.45rem;
        }}
        .sh-page-title {{
          font-size: 1.18rem;
        }}
        .sh-page-sub {{
          font-size: 0.78rem;
        }}
        .sh-kpi-grid {{
          grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
          gap: 0.45rem !important;
        }}
        .sh-kpi-card {{
          padding: 0.45rem 0.62rem;
        }}
        .sh-kpi-value {{
          font-size: 1.12rem;
        }}
        .sh-flashcard {{
          padding: 0.85rem 0.9rem;
          min-height: 180px;
          border-radius: 11px;
        }}
        .sh-term {{
          font-size: 1.55rem;
          word-break: break-word;
        }}
        .sh-front-meaning {{
          font-size: 0.92rem;
          line-height: 1.42;
        }}
        .sh-tr-meaning {{
          font-size: 1.12rem;
        }}
        .sh-card-footer {{
          flex-direction: column;
          align-items: flex-start;
          gap: 0.28rem;
          font-size: 0.72rem;
        }}
        [data-testid="stButton"] button,
        [data-testid="stDownloadButton"] button,
        [data-testid="stFormSubmitButton"] button {{
          font-size: 0.8rem !important;
          padding: 0.4rem 0.48rem !important;
          white-space: normal !important;
          word-break: keep-all !important;
          line-height: 1.2 !important;
        }}
      }}
    </style>
    """
    clean_css = "\n".join(line.strip() for line in css.splitlines() if line.strip())
    st.html(clean_css)
    return p
