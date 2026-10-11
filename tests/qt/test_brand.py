from pathlib import Path

from pytestqt.qtbot import QtBot

from observatorio.ui.theme import tokens
from observatorio.ui.theme.fonts import load_brand_fonts


def test_brand_assets_are_bundled() -> None:
    assert tokens.BRAND_LOGO.is_file()
    assert (tokens.FONTS_DIR / "OFL.txt").is_file()  # Montserrat licence travels with it
    assert len(list(tokens.FONTS_DIR.glob("Montserrat-*.ttf"))) >= 5


def test_brand_font_is_registered(qtbot: QtBot) -> None:
    assert tokens.FONT_FAMILIES[0] in load_brand_fonts()


def test_missing_fonts_fall_back_gracefully(qtbot: QtBot, tmp_path: Path) -> None:
    assert load_brand_fonts(tmp_path) == set()
