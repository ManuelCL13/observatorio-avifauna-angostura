"""Registers the bundled brand fonts (Montserrat, OFL) with Qt.

Must run after the QApplication exists and before the stylesheet is applied. If the
files are missing, Qt falls back to the next family in ``tokens.FONT_FAMILIES`` (Arial,
the brand's own system fallback), so the app still works.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtGui import QFontDatabase

from observatorio.ui.theme import tokens

log = logging.getLogger(__name__)


def load_brand_fonts(fonts_dir: Path = tokens.FONTS_DIR) -> set[str]:
    """Register every .ttf in ``fonts_dir``; returns the font families loaded."""
    families: set[str] = set()
    for ttf in sorted(fonts_dir.glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(ttf))
        if font_id < 0:
            log.warning("Could not load font %s", ttf.name)
            continue
        families.update(QFontDatabase.applicationFontFamilies(font_id))
    brand_family = tokens.FONT_FAMILIES[0]
    if brand_family in families:
        log.info("Brand font loaded: %s", brand_family)
    else:
        log.warning("Brand font %s not found in %s; using fallback", brand_family, fonts_dir)
    return families
