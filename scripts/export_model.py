"""Download YOLO weights into models/weights/ and export them to OpenVINO.

Run once per development machine (PC AMD / notebook Intel):
    uv run python scripts/export_model.py
    uv run python scripts/export_model.py --model yolo11n.pt   # other base model

The park machine (NVIDIA) uses the .pt file directly; no export needed there.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

os.environ.setdefault("YOLO_AUTOINSTALL", "false")

from ultralytics import YOLO
from ultralytics.utils.downloads import attempt_download_asset

from observatorio.config import PROJECT_ROOT, load_settings

WEIGHTS_DIR = PROJECT_ROOT / "models" / "weights"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="yolov8n.pt", help="Ultralytics model name")
    parser.add_argument("--half", action="store_true", help="FP16 weights (Intel GPU)")
    args = parser.parse_args()

    WEIGHTS_DIR.mkdir(parents=True, exist_ok=True)
    weights = Path(attempt_download_asset(WEIGHTS_DIR / args.model))
    print(f"Weights: {weights}")

    imgsz = load_settings().vision.imgsz
    precision = {"quantize": 16} if args.half else {}
    exported = Path(YOLO(str(weights)).export(format="openvino", imgsz=imgsz, **precision))
    print(f"OpenVINO model: {exported}")
    print("\nIn config.toml:")
    print('  [vision]\n  backend = "openvino"')
    print(f'  weights = "{exported.relative_to(PROJECT_ROOT).as_posix()}"')


if __name__ == "__main__":
    main()
