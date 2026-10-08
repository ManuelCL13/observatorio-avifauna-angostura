"""Wires detector, inference thread and sightings registry.

Detection runs on whatever is on screen (live or contingency) so the interactive
experience continues during an outage; only live results feed the daily sightings.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date

from PySide6.QtCore import QObject, Signal

from observatorio.config import SightingsSettings, VisionSettings
from observatorio.core.metrics import RateMeter
from observatorio.video.frame_slot import Frame, SourceKind
from observatorio.vision.detector import DetectionResult, Detector
from observatorio.vision.fake_detector import FakeDetector
from observatorio.vision.inference_worker import InferenceStatus, InferenceWorker
from observatorio.vision.sightings import Sighting, SightingRegistry, SightingStore

log = logging.getLogger(__name__)


def create_detector(settings: VisionSettings) -> Detector:
    if settings.backend == "fake":
        return FakeDetector()
    # Imported lazily: keeps torch/OpenVINO out of the process in fake mode.
    from observatorio.vision.ultralytics_detector import UltralyticsDetector

    return UltralyticsDetector(settings)


class VisionPipeline(QObject):
    detections_changed = Signal(object)  # DetectionResult
    sightings_changed = Signal()
    status_changed = Signal(InferenceStatus)

    def __init__(
        self,
        vision: VisionSettings,
        sightings: SightingsSettings,
        frame_provider: Callable[[], Frame | None],
        store: SightingStore | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.registry = SightingRegistry(sightings.cooldown_min)
        self._store = store
        if store is not None:
            today = store.for_day(date.today())
            self.registry.restore(today)
            log.info("Restored %d sightings from today", len(today))
        self.latest_result: DetectionResult | None = None
        self.status = InferenceStatus.LOADING
        self._fps = RateMeter()
        self._worker = InferenceWorker(lambda: create_detector(vision), frame_provider)
        self._worker.result_ready.connect(self._on_result)
        self._worker.status_changed.connect(self._on_status)

    @property
    def device(self) -> str:
        return self._worker.device

    def inference_fps(self) -> float:
        return self._fps.rate()

    def start(self) -> None:
        self._worker.start()

    def stop(self) -> None:
        self._worker.stop()

    def _on_status(self, status: InferenceStatus) -> None:
        self.status = status
        log.info("Inference status: %s (device=%s)", status, self.device or "-")
        self.status_changed.emit(status)

    def _on_result(self, result: DetectionResult) -> None:
        self.latest_result = result
        self._fps.tick()
        self.detections_changed.emit(result)
        if result.source is not SourceKind.LIVE:
            return  # contingency birds are shown for interaction but are not in the wetland
        changed: list[Sighting] = self.registry.update(result.detections)
        if changed:
            for sighting in changed:
                log.info("Sighting: %s x%d", sighting.class_name, sighting.max_count)
                self._persist(sighting)
            self.sightings_changed.emit()

    def _persist(self, sighting: Sighting) -> None:
        if self._store is None:
            return
        try:
            self._store.save(sighting)
        except Exception:  # a storage hiccup must never stop the live experience
            log.exception("Could not save sighting %s", sighting.class_name)
