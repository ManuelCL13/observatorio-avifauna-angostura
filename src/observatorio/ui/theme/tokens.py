"""Design tokens: the only place where colors and sizes are defined (WCAG 2.1 AA).

Visual identity: Colbún brand manual 2023 (``docs/marca/``, kept out of git): colors
from §1.9-1.10 and §5.3.2, typography from §1.11-1.14, logo from §1.8.

Every text/background pair used by the UI is listed in ``TEXT_PAIRS`` and checked by
``tests/unit/test_theme.py`` (contrast >= 4.5:1). The bright brand colors (blue, green,
orange, yellow) fail that contrast with white text (1.5-2.5:1), so they are used as
accents (stripe, active tab, tints) and never behind text; buttons use the brand's dark
blue, one of the button colors of §5.3.2.
"""

from __future__ import annotations

from PySide6.QtGui import QColor

from observatorio.config import PROJECT_ROOT

# --- Colbún brand colors (manual §1.9 primary, §1.10 secondary) ---------------------------

BRAND_BLUE = "#00B2E6"
BRAND_GREEN = "#8BBB2F"
BRAND_ORANGE = "#FF8031"
BRAND_GRAY = "#706F6F"
BRAND_YELLOW = "#FFCD00"
BRAND_DARK_BLUE = "#3662B2"

# "Franja decorativa" (§5.3.2): orange -> yellow -> green -> blue.
BRAND_STRIPE_STOPS = [BRAND_ORANGE, BRAND_YELLOW, BRAND_GREEN, BRAND_BLUE]
BRAND_STRIPE_PX = 6

# Small articulation of the logo, without slogan (§1.8). Digital minimum width: 56 px;
# clear space: the height of the "o" (~0.64 of the logo height) on every side (§1.6-1.7).
BRAND_LOGO = PROJECT_ROOT / "assets" / "brand" / "colbun_logo.png"
LOGO_HEIGHT_PX = 32
LOGO_MIN_WIDTH_PX = 56
LOGO_CLEAR_SPACE_RATIO = 0.64
FONTS_DIR = PROJECT_ROOT / "assets" / "fonts"

# Quiz mascot (official 3D render, background removed) and photo placeholder.
QUIBAR_IMAGE = PROJECT_ROOT / "assets" / "quibar" / "quibar.png"
QUIBAR_HEIGHT_PX = 220
QUIBAR_SMALL_HEIGHT_PX = 120
QUIBAR_QUESTION_HEIGHT_PX = 110  # beside each quiz question
BIRD_SILHOUETTE = PROJECT_ROOT / "assets" / "ui" / "bird_silhouette.svg"
ICONS_DIR = PROJECT_ROOT / "assets" / "ui" / "icons"  # Lucide (ISC licence)

# --- Video surface (wall display) --------------------------------------------------------

VIDEO_BACKGROUND = QColor(0, 0, 0)

# Debug HUD: white on 67 % black keeps > 4.5:1 contrast over any video content.
HUD_BACKGROUND = QColor(0, 0, 0, 170)
HUD_FOREGROUND = QColor(255, 255, 255)
HUD_FONT_PX = 18

# Detection boxes: brand yellow stands out on water, sky and vegetation; black label text
# on it gives ~14:1 contrast.
BOX_COLOR = QColor(BRAND_YELLOW)
BOX_LABEL_TEXT = QColor(0, 0, 0)
BOX_LINE_PX = 3
BOX_FLOCK_LINE_PX = 1  # the rest of a flock: one labelled box per species is enough
BOX_LABEL_MIN_PX = 16
BOX_LABEL_HEIGHT_RATIO = 1 / 36  # label font grows with the video height (wall display)

# Contingency banner, always shown to visitors while the recorded video plays (so its
# birds are not taken for live ones): white on brand dark blue, 5.9:1 (ON_PRIMARY on
# PRIMARY in TEXT_PAIRS).
BANNER_BACKGROUND = QColor(BRAND_DARK_BLUE)
BANNER_TEXT = QColor(255, 255, 255)
BANNER_MIN_PX = 18
BANNER_HEIGHT_RATIO = 1 / 28

# --- Console palette ---------------------------------------------------------------------

BACKGROUND = "#F4F7F9"  # cool near-white
SURFACE = "#FFFFFF"  # cards (white is a brand background, §5.3.1)
SURFACE_ALT = "#E6F6FC"  # brand blue at 10 % (nav bar, placeholders)
TEXT = "#2B2A2A"  # darkest shade of the brand gray
TEXT_MUTED = "#5E5D5D"  # brand gray darkened to reach 4.5:1 on every surface
PRIMARY = BRAND_DARK_BLUE  # buttons, selected states (white text 5.9:1)
PRIMARY_PRESSED = "#284A87"
ON_PRIMARY = "#FFFFFF"
OUTLINE = BRAND_GRAY  # borders of interactive elements (>= 3:1, WCAG 1.4.11)
DISABLED_TEXT = "#575656"
DISABLED_BACKGROUND = "#E1E5E8"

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

# Quiz feedback (white text; never colour alone: answers also get ✓ / ✗ marks).
SUCCESS = "#1E6B34"
ERROR = "#B3261E"
WARNING = "#7A5300"  # admin status: needs attention (icon + text, never colour alone)
SILHOUETTE = "#9AA4AB"  # placeholder bird drawing on SURFACE_ALT (decorative)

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
    (ON_PRIMARY, SUCCESS),
    (ON_PRIMARY, ERROR),
    (PRIMARY, BACKGROUND),  # catalog entry numbers
    (SUCCESS, BACKGROUND),  # "¡Correcto!" feedback heading
    (ERROR, BACKGROUND),  # "¡Casi!" feedback heading
    (SUCCESS, SURFACE),  # messages inside admin cards
    (ERROR, SURFACE),
    *((ON_STATUS, color) for color in STATUS_COLORS.values()),
]
NON_TEXT_PAIRS: list[tuple[str, str]] = [
    (OUTLINE, SURFACE),
    (OUTLINE, BACKGROUND),
    (OUTLINE, SURFACE_ALT),  # on-screen keyboard keys on the keyboard background
    (TEXT_MUTED, BACKGROUND),  # admin lock icon in the header
    (PRIMARY, SURFACE),  # active tab line (brand blue is only 2.5:1: stripe/tints only)
    (SUCCESS, SURFACE),  # admin: status icon and switch turned on
    (WARNING, SURFACE),  # admin: status icon that needs attention
    (ON_PRIMARY, OUTLINE),  # admin: knob of a switch turned off
]

# --- Typography (§1.11 Montserrat, OFL licence, bundled in assets/fonts) ------------------
# Hierarchy (§1.14): titles Extra Bold, lead text Medium, body Regular, others Bold.
# Arial is the brand's system fallback (§1.13).

FONT_FAMILIES = ["Montserrat", "Arial", "sans-serif"]
FONT_SMALL_PX = 17  # nothing smaller anywhere in the console
FONT_BODY_PX = 20
FONT_BUTTON_PX = 21
FONT_HEADING_PX = 24
FONT_TITLE_PX = 30
WEIGHT_TITLE = 800  # Extra Bold
WEIGHT_HEADING = 700  # Bold
WEIGHT_BUTTON = 700  # Bold ("otros")
WEIGHT_LEAD = 500  # Medium

# --- Touch targets and spacing (WCAG 2.5.5: >= 44x44 px) ---------------------------------

TOUCH_MIN_PX = 44
BUTTON_HEIGHT_PX = 64  # comfortable for children and wheelchair users
NAV_HEIGHT_PX = 80
CARD_HEIGHT_PX = 96
# Bird photos fill the available width at this aspect ratio (cropped to the centre), up to
# a maximum height: big on the card, smaller in the bird-guide grid.
PHOTO_ASPECT = 3 / 2
PHOTO_MAX_HEIGHT_PX = 420
ENTRY_PHOTO_MAX_HEIGHT_PX = 220
# On a wide touch screen the console is a centred column (content + side panel): full-
# width buttons on a 2560 px monitor would be hard to scan and to reach.
CONSOLE_MAX_WIDTH_PX = 1440
# Side panel ("On screen now" + today's sightings), shown when the console is at least
# SIDEBAR_BREAKPOINT_PX wide; narrower consoles (split mode, notebooks) use the "Today" tab.
SIDEBAR_WIDTH_PX = 380
SIDEBAR_BREAKPOINT_PX = 1000
GUIDE_COLUMNS = 2
GUIDE_COLUMNS_WIDE = 3  # when the guide is at least GUIDE_WIDE_MIN_PX wide
GUIDE_WIDE_MIN_PX = 900
OUTLINE_PX = 2  # border width of secondary/card buttons
FOCUS_OUTLINE_PX = 3  # border of the text field being edited
# Admin panel (Phase 7).
LOCK_BUTTON_PX = 48  # discreet header button, still >= 44 px
LOCK_ICON_PX = 26
FIELD_HEIGHT_PX = 56  # single-line text fields
TEXT_AREA_HEIGHT_PX = 130  # multi-line fields (descriptions)
KEY_HEIGHT_PX = 56  # on-screen keyboard keys (>= 44 px wide too)
KEYBOARD_MAX_WIDTH_PX = 1100  # wider keyboards make the outer keys hard to reach
# Admin layout: a side menu beside the page when the panel is wide enough; narrower panels
# (not a real kiosk screen) move through the cards of the home page and "Back".
ADMIN_MENU_MIN_PX = 1000  # panel width that fits the menu and a page
ADMIN_MENU_WIDTH_PX = 324
ADMIN_MENU_ITEM_PX = 54
ADMIN_CONTENT_MAX_PX = 1400  # lines and buttons never stretch over a whole big screen
ADMIN_WIDE_MIN_PX = 820  # page width with two columns
ADMIN_CARD_MIN_PX = 228  # narrowest card of a grid
ADMIN_MEDIA_COLUMN_PX = 340  # photo and song beside the texts of a card
ADMIN_LOGIN_WIDTH_PX = 480
ADMIN_TILE_HEIGHT_PX = 150  # picture on top of the cards of the admin home
ADMIN_ICON_PX = 24
ADMIN_TILE_ICON_PX = 68
SWITCH_WIDTH_PX = 80
SWITCH_HEIGHT_PX = 46
VIDEO_PREVIEW_HEIGHT_PX = 270
VIDEO_PREVIEW_WIDTH_PX = 480  # 16:9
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
