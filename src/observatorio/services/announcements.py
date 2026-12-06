"""Say which bird just appeared on screen (read aloud, stage 3; user decision 06-12-2026).

Only when the admin turned it on (a content setting, off by default) and the visitor has
read aloud on. It never interrupts: if the voice is already speaking, a bird song plays
or the admin panel is open, the announcement is skipped. The same species is not
announced again for ``cooldown_s``, and birds the model could not identify (generic
card) are never announced.
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable

from PySide6.QtCore import QObject

from observatorio.core.now_on_screen import NowOnScreen
from observatorio.core.state import AppState
from observatorio.data.repositories import SettingsRepository, SpeciesRepository
from observatorio.services.audio import AudioService
from observatorio.services.speech import SpeechService

log = logging.getLogger(__name__)

SETTING_KEY = "announce_detections"


class DetectionAnnouncements(QObject):
    def __init__(
        self,
        settings: SettingsRepository,
        state: AppState,
        speech: SpeechService,
        audio: AudioService,
        species: SpeciesRepository,
        now_on_screen: NowOnScreen,
        cooldown_s: float,
        clock: Callable[[], float] = time.monotonic,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._state = state
        self._speech = speech
        self._audio = audio
        self._species = species
        self._now_on_screen = now_on_screen
        self._cooldown_s = cooldown_s
        self._clock = clock
        self._enabled = settings.get(SETTING_KEY) == "1"
        self._on_screen: set[str] = set()
        self._announced: dict[str, float] = {}  # species key -> when
        self.busy: Callable[[], bool] = lambda: False  # e.g. the admin panel is open
        now_on_screen.changed.connect(self._on_changed)

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, on: bool) -> None:
        self._enabled = on
        self._settings.set(SETTING_KEY, "1" if on else None)  # None = default (off)
        log.info("Announce detected birds: %s", "on" if on else "off")

    def _quiet(self) -> bool:
        return (
            not self._enabled
            or not self._state.reading_mode
            or self._speech.speaking
            or self._audio.is_playing
            or self.busy()
        )

    def _on_changed(self) -> None:
        classes = self._now_on_screen.classes()
        appeared = [name for name in classes if name not in self._on_screen]
        self._on_screen = set(classes)
        if not appeared or self._quiet():
            return
        language, now = self._state.language, self._clock()
        names: list[str] = []
        for class_name in appeared:
            card = self._species.card_for_class(class_name, language)
            if card is None or not card.in_catalog or card.common_name in names:
                continue
            if now - self._announced.get(card.key, -math.inf) < self._cooldown_s:
                continue
            self._announced[card.key] = now
            names.append(card.common_name)
        if not names:
            return
        t = self._state.i18n.t
        joined = (
            names[0]
            if len(names) == 1
            else f"{', '.join(names[:-1])} {t('speech.and')} {names[-1]}"
        )
        self._speech.say(t("speech.detected", names=joined), language)
