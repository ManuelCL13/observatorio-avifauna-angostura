import math
import struct
import wave
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from observatorio.core.inactivity import InactivityWatcher
from observatorio.core.now_on_screen import NowOnScreen
from observatorio.core.state import AppState
from observatorio.services.audio import AudioService
from observatorio.services.i18n import I18n
from observatorio.vision.detector import Detection, DetectionResult

# --- AppState ---------------------------------------------------------------------------


def test_language_switch_notifies_and_translates(qtbot: QtBot) -> None:
    state = AppState(I18n("es"), "es")

    with qtbot.waitSignal(state.language_changed) as blocker:
        state.set_language("en")

    assert blocker.args == ["en"]
    assert state.i18n.t("nav.home") == "Home"


def test_same_language_does_not_notify(qtbot: QtBot) -> None:
    state = AppState(I18n("es"), "es")

    with qtbot.assertNotEmitted(state.language_changed):
        state.set_language("es")


def test_unsupported_language_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        AppState(I18n("es"), "es").set_language("fr")


def test_reset_restores_default_language() -> None:
    state = AppState(I18n("es"), "es")
    state.set_language("en")

    state.reset()

    assert state.language == "es"


# --- InactivityWatcher ------------------------------------------------------------------


def press(widget: QWidget) -> None:
    event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(5, 5),
        QPointF(5, 5),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def test_times_out_without_input(qtbot: QtBot) -> None:
    watcher = InactivityWatcher(timeout_s=0.2)
    watcher.start()
    try:
        with qtbot.waitSignal(watcher.timed_out, timeout=2000):
            pass
    finally:
        watcher.stop()


def test_touches_postpone_the_timeout(qtbot: QtBot) -> None:
    widget = QWidget()
    qtbot.addWidget(widget)
    watcher = InactivityWatcher(timeout_s=0.3)
    fired: list[bool] = []
    watcher.timed_out.connect(lambda: fired.append(True))
    watcher.start()
    try:
        for _ in range(5):  # 0.5 s of activity, longer than the timeout
            qtbot.wait(100)
            press(widget)
        assert fired == []
        qtbot.waitUntil(lambda: fired == [True], timeout=2000)
    finally:
        watcher.stop()


# --- NowOnScreen ------------------------------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def result(*classes: str) -> DetectionResult:
    return DetectionResult(1, 0.0, [Detection(0, 0, 1, 1, 0.9, name, 1) for name in classes])


def test_species_appear_in_order_and_notify_once(qtbot: QtBot) -> None:
    clock = FakeClock()
    now_on_screen = NowOnScreen(hold_s=2.0, clock=clock)
    changes: list[bool] = []
    now_on_screen.changed.connect(lambda: changes.append(True))

    now_on_screen.update(result("garza"))
    now_on_screen.update(result("garza"))  # still there: no notification
    now_on_screen.update(result("garza", "tagua"))

    assert now_on_screen.classes() == ["garza", "tagua"]
    assert len(changes) == 2


def test_species_stay_listed_for_the_hold_time(qtbot: QtBot) -> None:
    clock = FakeClock()
    now_on_screen = NowOnScreen(hold_s=2.0, clock=clock)
    now_on_screen.update(result("garza"))

    clock.now = 1.5
    now_on_screen.expire()
    assert now_on_screen.classes() == ["garza"]

    clock.now = 2.5
    with qtbot.waitSignal(now_on_screen.changed):
        now_on_screen.expire()
    assert now_on_screen.classes() == []


# --- AudioService -----------------------------------------------------------------------


def write_tone(path: Path, seconds: float = 2.0, rate: int = 8000) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        samples = (
            int(8000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(int(rate * seconds))
        )
        wav.writeframes(b"".join(struct.pack("<h", s) for s in samples))


@pytest.mark.skipif(not QMediaDevices.audioOutputs(), reason="no audio output device")
def test_audio_plays_and_stops(qtbot: QtBot, tmp_path: Path) -> None:
    song = tmp_path / "song.wav"
    write_tone(song)
    audio = AudioService()

    audio.play(song)
    qtbot.waitUntil(lambda: audio.is_playing, timeout=3000)
    assert audio.current == song

    audio.stop()
    qtbot.waitUntil(lambda: not audio.is_playing, timeout=3000)
    assert audio.current is None


def test_stop_without_playing_is_harmless() -> None:
    audio = AudioService()
    audio.stop()
    assert not audio.is_playing
