"""Real-model smoke test. Skipped when the weights have not been exported on this machine
(run scripts/export_model.py), so the suite never needs a model, GPU or network."""

from pathlib import Path

import numpy as np
import pytest

from observatorio.config import PROJECT_ROOT, VisionSettings
from observatorio.vision.ultralytics_detector import UltralyticsDetector

OPENVINO_WEIGHTS = PROJECT_ROOT / "models" / "weights" / "yolov8n_openvino_model"


def test_keeps_only_configured_classes() -> None:
    detector = UltralyticsDetector(VisionSettings(classes=["bird", "unicorn"]))

    assert detector._resolve_class_ids({0: "person", 14: "bird"}) == [14]


def test_empty_class_filter_keeps_all_classes() -> None:
    detector = UltralyticsDetector(VisionSettings(classes=[]))

    assert detector._resolve_class_ids({0: "person", 14: "bird"}) is None


def test_species_model_with_leftover_coco_filter_keeps_all_classes() -> None:
    # classes = ["bird"] still in config.toml after switching to the Phase 9 species model:
    # an empty filter would hide every bird, so the detector uses all of the model's classes.
    detector = UltralyticsDetector(VisionSettings(classes=["bird"]))

    assert detector._resolve_class_ids({0: "cisne_cuello_negro", 6: "tagua"}) is None


def test_missing_weights_fail_with_a_helpful_message(tmp_path: Path) -> None:
    detector = UltralyticsDetector(VisionSettings(backend="torch", weights=tmp_path / "missing.pt"))

    with pytest.raises(FileNotFoundError, match=r"export_model\.py"):
        detector.load()


@pytest.mark.skipif(not OPENVINO_WEIGHTS.exists(), reason="OpenVINO weights not exported")
def test_openvino_model_runs_on_cpu() -> None:
    detector = UltralyticsDetector(
        VisionSettings(backend="openvino", weights=OPENVINO_WEIGHTS, device="cpu")
    )
    detector.load()
    try:
        detections = detector.track(np.zeros((480, 640, 3), dtype=np.uint8))
    finally:
        detector.close()

    assert detector.device == "cpu"
    assert detections == []  # a black frame has no birds
