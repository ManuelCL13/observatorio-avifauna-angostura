"""Inactivity timer: when nobody touches the console for ``timeout_s``, the kiosk returns
to its start screen for the next visitor (RF-01)."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

USER_EVENTS = frozenset(
    {
        QEvent.Type.MouseButtonPress,
        QEvent.Type.TouchBegin,
        QEvent.Type.TouchUpdate,
        QEvent.Type.KeyPress,
        QEvent.Type.Wheel,
    }
)


class InactivityWatcher(QObject):
    timed_out = Signal()

    def __init__(self, timeout_s: float, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(int(timeout_s * 1000))
        self._timer.timeout.connect(self.timed_out)
        self._paused = False

    def start(self) -> None:
        """Watch every input event of the application (cheap type check per event)."""
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        self._timer.start()

    def stop(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self._timer.stop()

    def set_paused(self, paused: bool) -> None:
        """While the console reads aloud the visitor is listening, not idle: the
        countdown starts again when the voice ends."""
        self._paused = paused
        if paused:
            self._timer.stop()
        else:
            self._timer.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt override)
        if event.type() in USER_EVENTS and not self._paused:
            self._timer.start()  # restart the countdown
        return False  # never consume the event
