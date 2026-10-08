"""Letterboxed video surface with detection boxes. Pulls the latest frame on a timer and
repaints only on change."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QFont, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from observatorio.core.metrics import RateMeter
from observatorio.ui.theme import tokens
from observatorio.video.frame_slot import Frame

POLL_INTERVAL_MS = 15
HUD_MARGIN = 12
HUD_PADDING = 8
LABEL_PADDING = 4


@dataclass(frozen=True, slots=True)
class OverlayBox:
    """A box in source-frame pixel coordinates with its display label."""

    x1: float
    y1: float
    x2: float
    y2: float
    label: str


@dataclass(frozen=True, slots=True)
class Overlay:
    frame_timestamp: float
    boxes: list[OverlayBox] = field(default_factory=list)


def map_box(box: OverlayBox, image_size: QSize, target: QRect) -> QRectF:
    """Frame-pixel box → widget coordinates, given where the frame is drawn."""
    scale_x = target.width() / image_size.width()
    scale_y = target.height() / image_size.height()
    return QRectF(
        target.x() + box.x1 * scale_x,
        target.y() + box.y1 * scale_y,
        (box.x2 - box.x1) * scale_x,
        (box.y2 - box.y1) * scale_y,
    )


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
        self,
        frame_provider: Callable[[], Frame | None],
        box_max_age_s: float = 0.5,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._frame_provider = frame_provider
        self._box_max_age_s = box_max_age_s
        self._frame: Frame | None = None
        self._overlay: Overlay | None = None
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

    def set_overlay(self, overlay: Overlay | None) -> None:
        self._overlay = overlay
        self.update()

    def visible_boxes(self) -> list[OverlayBox]:
        """Boxes fresh enough for the current frame. Inference is slower than video, so
        boxes from a recent frame are reused; stale ones (or ones from before a switch to
        the contingency video, whose frames are much newer) are hidden."""
        if self._overlay is None or self._frame is None:
            return []
        age = self._frame.timestamp - self._overlay.frame_timestamp
        return self._overlay.boxes if abs(age) <= self._box_max_age_s else []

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
            target = fit_rect(image.size(), self.rect())
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(target, image)
            boxes = self.visible_boxes()
            if boxes:
                self._paint_boxes(painter, boxes, image.size(), target)
        if self._hud_lines:
            self._paint_hud(painter)
        painter.end()

    def _paint_boxes(
        self, painter: QPainter, boxes: list[OverlayBox], image_size: QSize, target: QRect
    ) -> None:
        font = QFont()
        font.setPixelSize(
            max(tokens.BOX_LABEL_MIN_PX, round(target.height() * tokens.BOX_LABEL_HEIGHT_RATIO))
        )
        font.setBold(True)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        for box in boxes:
            rect = map_box(box, image_size, target)
            painter.setPen(QPen(tokens.BOX_COLOR, tokens.BOX_LINE_PX))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)

            label_w = metrics.horizontalAdvance(box.label) + 2 * LABEL_PADDING
            label_h = metrics.height() + LABEL_PADDING
            # Above the box, or inside its top edge when there is no room above.
            label_top = rect.top() - label_h if rect.top() - label_h >= target.top() else rect.top()
            label = QRectF(rect.left(), label_top, label_w, label_h)
            painter.fillRect(label, tokens.BOX_COLOR)
            painter.setPen(tokens.BOX_LABEL_TEXT)
            painter.drawText(label, Qt.AlignmentFlag.AlignCenter, box.label)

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
