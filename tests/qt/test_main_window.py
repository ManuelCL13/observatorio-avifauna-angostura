from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from observatorio.config import SightingsSettings, VideoSettings, VisionSettings
from observatorio.services.i18n import I18n
from observatorio.ui.main_window import MainWindow
from observatorio.video.failover import SourceKind
from observatorio.video.pipeline import VideoPipeline
from observatorio.vision.pipeline import VisionPipeline

WAIT_MS = 5000


@pytest.fixture
def video(tiny_video: Path) -> Iterator[VideoPipeline]:
    settings = VideoSettings(
        source="mock",
        mock_path=tiny_video,
        contingency_path=tiny_video,
        failover_timeout_s=0.5,
        recovery_s=0.3,
    )
    pipeline = VideoPipeline(settings)
    pipeline.start()
    yield pipeline
    pipeline.stop()


@pytest.fixture
def vision(video: VideoPipeline) -> Iterator[VisionPipeline]:
    pipeline = VisionPipeline(VisionSettings(backend="fake"), SightingsSettings(), video.live_slot)
    video.source_changed.connect(pipeline.on_source_changed)
    pipeline.start()
    yield pipeline
    pipeline.stop()


def make_window(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, debug: bool, lang: str = "es"
) -> MainWindow:
    window = MainWindow(I18n(lang), video, vision, debug=debug, box_max_age_s=1.0)
    qtbot.addWidget(window)
    window.show()
    return window


def test_shows_live_video_with_translated_title(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline
) -> None:
    window = make_window(qtbot, video, vision, debug=False)

    assert window.windowTitle() == I18n("es").t("app.title")
    qtbot.waitUntil(lambda: window.video_view.current_frame is not None, timeout=WAIT_MS)


def test_detected_birds_are_boxed_with_translated_name(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline
) -> None:
    window = make_window(qtbot, video, vision, debug=False, lang="en")

    qtbot.waitUntil(lambda: len(window.video_view.visible_boxes()) == 2, timeout=WAIT_MS)
    assert {box.label for box in window.video_view.visible_boxes()} == {"Bird"}
    qtbot.waitUntil(lambda: len(vision.registry.today()) == 1, timeout=WAIT_MS)


def test_debug_labels_include_confidence_and_track_id(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline
) -> None:
    window = make_window(qtbot, video, vision, debug=True)

    qtbot.waitUntil(lambda: bool(window.video_view.visible_boxes()), timeout=WAIT_MS)
    labels = {box.label for box in window.video_view.visible_boxes()}
    assert any(label.startswith("Ave ") and "%" in label and "#" in label for label in labels)


def test_simulated_outage_fails_over_pauses_ai_and_recovers(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline
) -> None:
    window = make_window(qtbot, video, vision, debug=True)
    qtbot.waitUntil(lambda: window.video_view.current_frame is not None, timeout=WAIT_MS)
    assert video.active_source is SourceKind.LIVE

    window.toggle_simulated_outage()
    qtbot.waitUntil(lambda: video.active_source is SourceKind.CONTINGENCY, timeout=WAIT_MS)
    qtbot.waitUntil(
        lambda: (
            (frame := video.active_frame()) is not None and frame is video.contingency_slot.latest()
        ),
        timeout=WAIT_MS,
    )
    qtbot.waitUntil(lambda: window.video_view.visible_boxes() == [], timeout=WAIT_MS)

    window.toggle_simulated_outage()
    qtbot.waitUntil(lambda: video.active_source is SourceKind.LIVE, timeout=WAIT_MS)
    qtbot.waitUntil(lambda: bool(window.video_view.visible_boxes()), timeout=WAIT_MS)
