from typing import get_args

import pytest

from observatorio.data.schemas import ConservationStatus
from observatorio.ui.theme import tokens
from observatorio.ui.theme.stylesheet import SCOPE, build_stylesheet

WCAG_AA_TEXT = 4.5
WCAG_AA_NON_TEXT = 3.0


@pytest.mark.parametrize(("foreground", "background"), tokens.TEXT_PAIRS)
def test_text_colors_meet_wcag_aa(foreground: str, background: str) -> None:
    assert tokens.contrast_ratio(foreground, background) >= WCAG_AA_TEXT


@pytest.mark.parametrize(("foreground", "background"), tokens.NON_TEXT_PAIRS)
def test_outlines_meet_non_text_contrast(foreground: str, background: str) -> None:
    assert tokens.contrast_ratio(foreground, background) >= WCAG_AA_NON_TEXT


def test_contrast_ratio_reference_values() -> None:
    assert tokens.contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert tokens.contrast_ratio("#777777", "#777777") == pytest.approx(1.0)


def test_every_conservation_status_has_a_badge_color() -> None:
    assert set(get_args(ConservationStatus)) == set(tokens.STATUS_COLORS)


def test_touch_targets_respect_wcag_minimum() -> None:
    assert tokens.TOUCH_MIN_PX >= 44
    assert min(tokens.BUTTON_HEIGHT_PX, tokens.NAV_HEIGHT_PX, tokens.CARD_HEIGHT_PX) >= 44


def test_every_stylesheet_rule_is_scoped_to_the_console() -> None:
    """Unscoped rules lose to ``#console QWidget`` in Qt (see stylesheet.py docstring)."""
    selectors = [
        block.split("{")[0].strip() for block in build_stylesheet().split("}") if "{" in block
    ]
    for selector_group in selectors:
        for selector in selector_group.split(","):
            assert selector.strip().startswith(SCOPE), selector
