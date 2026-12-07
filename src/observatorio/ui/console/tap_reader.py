"""Read aloud what is touched: in read-aloud mode every button of the visitor console says
its text and still does its job (user decision: read and act on the same tap).

An application event filter sees the release of a pressed button just before the button
handles it (that is the click). The text is spoken right after the click, unless the
click spoke by itself (a card, the quiz, the mode switch) or started a bird song.
Never inside the admin panel: it has passwords and an on-screen keyboard.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QWidget

from observatorio.core.state import AppState
from observatorio.services.audio import AudioService
from observatorio.services.speech import SpeechService


def spoken_text(button: QAbstractButton) -> str:
    """What a button says: its accessible name, its text, or the texts of the labels it
    holds (content buttons: quiz answers, guide entries)."""
    if button.accessibleName():
        return button.accessibleName()
    if button.text():
        return button.text()
    labels = [label.text() for label in button.findChildren(QLabel) if label.text()]
    return "\n".join(labels)


class TapReader(QObject):
    def __init__(
        self,
        state: AppState,
        speech: SpeechService,
        audio: AudioService,
        reads: Callable[[QWidget], bool],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._state = state
        self._speech = speech
        self._audio = audio
        self._reads = reads
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt override)
        if (
            event.type() == QEvent.Type.MouseButtonRelease
            and self._state.reading_mode
            and isinstance(watched, QAbstractButton)
            and watched.isDown()
            and watched.isEnabled()
            and self._reads(watched)
        ):
            text, requests = spoken_text(watched), self._speech.requests
            QTimer.singleShot(0, lambda: self._after_click(text, requests))
        return False  # never consume the event

    def _after_click(self, text: str, requests: int) -> None:
        if (
            self._speech.requests != requests  # the click spoke by itself
            or self._audio.busy  # or started a bird song (it may not be playing yet)
            or not self._state.reading_mode
        ):
            return
        self._speech.say(text, self._state.language)
