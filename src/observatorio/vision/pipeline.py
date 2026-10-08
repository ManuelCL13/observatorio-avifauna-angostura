"""Wires detector, inference thread and sightings registry; pauses AI on contingency."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal

from observatorio.config import SightingsSettings, VisionSettings
from observatorio.core.metrics import RateMeter
from observatorio.video.failover import SourceKind
from observatorio.video.frame_slot import LatestFrameSlot
from observatorio.vision.detector import DetectionResult, Detector
from observatorio.vision.fake_detector import FakeDetector
from observatorio.vision.inference_worker import InferenceStatus, InferenceWorker
from observatorio.vision.sightings import Sighting, SightingRegistry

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
        live_slot: LatestFrameSlot,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.registry = SightingRegistry(sightings.cooldown_min)
        self.latest_result: DetectionResult | None = None
        self.status = InferenceStatus.LOADING
        self._fps = RateMeter()
        self._worker = InferenceWorker(lambda: create_detector(vision), live_slot)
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

    def on_source_changed(self, kind: SourceKind) -> None:
        """No inference on the contingency video: it is not the wetland."""
        self._worker.set_paused(kind is SourceKind.CONTINGENCY)

    def _on_status(self, status: InferenceStatus) -> None:
        self.status = status
        log.info("Inference status: %s (device=%s)", status, self.device or "-")
        self.status_changed.emit(status)

    def _on_result(self, result: DetectionResult) -> None:
        self.latest_result = result
        self._fps.tick()
        changed: list[Sighting] = self.registry.update(result.detections)
        self.detections_changed.emit(result)
        if changed:
            for sighting in changed:
                log.info("Sighting: %s x%d", sighting.class_name, sighting.max_count)
            self.sightings_changed.emit()
