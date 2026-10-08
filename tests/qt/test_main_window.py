from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from observatorio.config import VideoSettings
from observatorio.services.i18n import I18n
from observatorio.ui.main_window import MainWindow
from observatorio.video.failover import SourceKind
from observatorio.video.pipeline import VideoPipeline

WAIT_MS = 5000


@pytest.fixture
def pipeline(tiny_video: Path) -> Iterator[VideoPipeline]:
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


def test_shows_live_video_with_translated_title(qtbot: QtBot, pipeline: VideoPipeline) -> None:
    i18n = I18n("es")
    window = MainWindow(i18n, pipeline, debug=False)
    qtbot.addWidget(window)
    window.show()

    assert window.windowTitle() == i18n.t("app.title")
    qtbot.waitUntil(lambda: window.video_view.current_frame is not None, timeout=WAIT_MS)


def test_simulated_outage_fails_over_and_recovers(qtbot: QtBot, pipeline: VideoPipeline) -> None:
    window = MainWindow(I18n("es"), pipeline, debug=True)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: window.video_view.current_frame is not None, timeout=WAIT_MS)
    assert pipeline.active_source is SourceKind.LIVE

    window.toggle_simulated_outage()
    qtbot.waitUntil(lambda: pipeline.active_source is SourceKind.CONTINGENCY, timeout=WAIT_MS)
    qtbot.waitUntil(
        lambda: (
            (frame := pipeline.active_frame()) is not None
            and frame is pipeline.contingency_slot.latest()
        ),
        timeout=WAIT_MS,
    )

    window.toggle_simulated_outage()
    qtbot.waitUntil(lambda: pipeline.active_source is SourceKind.LIVE, timeout=WAIT_MS)
