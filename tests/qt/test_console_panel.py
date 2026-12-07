import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from fakes import FakeAudio, FakeSpeechEngine, FakeSpeechPlayer, make_species
from observatorio.core.now_on_screen import NowOnScreen
from observatorio.core.state import AppState
from observatorio.data.db import Database
from observatorio.data.repositories import QuizRepository, SpeciesRepository
from observatorio.data.seed import install_media, load_seed, seed_if_empty
from observatorio.services.i18n import I18n
from observatorio.services.media_store import MediaStore
from observatorio.services.speech import SpeechCache, SpeechService
from observatorio.ui.console.common import BirdPhoto
from observatorio.ui.console.console_panel import (
    CATALOG,
    HOME,
    QUIZ,
    SIGHTINGS,
    SPECIES,
    ConsolePanel,
)
from observatorio.ui.console.views import ConsoleContext
from observatorio.ui.theme import tokens
from observatorio.ui.theme.fonts import load_brand_fonts
from observatorio.ui.theme.stylesheet import build_stylesheet
from observatorio.ui.widgets.touch_button import TouchButton
from observatorio.vision.detector import Detection, DetectionResult
from observatorio.vision.sightings import Sighting

TOUCH_BUDGET_S = 0.3  # RNF-02
QUESTIONS_PER_GAME = 3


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
    qtbot: QtBot,
    species: SpeciesRepository,
    db: Database,
    tmp_path: Path,
    sightings: list[Sighting],
) -> Iterator[ConsolePanel]:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    load_brand_fonts()  # real brand font: size checks must use the real glyph widths
    app.setStyleSheet(build_stylesheet())
    fake_audio = FakeAudio()
    # With a voice, as in the kiosk: the read-aloud switch takes room in the header.
    speech = SpeechService(
        FakeSpeechEngine(),
        SpeechCache(tmp_path / "voz", 100),
        fake_audio,  # type: ignore[arg-type]
        FakeSpeechPlayer(),
    )
    speech.start()
    ctx = ConsoleContext(
        state=AppState(I18n("es"), "es"),
        species=species,
        media=MediaStore(tmp_path / "media"),
        audio=fake_audio,  # type: ignore[arg-type]
        now_on_screen=NowOnScreen(hold_s=60),
        sightings_today=lambda: sightings,
        quiz=QuizRepository(db),
        questions_per_game=QUESTIONS_PER_GAME,
        speech=speech,
    )
    console = ConsolePanel(ctx)
    qtbot.addWidget(console)
    console.resize(576, 1080)
    console.show()
    yield console
    speech.shutdown()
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


def card_lines(panel: ConsolePanel, key: str) -> list[str]:
    """The lines of text on the visible card of a species (name, then when it was seen)."""
    card = visible_button(panel, f"species:{key}")
    return [label.text() for label in card.findChildren(QLabel)]


def visible_button(panel: ConsolePanel, object_name: str) -> QPushButton:
    """The visible button with that name (replaced widgets may linger, hidden, until
    their deferred deletion)."""
    QApplication.processEvents()
    matches = [b for b in panel.findChildren(QPushButton, object_name) if b.isVisible()]
    assert len(matches) == 1, (object_name, len(matches))
    return matches[0]


def visible_widget(panel: ConsolePanel, kind: Any, object_name: str) -> Any:
    QApplication.processEvents()
    matches = [w for w in panel.findChildren(kind, object_name) if w.isVisible()]
    assert len(matches) == 1, (object_name, len(matches))
    return matches[0]


def visible_buttons(panel: ConsolePanel, object_name: str) -> list[QPushButton]:
    QApplication.processEvents()
    return [b for b in panel.findChildren(QPushButton, object_name) if b.isVisible()]


def click(qtbot: QtBot, panel: ConsolePanel, object_name: str) -> None:
    qtbot.mouseClick(visible_button(panel, object_name), Qt.MouseButton.LeftButton)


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
    click(qtbot, panel, "species:pato_cuchara")

    assert panel.current == SPECIES
    shown = texts(panel)
    assert "Pato cuchara" in shown
    assert "Spatula platalea" in shown
    assert "Preocupación menor" in shown
    assert "Tamaño: 45–56 cm" in shown  # noqa: RUF001 (en dash, as displayed)
    assert "N.º 004" in shown  # guide entry number

    click(qtbot, panel, "back")
    assert panel.current == CATALOG


def test_card_credits_the_photo_and_song_authors(
    qtbot: QtBot, panel: ConsolePanel, species: SpeciesRepository
) -> None:
    install_media(load_seed().species, panel.ctx.media)
    panel.open_species("tagua")

    shown = texts(panel)
    assert "Foto: Dick Daniels (Wikimedia Commons) · CC BY-SA 4.0" in shown
    assert "Canto: Franco Arenas (iNaturalist) · CC BY 4.0" in shown
    assert visible_button(panel, "playSong").isEnabled()


def test_bird_photos_fill_the_column_width(
    qtbot: QtBot, panel: ConsolePanel, species: SpeciesRepository
) -> None:
    install_media(load_seed().species, panel.ctx.media)
    panel.open_species("cisne_cuello_negro")
    QApplication.processEvents()

    photo = visible_widget(panel, BirdPhoto, "speciesPhoto")
    back = visible_button(panel, "back")
    frame = photo.frame_size()
    assert photo.has_photo
    assert abs(photo.width() - back.width()) <= 2  # as wide as the rest of the card
    expected_height = min(round(photo.width() / tokens.PHOTO_ASPECT), tokens.PHOTO_MAX_HEIGHT_PX)
    assert abs(frame.height() - expected_height) <= 1
    pixmap = photo.pixmap()
    assert abs(pixmap.width() / pixmap.devicePixelRatio() - frame.width()) <= 1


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

    card = panel.findChild(QPushButton, "species:ave")
    assert card is not None
    assert card.accessibleName() == "Ave del humedal"
    lines = [label.text() for label in card.findChildren(QLabel)]
    assert lines == ["Ave del humedal"]  # common name only, no scientific name

    click(qtbot, panel, "species:ave")

    assert panel.current == SPECIES
    assert "Ave del humedal" in texts(panel)


def test_sightings_view_shows_todays_list(
    qtbot: QtBot, panel: ConsolePanel, sightings: list[Sighting]
) -> None:
    seen = datetime(2026, 10, 8, 10, 42)
    sightings.append(Sighting("tagua", seen, seen, 3, 0.9))

    click(qtbot, panel, "nav:sightings")

    assert panel.current == SIGHTINGS
    assert card_lines(panel, "tagua") == ["Tagua común", "10:42 · 3 a la vez"]


def test_unidentified_birds_add_up_in_one_line_after_the_species(
    qtbot: QtBot, panel: ConsolePanel, sightings: list[Sighting]
) -> None:
    seen = datetime(2026, 10, 8, 10, 42)
    sightings.extend(
        [
            Sighting("bird", seen, seen, 3, 0.9),
            Sighting("tagua", seen, seen, 2, 0.9),
            Sighting("bird", seen, seen, 1, 0.8),
        ]
    )

    click(qtbot, panel, "nav:sightings")
    shown = texts(panel)

    assert card_lines(panel, "tagua") == ["Tagua común", "10:42 · 2 a la vez"]
    assert "y 4 aves sin identificar" in shown
    assert not any(text.startswith("Ave del humedal") for text in shown)
    line = panel.findChild(QLabel, "unidentifiedSightings")
    entry = panel.findChild(QPushButton, "species:tagua")
    assert line.mapTo(panel, QPoint()).y() > entry.mapTo(panel, QPoint()).y()  # last


def test_only_unidentified_birds_show_just_their_count(
    qtbot: QtBot, panel: ConsolePanel, sightings: list[Sighting]
) -> None:
    seen = datetime(2026, 10, 8, 10, 42)
    sightings.append(Sighting("bird", seen, seen, 1, 0.9))

    click(qtbot, panel, "nav:sightings")

    assert "1 ave sin identificar" in texts(panel)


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
    layout.addWidget(QWidget(), 7)  # video placeholder, same 70/30 split as the ScreenManager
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


# --- Bird guide ------------------------------------------------------------------------


def test_guide_shows_numbered_entries_for_every_species(qtbot: QtBot, panel: ConsolePanel) -> None:
    click(qtbot, panel, "nav:catalog")

    shown = texts(panel)
    assert "Guía de aves" in shown
    assert "8 especies del humedal" in shown
    assert {"N.º 001", "N.º 008"} <= set(shown)
    assert "Tagua común" in shown  # every species fully visible (no locked entries)


# --- Quiz de Quíbar --------------------------------------------------------------------


def choice_buttons(panel: ConsolePanel) -> list[QPushButton]:
    QApplication.processEvents()
    return sorted(
        (
            b
            for b in panel.findChildren(QPushButton)
            if b.objectName().startswith("choice:") and b.isVisible()
        ),
        key=lambda b: b.objectName(),
    )


def test_quiz_intro_shows_quibar_and_starts(qtbot: QtBot, panel: ConsolePanel) -> None:
    click(qtbot, panel, "nav:quiz")

    assert "Quiz de Quíbar" in texts(panel)
    click(qtbot, panel, "quizStart")
    assert f"Pregunta 1 de {QUESTIONS_PER_GAME}" in texts(panel)
    assert len(choice_buttons(panel)) >= 2


def test_answering_shows_feedback_and_marks_the_right_answer(
    qtbot: QtBot, panel: ConsolePanel
) -> None:
    click(qtbot, panel, "nav:quiz")
    click(qtbot, panel, "quizStart")

    click(qtbot, panel, "choice:0")

    buttons = choice_buttons(panel)
    assert all(not b.isEnabled() for b in buttons)  # one answer per question
    correct = [b for b in buttons if b.property("state") == "correct"]
    assert len(correct) == 1
    shown = texts(panel)
    assert ("¡Correcto!" in shown) != ("¡Casi!" in shown)
    marks = [m for m in panel.findChildren(QLabel, "markCorrect") if m.isVisible()]
    assert len(marks) == 1  # drawn ✔ icon on the right answer: not colour alone (WCAG 1.4.1)


def test_full_game_ends_with_score_and_replay(qtbot: QtBot, panel: ConsolePanel) -> None:
    click(qtbot, panel, "nav:quiz")
    click(qtbot, panel, "quizStart")
    for _ in range(QUESTIONS_PER_GAME):
        click(qtbot, panel, "choice:0")
        click(qtbot, panel, "quizNext")

    shown = texts(panel)
    assert "¡Terminaste!" in shown
    game = panel.quiz.game
    assert game is not None
    assert f"Acertaste {game.score} de {QUESTIONS_PER_GAME}" in shown

    click(qtbot, panel, "quizAgain")
    assert f"Pregunta 1 de {QUESTIONS_PER_GAME}" in texts(panel)


def test_language_switch_mid_game_keeps_progress(qtbot: QtBot, panel: ConsolePanel) -> None:
    click(qtbot, panel, "nav:quiz")
    click(qtbot, panel, "quizStart")
    click(qtbot, panel, "choice:0")
    click(qtbot, panel, "quizNext")
    before = [b.property("state") for b in choice_buttons(panel)]

    click(qtbot, panel, "lang:en")

    assert f"Question 2 of {QUESTIONS_PER_GAME}" in texts(panel)
    assert [b.property("state") for b in choice_buttons(panel)] == before


def test_game_in_progress_survives_tab_changes_but_not_inactivity(
    qtbot: QtBot, panel: ConsolePanel
) -> None:
    click(qtbot, panel, "nav:quiz")
    click(qtbot, panel, "quizStart")
    click(qtbot, panel, "choice:0")
    click(qtbot, panel, "quizNext")

    click(qtbot, panel, "nav:catalog")
    click(qtbot, panel, "nav:quiz")
    assert f"Pregunta 2 de {QUESTIONS_PER_GAME}" in texts(panel)

    panel.reset()
    click(qtbot, panel, "nav:quiz")
    assert "Quiz de Quíbar" in texts(panel)


def test_quiz_fits_small_screens(panel: ConsolePanel) -> None:
    host = QWidget()
    layout = QHBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(QWidget(), 7)
    layout.addWidget(panel, 3)
    host.resize(1280, 720)
    host.show()
    panel.navigate(QUIZ)
    panel.quiz.start()
    QApplication.processEvents()

    # Long answers wrap instead of widening the console beyond the 70/30 split.
    assert panel.minimumSizeHint().width() <= 1280 * 0.4
    for button in choice_buttons(panel):
        assert button.width() <= panel.width()
        assert button.height() >= tokens.TOUCH_MIN_PX
    panel.setParent(None)


# --- Side panel on wide screens ----------------------------------------------------------


def test_wide_console_shows_the_side_panel_and_hides_the_today_tab(
    panel: ConsolePanel, sightings: list[Sighting]
) -> None:
    seen = datetime(2026, 10, 8, 10, 42)
    sightings.append(Sighting("bird", seen, seen, 3, 0.9))
    panel.ctx.now_on_screen.update(DetectionResult(1, 0.0, [Detection(0, 0, 1, 1, 0.9, "bird", 1)]))

    panel.resize(1400, 900)
    shown = texts(panel)

    assert panel.side_panel_visible
    assert "En pantalla ahora" in shown
    assert "Avistamientos de hoy" in shown
    assert "3 aves sin identificar" in shown
    assert not visible_buttons(panel, "nav:sightings")
    assert not visible_buttons(panel, "go:sightings")  # Home drops what the panel shows
    assert visible_buttons(panel, "go:quiz")


def test_narrow_console_keeps_the_today_tab(panel: ConsolePanel) -> None:
    panel.resize(576, 1080)

    assert not panel.side_panel_visible
    assert visible_buttons(panel, "nav:sightings")


def test_side_panel_follows_resizes_and_leaves_the_today_view(
    qtbot: QtBot, panel: ConsolePanel
) -> None:
    click(qtbot, panel, "nav:sightings")

    panel.resize(1400, 900)
    assert panel.side_panel_visible
    assert panel.current == HOME  # the Today tab no longer exists

    panel.resize(576, 1080)
    assert not panel.side_panel_visible
    assert visible_buttons(panel, "nav:sightings")


def test_split_screen_never_shows_the_side_panel_even_when_wide(panel: ConsolePanel) -> None:
    # In the split window the console is wide only while the admin panel hides the video:
    # a side panel shown then kept the console at ~half the screen after leaving the admin.
    panel.resize(1400, 900)
    assert panel.side_panel_visible

    panel.set_side_panel_allowed(False)
    assert not panel.side_panel_visible
    assert visible_buttons(panel, "nav:sightings")

    panel.resize(1500, 900)
    assert not panel.side_panel_visible

    panel.set_side_panel_allowed(True)
    assert panel.side_panel_visible


def test_side_panel_cards_open_the_species(qtbot: QtBot, panel: ConsolePanel) -> None:
    panel.ctx.now_on_screen.update(DetectionResult(1, 0.0, [Detection(0, 0, 1, 1, 0.9, "bird", 1)]))
    panel.resize(1400, 900)
    click(qtbot, panel, "nav:quiz")  # visitor is playing...

    card = [b for b in panel.side.findChildren(QPushButton, "species:ave") if b.isVisible()]
    assert len(card) == 1
    qtbot.mouseClick(card[0], Qt.MouseButton.LeftButton)  # ...and taps a bird on the side

    assert panel.current == SPECIES
    assert "Ave del humedal" in texts(panel)


def test_side_panel_updates_when_a_sighting_is_recorded(
    panel: ConsolePanel, sightings: list[Sighting]
) -> None:
    panel.resize(1400, 900)
    assert "Aún no hay avistamientos hoy. ¡Atento a la pantalla!" in texts(panel)

    seen = datetime(2026, 10, 8, 11, 5)
    sightings.append(Sighting("bird", seen, seen, 1, 0.9))
    panel.on_sightings_changed()

    assert "1 ave sin identificar" in texts(panel)


@pytest.mark.parametrize(("width", "columns"), [(576, 2), (1440, 3)])
def test_guide_uses_more_columns_when_there_is_room(
    qtbot: QtBot, panel: ConsolePanel, width: int, columns: int
) -> None:
    panel.resize(width, 1000)
    click(qtbot, panel, "nav:catalog")
    QApplication.processEvents()

    entries = [
        b
        for b in panel.catalog.findChildren(QPushButton)
        if b.isVisible() and b.objectName().startswith("species:")
    ]
    assert len(entries) == 8
    assert len({entry.x() for entry in entries}) == columns


def visible_quibar(panel: ConsolePanel) -> list[QLabel]:
    QApplication.processEvents()
    return [
        label
        for label in panel.findChildren(QLabel, "quibar")
        if label.isVisible() and not label.pixmap().isNull()
    ]


@pytest.mark.parametrize("width", [576, 1400])
def test_quibar_welcomes_visitors_on_home(panel: ConsolePanel, width: int) -> None:
    panel.resize(width, 1000)
    panel.navigate(HOME)

    assert len(visible_quibar(panel)) == 1


def test_quibar_accompanies_every_question(qtbot: QtBot, panel: ConsolePanel) -> None:
    click(qtbot, panel, "nav:quiz")
    click(qtbot, panel, "quizStart")
    assert len(visible_quibar(panel)) == 1

    click(qtbot, panel, "choice:0")
    click(qtbot, panel, "quizNext")
    assert len(visible_quibar(panel)) == 1


def test_long_species_names_wrap_in_the_side_panel(
    panel: ConsolePanel, species: SpeciesRepository, sightings: list[Sighting]
) -> None:
    long_name = "Pato rana de pico delgado"
    species.upsert(make_species("pato_rana", long_name, "Lake Duck", "pato_rana"))
    seen = datetime(2026, 10, 8, 12, 51)
    sightings.append(Sighting("pato_rana", seen, seen, 2, 0.9))
    panel.ctx.now_on_screen.update(
        DetectionResult(1, 0.0, [Detection(0, 0, 1, 1, 0.9, "pato_rana", 1)])
    )
    panel.resize(1400, 900)
    QApplication.processEvents()

    cards = [b for b in panel.side.findChildren(QPushButton, "species:pato_rana") if b.isVisible()]
    assert len(cards) == 2  # on screen now + today's sightings
    for card in cards:
        assert card.width() <= panel.side.width()
        name = next(label for label in card.findChildren(QLabel) if label.text() == long_name)
        assert name.width() >= name.minimumSizeHint().width()  # wrapped, never cut
        assert card.height() >= card.heightForWidth(card.width())  # and tall enough


def test_one_bird_on_screen_does_not_get_a_giant_card(panel: ConsolePanel) -> None:
    panel.ctx.now_on_screen.update(DetectionResult(1, 0.0, [Detection(0, 0, 1, 1, 0.9, "bird", 1)]))
    QApplication.processEvents()

    card = visible_button(panel, "species:ave")

    assert card.height() <= tokens.CARD_HEIGHT_PX + 2 * tokens.OUTLINE_PX  # free space stays free
