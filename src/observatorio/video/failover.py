"""Live/contingency source selection (RF-11).

``FailoverPolicy`` is pure logic driven by an injected clock so it can be unit-tested;
``FailoverSupervisor`` runs it on a GUI-thread QTimer. The check is a couple of
comparisons, so it never blocks the GUI.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from observatorio.video.frame_slot import Frame, LatestFrameSlot, SourceKind

__all__ = ["FailoverPolicy", "FailoverSupervisor", "SourceKind"]

log = logging.getLogger(__name__)

CHECK_INTERVAL_MS = 100
RECOVERY_MAX_GAP_S = 0.5


class FailoverPolicy:
    """Switch to contingency after ``timeout_s`` without new live frames; switch back only
    after live frames have flowed without gaps for ``recovery_s`` (hysteresis).

    At startup the camera is still connecting, which is not an outage: until the first
    live frame (``connecting``) the policy waits up to ``startup_grace_s`` before switching,
    so the contingency banner does not flash for a few seconds on every start."""

    def __init__(
        self, timeout_s: float, recovery_s: float, now: float, startup_grace_s: float = 0.0
    ) -> None:
        self._timeout_s = timeout_s
        self._recovery_s = recovery_s
        self._startup_limit_s = max(timeout_s, startup_grace_s)
        self.active = SourceKind.LIVE
        self.connecting = True  # no live frame seen yet since startup
        self._last_index: int | None = None
        self._last_advance = now
        self._recovering_since: float | None = None

    def update(self, live_frame: Frame | None, now: float) -> SourceKind:
        advanced = False
        if live_frame is not None and live_frame.index != self._last_index:
            self._last_index = live_frame.index
            advanced = True

        if self.active is SourceKind.LIVE:
            limit = self._startup_limit_s if self.connecting else self._timeout_s
            if advanced:
                self._last_advance = now
                self.connecting = False
            elif now - self._last_advance > limit:
                self.active = SourceKind.CONTINGENCY
                self.connecting = False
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
        startup_grace_s: float = 0.0,
    ) -> None:
        super().__init__(parent)
        self._live_slot = live_slot
        self._contingency_slot = contingency_slot
        self._clock = clock
        self._policy = FailoverPolicy(timeout_s, recovery_s, clock(), startup_grace_s)
        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_INTERVAL_MS)
        self._timer.timeout.connect(self.check)

    @property
    def active(self) -> SourceKind:
        return self._policy.active

    @property
    def connecting(self) -> bool:
        """Startup: still waiting for the first live frame (within the grace period)."""
        return self._policy.connecting

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def check(self) -> None:
        previous, was_connecting = self._policy.active, self._policy.connecting
        current = self._policy.update(self._live_slot.latest(), self._clock())
        if current is not previous:
            log.warning("Video source switched: %s -> %s", previous, current)
            self.source_changed.emit(current)
        elif was_connecting and not self._policy.connecting:
            log.info("Live video connected")
            self.source_changed.emit(current)  # so the "connecting" notice goes away

    def active_frame(self) -> Frame | None:
        slot = self._live_slot if self.active is SourceKind.LIVE else self._contingency_slot
        return slot.latest()
