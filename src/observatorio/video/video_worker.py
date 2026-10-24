"""Capture thread: reads a FrameSource into a LatestFrameSlot, reconnecting with backoff."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from PySide6.QtCore import QThread, Signal

from observatorio.video.frame_slot import Frame, LatestFrameSlot, SourceKind, to_qimage
from observatorio.video.sources import FrameSource

log = logging.getLogger(__name__)

INITIAL_BACKOFF_S = 0.5
PAUSE_POLL_S = 0.05


class VideoWorker(QThread):
    """Owns one FrameSource for its whole life; the GUI only reads the slot."""

    connection_changed = Signal(bool)

    def __init__(
        self,
        source_factory: Callable[[], FrameSource],
        slot: LatestFrameSlot,
        reconnect_max_s: float,
        name: str,
        kind: SourceKind = SourceKind.LIVE,
    ) -> None:
        super().__init__()
        self.setObjectName(name)
        self._source_factory = source_factory
        self._slot = slot
        self._kind = kind
        self._reconnect_max_s = reconnect_max_s
        self._stop_event = threading.Event()
        self._running = threading.Event()
        self._running.set()
        self._reopen = threading.Event()
        self._index = 0

    def set_paused(self, paused: bool) -> None:
        """Paused workers keep their source open but stop reading frames."""
        if paused:
            self._running.clear()
        else:
            self._running.set()

    @property
    def paused(self) -> bool:
        return not self._running.is_set()

    def reopen(self) -> None:
        """Close the current source and open a fresh one from the factory (e.g. the
        admin picked another contingency video). Works while paused too."""
        self._reopen.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._running.set()
        self.wait()

    def run(self) -> None:
        threading.current_thread().name = self.objectName()  # readable %(threadName)s in logs
        backoff = INITIAL_BACKOFF_S
        while not self._stop_event.is_set():
            self._reopen.clear()
            try:
                if self._play_source(backoff):
                    backoff = INITIAL_BACKOFF_S
                    continue
            except Exception:  # a decoder or driver error must never end the capture thread
                log.exception("%s: source failed, retrying in %.1fs", self.objectName(), backoff)
            self._stop_event.wait(backoff)
            backoff = min(backoff * 2, self._reconnect_max_s)
        log.info("%s: stopped", self.objectName())

    def _play_source(self, backoff: float) -> bool:
        """Open a fresh source and read it until it is lost, replaced or stopped.
        False if it could not be opened."""
        source = self._source_factory()
        try:
            if not source.open():
                log.warning(
                    "%s: cannot open %s, retrying in %.1fs", self.objectName(), source.name, backoff
                )
                return False
            log.info("%s: connected to %s", self.objectName(), source.name)
            self.connection_changed.emit(True)
            try:
                self._read_loop(source)
            finally:
                self.connection_changed.emit(False)
        finally:
            source.release()
        if self._reopen.is_set():
            log.info("%s: switching source", self.objectName())
        elif not self._stop_event.is_set():
            log.warning("%s: lost %s, reconnecting", self.objectName(), source.name)
        return True

    def _read_loop(self, source: FrameSource) -> None:
        pace_fps = source.pace_fps
        period = 1.0 / pace_fps if pace_fps else 0.0
        next_due = time.monotonic()
        while not self._stop_event.is_set():
            if self._reopen.is_set():
                return
            if not self._running.is_set():
                self._stop_event.wait(PAUSE_POLL_S)
                next_due = time.monotonic()
                continue

            image = source.read()
            if image is None:
                return
            self._index += 1
            self._slot.put(
                Frame(image, to_qimage(image), self._index, time.monotonic(), self._kind)
            )

            if period:
                next_due += period
                delay = next_due - time.monotonic()
                if delay > 0:
                    self._stop_event.wait(delay)
                else:
                    next_due = time.monotonic()  # fell behind: don't try to catch up
