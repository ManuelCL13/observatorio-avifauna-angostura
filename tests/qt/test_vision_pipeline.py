from collections.abc import Iterator

import pytest
from pytestqt.qtbot import QtBot

from fakes import make_frame
from observatorio.config import SightingsSettings, VisionSettings
from observatorio.video.frame_slot import Frame, SourceKind
from observatorio.vision.detector import DetectionResult
from observatorio.vision.pipeline import VisionPipeline

WAIT_MS = 3000


@pytest.fixture
def current() -> list[Frame | None]:
    return [None]


@pytest.fixture
def vision(current: list[Frame | None]) -> Iterator[VisionPipeline]:
    pipeline = VisionPipeline(
        VisionSettings(backend="fake"), SightingsSettings(), lambda: current[0]
    )
    pipeline.start()
    yield pipeline
    pipeline.stop()


def feed(qtbot: QtBot, vision: VisionPipeline, current: list[Frame | None], frame: Frame) -> None:
    results: list[DetectionResult] = []

    def collect(result: DetectionResult) -> None:
        results.append(result)

    vision.detections_changed.connect(collect)
    current[0] = frame
    qtbot.waitUntil(lambda: any(r.frame_index == frame.index for r in results), timeout=WAIT_MS)
    vision.detections_changed.disconnect(collect)


def test_contingency_detections_are_shown_but_not_counted(
    qtbot: QtBot, vision: VisionPipeline, current: list[Frame | None]
) -> None:
    for index in range(1, 4):  # tracked birds over several frames
        feed(qtbot, vision, current, make_frame(index, source=SourceKind.CONTINGENCY))

    assert vision.latest_result is not None
    assert vision.latest_result.detections
    assert vision.registry.today() == []


def test_live_detections_are_counted(
    qtbot: QtBot, vision: VisionPipeline, current: list[Frame | None]
) -> None:
    with qtbot.waitSignal(vision.sightings_changed, timeout=WAIT_MS):
        current[0] = make_frame(1)

    assert len(vision.registry.today()) == 1
