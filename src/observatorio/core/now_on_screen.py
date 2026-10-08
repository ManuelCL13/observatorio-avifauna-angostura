"""Which species are on screen right now (console "On screen now" list).

Detections arrive ~24 times per second; this reduces them to a stable list of species
that only changes when a species appears or has been gone for ``hold_s``.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from observatorio.vision.detector import DetectionResult

EXPIRY_CHECK_MS = 500


class NowOnScreen(QObject):
    changed = Signal()

    def __init__(
        self,
        hold_s: float,
        clock: Callable[[], float] = time.monotonic,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._hold_s = hold_s
        self._clock = clock
        self._last_seen: dict[str, float] = {}  # insertion order = order of appearance
        self._timer = QTimer(self)
        self._timer.setInterval(EXPIRY_CHECK_MS)
        self._timer.timeout.connect(self.expire)
        self._timer.start()

    def classes(self) -> list[str]:
        return list(self._last_seen)

    def update(self, result: DetectionResult) -> None:
        now = self._clock()
        appeared = False
        for detection in result.detections:
            appeared |= detection.class_name not in self._last_seen
            self._last_seen[detection.class_name] = now
        expired = self._drop_expired(now)
        if appeared or expired:
            self.changed.emit()

    def expire(self) -> None:
        if self._drop_expired(self._clock()):
            self.changed.emit()

    def _drop_expired(self, now: float) -> bool:
        gone = [name for name, seen in self._last_seen.items() if now - seen > self._hold_s]
        for name in gone:
            del self._last_seen[name]
        return bool(gone)
