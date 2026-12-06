"""Sidebar icon loading with theme-aware colouring."""

import base64
import io

import customtkinter as ctk
from PIL import Image

from assets.nav_icons import NAV_ICON_DATA

# Icon ink for each appearance mode, matching the palette's text colours.
ICON_INK_LIGHT = (22, 32, 46, 255)
ICON_INK_DARK = (230, 236, 243, 255)

# Menu keys whose drawing lives under another name.
ICON_ALIASES = {"budget_requests": "requests"}


def _rgba(color):
    color = color.lstrip("#")
    return tuple(int(color[i : i + 2], 16) for i in (0, 2, 4)) + (255,)


def load_nav_icon(key, size=18, color=None):
    """Load a menu icon with theme-aware monochrome coloring.

    A menu entry that has no drawing of its own reuses another icon, so a
    missing key must not stop the sidebar from being built.
    """
    data = NAV_ICON_DATA.get(ICON_ALIASES.get(key, key))
    if data is None:
        return None
    raw = base64.b64decode(data)
    source_image = Image.open(io.BytesIO(raw)).convert("RGBA")
    alpha = source_image.getchannel("A")
    light_icon = Image.new("RGBA", source_image.size, ICON_INK_LIGHT)
    light_icon.putalpha(alpha)
    dark_icon = Image.new("RGBA", source_image.size, ICON_INK_DARK)
    dark_icon.putalpha(alpha)
    if color is not None:
        light_icon = Image.new("RGBA", source_image.size, _rgba(color))
        light_icon.putalpha(alpha)
        dark_icon = light_icon
    return ctk.CTkImage(light_image=light_icon, dark_image=dark_icon, size=(size, size))
