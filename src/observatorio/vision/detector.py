"""Detector abstraction. The rest of the app depends only on this module, never on
``ultralytics`` directly (licence isolation + hardware independence)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from observatorio.video.frame_slot import BgrImage, SourceKind


@dataclass(frozen=True, slots=True)
class Detection:
    """One object in frame pixel coordinates (x1, y1) top-left, (x2, y2) bottom-right."""

    x1: float
    y1: float
    x2: float
    y2: float
    conf: float
    class_name: str
    track_id: int | None = None


@dataclass(frozen=True, slots=True)
class DetectionResult:
    """Detections for one frame, plus timing for the HUD/logs. ``source`` says whether
    the frame was live wetland footage (counts as a sighting) or the contingency video."""

    frame_index: int
    frame_timestamp: float
    detections: list[Detection] = field(default_factory=list)
    inference_ms: float = 0.0
    source: SourceKind = SourceKind.LIVE


class Detector(Protocol):
    @property
    def device(self) -> str:
        """Human-readable device actually used (for logs/HUD)."""
        ...

    def load(self) -> None:
        """Load weights and warm up. Called inside the inference thread."""
        ...

    def track(self, image: BgrImage) -> list[Detection]:
        """Detect + track objects in consecutive frames (track ids persist)."""
        ...

    def close(self) -> None: ...
