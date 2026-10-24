import time
from collections.abc import Iterator

import pytest
from pytestqt.qtbot import QtBot

from fakes import FakeSource, SourceSequence
from observatorio.video.frame_slot import LatestFrameSlot
from observatorio.video.video_worker import VideoWorker

WAIT_MS = 3000


@pytest.fixture
def slot() -> LatestFrameSlot:
    return LatestFrameSlot()


@pytest.fixture
def workers() -> Iterator[list[VideoWorker]]:
    created: list[VideoWorker] = []
    yield created
    for worker in created:
        worker.stop()


def make_worker(
    factory: SourceSequence, slot: LatestFrameSlot, workers: list[VideoWorker]
) -> VideoWorker:
    worker = VideoWorker(factory, slot, reconnect_max_s=0.5, name="test-worker")
    workers.append(worker)
    return worker


def latest_index(slot: LatestFrameSlot) -> int:
    frame = slot.latest()
    return frame.index if frame else 0


def test_fills_slot_with_frames(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[VideoWorker]
) -> None:
    worker = make_worker(SourceSequence(FakeSource()), slot, workers)
    worker.start()

    qtbot.waitUntil(lambda: latest_index(slot) > 10, timeout=WAIT_MS)


def test_reconnects_after_losing_the_source(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[VideoWorker]
) -> None:
    lost, healthy = FakeSource(frames=3), FakeSource()
    factory = SourceSequence(lost, healthy)
    events: list[bool] = []
    worker = make_worker(factory, slot, workers)
    worker.connection_changed.connect(events.append)
    worker.start()

    qtbot.waitUntil(lambda: healthy.reads > 0, timeout=WAIT_MS)
    assert lost.released
    assert factory.calls >= 2
    qtbot.waitUntil(lambda: events[:3] == [True, False, True], timeout=WAIT_MS)


def test_survives_a_source_that_raises_and_reconnects(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[VideoWorker]
) -> None:
    broken, healthy = FakeSource(crash_after=3), FakeSource()
    worker = make_worker(SourceSequence(broken, healthy), slot, workers)
    worker.start()

    qtbot.waitUntil(lambda: healthy.reads > 0, timeout=WAIT_MS)
    assert broken.released
    assert worker.isRunning()


def test_retries_when_open_fails(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[VideoWorker]
) -> None:
    factory = SourceSequence(FakeSource(fail_open=True), FakeSource())
    worker = make_worker(factory, slot, workers)
    worker.start()

    qtbot.waitUntil(lambda: latest_index(slot) > 0, timeout=WAIT_MS)
    assert factory.calls >= 2


def test_paused_worker_stops_producing_frames(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[VideoWorker]
) -> None:
    worker = make_worker(SourceSequence(FakeSource(pace_fps=100)), slot, workers)
    worker.start()
    qtbot.waitUntil(lambda: latest_index(slot) > 0, timeout=WAIT_MS)

    worker.set_paused(True)
    qtbot.wait(100)
    frozen = latest_index(slot)
    qtbot.wait(200)
    assert latest_index(slot) == frozen

    worker.set_paused(False)
    qtbot.waitUntil(lambda: latest_index(slot) > frozen, timeout=WAIT_MS)


def test_file_like_sources_are_paced_to_their_frame_rate(
    slot: LatestFrameSlot, workers: list[VideoWorker]
) -> None:
    worker = make_worker(SourceSequence(FakeSource(pace_fps=20)), slot, workers)
    worker.start()
    time.sleep(0.5)

    assert 4 <= latest_index(slot) <= 16


def test_stop_returns_promptly_even_while_reconnecting(slot: LatestFrameSlot) -> None:
    worker = VideoWorker(
        SourceSequence(FakeSource(fail_open=True)), slot, reconnect_max_s=10.0, name="w"
    )
    worker.start()
    time.sleep(0.1)

    started = time.monotonic()
    worker.stop()
    assert time.monotonic() - started < 1.0
    assert worker.isFinished()


def test_reopen_switches_to_a_fresh_source_even_while_paused(
    qtbot: QtBot, slot: LatestFrameSlot, workers: list[VideoWorker]
) -> None:
    first, second = FakeSource(), FakeSource()
    worker = make_worker(SourceSequence(first, second), slot, workers)
    worker.start()
    qtbot.waitUntil(lambda: first.reads > 0, timeout=WAIT_MS)
    worker.set_paused(True)

    worker.reopen()

    qtbot.waitUntil(lambda: first.released, timeout=WAIT_MS)
    worker.set_paused(False)
    qtbot.waitUntil(lambda: second.reads > 0, timeout=WAIT_MS)
