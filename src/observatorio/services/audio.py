"""Bird song playback through the room speakers (RF-07).

QMediaPlayer decodes mp3 natively (Qt's FFmpeg backend) and plays asynchronously, so
the touch handler returns immediately. Only one song at a time; ``stop()`` is called on
every view change and on inactivity.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

log = logging.getLogger(__name__)


class AudioService(QObject):
    playing_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._output = QAudioOutput(self)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._output)
        self._player.playbackStateChanged.connect(self._on_state_changed)
        self._player.errorOccurred.connect(self._on_error)
        self.current: Path | None = None

    @property
    def is_playing(self) -> bool:
        return self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    @property
    def busy(self) -> bool:
        """A song was asked for and has not ended. Unlike ``is_playing`` this is true right
        after ``play()``: the player starts asynchronously, a few milliseconds later."""
        return self.current is not None

    def play(self, path: Path) -> None:
        self._player.stop()
        self.current = path
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self._player.play()

    def stop(self) -> None:
        if self.current is None:
            return
        self._player.stop()
        self._player.setSource(QUrl())  # release the file handle
        self.current = None

    def _on_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        if not playing and self._player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
            self.current = None
        self.playing_changed.emit(playing)

    def _on_error(self, error: QMediaPlayer.Error, message: str) -> None:
        log.error("Audio error (%s) playing %s: %s", error, self.current, message)
        self.current = None
