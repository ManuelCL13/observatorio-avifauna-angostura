import time
from collections.abc import Iterator

import pytest
from pytestqt.qtbot import QtBot

from fakes import make_frame
from observatorio.video.frame_slot import BgrImage, LatestFrameSlot, SourceKind
from observatorio.vision.detector import Detection, DetectionResult
from observatorio.vision.inference_worker import InferenceStatus, InferenceWorker

WAIT_MS = 3000


class ScriptedDetector:
    """Detector double: configurable delay, failures, and a record of processed frames."""

    def __init__(
        self, delay_s: float = 0.0, fail_load: bool = False, fail_first_track: bool = False
    ) -> None:
        self.delay_s = delay_s
        self.fail_load = fail_load
        self.fail_next_track = fail_first_track
        self.calls = 0
        self.closed = False

    @property
    def device(self) -> str:
        return "test"

    def load(self) -> None:
        if self.fail_load:
            raise RuntimeError("cannot load")

    def track(self, image: BgrImage) -> list[Detection]:
        self.calls += 1
        if self.fail_next_track:
            self.fail_next_track = False
            raise RuntimeError("boom")
        time.sleep(self.delay_s)
        return [Detection(1, 2, 3, 4, 0.9, "bird", 1)]

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def slot() -> LatestFrameSlot:
    return LatestFrameSlot()


@pytest.fixture
def workers() -> Iterator[list[InferenceWorker]]:
    created: list[InferenceWorker] = []
    yield created
    for worker in created:
        worker.stop()


def start_worker(
    detector: ScriptedDetector, slot: LatestFrameSlot, workers: list[InferenceWorker]
) -> tuple[InferenceWorker, list[DetectionResult]]:
    worker = InferenceWorker(lambda: detector, slot.latest)
    results: list[DetectionResult] = []
    worker.result_ready.connect(results.append)
    workers.append(worker)
    worker.start()
    return worker, results


def test_emits_detections_for_new_frames(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[InferenceWorker]
) -> None:
    detector = ScriptedDetector()
    worker, results = start_worker(detector, slot, workers)
    slot.put(make_frame(5, timestamp=12.5))

    qtbot.waitUntil(lambda: len(results) == 1, timeout=WAIT_MS)
    assert results[0].frame_index == 5
    assert results[0].frame_timestamp == 12.5
    assert results[0].detections[0].class_name == "bird"
    assert worker.device == "test"


def test_same_frame_is_not_processed_twice(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[InferenceWorker]
) -> None:
    detector = ScriptedDetector()
    _, results = start_worker(detector, slot, workers)
    slot.put(make_frame(1))
    qtbot.waitUntil(lambda: len(results) == 1, timeout=WAIT_MS)

    qtbot.wait(100)
    assert detector.calls == 1


def test_slow_inference_skips_intermediate_frames(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[InferenceWorker]
) -> None:
    detector = ScriptedDetector(delay_s=0.05)
    _, results = start_worker(detector, slot, workers)

    for index in range(1, 101):  # 100 frames at ~400 FPS, inference at ~20 FPS
        slot.put(make_frame(index))
        time.sleep(0.0025)
    qtbot.waitUntil(lambda: bool(results) and results[-1].frame_index == 100, timeout=WAIT_MS)

    assert len(results) < 30
    indices = [r.frame_index for r in results]
    assert indices == sorted(indices)


def test_results_carry_the_source_of_the_frame(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[InferenceWorker]
) -> None:
    _, results = start_worker(ScriptedDetector(), slot, workers)
    slot.put(make_frame(1, source=SourceKind.CONTINGENCY))

    qtbot.waitUntil(lambda: len(results) == 1, timeout=WAIT_MS)
    assert results[0].source is SourceKind.CONTINGENCY


def test_frames_from_different_sources_with_equal_index_are_both_processed(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[InferenceWorker]
) -> None:
    _, results = start_worker(ScriptedDetector(), slot, workers)
    slot.put(make_frame(7))
    qtbot.waitUntil(lambda: len(results) == 1, timeout=WAIT_MS)

    slot.put(make_frame(7, source=SourceKind.CONTINGENCY))  # independent counters collide
    qtbot.waitUntil(lambda: len(results) == 2, timeout=WAIT_MS)


def test_load_failure_reports_error_status(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[InferenceWorker]
) -> None:
    worker = InferenceWorker(lambda: ScriptedDetector(fail_load=True), slot.latest)
    workers.append(worker)
    with qtbot.waitSignal(
        worker.status_changed, check_params_cb=lambda s: s is InferenceStatus.ERROR
    ):
        worker.start()


def test_inference_error_does_not_kill_the_worker(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[InferenceWorker]
) -> None:
    detector = ScriptedDetector(fail_first_track=True)
    _, results = start_worker(detector, slot, workers)
    slot.put(make_frame(1))
    qtbot.waitUntil(lambda: detector.calls == 1, timeout=WAIT_MS)

    slot.put(make_frame(2))
    qtbot.waitUntil(lambda: len(results) == 1, timeout=WAIT_MS)
    assert results[0].frame_index == 2


def test_stop_closes_the_detector(slot: LatestFrameSlot) -> None:
    detector = ScriptedDetector()
    worker = InferenceWorker(lambda: detector, slot.latest)
    worker.start()
    time.sleep(0.05)
    worker.stop()

    assert detector.closed
