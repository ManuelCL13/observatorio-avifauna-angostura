from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from fakes import make_species
from observatorio.config import SightingsSettings, VideoSettings, VisionSettings
from observatorio.core.state import AppState
from observatorio.data.db import Database
from observatorio.data.repositories import SpeciesRepository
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
    pipeline = VisionPipeline(
        VisionSettings(backend="fake"), SightingsSettings(), video.active_frame
    )
    pipeline.start()
    yield pipeline
    pipeline.stop()


@pytest.fixture
def species(db: Database) -> SpeciesRepository:
    repo = SpeciesRepository(db)
    repo.upsert(make_species("ave", "Ave del humedal", "Wetland bird", model_class_name="bird"))
    return repo


def make_window(
    qtbot: QtBot,
    video: VideoPipeline,
    vision: VisionPipeline,
    species: SpeciesRepository,
    debug: bool,
    lang: str = "es",
) -> MainWindow:
    state = AppState(I18n(lang), "es")
    window = MainWindow(state, video, vision, species, QWidget(), debug=debug, box_max_age_s=1.0)
    qtbot.addWidget(window)
    window.show()
    return window


def test_shows_live_video_with_translated_title(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    window = make_window(qtbot, video, vision, species, debug=False)

    assert window.windowTitle() == I18n("es").t("app.title")
    qtbot.waitUntil(lambda: window.video_view.current_frame is not None, timeout=WAIT_MS)


def test_detected_birds_are_boxed_with_translated_name(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    window = make_window(qtbot, video, vision, species, debug=False, lang="en")

    qtbot.waitUntil(lambda: len(window.video_view.visible_boxes()) == 2, timeout=WAIT_MS)
    assert {box.label for box in window.video_view.visible_boxes()} == {"Wetland bird"}
    qtbot.waitUntil(lambda: len(vision.registry.today()) == 1, timeout=WAIT_MS)


def test_debug_labels_include_confidence_and_track_id(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    window = make_window(qtbot, video, vision, species, debug=True)

    qtbot.waitUntil(lambda: bool(window.video_view.visible_boxes()), timeout=WAIT_MS)
    labels = {box.label for box in window.video_view.visible_boxes()}
    assert any(
        label.startswith("Ave del humedal ") and "%" in label and "#" in label for label in labels
    )


def test_outage_keeps_detecting_on_contingency_without_counting_sightings(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    window = make_window(qtbot, video, vision, species, debug=True)
    qtbot.waitUntil(lambda: len(vision.registry.today()) == 1, timeout=WAIT_MS)
    assert video.active_source is SourceKind.LIVE

    window.toggle_simulated_outage()
    qtbot.waitUntil(lambda: video.active_source is SourceKind.CONTINGENCY, timeout=WAIT_MS)
    qtbot.waitUntil(
        lambda: (
            (result := vision.latest_result) is not None
            and result.source is SourceKind.CONTINGENCY
            and bool(window.video_view.visible_boxes())
        ),
        timeout=WAIT_MS,
    )

    # Birds keep being boxed for visitors, but the daily list is untouched.
    def snapshot() -> list[tuple[object, ...]]:
        return [(s.first_seen, s.last_seen, s.max_count) for s in vision.registry.today()]

    before = snapshot()
    qtbot.wait(300)
    assert snapshot() == before
    assert len(before) == 1

    window.toggle_simulated_outage()
    qtbot.waitUntil(lambda: video.active_source is SourceKind.LIVE, timeout=WAIT_MS)
    qtbot.waitUntil(lambda: bool(window.video_view.visible_boxes()), timeout=WAIT_MS)


def test_editing_the_species_card_updates_labels_live(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    window = make_window(qtbot, video, vision, species, debug=False)
    qtbot.waitUntil(lambda: bool(window.video_view.visible_boxes()), timeout=WAIT_MS)

    species.upsert(make_species("ave", "Ave acuática", "Waterbird", model_class_name="bird"))

    qtbot.waitUntil(
        lambda: {b.label for b in window.video_view.visible_boxes()} == {"Ave acuática"},
        timeout=WAIT_MS,
    )


def test_class_without_a_card_falls_back_to_model_name(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, db: Database
) -> None:
    window = make_window(qtbot, video, vision, SpeciesRepository(db), debug=False)

    qtbot.waitUntil(
        lambda: {b.label for b in window.video_view.visible_boxes()} == {"bird"}, timeout=WAIT_MS
    )


def test_language_switch_relabels_video_boxes(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    state = AppState(I18n("es"), "es")
    window = MainWindow(state, video, vision, species, QWidget(), debug=False, box_max_age_s=1.0)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(
        lambda: {b.label for b in window.video_view.visible_boxes()} == {"Ave del humedal"},
        timeout=WAIT_MS,
    )

    state.set_language("en")

    qtbot.waitUntil(
        lambda: {b.label for b in window.video_view.visible_boxes()} == {"Wetland bird"},
        timeout=WAIT_MS,
    )
