"""Shared application state observed by every view."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal

from observatorio.config import SUPPORTED_LANGUAGES, Language
from observatorio.services.i18n import I18n

log = logging.getLogger(__name__)


class AppState(QObject):
    """Holds the UI language. Views read texts through ``state.i18n`` and re-render on
    ``language_changed`` (RF-08: instant switch, no restart)."""

    language_changed = Signal(str)

    def __init__(self, i18n: I18n, default_language: Language, parent: QObject | None = None):
        super().__init__(parent)
        self.i18n = i18n
        self.default_language = default_language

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

    def reset(self) -> None:
        """Back to the default language (after inactivity: next visitor)."""
        self.set_language(self.default_language)
