"""Read aloud (accessibility): an offline synthetic voice speaks cards, the quiz and the
buttons the visitor touches.

- ``SpeechEngine`` (Protocol): text -> WAV file for a language. ``PiperEngine`` uses Piper
  (ONNX voices in ``models/voices/``, CPU only: the GPU belongs to the bird detector, and
  a few threads are left for video and inference). Another engine (e.g. Kokoro, recorded
  voices) only has to implement the Protocol.
- ``SpeechWorker`` (QThread): synthesis never runs on the GUI thread. Text is split into
  sentences, so a long card starts speaking as soon as its first sentence is ready; only
  the latest request matters (a new tap replaces what was being prepared).
- ``SpeechCache``: every sentence is kept as a WAV named by voice + text, so a button or
  card heard before speaks instantly. Oldest files are pruned at start.
- ``SpeechService`` (GUI thread): plays the sentences in order, never at the same time as
  a bird song (a song stops the voice and the voice stops the song).
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import logging
import os
import re
import threading
import unicodedata
import wave
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from PySide6.QtCore import QObject, QThread, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

if TYPE_CHECKING:
    from observatorio.services.audio import AudioService

log = logging.getLogger(__name__)

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|\s*\n+\s*")
_SPACES = re.compile(r"\s+")
_SPACE_BEFORE_PAUSE = re.compile(r"\s+(?=[,.;:])")
_READ_AS_PAUSE = {"·": ",", "|": ",", "•": ","}


def clean_for_speech(text: str) -> str:
    """Text as it should be spoken: symbols drawn on buttons (▶, ■...) are dropped and
    separators become pauses."""
    out = []
    for char in text:
        if char in _READ_AS_PAUSE:
            out.append(_READ_AS_PAUSE[char])
        elif char == "\n" or unicodedata.category(char)[0] in "LNPZ":
            out.append(char)
        else:
            out.append(" ")
    lines = [
        _SPACE_BEFORE_PAUSE.sub("", _SPACES.sub(" ", line)).strip(" ,")
        for line in "".join(out).split("\n")
    ]
    return "\n".join(line for line in lines if line)


def split_sentences(text: str) -> list[str]:
    return [part for part in _SENTENCE_END.split(clean_for_speech(text)) if part.strip(" .,")]


class SpeechEngine(Protocol):
    def languages(self) -> set[str]:
        """Languages with a voice ready to use."""
        ...

    def voice_id(self, language: str) -> str:
        """Names the voice (part of the cache key: another voice, other files)."""
        ...

    def synthesize(self, text: str, language: str, target: Path) -> None:
        """Write ``text`` spoken in ``language`` to the WAV file ``target``. Called on the
        worker thread only."""
        ...


class PiperEngine:
    """Piper voices, one ``.onnx`` (+ ``.onnx.json``) per language, loaded on first use."""

    def __init__(self, voices: Mapping[Any, Path], threads: int) -> None:
        self._threads = threads
        self._voices: dict[str, Path] = {}
        self._loaded: dict[str, Any] = {}
        if importlib.util.find_spec("piper_tts") is None:
            log.warning("Read aloud off: the piper-tts package is not installed")
            return
        for language, model in voices.items():
            if model.is_file() and model.with_name(model.name + ".json").is_file():
                self._voices[language] = model
            else:
                log.warning("No voice for %s (missing %s): read aloud off in it", language, model)

    def languages(self) -> set[str]:
        return set(self._voices)

    def voice_id(self, language: str) -> str:
        return self._voices[language].stem

    def load(self, language: str) -> Any:
        if language not in self._loaded:
            import json

            import onnxruntime
            from piper_tts import PiperConfig, PiperVoice

            model = self._voices[language]
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = self._threads
            options.inter_op_num_threads = 1
            config = json.loads(model.with_name(model.name + ".json").read_text("utf-8"))
            self._loaded[language] = PiperVoice(
                session=onnxruntime.InferenceSession(
                    str(model), sess_options=options, providers=["CPUExecutionProvider"]
                ),
                config=PiperConfig.from_dict(config),
            )
            log.info("Voice loaded for %s: %s", language, model.name)
        return self._loaded[language]

    def synthesize(self, text: str, language: str, target: Path) -> None:
        voice = self.load(language)
        with wave.open(str(target), "wb") as wav:
            voice.synthesize_wav(text, wav)


class SpeechCache:
    """One WAV per (voice, sentence)."""

    def __init__(self, folder: Path, max_files: int) -> None:
        self.folder = folder
        self.max_files = max_files

    def path(self, voice_id: str, text: str) -> Path:
        digest = hashlib.sha1(f"{voice_id}|{text}".encode()).hexdigest()[:20]
        return self.folder / f"{digest}.wav"

    def touch(self, path: Path) -> None:
        with contextlib.suppress(OSError):
            os.utime(path)  # recently used: pruned last

    def prune(self) -> None:
        try:
            files = sorted(self.folder.glob("*.wav"), key=lambda p: p.stat().st_mtime)
        except OSError:
            return
        for old in files[: max(0, len(files) - self.max_files)]:
            old.unlink(missing_ok=True)


@dataclass(frozen=True)
class _Request:
    id: int
    language: str
    sentences: tuple[str, ...]


class SpeechWorker(QThread):
    ready = Signal(int, int, str)  # request id, sentence index, WAV path
    failed = Signal(int)  # request id

    def __init__(self, engine: SpeechEngine, cache: SpeechCache) -> None:
        super().__init__()
        self.setObjectName("SpeechWorker")
        self._engine = engine
        self._cache = cache
        self._condition = threading.Condition()
        self._request: _Request | None = None
        self._latest = 0
        self._stopping = False

    def request(self, request_id: int, language: str, sentences: list[str]) -> None:
        with self._condition:
            self._request = _Request(request_id, language, tuple(sentences))
            self._latest = request_id
            self._condition.notify()

    def cancel(self, request_id: int) -> None:
        """Anything older than ``request_id`` is no longer wanted."""
        with self._condition:
            self._latest = request_id
            self._request = None

    def stop(self) -> None:
        with self._condition:
            self._stopping = True
            self._condition.notify()
        self.wait()

    def _wanted(self, request: _Request) -> bool:
        with self._condition:
            return not self._stopping and self._latest == request.id

    def run(self) -> None:
        threading.current_thread().name = self.objectName()
        self._cache.folder.mkdir(parents=True, exist_ok=True)
        self._cache.prune()
        for language in sorted(self._engine.languages()):  # the first tap speaks at once
            self._preload(language)
        while True:
            with self._condition:
                while self._request is None and not self._stopping:
                    self._condition.wait()
                if self._stopping:
                    return
                request, self._request = self._request, None
            assert request is not None
            self._speak(request)

    def _preload(self, language: str) -> None:
        load = getattr(self._engine, "load", None)
        if load is None:
            return
        try:
            load(language)
        except Exception:
            log.exception("Could not load the voice for %s", language)

    def _speak(self, request: _Request) -> None:
        try:
            voice = self._engine.voice_id(request.language)
            for index, sentence in enumerate(request.sentences):
                if not self._wanted(request):
                    return
                path = self._cache.path(voice, sentence)
                if path.exists():
                    self._cache.touch(path)
                else:
                    partial = path.with_suffix(".tmp")
                    self._engine.synthesize(sentence, request.language, partial)
                    partial.replace(path)
                self.ready.emit(request.id, index, str(path))
        except Exception:  # a voice problem must never take the console down
            log.exception("Speech synthesis failed")
            self.failed.emit(request.id)


class SpeechPlayer(Protocol):
    finished: Any  # Signal(): the current file ended (or could not play)

    def play(self, path: Path) -> None: ...

    def stop(self) -> None: ...


class QtSpeechPlayer(QObject):
    finished = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._output = QAudioOutput(self)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._output)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(self._on_error)

    def play(self, path: Path) -> None:
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self._player.play()

    def stop(self) -> None:
        self._player.stop()
        self._player.setSource(QUrl())  # release the file

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.finished.emit()

    def _on_error(self, error: QMediaPlayer.Error, message: str) -> None:
        log.error("Speech playback error (%s): %s", error, message)
        self.finished.emit()


class SpeechService(QObject):
    """What the views use: ``say(text)`` in the current language, ``stop()``."""

    speaking_changed = Signal(bool)

    def __init__(
        self,
        engine: SpeechEngine,
        cache: SpeechCache,
        audio: AudioService | None = None,
        player: SpeechPlayer | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._engine = engine
        self._languages = engine.languages()
        self._player: SpeechPlayer = player or QtSpeechPlayer(self)
        self._player.finished.connect(self._on_finished)
        self._worker = SpeechWorker(engine, cache)
        self._worker.ready.connect(self._on_ready)
        self._worker.failed.connect(self._on_failed)
        self._audio = audio
        if audio is not None:
            audio.playing_changed.connect(self._on_song)
        self._request = 0
        self._total = 0
        self._next = 0
        self._ready: dict[int, Path] = {}
        self._busy = False
        self.speaking = False
        self.requests = 0  # how many times say() was called (tap reader: was it spoken?)

    def start(self) -> None:
        self._worker.start()

    def shutdown(self) -> None:
        self.stop()
        self._worker.stop()

    def available(self, language: str) -> bool:
        return language in self._languages

    @property
    def any_language(self) -> bool:
        return bool(self._languages)

    def say(self, text: str, language: str) -> None:
        self.requests += 1
        if not self.available(language):
            return
        sentences = split_sentences(text)
        if not sentences:
            self.stop()
            return
        self._halt()
        if self._audio is not None:
            self._audio.stop()  # the voice and a bird song never sound together
        self._request += 1
        self._total, self._next, self._ready = len(sentences), 0, {}
        self._set_speaking(True)
        self._worker.request(self._request, language, sentences)

    def stop(self) -> None:
        self._halt()
        self._set_speaking(False)

    def _halt(self) -> None:
        self._request += 1
        self._worker.cancel(self._request)
        self._ready = {}
        if self._busy:
            self._busy = False
            self._player.stop()

    def _set_speaking(self, speaking: bool) -> None:
        if speaking != self.speaking:
            self.speaking = speaking
            self.speaking_changed.emit(speaking)

    def _on_ready(self, request_id: int, index: int, path: str) -> None:
        if request_id != self._request:
            return
        self._ready[index] = Path(path)
        if not self._busy:
            self._play_next()

    def _play_next(self) -> None:
        if self._next in self._ready:
            self._busy = True
            self._player.play(self._ready.pop(self._next))
            self._next += 1
        elif self._next >= self._total:
            self._set_speaking(False)

    def _on_finished(self) -> None:
        if not self._busy:
            return
        self._busy = False
        self._play_next()

    def _on_failed(self, request_id: int) -> None:
        if request_id == self._request:
            self.stop()

    def _on_song(self, playing: bool) -> None:
        if playing:
            self.stop()
