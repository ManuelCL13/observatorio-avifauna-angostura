from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from pytestqt.qtbot import QtBot

from fakes import make_species
from observatorio.config import SightingsSettings, VideoSettings, VisionSettings
from observatorio.core.state import AppState
from observatorio.data.db import Database
from observatorio.data.repositories import SpeciesRepository
from observatorio.services.i18n import I18n
from observatorio.ui.video_panel import VideoPanel
from observatorio.ui.widgets.video_view import fit_rect, map_box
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
) -> VideoPanel:
    state = AppState(I18n(lang), "es")
    window = VideoPanel(state, video, vision, species, debug=debug, box_max_age_s=1.0)
    qtbot.addWidget(window)
    window.show()
    return window


def test_shows_live_video(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    window = make_window(qtbot, video, vision, species, debug=False)

    qtbot.waitUntil(lambda: window.video_view.current_frame is not None, timeout=WAIT_MS)


def test_detected_birds_are_boxed_with_translated_name(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    window = make_window(qtbot, video, vision, species, debug=False, lang="en")

    qtbot.waitUntil(lambda: len(window.video_view.visible_boxes()) == 2, timeout=WAIT_MS)
    assert {box.label for box in window.video_view.visible_boxes()} == {"Wetland bird"}
    qtbot.waitUntil(lambda: len(vision.registry.today()) == 1, timeout=WAIT_MS)


def press_f8(window: VideoPanel) -> None:
    """The application-wide shortcut (offscreen windows never get keyboard focus)."""
    (shortcut,) = [s for s in window.findChildren(QShortcut) if s.key().toString() == "F8"]
    shortcut.activated.emit()


def test_debug_data_starts_hidden_and_f8_toggles_it(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    window = make_window(qtbot, video, vision, species, debug=True)
    qtbot.waitUntil(lambda: bool(window.video_view.visible_boxes()), timeout=WAIT_MS)
    assert window.video_view.hud_lines == []  # a demo starts clean
    assert {box.label for box in window.video_view.visible_boxes()} == {"Ave del humedal"}

    press_f8(window)
    assert window.hud_visible
    assert any("FPS" in line for line in window.video_view.hud_lines)
    assert "F8: ocultar estos datos" in window.video_view.hud_lines

    window.toggle_hud()
    assert window.video_view.hud_lines == []


def test_f8_does_nothing_outside_debug(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    window = make_window(qtbot, video, vision, species, debug=False)

    assert not [s for s in window.findChildren(QShortcut) if s.key().toString() == "F8"]
    window.refresh_hud()

    assert not window.hud_visible
    assert window.video_view.hud_lines == []


def test_debug_labels_include_confidence_and_track_id(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    window = make_window(qtbot, video, vision, species, debug=True)
    window.toggle_hud()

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


def test_contingency_video_shows_a_banner_to_visitors(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    state = AppState(I18n("es"), "es")
    window = VideoPanel(state, video, vision, species, debug=False, box_max_age_s=1.0)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: window.video_view.current_frame is not None, timeout=WAIT_MS)
    qtbot.waitUntil(lambda: window.video_view.banner == "", timeout=WAIT_MS)  # connected

    video.simulate_outage(True)
    qtbot.waitUntil(lambda: video.active_source is SourceKind.CONTINGENCY, timeout=WAIT_MS)
    assert window.video_view.banner.startswith("Modo contingencia")
    window.video_view.grab()  # paints the banner without errors

    state.set_language("en")
    assert window.video_view.banner.startswith("Backup mode")

    video.simulate_outage(False)
    qtbot.waitUntil(lambda: video.active_source is SourceKind.LIVE, timeout=WAIT_MS)
    assert window.video_view.banner == ""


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
    window = VideoPanel(state, video, vision, species, debug=False, box_max_age_s=1.0)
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


def test_tapping_a_boxed_bird_requests_its_species_card(
    qtbot: QtBot, video: VideoPipeline, vision: VisionPipeline, species: SpeciesRepository
) -> None:
    panel = make_window(qtbot, video, vision, species, debug=False)
    panel.resize(640, 480)
    view = panel.video_view
    qtbot.waitUntil(lambda: bool(view.visible_boxes()), timeout=WAIT_MS)
    frame = view.current_frame
    assert frame is not None
    target = fit_rect(frame.qimage.size(), view.rect())
    centre = map_box(view.visible_boxes()[0], frame.qimage.size(), target).center().toPoint()

    with qtbot.waitSignal(panel.species_tapped) as blocker:
        qtbot.mouseClick(view, Qt.MouseButton.LeftButton, pos=centre)

    assert blocker.args == ["ave"]
