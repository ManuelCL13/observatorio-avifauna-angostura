"""Read aloud service: sentences spoken in order, cache, latest request wins, never over a
bird song."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from fakes import FakeAudio, FakeSpeechEngine, FakeSpeechPlayer
from observatorio.core.inactivity import InactivityWatcher
from observatorio.services.speech import (
    SpeechCache,
    SpeechService,
    clean_for_speech,
    split_sentences,
)

WAIT_MS = 5000


@pytest.fixture
def engine() -> FakeSpeechEngine:
    return FakeSpeechEngine()


@pytest.fixture
def player() -> FakeSpeechPlayer:
    return FakeSpeechPlayer()


@pytest.fixture
def audio() -> FakeAudio:
    return FakeAudio()


@pytest.fixture
def speech(
    engine: FakeSpeechEngine, player: FakeSpeechPlayer, audio: FakeAudio, tmp_path: Path
) -> Iterator[SpeechService]:
    service = SpeechService(
        engine,
        SpeechCache(tmp_path / "voz", 100),
        audio,  # type: ignore[arg-type]
        player,
    )
    service.start()
    yield service
    service.shutdown()


def heard(engine: FakeSpeechEngine, player: FakeSpeechPlayer) -> list[str]:
    return [engine.texts[path] for path in player.played]


def test_button_symbols_are_not_read_and_separators_become_pauses() -> None:
    assert clean_for_speech("▶  Escuchar canto") == "Escuchar canto"
    assert clean_for_speech("Tagua común\n14:32 · 2 a la vez") == "Tagua común\n14:32, 2 a la vez"
    assert split_sentences("¡Correcto! La tagua tiene ligas. ¿Y el yeco?\nGuía de aves") == [
        "¡Correcto!",
        "La tagua tiene ligas.",
        "¿Y el yeco?",
        "Guía de aves",
    ]
    assert split_sentences("■ ") == []


def test_sentences_are_spoken_in_order_and_then_it_is_quiet(
    qtbot: QtBot, speech: SpeechService, engine: FakeSpeechEngine, player: FakeSpeechPlayer
) -> None:
    with qtbot.waitSignal(speech.speaking_changed, timeout=WAIT_MS):
        speech.say("Uno. Dos. Tres.", "es")
    assert speech.speaking

    qtbot.waitUntil(lambda: not speech.speaking, timeout=WAIT_MS)
    assert heard(engine, player) == ["Uno.", "Dos.", "Tres."]


def test_a_sentence_heard_before_is_not_synthesized_again(
    qtbot: QtBot, speech: SpeechService, engine: FakeSpeechEngine, player: FakeSpeechPlayer
) -> None:
    speech.say("Guía de aves", "es")
    qtbot.waitUntil(lambda: not speech.speaking, timeout=WAIT_MS)
    speech.say("Guía de aves", "es")
    qtbot.waitUntil(lambda: len(player.played) == 2, timeout=WAIT_MS)

    assert engine.synthesized == ["Guía de aves"]


def test_a_new_request_replaces_the_one_being_spoken(
    qtbot: QtBot, speech: SpeechService, engine: FakeSpeechEngine, player: FakeSpeechPlayer
) -> None:
    player.hold = True
    speech.say("Primera frase. Segunda frase.", "es")
    qtbot.waitUntil(lambda: len(player.played) == 1, timeout=WAIT_MS)

    speech.say("Aves.", "es")
    qtbot.waitUntil(lambda: len(player.played) == 2, timeout=WAIT_MS)
    player.end()

    qtbot.waitUntil(lambda: not speech.speaking, timeout=WAIT_MS)
    assert heard(engine, player) == ["Primera frase.", "Aves."]


def test_stop_silences_it(qtbot: QtBot, speech: SpeechService, player: FakeSpeechPlayer) -> None:
    player.hold = True
    speech.say("Una ficha larga. Con varias frases.", "es")
    qtbot.waitUntil(lambda: len(player.played) == 1, timeout=WAIT_MS)

    speech.stop()

    assert not speech.speaking
    assert player.stops == 1
    player.end()  # a late "ended" from the stopped file changes nothing
    QtBot.wait(qtbot, 50)
    assert len(player.played) == 1


def test_the_voice_and_a_bird_song_never_sound_together(
    qtbot: QtBot, speech: SpeechService, audio: FakeAudio, player: FakeSpeechPlayer
) -> None:
    audio.play(Path("canto.mp3"))
    speech.say("Tagua común.", "es")
    assert not audio.is_playing  # the voice stops the song

    player.hold = True
    qtbot.waitUntil(lambda: len(player.played) == 1, timeout=WAIT_MS)
    audio.play(Path("canto.mp3"))
    assert not speech.speaking  # and a song stops the voice


def test_a_language_without_voice_stays_silent(
    tmp_path: Path, audio: FakeAudio, player: FakeSpeechPlayer
) -> None:
    service = SpeechService(
        FakeSpeechEngine(languages=("es",)),
        SpeechCache(tmp_path, 100),
        audio,  # type: ignore[arg-type]
        player,
    )
    assert service.available("es")
    assert not service.available("en")

    service.say("Bird guide", "en")

    assert not service.speaking
    assert service.requests == 1  # the console still knows the tap asked for speech


def test_a_broken_voice_never_leaves_it_stuck_speaking(
    qtbot: QtBot, tmp_path: Path, audio: FakeAudio, player: FakeSpeechPlayer
) -> None:
    service = SpeechService(
        FakeSpeechEngine(fail=True),
        SpeechCache(tmp_path, 100),
        audio,  # type: ignore[arg-type]
        player,
    )
    service.start()
    try:
        service.say("Hola.", "es")
        qtbot.waitUntil(lambda: not service.speaking, timeout=WAIT_MS)
        assert player.played == []
    finally:
        service.shutdown()


def test_the_cache_keeps_the_most_recently_used_files(tmp_path: Path) -> None:
    cache = SpeechCache(tmp_path, max_files=2)
    paths = [cache.path("voz", text) for text in ("uno", "dos", "tres")]
    for age, path in enumerate(paths):
        path.write_bytes(b"wav")
        stamp = 1_000_000 + age
        import os

        os.utime(path, (stamp, stamp))

    cache.prune()

    assert [p.exists() for p in paths] == [False, True, True]


def test_listening_is_not_inactivity(qtbot: QtBot) -> None:
    watcher = InactivityWatcher(0.05)
    watcher.start()
    try:
        watcher.set_paused(True)
        with qtbot.assertNotEmitted(watcher.timed_out, wait=150):
            pass
        with qtbot.waitSignal(watcher.timed_out, timeout=WAIT_MS):
            watcher.set_paused(False)
    finally:
        watcher.stop()
