"""UI string translation backed by ``locales/<lang>.json``.

Minimal version for Phase 0; Phase 4 adds the ``languageChanged`` signal and the
on-screen language selector.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from observatorio.config import PROJECT_ROOT

LOCALES_DIR = PROJECT_ROOT / "locales"
FALLBACK_LANGUAGE = "es"

log = logging.getLogger(__name__)


def load_locale(language: str, locales_dir: Path = LOCALES_DIR) -> dict[str, str]:
    with (locales_dir / f"{language}.json").open(encoding="utf-8") as f:
        data: dict[str, str] = json.load(f)
    return data


class I18n:
    def __init__(self, language: str, locales_dir: Path = LOCALES_DIR) -> None:
        self._locales_dir = locales_dir
        self._fallback = load_locale(FALLBACK_LANGUAGE, locales_dir)
        self._strings = self._fallback
        self.language = FALLBACK_LANGUAGE
        self.set_language(language)

    def set_language(self, language: str) -> None:
        self._strings = load_locale(language, self._locales_dir)
        self.language = language

    def has(self, key: str) -> bool:
        return key in self._strings or key in self._fallback

    def t(self, key: str, /, **params: object) -> str:
        """Translate ``key``; falls back to Spanish, then to the key itself."""
        text = self._strings.get(key) or self._fallback.get(key)
        if text is None:
            log.warning("Missing translation key: %s", key)
            return key
        return text.format(**params) if params else text
