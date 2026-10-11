import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from fakes import make_species
from observatorio.core.now_on_screen import NowOnScreen
from observatorio.core.state import AppState
from observatorio.data.db import Database
from observatorio.data.repositories import QuizRepository, SpeciesRepository
from observatorio.data.seed import load_seed, seed_if_empty
from observatorio.services.i18n import I18n
from observatorio.services.media_store import MediaStore
from observatorio.ui.console.console_panel import CATALOG, HOME, SIGHTINGS, SPECIES, ConsolePanel
from observatorio.ui.console.views import ConsoleContext
from observatorio.ui.theme import tokens
from observatorio.ui.theme.fonts import load_brand_fonts
from observatorio.ui.theme.stylesheet import build_stylesheet
from observatorio.ui.widgets.touch_button import TouchButton
from observatorio.vision.detector import Detection, DetectionResult
from observatorio.vision.sightings import Sighting

TOUCH_BUDGET_S = 0.3  # RNF-02


class FakeAudio(QObject):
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


@pytest.fixture
def species(db: Database) -> SpeciesRepository:
    repo = SpeciesRepository(db)
    seed_if_empty(load_seed(), repo, QuizRepository(db))
    return repo


@pytest.fixture
def sightings() -> list[Sighting]:
    return []


@pytest.fixture
def panel(
    qtbot: QtBot, species: SpeciesRepository, tmp_path: Path, sightings: list[Sighting]
) -> Iterator[ConsolePanel]:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    load_brand_fonts()  # real brand font: size checks must use the real glyph widths
    app.setStyleSheet(build_stylesheet())
    ctx = ConsoleContext(
        state=AppState(I18n("es"), "es"),
        species=species,
        media=MediaStore(tmp_path / "media"),
        audio=FakeAudio(),  # type: ignore[arg-type]
        now_on_screen=NowOnScreen(hold_s=60),
        sightings_today=lambda: sightings,
    )
    console = ConsolePanel(ctx)
    qtbot.addWidget(console)
    console.resize(576, 1080)
    console.show()
    yield console
    app.setStyleSheet("")


def audio(panel: ConsolePanel) -> FakeAudio:
    fake = panel.ctx.audio
    assert isinstance(fake, FakeAudio)
    return fake


def texts(panel: ConsolePanel) -> list[str]:
    """Visible texts. Widgets added to an already-visible view are shown on the next
    event-loop pass, so process pending events first (as the running app would)."""
    QApplication.processEvents()
    widgets: list[Any] = [
        *panel.findChildren(QLabel),
        *panel.findChildren(QPushButton),
    ]
    return [w.text() for w in widgets if w.isVisible()]


def click(qtbot: QtBot, panel: ConsolePanel, object_name: str) -> None:
    button = panel.findChild(QPushButton, object_name)
    assert button is not None, object_name
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)


def test_starts_on_home_in_spanish(panel: ConsolePanel) -> None:
    assert panel.current == HOME
    assert "¡Bienvenidos!" in texts(panel)


def test_catalog_lists_species_but_not_the_generic_card(qtbot: QtBot, panel: ConsolePanel) -> None:
    click(qtbot, panel, "nav:catalog")

    assert panel.current == CATALOG
    assert panel.findChild(QPushButton, "species:tagua") is not None
    assert panel.findChild(QPushButton, "species:ave") is None


def test_tapping_a_species_opens_its_card_and_back_returns(
    qtbot: QtBot, panel: ConsolePanel
) -> None:
    click(qtbot, panel, "nav:catalog")
    click(qtbot, panel, "species:garza_chica")

    assert panel.current == SPECIES
    shown = texts(panel)
    assert "Garza chica" in shown
    assert "Egretta thula" in shown
    assert "Preocupación menor" in shown
    assert "Tamaño: 55–66 cm" in shown  # noqa: RUF001 (en dash, as displayed)

    click(qtbot, panel, "back")
    assert panel.current == CATALOG


def test_language_switch_retranslates_everything(qtbot: QtBot, panel: ConsolePanel) -> None:
    panel.open_species("tagua")

    click(qtbot, panel, "lang:en")

    shown = texts(panel)
    assert "Red-gartered Coot" in shown
    assert "Least Concern" in shown
    assert {"Home", "Birds", "Today"} <= set(shown)
    assert "Tagua común" not in shown


def test_navigation_stops_the_song(qtbot: QtBot, panel: ConsolePanel) -> None:
    before = audio(panel).stops
    click(qtbot, panel, "nav:catalog")
    click(qtbot, panel, "nav:home")

    assert audio(panel).stops >= before + 2


def test_song_button_is_disabled_without_audio(panel: ConsolePanel) -> None:
    panel.open_species("tagua")

    button = panel.findChild(QPushButton, "playSong")
    assert button is not None
    assert not button.isEnabled()
    assert button.text() == "Canto no disponible"


def test_song_button_plays_and_stops(
    qtbot: QtBot, panel: ConsolePanel, species: SpeciesRepository, tmp_path: Path
) -> None:
    song = tmp_path / "media" / "audio" / "tagua.mp3"
    song.parent.mkdir(parents=True)
    song.write_bytes(b"fake mp3")
    species.upsert(make_species("tagua", "Tagua", "Coot", audio_path="audio/tagua.mp3"))
    panel.open_species("tagua")

    click(qtbot, panel, "playSong")
    assert audio(panel).played == [song.resolve()]
    button = panel.findChild(QPushButton, "playSong")
    assert button is not None
    assert button.text() == "■  Detener canto"

    click(qtbot, panel, "playSong")
    assert not audio(panel).is_playing


def test_home_lists_birds_on_screen_and_opens_their_card(qtbot: QtBot, panel: ConsolePanel) -> None:
    panel.ctx.now_on_screen.update(DetectionResult(1, 0.0, [Detection(0, 0, 1, 1, 0.9, "bird", 1)]))

    click(qtbot, panel, "species:ave")

    assert panel.current == SPECIES
    assert "Ave del humedal" in texts(panel)


def test_sightings_view_shows_todays_list(
    qtbot: QtBot, panel: ConsolePanel, sightings: list[Sighting]
) -> None:
    seen = datetime(2026, 10, 8, 10, 42)
    sightings.append(Sighting("bird", seen, seen, 3, 0.9))

    click(qtbot, panel, "nav:sightings")

    assert panel.current == SIGHTINGS
    assert "Ave del humedal\n10:42 · 3 a la vez" in texts(panel)


def test_admin_edits_refresh_the_open_card(panel: ConsolePanel, species: SpeciesRepository) -> None:
    panel.open_species("tagua")

    species.upsert(make_species("tagua", "Tagua (editada)", "Coot"))

    assert "Tagua (editada)" in texts(panel)


def test_reset_returns_home_in_default_language(qtbot: QtBot, panel: ConsolePanel) -> None:
    click(qtbot, panel, "lang:en")
    panel.open_species("tagua")

    panel.reset()

    assert panel.current == HOME
    assert panel.ctx.state.language == "es"
    assert "¡Bienvenidos!" in texts(panel)


@pytest.mark.parametrize("view", [HOME, CATALOG, SIGHTINGS])
def test_every_button_is_a_valid_touch_target(panel: ConsolePanel, view: str) -> None:
    panel.navigate(view)
    QApplication.processEvents()

    buttons = [b for b in panel.findChildren(QPushButton) if b.isVisible()]
    assert buttons
    for button in buttons:
        assert button.width() >= tokens.TOUCH_MIN_PX, button.objectName()
        assert button.height() >= tokens.TOUCH_MIN_PX, button.objectName()


def test_navigation_responds_within_the_touch_budget(qtbot: QtBot, panel: ConsolePanel) -> None:
    for target in ("nav:catalog", "species:tagua", "nav:sightings", "nav:home"):
        started = time.perf_counter()
        click(qtbot, panel, target)
        QApplication.processEvents()
        assert time.perf_counter() - started < TOUCH_BUDGET_S, target


SMALL_SCREENS = [(1280, 720), (1366, 768)]  # typical notebooks (logical px, Windows scaling)


@pytest.mark.parametrize(("width", "height"), SMALL_SCREENS)
def test_ui_fits_and_never_clips_text_on_small_screens(
    panel: ConsolePanel, width: int, height: int
) -> None:
    host = QWidget()
    layout = QHBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(QWidget(), 7)  # video placeholder, same 70/30 split as MainWindow
    layout.addWidget(panel, 3)
    host.resize(width, height)
    host.show()

    minimum = host.minimumSizeHint()
    assert minimum.width() <= width and minimum.height() <= height
    for view in (HOME, CATALOG, SIGHTINGS):
        panel.navigate(view)
        QApplication.processEvents()
        for button in panel.findChildren(TouchButton):
            if button.isVisible():
                assert button.width() >= button.sizeHint().width(), button.text()
    panel.setParent(None)  # hand the panel back to the fixture before `host` is freed


def test_header_shows_the_colbun_logo_at_a_legible_size(panel: ConsolePanel) -> None:
    logo = panel.findChild(QLabel, "brandLogo")
    assert logo is not None
    pixmap = logo.pixmap()
    assert not pixmap.isNull()
    logical_width = pixmap.width() / pixmap.devicePixelRatio()
    assert logical_width >= tokens.LOGO_MIN_WIDTH_PX
