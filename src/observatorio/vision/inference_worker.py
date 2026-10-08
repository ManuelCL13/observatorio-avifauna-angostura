"""Inference thread: runs the detector on the newest live frame only (drop-frame).

If inference is slower than the camera, intermediate frames are simply skipped, so
detections never lag behind the video.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from enum import StrEnum

from PySide6.QtCore import QThread, Signal

from observatorio.video.frame_slot import LatestFrameSlot
from observatorio.vision.detector import DetectionResult, Detector

log = logging.getLogger(__name__)

IDLE_POLL_S = 0.005
PAUSE_POLL_S = 0.05
ERROR_BACKOFF_S = 1.0


class InferenceStatus(StrEnum):
    LOADING = "loading"
    READY = "ready"
    ERROR = "error"


class InferenceWorker(QThread):
    result_ready = Signal(object)  # DetectionResult
    status_changed = Signal(InferenceStatus)

    def __init__(
        self,
        detector_factory: Callable[[], Detector],
        slot: LatestFrameSlot,
        name: str = "InferenceWorker",
    ) -> None:
        super().__init__()
        self.setObjectName(name)
        self._detector_factory = detector_factory
        self._slot = slot
        self._stop_event = threading.Event()
        self._running = threading.Event()
        self._running.set()
        self.device = ""

    def set_paused(self, paused: bool) -> None:
        if paused:
            self._running.clear()
        else:
            self._running.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._running.set()
        self.wait()

    def run(self) -> None:
        threading.current_thread().name = self.objectName()
        self.status_changed.emit(InferenceStatus.LOADING)
        detector = self._detector_factory()
        try:
            detector.load()
        except Exception:
            log.exception("Detector failed to load; detection disabled")
            self.status_changed.emit(InferenceStatus.ERROR)
            return

        self.device = detector.device
        self.status_changed.emit(InferenceStatus.READY)
        try:
            self._loop(detector)
        finally:
            detector.close()
            log.info("%s: stopped", self.objectName())

    def _loop(self, detector: Detector) -> None:
        last_index: int | None = None
        while not self._stop_event.is_set():
            if not self._running.is_set():
                self._stop_event.wait(PAUSE_POLL_S)
                continue
            frame = self._slot.latest()
            if frame is None or frame.index == last_index:
                self._stop_event.wait(IDLE_POLL_S)
                continue
            last_index = frame.index

            started = time.perf_counter()
            try:
                detections = detector.track(frame.image)
            except Exception:
                log.exception("Inference failed on frame %d", frame.index)
                self._stop_event.wait(ERROR_BACKOFF_S)
                continue
            elapsed_ms = (time.perf_counter() - started) * 1000
            self.result_ready.emit(
                DetectionResult(frame.index, frame.timestamp, detections, elapsed_ms)
            )
