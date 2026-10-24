"""Test doubles shared across test modules (importable thanks to ``pythonpath = ["tests"]``)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QObject, Signal

from observatorio.data.schemas import QuizQuestionIn, SpeciesIn
from observatorio.video.frame_slot import BgrImage, Frame, SourceKind, to_qimage

FRAME_SHAPE = (48, 64, 3)
TINY_VIDEO_FPS = 10.0
TINY_VIDEO_FRAMES = 5


def make_image(value: int = 0) -> BgrImage:
    return np.full(FRAME_SHAPE, value % 256, dtype=np.uint8)


def make_frame(index: int, timestamp: float = 0.0, source: SourceKind = SourceKind.LIVE) -> Frame:
    image = make_image(index)
    return Frame(image, to_qimage(image), index, timestamp, source)


class FakeSource:
    """In-memory FrameSource: yields ``frames`` frames (or forever) then reports loss."""

    def __init__(
        self,
        frames: int | None = None,
        fail_open: bool = False,
        pace_fps: float | None = None,
        crash_after: int | None = None,
    ) -> None:
        """``crash_after``: ``read()`` raises after that many frames (a decoder failure)."""
        self.name = "fake"
        self._frames = frames
        self._fail_open = fail_open
        self._pace_fps = pace_fps
        self._crash_after = crash_after
        self.reads = 0
        self.released = False

    @property
    def pace_fps(self) -> float | None:
        return self._pace_fps

    def open(self) -> bool:
        return not self._fail_open

    def read(self) -> BgrImage | None:
        if self._frames is not None and self.reads >= self._frames:
            return None
        if self._crash_after is not None and self.reads >= self._crash_after:
            raise RuntimeError("simulated decoder failure")
        self.reads += 1
        return make_image(self.reads)

    def release(self) -> None:
        self.released = True


class SourceSequence:
    """Source factory returning the given sources in order, then repeating the last one."""

    def __init__(self, *sources: FakeSource) -> None:
        self._sources = list(sources)
        self.calls = 0

    def __call__(self) -> FakeSource:
        source = self._sources[min(self.calls, len(self._sources) - 1)]
        self.calls += 1
        return source


def make_species(
    key: str = "tagua",
    name_es: str = "Tagua",
    name_en: str = "Coot",
    model_class_name: str | None = None,
    **fields: Any,
) -> SpeciesIn:
    def text(name: str) -> dict[str, str]:
        return {"common_name": name, "habitat": "h", "diet": "d", "description": "x"}

    return SpeciesIn.model_validate(
        {
            "key": key,
            "scientific_name": "Fulica armillata",
            "conservation_status": "LC",
            "model_class_name": model_class_name,
            "texts": {"es": text(name_es), "en": text(name_en)},
            **fields,
        }
    )


def make_question(key: str = "q1", correct_index: int = 0, options: int = 3) -> QuizQuestionIn:
    return QuizQuestionIn.model_validate(
        {
            "key": key,
            "texts": {
                "es": {"text": f"¿{key}?", "explanation": "porque sí"},
                "en": {"text": f"{key}?", "explanation": "because"},
            },
            "options": [
                {"correct": i == correct_index, "texts": {"es": f"op{i}", "en": f"opt{i}"}}
                for i in range(options)
            ],
        }
    )


class FakeAudio(QObject):
    """AudioService double: records what would have played."""

    playing_changed = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.is_playing = False
        self.stops = 0
        self.played: list[Path] = []

    def play(self, path: Path) -> None:
        self.played.append(path)
        self.is_playing = True
        self.playing_changed.emit(True)

    def stop(self) -> None:
        self.stops += 1
        self.is_playing = False
        self.playing_changed.emit(False)
