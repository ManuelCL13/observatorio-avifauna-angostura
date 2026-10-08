"""Letterboxed video surface. Pulls the latest frame on a timer and repaints only on change."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import QFont, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from observatorio.core.metrics import RateMeter
from observatorio.ui.theme import tokens
from observatorio.video.frame_slot import Frame

POLL_INTERVAL_MS = 15
HUD_MARGIN = 12
HUD_PADDING = 8


def fit_rect(source: QSize, target: QRect) -> QRect:
    """Largest rect with ``source`` aspect ratio centred inside ``target``."""
    if source.isEmpty() or target.isEmpty():
        return QRect(target)
    scale = min(target.width() / source.width(), target.height() / source.height())
    width = round(source.width() * scale)
    height = round(source.height() * scale)
    left = target.x() + (target.width() - width) // 2
    top = target.y() + (target.height() - height) // 2
    return QRect(left, top, width, height)


class VideoView(QWidget):
    def __init__(
        self, frame_provider: Callable[[], Frame | None], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._frame_provider = frame_provider
        self._frame: Frame | None = None
        self._hud_lines: list[str] = []
        self._fps = RateMeter()

        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._hud_font = QFont()
        self._hud_font.setPixelSize(tokens.HUD_FONT_PX)

        self._timer = QTimer(self)
        self._timer.setInterval(POLL_INTERVAL_MS)
        self._timer.timeout.connect(self.poll)
        self._timer.start()

    @property
    def current_frame(self) -> Frame | None:
        return self._frame

    def display_fps(self) -> float:
        return self._fps.rate()

    def set_hud_lines(self, lines: list[str]) -> None:
        self._hud_lines = lines
        self.update()

    def poll(self) -> None:
        frame = self._frame_provider()
        if frame is not None and frame is not self._frame:
            self._frame = frame
            self._fps.tick()
            self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.fillRect(self.rect(), tokens.VIDEO_BACKGROUND)
        if self._frame is not None:
            image = self._frame.qimage
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(fit_rect(image.size(), self.rect()), image)
        if self._hud_lines:
            self._paint_hud(painter)
        painter.end()

    def _paint_hud(self, painter: QPainter) -> None:
        painter.setFont(self._hud_font)
        metrics = painter.fontMetrics()
        line_height = metrics.height()
        width = max(metrics.horizontalAdvance(line) for line in self._hud_lines)
        box = QRect(
            HUD_MARGIN,
            HUD_MARGIN,
            width + 2 * HUD_PADDING,
            line_height * len(self._hud_lines) + 2 * HUD_PADDING,
        )
        painter.fillRect(box, tokens.HUD_BACKGROUND)
        painter.setPen(tokens.HUD_FOREGROUND)
        for i, line in enumerate(self._hud_lines):
            baseline = box.top() + HUD_PADDING + metrics.ascent() + i * line_height
            painter.drawText(box.left() + HUD_PADDING, baseline, line)
