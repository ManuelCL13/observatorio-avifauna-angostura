"""Read aloud in the visitor console: the header switch, reading what is touched, the
species card, Quíbar's quiz, and never the admin panel."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QPushButton
from pytestqt.qtbot import QtBot
from test_admin_panel import (  # noqa: F401 (fixtures)
    PASSWORD,
    admin_ctx,
    click,
    default_video,
    fill,
    log_in,
    picker,
    settle,
    texts,
    visible,
)

from fakes import FakeAudio, FakeSpeechEngine, FakeSpeechPlayer
from observatorio.core.now_on_screen import NowOnScreen
from observatorio.data.db import Database
from observatorio.data.repositories import SettingsRepository
from observatorio.services.announcements import DetectionAnnouncements
from observatorio.services.speech import SpeechCache, SpeechService
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.console.console_panel import ConsolePanel
from observatorio.ui.console.views import ConsoleContext
from observatorio.ui.theme.fonts import load_brand_fonts
from observatorio.ui.theme.stylesheet import build_stylesheet

WAIT_MS = 5000


class Voice:
    """The speech service with a fake engine and speaker: what was heard, in order."""

    def __init__(self, tmp_path: Path, audio: FakeAudio, languages: tuple[str, ...]) -> None:
        self.engine = FakeSpeechEngine(languages)
        self.player = FakeSpeechPlayer()
        self.service = SpeechService(
            self.engine,
            SpeechCache(tmp_path / "voz", 1000),
            audio,  # type: ignore[arg-type]
            self.player,
        )
        self.service.start()

    def heard(self, qtbot: QtBot) -> list[str]:
        settle()  # a tapped button speaks right after its click
        qtbot.waitUntil(lambda: not self.service.speaking, timeout=WAIT_MS)
        return [self.engine.texts[path] for path in self.player.played]


@pytest.fixture
def languages() -> tuple[str, ...]:
    return ("es", "en")


@pytest.fixture
def voice(
    tmp_path: Path,
    admin_ctx: AdminContext,  # noqa: F811 (fixture from test_admin_panel)
    languages: tuple[str, ...],
) -> Iterator[Voice]:
    assert isinstance(admin_ctx.audio, FakeAudio)
    voice = Voice(tmp_path, admin_ctx.audio, languages)
    yield voice
    voice.service.shutdown()


def make_console(qtbot: QtBot, ctx: AdminContext, speech: SpeechService | None) -> ConsolePanel:
    console = ConsolePanel(
        ConsoleContext(
            state=ctx.state,
            species=ctx.species,
            media=ctx.media,
            audio=ctx.audio,
            now_on_screen=NowOnScreen(hold_s=60),
            sightings_today=list,
            quiz=ctx.quiz,
            questions_per_game=3,
            speech=speech,
        ),
        ctx,
    )
    qtbot.addWidget(console)
    console.resize(780, 560)  # inside the 800x600 offscreen screen: taps land
    console.show()
    return console


@pytest.fixture
def panel(
    qtbot: QtBot,
    admin_ctx: AdminContext,  # noqa: F811 (fixture from test_admin_panel)
    voice: Voice,
) -> Iterator[ConsolePanel]:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    load_brand_fonts()
    app.setStyleSheet(build_stylesheet())
    console = make_console(qtbot, admin_ctx, voice.service)
    yield console
    if console.admin is not None:
        console.admin.close_panel()
    app.setStyleSheet("")


def turn_on(qtbot: QtBot, panel: ConsolePanel, voice: Voice) -> None:
    click(qtbot, panel, "readingMode")
    assert voice.heard(qtbot)[-1] == "Toca cualquier botón para escucharlo."
    voice.player.played.clear()


def test_the_header_switch_turns_read_aloud_on_and_off_and_says_so(
    qtbot: QtBot, panel: ConsolePanel, voice: Voice
) -> None:
    switch = panel.findChild(QPushButton, "readingMode")
    assert switch is not None and switch.isVisible()
    assert switch.accessibleName() == "Leer en voz alta"

    click(qtbot, panel, "readingMode")
    assert panel.ctx.state.reading_mode and switch.isChecked()
    assert voice.heard(qtbot) == [
        "Lectura en voz alta activada.",
        "Toca cualquier botón para escucharlo.",
    ]

    click(qtbot, panel, "readingMode")
    assert not panel.ctx.state.reading_mode and not switch.isChecked()
    assert voice.heard(qtbot)[-1] == "Lectura en voz alta desactivada."


def test_taps_are_silent_until_read_aloud_is_on(
    qtbot: QtBot, panel: ConsolePanel, voice: Voice
) -> None:
    click(qtbot, panel, "nav:catalog")
    settle()
    assert voice.heard(qtbot) == []


def test_a_tapped_button_says_its_text_and_still_does_its_job(
    qtbot: QtBot, panel: ConsolePanel, voice: Voice
) -> None:
    turn_on(qtbot, panel, voice)

    click(qtbot, panel, "nav:catalog")

    assert voice.heard(qtbot) == ["Aves"]
    assert panel.current == "catalog"


def test_a_species_says_its_name_and_its_card_can_be_listened_to(
    qtbot: QtBot, panel: ConsolePanel, voice: Voice
) -> None:
    turn_on(qtbot, panel, voice)
    panel.navigate("catalog")
    voice.heard(qtbot)
    voice.player.played.clear()

    click(qtbot, panel, "species:tagua")
    assert voice.heard(qtbot) == ["Tagua común"]
    voice.player.played.clear()

    click(qtbot, panel, "listenCard")
    card = voice.heard(qtbot)
    assert card[:3] == [
        "Tagua común.",
        "Estado de conservación: Preocupación menor.",
        "Mide de 43 a 55 centímetros.",
    ]
    assert "Dónde vive." in card and "Qué come." in card


def test_the_card_can_be_listened_to_without_read_aloud_and_stopped(
    qtbot: QtBot, panel: ConsolePanel, voice: Voice
) -> None:
    panel.open_species("tagua")
    voice.player.hold = True
    click(qtbot, panel, "listenCard")
    qtbot.waitUntil(lambda: len(voice.player.played) == 1, timeout=WAIT_MS)
    listen = panel.findChildren(QPushButton, "listenCard")[-1]
    assert listen.text() == "Detener lectura"

    click(qtbot, panel, "listenCard")

    assert not voice.service.speaking
    assert listen.text() == "Escuchar ficha"


def test_quibar_reads_the_quiz_in_read_aloud_mode(
    qtbot: QtBot, panel: ConsolePanel, voice: Voice
) -> None:
    turn_on(qtbot, panel, voice)

    click(qtbot, panel, "nav:quiz")
    assert voice.heard(qtbot)[0] == "Quiz de Quíbar."
    voice.player.played.clear()

    click(qtbot, panel, "quizStart")
    question = voice.heard(qtbot)
    assert question[0] == "Pregunta 1 de 3."
    assert [line.split(":")[0] for line in question[2:]] == [
        "Alternativa 1",
        "Alternativa 2",
        "Alternativa 3",
    ]  # a listener hears where each answer starts
    voice.player.played.clear()

    click(qtbot, panel, "choice:0")
    assert voice.heard(qtbot)[0] in ("¡Correcto!", "¡Casi!")


def test_a_song_is_never_talked_over(qtbot: QtBot, panel: ConsolePanel, voice: Voice) -> None:
    song = panel.ctx.media.root / "audio" / "tagua.mp3"
    song.parent.mkdir(parents=True, exist_ok=True)
    song.write_bytes(b"mp3")
    turn_on(qtbot, panel, voice)
    panel.open_species("tagua")
    voice.heard(qtbot)
    voice.player.played.clear()

    click(qtbot, panel, "playSong")
    settle()

    assert panel.ctx.audio.is_playing
    assert voice.heard(qtbot) == []


def test_the_admin_panel_is_never_read_aloud(
    qtbot: QtBot,
    panel: ConsolePanel,
    voice: Voice,
    admin_ctx: AdminContext,  # noqa: F811 (fixture from test_admin_panel)
) -> None:
    turn_on(qtbot, panel, voice)

    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, "go:species")
    settle()

    heard = voice.heard(qtbot)
    assert "ana" not in heard and PASSWORD not in heard
    assert heard in ([], ["Administración"])  # at most the padlock, before the panel opens


def test_the_next_visitor_starts_without_read_aloud(
    qtbot: QtBot, panel: ConsolePanel, voice: Voice
) -> None:
    turn_on(qtbot, panel, voice)

    panel.reset()  # inactivity

    assert not panel.ctx.state.reading_mode
    switch = panel.findChild(QPushButton, "readingMode")
    assert switch is not None and not switch.isChecked()
    assert not voice.service.speaking


def test_no_voice_on_this_computer_no_switch_nor_listen_buttons(
    qtbot: QtBot,
    admin_ctx: AdminContext,  # noqa: F811 (fixture from test_admin_panel)
) -> None:
    console = make_console(qtbot, admin_ctx, None)
    console.open_species("tagua")
    settle()

    assert console.findChild(QPushButton, "readingMode") is None
    assert not [b for b in console.findChildren(QPushButton, "listenCard") if b.isVisible()]


@pytest.mark.parametrize("languages", [("es",)])
def test_a_language_without_voice_hides_the_switch_and_turns_it_off(
    qtbot: QtBot, panel: ConsolePanel, voice: Voice
) -> None:
    turn_on(qtbot, panel, voice)

    click(qtbot, panel, "lang:en")

    switch = panel.findChild(QPushButton, "readingMode")
    assert switch is not None and not switch.isVisible()
    assert not panel.ctx.state.reading_mode


def test_the_admin_turns_on_the_announcement_of_detected_birds(
    qtbot: QtBot,
    admin_ctx: AdminContext,  # noqa: F811 (fixture from test_admin_panel)
    voice: Voice,
    db: Database,
) -> None:
    announcer = DetectionAnnouncements(
        SettingsRepository(db),
        admin_ctx.state,
        voice.service,
        admin_ctx.audio,
        admin_ctx.species,
        NowOnScreen(hold_s=60),
        120.0,
    )
    ctx = dataclasses.replace(admin_ctx, announcements=announcer)
    console = make_console(qtbot, ctx, voice.service)
    log_in(qtbot, console, ctx)
    click(qtbot, console, "go:settings")
    assert not visible(console, QPushButton, "announce").isChecked()
    assert "Apagado" in texts(console)

    click(qtbot, console, "announce")

    assert announcer.enabled
    assert visible(console, QPushButton, "announce").isChecked()
    assert "Encendido" in texts(console)
    assert ctx.audit_log.recent(1)[0].action == "announce.on"
    console.admin.close_panel() if console.admin else None


class SlowAudio(FakeAudio):
    """Like the real player: after play() the song is asked for (busy) but only starts
    playing a moment later."""

    def __init__(self) -> None:
        super().__init__()
        self.asked = False

    @property
    def busy(self) -> bool:
        return self.asked

    def play(self, path: Path) -> None:
        self.played.append(path)
        self.asked = True  # is_playing stays False for now

    def stop(self) -> None:
        self.asked = False
        super().stop()


def test_listen_to_song_plays_the_song_in_read_aloud_mode(
    qtbot: QtBot,
    admin_ctx: AdminContext,  # noqa: F811 (fixture from test_admin_panel)
    tmp_path: Path,
) -> None:
    audio = SlowAudio()
    ctx = dataclasses.replace(admin_ctx, audio=audio)
    voice = Voice(tmp_path, audio, ("es", "en"))
    try:
        song = ctx.media.root / "audio" / "tagua.mp3"
        song.parent.mkdir(parents=True, exist_ok=True)
        song.write_bytes(b"mp3")
        console = make_console(qtbot, ctx, voice.service)
        turn_on(qtbot, console, voice)
        console.open_species("tagua")
        voice.heard(qtbot)
        voice.player.played.clear()

        click(qtbot, console, "playSong")

        assert voice.heard(qtbot) == []  # "Escuchar canto" is not read over the song...
        assert audio.busy  # ...and the song was not stopped by the voice
    finally:
        voice.service.shutdown()
