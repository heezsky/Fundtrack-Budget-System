import sys

import customtkinter as ctk

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

# Interface typeface: Segoe UI on Windows, the closest system sans elsewhere.
if sys.platform.startswith("win"):
    FONT = "Segoe UI"
elif sys.platform == "darwin":
    FONT = "Helvetica Neue"
else:
    FONT = "Inter"

# =========================================================
# Theme palettes used by FundTrack.set_theme()
# =========================================================
#
# One fixed navy blue theme: white sidebar and cards over a cool off-white page,
# with navy for actions and the open page. Light and dark appearance share it.

# primary, hover, accent text, soft tint, soft hover
_LIGHT_NAVY = ("#1B3F73", "#12305A", "#1B3F73", "#E6ECF7", "#D4DFF1")
_DARK_NAVY = ("#3A62A8", "#4973BC", "#A9C3EE", "#1B2B4A", "#24385F")

_LIGHT_BASE = {
    "BG": "#F5F7FA",
    "CARD": "#FFFFFF",
    "FIELD": "#FFFFFF",
    "BROWN": "#0F172A",
    "MID": "#0F172A",
    "ON_PRIMARY": "#FFFFFF",
    "GREEN": "#0F172A",
    "RED": "#C22F2F",
    "RED_HOVER": "#A22525",
    "DARK": "#0F172A",
    "LIGHT": "#F1F3F7",
    "MUTED": "#667085",
    "BORDER": "#E4E7EE",
    "SIDEBAR": "#FFFFFF",
    "NAV_HOVER": "#F1F3F7",
    "STATUS_GREEN": "#17754A",
    "EYE_COLOR": "#0F172A",
    # Dashboard-style surfaces shared by every page.
    "HERO": "#E9EFF9",
    "HERO_BORDER": "#D6E1F3",
    "ROW_ALT": "#F8FAFC",
    "DOT_NAVY": "#1B3F73",
    "DOT_BLUE": "#4C7BC0",
    "DOT_RED": "#D64545",
    "DOT_GREEN": "#1F9D68",
    "DOT_GOLD": "#F2B705",
    "DOT_GREY": "#98A2B3",
    "TRACK": "#E4E8F0",
    "SHADOW": "#14284B",
    "PILL_RED_BG": "#FDE8E6",
    "PILL_RED_FG": "#C22F2F",
    "PILL_GREEN_BG": "#DDF3E6",
    "PILL_GREEN_FG": "#17754A",
    "PILL_GREY_BG": "#EEF1F6",
    "PILL_GREY_FG": "#475467",
    "PILL_BLUE_BG": "#E1EAF8",
    "PILL_BLUE_FG": "#1B3F73",
    "PILL_GOLD_BG": "#FBF0C8",
    "PILL_GOLD_FG": "#8A6410",
}

_DARK_BASE = {
    "BG": "#0F1218",
    "CARD": "#171B23",
    "FIELD": "#1D222C",
    "BROWN": "#E8EBF1",
    "MID": "#E8EBF1",
    "ON_PRIMARY": "#FFFFFF",
    "GREEN": "#E8EBF1",
    "RED": "#F08C84",
    "RED_HOVER": "#DF766D",
    "DARK": "#E8EBF1",
    "LIGHT": "#222835",
    "MUTED": "#98A2B3",
    "BORDER": "#2A313F",
    "SIDEBAR": "#141820",
    "NAV_HOVER": "#222835",
    "STATUS_GREEN": "#6FCB9A",
    "EYE_COLOR": "#E8EBF1",
    "HERO": "#1B2B4A",
    "HERO_BORDER": "#2A3F68",
    "ROW_ALT": "#1B202A",
    "DOT_NAVY": "#5B86CF",
    "DOT_BLUE": "#A9C3EE",
    "DOT_RED": "#F08C84",
    "DOT_GREEN": "#6FCB9A",
    "DOT_GOLD": "#E5B93C",
    "DOT_GREY": "#667085",
    "TRACK": "#2A313F",
    "SHADOW": "#000000",
    "PILL_RED_BG": "#4A2626",
    "PILL_RED_FG": "#F4A59E",
    "PILL_GREEN_BG": "#1E3B2E",
    "PILL_GREEN_FG": "#8FDDB2",
    "PILL_GREY_BG": "#2A313F",
    "PILL_GREY_FG": "#B6BECC",
    "PILL_BLUE_BG": "#24385F",
    "PILL_BLUE_FG": "#A9C3EE",
    "PILL_GOLD_BG": "#4A3E1A",
    "PILL_GOLD_FG": "#F0CF72",
}


def palette(mode="light"):
    """Every named colour for one appearance mode."""
    dark = mode == "dark"
    primary, hover, text, soft, soft_hover = _DARK_NAVY if dark else _LIGHT_NAVY
    colors = dict(_DARK_BASE if dark else _LIGHT_BASE)
    colors.update(
        PRIMARY=primary,
        PRIMARY_HOVER=hover,
        ACCENT_TEXT=text,
        GOLD_TEXT=text,
        YELLOW=soft,
        YELLOW_HOVER=soft_hover,
        ACCENT_SOFT=soft,
        # White sidebar: quiet text, soft navy highlight on the open page.
        NAV_TEXT=colors["MUTED"],
        NAV_MUTED=colors["MUTED"],
        NAV_TITLE=colors["DARK"],
        NAV_LINE=colors["BORDER"],
        NAV_ACTIVE=soft,
        NAV_ACTIVE_TEXT=text,
        # Secondary buttons inside table rows: soft navy chip.
        ROW_FILL=soft,
        ROW_HOVER=soft_hover,
        ROW_TEXT=text,
        CHART_COLORS=["#5B86CF", "#A9C3EE", "#34568F", "#D9A94A", "#64748B", "#CBD5E1"]
        if dark
        else ["#1B3F73", "#4C7BC0", "#9DB7E0", "#C9962B", "#64748B", "#334155"],
    )
    return colors


# Names the screens import directly; set_theme() rewrites them at runtime.
globals().update(palette())

# Button styles for make_button(). These are markers, not colours: the palette
# reuses hex values, so the style has to be named.
SOLID = "solid"
OUTLINE = "outline"
DANGER = "danger"

# Page titles shown in the compact top bar beside the brand.
PAGE_TITLES = {
    "dashboard": "Dashboard",
    "budget": "Budget Planning",
    "allocations": "Budget Allocation",
    "requests": "Budget Requests",
    "budget_requests": "Budget Requests",
    "approvals": "Approval Workflow",
    "expenses": "Expense Records",
    "liquidations": "Liquidations",
    "reports": "Reports",
    "transparency": "Transparency View",
    "audit": "Audit Trail",
    "users": "User Management",
    "settings": "Settings",
    "calendar": "Calendar",
}
