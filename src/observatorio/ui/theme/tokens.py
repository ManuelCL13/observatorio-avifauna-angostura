"""Design tokens: the only place where colors and sizes are defined (WCAG 2.1 AA).

Every text/background pair used by the UI is listed in ``TEXT_PAIRS`` and checked by
``tests/unit/test_theme.py`` (contrast >= 4.5:1). Light palette: the room is lit by
daylight, where dark-on-light reads best.
"""

from __future__ import annotations

from PySide6.QtGui import QColor

# --- Video surface (wall display) --------------------------------------------------------

VIDEO_BACKGROUND = QColor(0, 0, 0)

# Debug HUD: white on 67 % black keeps > 4.5:1 contrast over any video content.
HUD_BACKGROUND = QColor(0, 0, 0, 170)
HUD_FOREGROUND = QColor(255, 255, 255)
HUD_FONT_PX = 18

# Detection boxes: yellow stands out on water, sky and vegetation; black label text on
# yellow gives ~15:1 contrast.
BOX_COLOR = QColor(255, 214, 10)
BOX_LABEL_TEXT = QColor(0, 0, 0)
BOX_LINE_PX = 3
BOX_LABEL_MIN_PX = 16
BOX_LABEL_HEIGHT_RATIO = 1 / 36  # label font grows with the video height (wall display)

# --- Console palette ---------------------------------------------------------------------

BACKGROUND = "#F4F1EA"  # warm paper
SURFACE = "#FFFFFF"  # cards
SURFACE_ALT = "#E3ECE9"  # nav bar, placeholders
TEXT = "#17302E"
TEXT_MUTED = "#42524F"
PRIMARY = "#0A5C57"  # wetland teal
PRIMARY_PRESSED = "#063C39"
ON_PRIMARY = "#FFFFFF"
OUTLINE = "#5E716D"  # borders of interactive elements (>= 3:1, WCAG 1.4.11)
DISABLED_TEXT = "#5A6764"
DISABLED_BACKGROUND = "#DDE3E1"

# IUCN status badges (white text on each).
STATUS_COLORS: dict[str, str] = {
    "LC": "#1E6B34",
    "NT": "#7A5300",
    "VU": "#9C4A00",
    "EN": "#B3261E",
    "CR": "#8C1D18",
    "EW": "#5B2A86",
    "EX": "#333333",
    "DD": "#4F5B58",
    "NE": "#4F5B58",
}
ON_STATUS = "#FFFFFF"

TEXT_PAIRS: list[tuple[str, str]] = [
    (TEXT, BACKGROUND),
    (TEXT, SURFACE),
    (TEXT, SURFACE_ALT),
    (TEXT_MUTED, BACKGROUND),
    (TEXT_MUTED, SURFACE),
    (TEXT_MUTED, SURFACE_ALT),
    (ON_PRIMARY, PRIMARY),
    (ON_PRIMARY, PRIMARY_PRESSED),
    (PRIMARY, SURFACE),  # selected nav tab / secondary button text
    (PRIMARY, SURFACE_ALT),
    (DISABLED_TEXT, DISABLED_BACKGROUND),
    *((ON_STATUS, color) for color in STATUS_COLORS.values()),
]
NON_TEXT_PAIRS: list[tuple[str, str]] = [(OUTLINE, SURFACE), (OUTLINE, BACKGROUND)]

# --- Typography (Segoe UI ships with Windows: no font files to deploy) -------------------

FONT_FAMILIES = ["Segoe UI", "Arial", "sans-serif"]
FONT_SMALL_PX = 17  # nothing smaller anywhere in the console
FONT_BODY_PX = 20
FONT_BUTTON_PX = 21
FONT_HEADING_PX = 24
FONT_TITLE_PX = 30

# --- Touch targets and spacing (WCAG 2.5.5: >= 44x44 px) ---------------------------------

TOUCH_MIN_PX = 44
BUTTON_HEIGHT_PX = 64  # comfortable for children and wheelchair users
NAV_HEIGHT_PX = 80
CARD_HEIGHT_PX = 96
PHOTO_HEIGHT_PX = 240
OUTLINE_PX = 2  # border width of secondary/card buttons
RADIUS_PX = 12
SPACING_PX = 16
PADDING_PX = 20


def relative_luminance(hex_color: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    color = QColor(hex_color)
    return (
        0.2126 * channel(color.red())
        + 0.7152 * channel(color.green())
        + 0.0722 * channel(color.blue())
    )


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG 2.1 contrast ratio (1..21)."""
    lighter, darker = sorted(
        (relative_luminance(foreground), relative_luminance(background)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)
