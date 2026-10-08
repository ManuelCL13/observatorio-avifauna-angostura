"""Single-slot, latest-wins frame handoff between threads (natural drop-frame)."""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from PySide6.QtGui import QImage

BgrImage = NDArray[np.uint8]


@dataclass(frozen=True, slots=True)
class Frame:
    """A decoded video frame.

    ``image`` (BGR) is for inference; ``qimage`` is an independent copy ready to paint,
    built in the worker thread so the GUI thread never converts pixels.
    """

    image: BgrImage
    qimage: QImage
    index: int
    timestamp: float


def to_qimage(image: BgrImage) -> QImage:
    height, width = image.shape[:2]
    view = QImage(image.data, width, height, image.strides[0], QImage.Format.Format_BGR888)
    return view.copy()  # detach from the numpy buffer


class LatestFrameSlot:
    """Holds only the most recent frame; writers overwrite, readers never block for long."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._frame: Frame | None = None

    def put(self, frame: Frame) -> None:
        with self._lock:
            self._frame = frame

    def latest(self) -> Frame | None:
        with self._lock:
            return self._frame

    def clear(self) -> None:
        with self._lock:
            self._frame = None
