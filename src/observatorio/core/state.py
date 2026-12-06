"""Shared application state observed by every view."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal

from observatorio.config import SUPPORTED_LANGUAGES, Language
from observatorio.services.i18n import I18n

log = logging.getLogger(__name__)


class AppState(QObject):
    """Holds the UI language and the read-aloud mode. Views read texts through
    ``state.i18n`` and re-render on ``language_changed`` (RF-08: instant switch, no
    restart). Both go back to their defaults after inactivity (the next visitor)."""

    language_changed = Signal(str)
    reading_mode_changed = Signal(bool)

    def __init__(self, i18n: I18n, default_language: Language, parent: QObject | None = None):
        super().__init__(parent)
        self.i18n = i18n
        self.default_language = default_language
        self.reading_mode = False  # read aloud what is touched (accessibility)

    @property
    def language(self) -> str:
        return self.i18n.language

    def set_language(self, language: str) -> None:
        if language == self.i18n.language:
            return
        if language not in SUPPORTED_LANGUAGES:
            raise ValueError(f"Unsupported language: {language}")
        self.i18n.set_language(language)
        log.info("Language: %s", language)
        self.language_changed.emit(language)

    def set_reading_mode(self, on: bool) -> None:
        if on == self.reading_mode:
            return
        self.reading_mode = on
        log.info("Read aloud: %s", "on" if on else "off")
        self.reading_mode_changed.emit(on)

    def reset(self) -> None:
        """Back to the default language and no read aloud (after inactivity: next
        visitor)."""
        self.set_language(self.default_language)
        self.set_reading_mode(False)
