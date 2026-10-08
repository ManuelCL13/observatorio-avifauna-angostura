"""Synthetic detector (`vision.backend = "fake"`): no model, no GPU.

Emits one bird gliding across the frame and one perched bird that never moves, which
exercises box drawing and the stationary-bird sighting logic.
"""

from __future__ import annotations

import math

from observatorio.video.frame_slot import BgrImage
from observatorio.vision.detector import Detection

BIRD_CLASS = "bird"
FLYING_TRACK_ID = 1
PERCHED_TRACK_ID = 2
BOX_FRACTION = 0.12  # box side relative to frame height
FRAMES_PER_CROSSING = 240


class FakeDetector:
    def __init__(self) -> None:
        self._frame_count = 0

    @property
    def device(self) -> str:
        return "synthetic"

    def load(self) -> None:
        self._frame_count = 0

    def track(self, image: BgrImage) -> list[Detection]:
        height, width = image.shape[:2]
        size = height * BOX_FRACTION
        progress = (self._frame_count % FRAMES_PER_CROSSING) / FRAMES_PER_CROSSING
        self._frame_count += 1

        fly_x = progress * (width - size)
        fly_y = height * 0.3 + math.sin(progress * 2 * math.pi) * height * 0.1
        perch_x, perch_y = width * 0.7, height * 0.65
        return [
            Detection(fly_x, fly_y, fly_x + size, fly_y + size, 0.91, BIRD_CLASS, FLYING_TRACK_ID),
            Detection(
                perch_x, perch_y, perch_x + size, perch_y + size, 0.84, BIRD_CLASS, PERCHED_TRACK_ID
            ),
        ]

    def close(self) -> None:
        pass
