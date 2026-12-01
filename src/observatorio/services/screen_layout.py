"""Which screen shows the console and which the video, as chosen in the admin panel.

With two screens the app guesses (``ui.touch_screen_name`` or the primary screen gets the
console). If the guess is wrong, e.g. the cables were swapped, the staff can swap them
from the admin panel; the choice is a content setting, so it survives a restart. The app
connects ``changed`` to ``ScreenManager.apply_current``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication

from observatorio.data.repositories import SettingsRepository

log = logging.getLogger(__name__)

SETTING_KEY = "screens_swapped"


def connected_screens() -> int:
    return len(QGuiApplication.screens())


class ScreenLayout(QObject):
    changed = Signal()

    def __init__(
        self,
        settings: SettingsRepository,
        screen_count: Callable[[], int] = connected_screens,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._screen_count = screen_count

    @property
    def swapped(self) -> bool:
        return self._settings.get(SETTING_KEY) == "1"

    def can_swap(self) -> bool:
        """Only meaningful with two or more screens (one screen = split window)."""
        return self._screen_count() >= 2

    def toggle(self) -> None:
        swapped = not self.swapped
        self._settings.set(SETTING_KEY, "1" if swapped else None)  # None = default layout
        log.info("Screens swapped from the admin panel: %s", swapped)
        self.changed.emit()
