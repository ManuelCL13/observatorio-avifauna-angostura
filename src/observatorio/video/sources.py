"""Frame sources: looping video file (mock camera / contingency) and RTSP camera.

Sources are created and used exclusively inside a VideoWorker thread; ``open`` and
``read`` may block (network) and must never be called from the GUI thread.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Protocol, cast

import cv2

from observatorio.video.frame_slot import BgrImage

log = logging.getLogger(__name__)


def _read_bgr(cap: cv2.VideoCapture) -> BgrImage | None:
    ok, frame = cap.read()
    return cast(BgrImage, frame) if ok else None  # OpenCV decodes video as uint8 BGR


# FFmpeg options for every OpenCV capture in the process: TCP avoids UDP packet loss
# artifacts on the park network. Must be set before the first VideoCapture is created.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")


class FrameSource(Protocol):
    name: str

    @property
    def pace_fps(self) -> float | None:
        """Playback rate the worker should throttle to; ``None`` for live sources."""
        ...

    def open(self) -> bool: ...

    def read(self) -> BgrImage | None:
        """Next frame, or ``None`` if the source is lost (worker will reconnect)."""
        ...

    def release(self) -> None: ...


class FileSource:
    """Plays a video file in an endless loop at its native frame rate."""

    DEFAULT_FPS = 25.0

    def __init__(self, path: Path) -> None:
        self.name = path.name
        self._path = path
        self._cap: cv2.VideoCapture | None = None
        self._fps = self.DEFAULT_FPS

    @property
    def pace_fps(self) -> float | None:
        return self._fps

    def open(self) -> bool:
        if not self._path.is_file():
            log.error("Video file not found: %s", self._path)
            return False
        self._cap = cv2.VideoCapture(str(self._path))
        if not self._cap.isOpened():
            log.error("Cannot open video file: %s", self._path)
            return False
        fps = self._cap.get(cv2.CAP_PROP_FPS)
        self._fps = fps if fps > 0 else self.DEFAULT_FPS
        return True

    def read(self) -> BgrImage | None:
        if self._cap is None:
            return None
        frame = _read_bgr(self._cap)
        if frame is None:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            frame = _read_bgr(self._cap)
        return frame

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


class RtspSource:
    """Live RTSP camera with bounded open/read timeouts and a 1-frame buffer."""

    def __init__(self, url: str, timeout_s: float) -> None:
        self.name = "rtsp"
        self._url = url
        self._timeout_ms = int(timeout_s * 1000)
        self._cap: cv2.VideoCapture | None = None

    @property
    def pace_fps(self) -> float | None:
        return None

    def open(self) -> bool:
        if not self._url:
            log.error("video.rtsp_url is empty")
            return False
        params = [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
            self._timeout_ms,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC,
            self._timeout_ms,
        ]
        self._cap = cv2.VideoCapture(self._url, cv2.CAP_FFMPEG, params)
        if not self._cap.isOpened():
            return False
        self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return True

    def read(self) -> BgrImage | None:
        if self._cap is None:
            return None
        return _read_bgr(self._cap)

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


def probe_video(path: Path) -> bool:
    """True if ``path`` opens and decodes at least one frame. Blocking: call it from a
    worker thread, never from the GUI thread."""
    source = FileSource(path)
    try:
        return source.open() and source.read() is not None
    finally:
        source.release()
