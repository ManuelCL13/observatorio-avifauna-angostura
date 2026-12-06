"""Letterboxed video surface with detection boxes. Pulls the latest frame on a timer and
repaints only on change."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QMouseEvent, QPainter, QPaintEvent, QPen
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
    label: str  # "" = no label (rest of a flock)
    class_name: str = ""  # model class, to open the species card when tapped
    lead: bool = True  # False: rest of a flock, drawn with a thin line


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
    box_tapped = Signal(str)  # class name of the detection under the finger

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
        self._banner = ""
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

    @property
    def hud_lines(self) -> list[str]:
        return list(self._hud_lines)

    def set_hud_lines(self, lines: list[str]) -> None:
        self._hud_lines = lines
        self.update()

    @property
    def banner(self) -> str:
        return self._banner

    def set_banner(self, text: str) -> None:
        """Notice centred at the top of the video ("" hides it)."""
        if text != self._banner:
            self._banner = text
            self.update()

    def box_at(self, point: QPointF) -> OverlayBox | None:
        """Visible box under ``point`` (widget coordinates). Each box's hit area is grown
        to the 44 px touch minimum, since distant birds get tiny boxes; with overlaps,
        the smallest box wins (the bird actually pointed at)."""
        if self._frame is None:
            return None
        image_size = self._frame.qimage.size()
        target = fit_rect(image_size, self.rect())
        hits: list[tuple[float, OverlayBox]] = []
        for box in self.visible_boxes():
            rect = map_box(box, image_size, target)
            grow_x = max(0.0, (tokens.TOUCH_MIN_PX - rect.width()) / 2)
            grow_y = max(0.0, (tokens.TOUCH_MIN_PX - rect.height()) / 2)
            if rect.adjusted(-grow_x, -grow_y, grow_x, grow_y).contains(point):
                hits.append((rect.width() * rect.height(), box))
        return min(hits, key=lambda hit: hit[0])[1] if hits else None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt override)
        box = self.box_at(event.position())
        if box is not None and box.class_name:
            self.box_tapped.emit(box.class_name)
        super().mousePressEvent(event)

    def poll(self) -> None:
        frame = self._frame_provider()
        if frame is not None and frame is not self._frame:
            self._frame = frame
            self._fps.tick()
            self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.fillRect(self.rect(), tokens.VIDEO_BACKGROUND)
        target = self.rect()
        if self._frame is not None:
            image = self._frame.qimage
            target = fit_rect(image.size(), self.rect())
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(target, image)
            boxes = self.visible_boxes()
            if boxes:
                self._paint_boxes(painter, boxes, image.size(), target)
        if self._banner:
            self._paint_banner(painter, target)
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
            width = tokens.BOX_LINE_PX if box.lead else tokens.BOX_FLOCK_LINE_PX
            painter.setPen(QPen(tokens.BOX_COLOR, width))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)
            if not box.label:
                continue

            label_w = metrics.horizontalAdvance(box.label) + 2 * LABEL_PADDING
            label_h = metrics.height() + LABEL_PADDING
            # Above the box, or inside its top edge when there is no room above.
            label_top = rect.top() - label_h if rect.top() - label_h >= target.top() else rect.top()
            label = QRectF(rect.left(), label_top, label_w, label_h)
            painter.fillRect(label, tokens.BOX_COLOR)
            painter.setPen(tokens.BOX_LABEL_TEXT)
            painter.drawText(label, Qt.AlignmentFlag.AlignCenter, box.label)

    def _paint_banner(self, painter: QPainter, target: QRect) -> None:
        font = QFont()
        font.setFamilies(tokens.FONT_FAMILIES)
        font.setPixelSize(
            max(tokens.BANNER_MIN_PX, round(target.height() * tokens.BANNER_HEIGHT_RATIO))
        )
        font.setBold(True)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        padding = font.pixelSize() // 2
        text = metrics.elidedText(
            self._banner, Qt.TextElideMode.ElideRight, target.width() - 4 * padding
        )
        width = metrics.horizontalAdvance(text) + 4 * padding
        height = metrics.height() + 2 * padding
        # At the top: the bottom corners usually hold the video's author credit.
        box = QRect(target.center().x() - width // 2, target.top() + padding, width, height)
        painter.fillRect(box, tokens.BANNER_BACKGROUND)
        painter.setPen(tokens.BANNER_TEXT)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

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
