"""Qt stylesheet generated from the design tokens (single source of truth).

Widgets opt in through dynamic properties:
- ``QLabel[role=title|heading|body|muted|scientific|badge|placeholder]``
- ``QPushButton[variant=primary|secondary|nav|card|danger|key|lock|menu]`` (see ``TouchButton``)
- ``QLineEdit``, ``QPlainTextEdit``, ``QComboBox``, ``QCheckBox`` (admin forms)
- ``QFrame[role=card|adminCard]``
- ``QLabel[status=LC|NT|...]`` for IUCN badges

Every rule is scoped under ``#console``: in Qt stylesheets an ID selector outweighs any
number of attribute selectors, so an unscoped ``QPushButton[variant=primary]`` would
lose to the base ``#console QWidget`` rule (dark text on the dark button = failed
contrast).
"""

from __future__ import annotations

from observatorio.ui.theme import tokens as t

SCOPE = "#console"
SCROLLBAR_PX = 10


def build_stylesheet() -> str:
    families = ", ".join(f'"{family}"' for family in t.FONT_FAMILIES)
    s = SCOPE
    status_rules = "\n".join(
        f'{s} QLabel[status="{code}"] {{ background: {color}; }}'
        for code, color in t.STATUS_COLORS.items()
    )
    last = len(t.BRAND_STRIPE_STOPS) - 1
    stripe_stops = ", ".join(
        f"stop:{i / last:.2f} {color}" for i, color in enumerate(t.BRAND_STRIPE_STOPS)
    )
    return f"""
{s} {{
    background: {t.BACKGROUND};
}}
{s} QWidget {{
    font-family: {families};
    font-size: {t.FONT_BODY_PX}px;
    color: {t.TEXT};
}}
{s} QScrollArea, {s} QScrollArea > QWidget > QWidget {{
    background: transparent;
    border: none;
}}
{s} QScrollBar:vertical {{
    background: transparent;
    width: {SCROLLBAR_PX}px;
    margin: 0;
}}
{s} QScrollBar::handle:vertical {{
    background: {t.OUTLINE};
    border-radius: {SCROLLBAR_PX // 2}px;
    min-height: {t.TOUCH_MIN_PX}px;
}}
{s} QScrollBar::add-line:vertical, {s} QScrollBar::sub-line:vertical,
{s} QScrollBar::add-page:vertical, {s} QScrollBar::sub-page:vertical {{
    height: 0;
    background: none;
}}

{s} QLabel[role="title"] {{ font-size: {t.FONT_TITLE_PX}px; font-weight: {t.WEIGHT_TITLE}; }}
{s} QLabel[role="heading"] {{
    font-size: {t.FONT_HEADING_PX}px;
    font-weight: {t.WEIGHT_HEADING};
}}
{s} QLabel[role="muted"] {{
    font-size: {t.FONT_SMALL_PX}px;
    font-weight: {t.WEIGHT_LEAD};
    color: {t.TEXT_MUTED};
}}
{s} QLabel[role="scientific"] {{ font-style: italic; color: {t.TEXT_MUTED}; }}
{s} QLabel[role="badge"] {{
    font-size: {t.FONT_SMALL_PX}px;
    font-weight: {t.WEIGHT_BUTTON};
    color: {t.ON_STATUS};
    border-radius: {t.RADIUS_PX // 2}px;
    padding: 4px 12px;
}}
{status_rules}
{s} QLabel[role="placeholder"] {{
    background: {t.SURFACE_ALT};
    border-radius: {t.RADIUS_PX}px;
    color: {t.TEXT_MUTED};
    font-size: {t.FONT_SMALL_PX}px;
}}
{s} QFrame[role="card"] {{
    background: {t.SURFACE};
    border-radius: {t.RADIUS_PX}px;
}}
#consoleBackdrop {{
    background: {t.BACKGROUND};  /* side margins around the console on wide screens */
}}
{s} #sidePanel {{
    background: {t.SURFACE_ALT};
    border-left: {t.OUTLINE_PX}px solid {t.DISABLED_BACKGROUND};
}}
{s} #navBar {{
    background: {t.SURFACE_ALT};
}}
{s} #brandStripe {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, {stripe_stops});
}}

{s} QPushButton {{
    min-height: {t.BUTTON_HEIGHT_PX}px;
    border-radius: {t.RADIUS_PX}px;
    font-size: {t.FONT_BUTTON_PX}px;
    font-weight: {t.WEIGHT_BUTTON};
    padding: 0 {t.PADDING_PX}px;
}}
{s} QPushButton[variant="primary"] {{
    background: {t.PRIMARY};
    color: {t.ON_PRIMARY};
    border: none;
}}
{s} QPushButton[variant="primary"]:pressed {{ background: {t.PRIMARY_PRESSED}; }}
{s} QPushButton[variant="secondary"], {s} QPushButton[variant="card"] {{
    background: {t.SURFACE};
    color: {t.PRIMARY};
    border: {t.OUTLINE_PX}px solid {t.OUTLINE};
}}
{s} QPushButton[variant="card"] {{
    min-height: {t.CARD_HEIGHT_PX}px;
    text-align: left;
    color: {t.TEXT};
}}
{s} QPushButton[variant="secondary"]:pressed, {s} QPushButton[variant="card"]:pressed {{
    background: {t.SURFACE_ALT};
}}
{s} QPushButton[variant="secondary"]:checked {{
    background: {t.PRIMARY};
    color: {t.ON_PRIMARY};
    border-color: {t.PRIMARY};
}}
{s} QPushButton[variant="nav"] {{
    background: transparent;
    color: {t.TEXT_MUTED};
    border: none;
    border-radius: 0;
    min-height: {t.NAV_HEIGHT_PX}px;
}}
{s} QPushButton[variant="nav"]:checked {{
    color: {t.PRIMARY};
    border-top: 4px solid {t.PRIMARY};
    background: {t.SURFACE};
}}
{s} QPushButton:disabled {{
    background: {t.DISABLED_BACKGROUND};
    color: {t.DISABLED_TEXT};
    border: none;
}}

{s} QPushButton[variant="choice"], {s} QPushButton[variant="entry"] {{
    background: {t.SURFACE};
    border: {t.OUTLINE_PX}px solid {t.OUTLINE};
    text-align: left;
}}
{s} QPushButton[variant="choice"]:pressed, {s} QPushButton[variant="entry"]:pressed {{
    background: {t.SURFACE_ALT};
}}
{s} QPushButton[variant="choice"][state="correct"] {{
    background: {t.SUCCESS};
    border-color: {t.SUCCESS};
}}
{s} QPushButton[variant="choice"][state="wrong"] {{
    background: {t.ERROR};
    border-color: {t.ERROR};
}}
{s} QPushButton[state="correct"] QLabel, {s} QPushButton[state="wrong"] QLabel {{
    color: {t.ON_PRIMARY};
}}
{s} QLabel[role="choice"] {{ font-weight: {t.WEIGHT_BUTTON}; }}
{s} QLabel[role="entryNumber"] {{
    font-size: {t.FONT_SMALL_PX}px;
    font-weight: {t.WEIGHT_HEADING};
    color: {t.PRIMARY};
}}
{s} QLabel[role="entryName"] {{ font-weight: {t.WEIGHT_HEADING}; }}
{s} QLabel[role="entryScientific"] {{
    font-size: {t.FONT_SMALL_PX}px;
    font-style: italic;
    color: {t.TEXT_MUTED};
}}
{s} QLabel[role="photo"] {{
    background: {t.SURFACE_ALT};
    border-radius: {t.RADIUS_PX // 2}px;
}}

{s} QPushButton[variant="danger"] {{
    background: {t.ERROR};
    color: {t.ON_PRIMARY};
    border: none;
}}
{s} QPushButton[variant="lock"] {{
    background: transparent;
    border: none;
    padding: 0;
    min-height: {t.LOCK_BUTTON_PX}px;
}}
{s} QPushButton[variant="lock"]:pressed {{ background: {t.SURFACE_ALT}; }}
{s} QPushButton#readingMode {{ padding: 0; min-height: {t.TOUCH_MIN_PX}px; }}
{s} QPushButton[variant="menu"] {{
    background: transparent;
    color: {t.TEXT_MUTED};
    border: none;
    text-align: left;
    padding: 0 {t.PADDING_PX // 2}px;
    min-height: {t.ADMIN_MENU_ITEM_PX}px;
    font-size: {t.FONT_BODY_PX}px;
    font-weight: {t.WEIGHT_LEAD};
}}
{s} QPushButton[variant="menu"]:pressed {{ background: {t.SURFACE_ALT}; }}
{s} QPushButton[variant="menu"]:checked {{
    background: {t.PRIMARY};
    color: {t.ON_PRIMARY};
    font-weight: {t.WEIGHT_BUTTON};
}}
{s} #adminMenu {{
    background: {t.SURFACE};
    border-right: {t.OUTLINE_PX}px solid {t.DISABLED_BACKGROUND};
}}
{s} QFrame[role="adminCard"] {{
    background: {t.SURFACE};
    border: 1px solid {t.DISABLED_BACKGROUND};
    border-radius: {t.RADIUS_PX}px;
}}
{s} QLabel[role="iconTile"] {{
    background: {t.SURFACE_ALT};
    border-radius: {t.RADIUS_PX // 2}px;
}}
{s} #virtualKeyboard {{
    background: {t.SURFACE_ALT};
    border-top: {t.OUTLINE_PX}px solid {t.DISABLED_BACKGROUND};
}}
{s} QPushButton[variant="key"] {{
    background: {t.SURFACE};
    color: {t.TEXT};
    border: {t.OUTLINE_PX}px solid {t.OUTLINE};
    border-radius: {t.RADIUS_PX // 2}px;
    padding: 0;
    min-height: {t.KEY_HEIGHT_PX}px;
}}
{s} QPushButton[variant="key"]:pressed {{ background: {t.SURFACE_ALT}; }}
{s} QPushButton[variant="key"]:checked {{
    background: {t.PRIMARY};
    color: {t.ON_PRIMARY};
    border-color: {t.PRIMARY};
}}

{s} QLineEdit, {s} QPlainTextEdit, {s} QComboBox {{
    background: {t.SURFACE};
    color: {t.TEXT};
    border: {t.OUTLINE_PX}px solid {t.OUTLINE};
    border-radius: {t.RADIUS_PX // 2}px;
    padding: 4px 12px;
    selection-background-color: {t.PRIMARY};
    selection-color: {t.ON_PRIMARY};
}}
{s} QLineEdit, {s} QComboBox {{ min-height: {t.FIELD_HEIGHT_PX - 2 * t.OUTLINE_PX - 8}px; }}
{s} QLineEdit:focus, {s} QPlainTextEdit:focus {{
    border: {t.FOCUS_OUTLINE_PX}px solid {t.PRIMARY};
}}
{s} QComboBox::drop-down {{ border: none; width: {t.TOUCH_MIN_PX}px; }}
{s} QComboBox::down-arrow {{
    image: url("{(t.ICONS_DIR / "chevron-down.svg").as_posix()}");
    width: {t.ADMIN_ICON_PX}px;
    height: {t.ADMIN_ICON_PX}px;
}}
{s} QComboBox QAbstractItemView {{
    background: {t.SURFACE};
    color: {t.TEXT};
    selection-background-color: {t.PRIMARY};
    selection-color: {t.ON_PRIMARY};
}}
{s} QComboBox QAbstractItemView::item {{ min-height: {t.TOUCH_MIN_PX}px; }}
{s} QCheckBox {{ spacing: {t.SPACING_PX}px; min-height: {t.TOUCH_MIN_PX}px; }}
{s} QCheckBox::indicator {{ width: 32px; height: 32px; }}
{s} QLabel[role="fieldLabel"] {{ font-weight: {t.WEIGHT_HEADING}; }}
{s} QLabel[role="error"] {{ font-weight: {t.WEIGHT_BUTTON}; color: {t.ERROR}; }}
{s} QLabel[role="success"] {{ font-weight: {t.WEIGHT_BUTTON}; color: {t.SUCCESS}; }}
{s} QLabel[role="correct"] {{ font-size: {t.FONT_HEADING_PX}px; font-weight: {t.WEIGHT_TITLE};
    color: {t.SUCCESS}; }}
{s} QLabel[role="wrong"] {{ font-size: {t.FONT_HEADING_PX}px; font-weight: {t.WEIGHT_TITLE};
    color: {t.ERROR}; }}
"""
