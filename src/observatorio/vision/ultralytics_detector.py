"""YOLO detector + ByteTrack via Ultralytics (AGPL-3.0, see CLAUDE.md pending items).

The only module allowed to import ``ultralytics``. Works with ``.pt`` weights (torch,
CPU/CUDA) and ``*_openvino_model/`` folders (OpenVINO, CPU/Intel GPU).
"""

from __future__ import annotations

import logging
import os
from typing import Any

import numpy as np

from observatorio.config import VisionSettings
from observatorio.video.frame_slot import BgrImage
from observatorio.vision.detector import Detection
from observatorio.vision.device import CUDA, resolve_device

# Kiosk is offline: never let Ultralytics pip-install packages or phone home at runtime.
os.environ.setdefault("YOLO_AUTOINSTALL", "false")
os.environ.setdefault("YOLO_OFFLINE", "1")

log = logging.getLogger(__name__)

TRACKER_CONFIG = "bytetrack.yaml"
FP16 = 16  # Ultralytics `quantize` scheme; only used on CUDA


class UltralyticsDetector:
    def __init__(self, settings: VisionSettings) -> None:
        self._settings = settings
        self._device = "not loaded"
        self._model: Any = None
        self._class_ids: list[int] | None = None

    @property
    def device(self) -> str:
        return self._device

    def load(self) -> None:
        from ultralytics import YOLO

        weights = self._settings.weights
        if not weights.exists():
            raise FileNotFoundError(
                f"Model weights not found: {weights}. Run: uv run python scripts/export_model.py"
            )
        self._device = resolve_device(self._settings.backend, self._settings.device)
        log.info("Loading %s on device %s", weights.name, self._device)
        self._model = YOLO(str(weights), task="detect")
        self._class_ids = self._resolve_class_ids(self._model.names)

        warmup = np.zeros((self._settings.imgsz, self._settings.imgsz, 3), dtype=np.uint8)
        self._model.predict(warmup, device=self._device, imgsz=self._settings.imgsz, verbose=False)
        log.info("Model ready (classes: %s)", self._settings.classes or "all")

    def _resolve_class_ids(self, names: dict[int, str]) -> list[int] | None:
        wanted = self._settings.classes
        if not wanted:
            return None
        ids = [class_id for class_id, name in names.items() if name in wanted]
        missing = set(wanted) - {names[i] for i in ids}
        if missing:
            log.warning("Classes not in model, ignored: %s", sorted(missing))
        if not ids:
            # e.g. classes = ["bird"] left over after switching to the species model: an empty
            # filter would hide every detection, so fall back to all of the model's classes.
            log.warning("None of vision.classes is in the model: using all its classes")
            return None
        return ids

    def track(self, image: BgrImage) -> list[Detection]:
        precision = {"quantize": FP16} if self._device == CUDA else {}
        results = self._model.track(
            image,
            persist=True,
            tracker=TRACKER_CONFIG,
            conf=self._settings.track_conf,
            classes=self._class_ids,
            imgsz=self._settings.imgsz,
            device=self._device,
            verbose=False,
            **precision,
        )
        result = results[0]
        boxes = result.boxes
        if boxes is None or len(boxes) == 0:
            return []

        xyxy = boxes.xyxy.cpu().numpy()
        confs = boxes.conf.cpu().numpy()
        classes = boxes.cls.cpu().numpy().astype(int)
        ids = boxes.id.cpu().numpy().astype(int) if boxes.id is not None else None
        return [
            Detection(
                x1=float(box[0]),
                y1=float(box[1]),
                x2=float(box[2]),
                y2=float(box[3]),
                conf=float(conf),
                class_name=str(result.names[cls]),
                track_id=int(ids[i]) if ids is not None else None,
            )
            for i, (box, conf, cls) in enumerate(zip(xyxy, confs, classes, strict=True))
            if conf >= self._settings.conf
        ]

    def close(self) -> None:
        self._model = None
