"""CustomerLens design tokens, brand constants and chart defaults.

This module is presentation-only: it centralises the approved Stage 11.2 visual
foundation so the shell, shared components and charts read from one source.
Analytical definitions and values remain in their domain packages.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

# Colour tokens (approved palette, spec section 8.1).
CANVAS = "#F7F8FA"
SURFACE = "#FFFFFF"
SURFACE_SUNKEN = "#F1F3F6"
TEXT_PRIMARY = "#172B4D"
TEXT_SECONDARY = "#5E6C84"
TEXT_INVERSE = "#FFFFFF"
BORDER = "#DFE1E6"
BORDER_STRONG = "#C1C7D0"
GRID = "#EBECF0"
ACCENT = "#2878D0"
ACCENT_SUBTLE = "#E8F1FB"
ACCENT_STRONG = "#1F63B0"
SUCCESS = "#1F7A4D"
SUCCESS_SUBTLE = "#E7F4EC"
WARNING = "#B54708"
WARNING_SUBTLE = "#FDF1E5"
DANGER = "#B42318"
DANGER_SUBTLE = "#FDECEA"
NEUTRAL = "#6B778C"
NEUTRAL_SUBTLE = "#F1F3F6"

# Status pills pair a subtle surface with a text colour that meets AA at
# normal size; the neutral tone uses primary text because #6B778C is reserved
# for badges and captions, not small body text.
STATUS_TONES: dict[str, tuple[str, str]] = {
    "success": (SUCCESS, SUCCESS_SUBTLE),
    "warning": (WARNING, WARNING_SUBTLE),
    "danger": (DANGER, DANGER_SUBTLE),
    "accent": (ACCENT_STRONG, ACCENT_SUBTLE),
    "neutral": (TEXT_PRIMARY, NEUTRAL_SUBTLE),
}

FONT_SANS = (
    '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", '
    "Arial, sans-serif"
)
FONT_MONO = 'ui-monospace, SFMono-Regular, "Cascadia Code", Consolas, monospace'

# Product identity (working portfolio name; not a commercial brand).
PRODUCT_NAME = "CustomerLens"
PRODUCT_DESCRIPTOR = "Behavioural Segmentation & Predictive Customer Intelligence"
PRODUCT_TAGLINE = "Understand customers. Discover patterns. Predict what comes next."

PROJECT_ROOT = Path(__file__).resolve().parents[3]
FAVICON_PATH = PROJECT_ROOT / "assets" / "favicon.svg"

# 32x32 C/lens monogram on a navy rounded tile; decorative beside the wordmark.
BRAND_MARK_SVG = (
    '<svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true" '
    'focusable="false" xmlns="http://www.w3.org/2000/svg">'
    f'<rect width="32" height="32" rx="8" fill="{TEXT_PRIMARY}"/>'
    f'<path d="M20.9 23.3 A9 9 0 1 1 20.9 8.7" fill="none" stroke="{SURFACE}" '
    'stroke-width="4"/>'
    f'<circle cx="20.5" cy="16" r="4.6" fill="{SURFACE}"/>'
    f'<circle cx="20.5" cy="16" r="2.3" fill="none" stroke="{TEXT_PRIMARY}" '
    'stroke-width="1.5"/>'
    f'<circle cx="21.5" cy="15" r="1.5" fill="{ACCENT}"/>'
    "</svg>"
)

# Shared Vega-Lite defaults. Chart titles stay in Streamlit section headers;
# these settings only align chart typography, gridlines and label limits.
VEGA_CONFIG: dict[str, object] = {
    "font": "sans-serif",
    "axis": {
        "labelLimit": 0,
        "labelColor": TEXT_SECONDARY,
        "titleColor": TEXT_PRIMARY,
        "gridColor": GRID,
        "domainColor": BORDER,
        "tickColor": BORDER,
    },
    "legend": {
        "labelLimit": 0,
        "labelColor": TEXT_PRIMARY,
        "titleColor": TEXT_SECONDARY,
    },
    "view": {"stroke": None},
}

# Streamlit's theme `font` setting only accepts its named families, so this is
# the single scoped rule the specification permits: the approved system stack
# on the app shell. No other CSS overrides are applied.
_APP_FONT_STYLE = (
    "<style>.stApp { font-family: "
    '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", '
    "Arial, sans-serif; }</style>"
)


def apply_global_theme() -> None:
    st.markdown(_APP_FONT_STYLE, unsafe_allow_html=True)
