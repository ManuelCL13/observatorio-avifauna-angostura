"""Inference thread: runs the detector on the newest *displayed* frame (drop-frame).

If inference is slower than the video, intermediate frames are simply skipped, so
detections never lag behind it. During failover the displayed frame comes from the
contingency video, so visitors keep seeing boxes; each result carries the frame's
``source`` so only live footage counts as a sighting.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from enum import StrEnum

from PySide6.QtCore import QThread, Signal

from observatorio.video.frame_slot import Frame
from observatorio.vision.detector import DetectionResult, Detector

log = logging.getLogger(__name__)

IDLE_POLL_S = 0.005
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
        frame_provider: Callable[[], Frame | None],
        name: str = "InferenceWorker",
    ) -> None:
        """``frame_provider`` is called from this thread; it must be thread-safe
        (e.g. ``VideoPipeline.active_frame``, which reads lock-protected slots)."""
        super().__init__()
        self.setObjectName(name)
        self._detector_factory = detector_factory
        self._frame_provider = frame_provider
        self._stop_event = threading.Event()
        self.device = ""

    def stop(self) -> None:
        self._stop_event.set()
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
        # Compare by identity: live and contingency frames have independent index counters.
        last_frame: Frame | None = None
        while not self._stop_event.is_set():
            frame = self._frame_provider()
            if frame is None or frame is last_frame:
                self._stop_event.wait(IDLE_POLL_S)
                continue
            last_frame = frame

            started = time.perf_counter()
            try:
                detections = detector.track(frame.image)
            except Exception:
                log.exception("Inference failed on frame %d", frame.index)
                self._stop_event.wait(ERROR_BACKOFF_S)
                continue
            elapsed_ms = (time.perf_counter() - started) * 1000
            self.result_ready.emit(
                DetectionResult(frame.index, frame.timestamp, detections, elapsed_ms, frame.source)
            )
