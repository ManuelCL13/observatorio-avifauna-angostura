from collections.abc import Iterator
from datetime import date, datetime

import pytest
from pytestqt.qtbot import QtBot

from fakes import make_frame
from observatorio.config import SightingsSettings, VisionSettings
from observatorio.video.frame_slot import Frame, SourceKind
from observatorio.vision.detector import DetectionResult
from observatorio.vision.pipeline import VisionPipeline
from observatorio.vision.sightings import Sighting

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


class MemoryStore:
    def __init__(self, existing: list[Sighting] | None = None) -> None:
        self.saved: list[Sighting] = []
        self._existing = existing or []

    def save(self, sighting: Sighting) -> None:
        sighting.id = sighting.id or len(self.saved) + 1
        self.saved.append(sighting)

    def for_day(self, day: date) -> list[Sighting]:
        return [s for s in self._existing if s.first_seen.date() == day]


def test_sightings_are_persisted_and_restored(qtbot: QtBot, current: list[Frame | None]) -> None:
    now = datetime.now()
    earlier = Sighting("tagua", now, now, 2, 0.9, id=7)
    store = MemoryStore(existing=[earlier])
    pipeline = VisionPipeline(
        VisionSettings(backend="fake"), SightingsSettings(), lambda: current[0], store
    )
    assert pipeline.registry.today() == [earlier]

    pipeline.start()
    try:
        with qtbot.waitSignal(pipeline.sightings_changed, timeout=WAIT_MS):
            current[0] = make_frame(1)
    finally:
        pipeline.stop()

    assert [s.class_name for s in store.saved] == ["bird"]
    assert store.saved[0].id is not None


def test_a_failing_store_does_not_break_detection(
    qtbot: QtBot, current: list[Frame | None]
) -> None:
    class BrokenStore(MemoryStore):
        def save(self, sighting: Sighting) -> None:
            raise OSError("disk full")

    pipeline = VisionPipeline(
        VisionSettings(backend="fake"), SightingsSettings(), lambda: current[0], BrokenStore()
    )
    pipeline.start()
    try:
        with qtbot.waitSignal(pipeline.sightings_changed, timeout=WAIT_MS):
            current[0] = make_frame(1)
    finally:
        pipeline.stop()

    assert len(pipeline.registry.today()) == 1
