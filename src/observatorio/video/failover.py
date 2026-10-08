"""Live/contingency source selection (RF-11).

``FailoverPolicy`` is pure logic driven by an injected clock so it can be unit-tested;
``FailoverSupervisor`` runs it on a GUI-thread QTimer. The check is a couple of
comparisons, so it never blocks the GUI.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from enum import StrEnum

from PySide6.QtCore import QObject, QTimer, Signal

from observatorio.video.frame_slot import Frame, LatestFrameSlot

log = logging.getLogger(__name__)

CHECK_INTERVAL_MS = 100
RECOVERY_MAX_GAP_S = 0.5


class SourceKind(StrEnum):
    LIVE = "live"
    CONTINGENCY = "contingency"


class FailoverPolicy:
    """Switch to contingency after ``timeout_s`` without new live frames; switch back only
    after live frames have flowed without gaps for ``recovery_s`` (hysteresis)."""

    def __init__(self, timeout_s: float, recovery_s: float, now: float) -> None:
        self._timeout_s = timeout_s
        self._recovery_s = recovery_s
        self.active = SourceKind.LIVE
        self._last_index: int | None = None
        self._last_advance = now
        self._recovering_since: float | None = None

    def update(self, live_frame: Frame | None, now: float) -> SourceKind:
        advanced = False
        if live_frame is not None and live_frame.index != self._last_index:
            self._last_index = live_frame.index
            advanced = True

        if self.active is SourceKind.LIVE:
            if advanced:
                self._last_advance = now
            elif now - self._last_advance > self._timeout_s:
                self.active = SourceKind.CONTINGENCY
                self._recovering_since = None
        elif advanced:
            gap = now - self._last_advance
            if self._recovering_since is None or gap > RECOVERY_MAX_GAP_S:
                self._recovering_since = now
            self._last_advance = now
            if now - self._recovering_since >= self._recovery_s:
                self.active = SourceKind.LIVE
                self._recovering_since = None
        return self.active


class FailoverSupervisor(QObject):
    """Watches the live slot and exposes whichever slot should be displayed."""

    source_changed = Signal(SourceKind)

    def __init__(
        self,
        live_slot: LatestFrameSlot,
        contingency_slot: LatestFrameSlot,
        timeout_s: float,
        recovery_s: float,
        clock: Callable[[], float] = time.monotonic,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._live_slot = live_slot
        self._contingency_slot = contingency_slot
        self._clock = clock
        self._policy = FailoverPolicy(timeout_s, recovery_s, clock())
        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_INTERVAL_MS)
        self._timer.timeout.connect(self.check)

    @property
    def active(self) -> SourceKind:
        return self._policy.active

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def check(self) -> None:
        previous = self._policy.active
        current = self._policy.update(self._live_slot.latest(), self._clock())
        if current is not previous:
            log.warning("Video source switched: %s -> %s", previous, current)
            self.source_changed.emit(current)

    def active_frame(self) -> Frame | None:
        slot = self._live_slot if self.active is SourceKind.LIVE else self._contingency_slot
        return slot.latest()
