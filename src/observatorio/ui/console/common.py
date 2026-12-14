"""Small building blocks shared by the console views."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QResizeEvent
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QLayout, QScrollArea, QScroller, QSizePolicy, QWidget

from observatorio.data.schemas import SpeciesCard
from observatorio.services.media_store import MediaStore
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.content_button import ContentButton

THUMBNAIL_PX = 72


def make_label(text: str = "", role: str = "body", wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", role)
    label.setWordWrap(wrap)
    label.setTextFormat(Qt.TextFormat.PlainText)  # content comes from an editable DB
    return label


def make_scroll(content: QWidget) -> QScrollArea:
    """Vertical scroll area that scrolls by dragging a finger (kinetic, touch kiosk)."""
    scroll = QScrollArea()
    scroll.setWidget(content)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    QScroller.grabGesture(scroll.viewport(), QScroller.ScrollerGestureType.LeftMouseButtonGesture)
    return scroll


def clear_layout(layout: QLayout) -> None:
    """Remove everything, nested layouts included. Widgets are hidden right away:
    ``deleteLater`` only frees them on the next event-loop pass, and until then they
    would still be painted under the new content."""
    while (item := layout.takeAt(0)) is not None:
        if (widget := item.widget()) is not None:
            widget.hide()
            widget.deleteLater()
        elif (child := item.layout()) is not None:
            clear_layout(child)
            child.deleteLater()


def tinted_svg(path: Path, size: int, color: str, device_pixel_ratio: float = 1.0) -> QPixmap:
    """A square SVG drawing in a single colour of the palette."""
    side = round(size * device_pixel_ratio)
    pixmap = QPixmap(side, side)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(str(path)).render(painter)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QColor(color))
    painter.end()
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    return pixmap


def silhouette_pixmap(height: int) -> QPixmap:
    """Generic bird drawing tinted with the palette, for species without a photo."""
    return tinted_svg(tokens.BIRD_SILHOUETTE, height, tokens.SILHOUETTE)


def icon_pixmap(name: str, size: int, color: str, device_pixel_ratio: float = 1.0) -> QPixmap:
    """One of the line icons in ``assets/ui/icons`` ("bird", "monitor"...)."""
    return tinted_svg(tokens.ICONS_DIR / f"{name}.svg", size, color, device_pixel_ratio)


def quibar_label(height: int, device_pixel_ratio: float) -> QLabel:
    """The park mascot Quíbar, crisp on high-DPI screens (empty if the asset is missing)."""
    label = QLabel()
    label.setObjectName("quibar")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setAccessibleName("Quíbar")
    pixmap = QPixmap(str(tokens.QUIBAR_IMAGE))
    if not pixmap.isNull():
        scaled = pixmap.scaledToHeight(
            round(height * device_pixel_ratio), Qt.TransformationMode.SmoothTransformation
        )
        scaled.setDevicePixelRatio(device_pixel_ratio)
        label.setPixmap(scaled)
    return label


def answer_mark(correct: bool, size: int) -> QPixmap:
    """White ✔ / ✘ drawn as vector strokes: font glyphs are unreliable (Windows swaps
    the check mark for a coloured emoji). Gives quiz answers a cue beyond colour."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(tokens.ON_PRIMARY), size / 6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    s = float(size)
    if correct:
        painter.drawPolyline(
            [QPointF(s * 0.18, s * 0.52), QPointF(s * 0.42, s * 0.76), QPointF(s * 0.84, s * 0.26)]
        )
    else:
        painter.drawLine(QPointF(s * 0.24, s * 0.24), QPointF(s * 0.76, s * 0.76))
        painter.drawLine(QPointF(s * 0.76, s * 0.24), QPointF(s * 0.24, s * 0.76))
    painter.end()
    return pixmap


def lock_icon(size: int, color: str, device_pixel_ratio: float = 1.0) -> QPixmap:
    """Padlock drawn as vector shapes (admin access, discreet in the header)."""
    pixmap = QPixmap(round(size * device_pixel_ratio), round(size * device_pixel_ratio))
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = float(size)
    pen = QPen(QColor(color), s * 0.11)
    painter.setPen(pen)
    painter.drawArc(QRectF(s * 0.28, s * 0.08, s * 0.44, s * 0.5), 0, 180 * 16)  # shackle
    painter.drawLine(QPointF(s * 0.28, s * 0.33), QPointF(s * 0.28, s * 0.46))
    painter.drawLine(QPointF(s * 0.72, s * 0.33), QPointF(s * 0.72, s * 0.46))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(QRectF(s * 0.16, s * 0.44, s * 0.68, s * 0.5), s * 0.08, s * 0.08)
    painter.end()
    return pixmap


def speaker_icon(size: int, color: str, device_pixel_ratio: float = 1.0) -> QPixmap:
    """Loudspeaker with sound waves drawn as vector shapes (read aloud toggle)."""
    pixmap = QPixmap(round(size * device_pixel_ratio), round(size * device_pixel_ratio))
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = float(size)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawPolygon(
        [
            QPointF(s * 0.08, s * 0.36),
            QPointF(s * 0.26, s * 0.36),
            QPointF(s * 0.50, s * 0.14),
            QPointF(s * 0.50, s * 0.86),
            QPointF(s * 0.26, s * 0.64),
            QPointF(s * 0.08, s * 0.64),
        ]
    )
    pen = QPen(QColor(color), s * 0.08)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for radius in (0.16, 0.32):  # waves
        box = QRectF(s * (0.52 - radius), s * (0.5 - radius), s * 2 * radius, s * 2 * radius)
        painter.drawArc(box, -50 * 16, 100 * 16)
    painter.end()
    return pixmap


class BirdPhoto(QLabel):
    """Species photo as wide as its column, in a ``tokens.PHOTO_ASPECT`` frame (cropped
    to the centre) of at most ``max_height``; the bird silhouette when there is none.
    ``fill``: always ``max_height`` tall and the whole column wide, whatever the aspect."""

    def __init__(
        self,
        media: MediaStore,
        relative: str | None,
        alt_text: str,
        max_height: int,
        fill: bool = False,
    ) -> None:
        super().__init__()
        self.setProperty("role", "photo")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAccessibleName(alt_text)
        path = media.resolve(relative)
        source = QPixmap(str(path)) if path is not None else None
        self.has_photo = source is not None and not source.isNull()
        self._source = source if self.has_photo else None
        self._max_height = max_height
        self._fill = fill
        self._rendered_for = QSize()
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt override)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt override)
        if self._fill:
            return self._max_height
        return min(round(width / tokens.PHOTO_ASPECT), self._max_height)

    # The column decides the width; the pixmap must never widen the console.
    def sizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        return QSize(round(self._max_height * tokens.PHOTO_ASPECT), self._max_height)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        return QSize(tokens.TOUCH_MIN_PX, tokens.TOUCH_MIN_PX)

    def frame_size(self) -> QSize:
        """The photo itself: full width, or centred when the height limit is reached."""
        height = min(self.height(), self._max_height)
        if self._fill:
            return QSize(self.width(), height)
        return QSize(min(self.width(), round(height * tokens.PHOTO_ASPECT)), height)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        frame = self.frame_size()
        if frame == self._rendered_for or frame.isEmpty():
            return
        self._rendered_for = frame
        if self._source is None:
            self.setPixmap(silhouette_pixmap(round(frame.height() * 0.8)))
            return
        ratio = self.devicePixelRatioF()
        target = frame * ratio
        scaled = self._source.scaled(
            target,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        left = (scaled.width() - target.width()) // 2
        top = (scaled.height() - target.height()) // 2
        cropped = scaled.copy(QRect(left, top, target.width(), target.height()))
        cropped.setDevicePixelRatio(ratio)
        self.setPixmap(cropped)


def catalog_numbers(cards: list[SpeciesCard]) -> dict[str, int]:
    """Guide entry numbers (N.º 001...) follow the catalog order."""
    return {card.key: number for number, card in enumerate(cards, start=1)}


def format_size(card: SpeciesCard) -> tuple[str, str] | None:
    if card.size_cm_min is None or card.size_cm_max is None:
        return None
    return f"{card.size_cm_min:g}", f"{card.size_cm_max:g}"


def species_button(card: SpeciesCard, media: MediaStore, subtitle: str = "") -> ContentButton:
    """Large tappable card: thumbnail (if any), common name and an optional second line
    (e.g. when it was seen). No scientific name: it made the live cards long (user decision);
    the species card and the guide still show it. The text wraps: a long name ("Pato rana de
    pico delgado") must never be cut in the narrow side panel."""
    button = ContentButton("card")
    button.setObjectName(f"species:{card.key}")
    button.setAccessibleName(card.common_name)
    button.setMinimumHeight(tokens.CARD_HEIGHT_PX)
    # Only as tall as its text needs: with few birds on a tall Home, a growing card would
    # take the free space (one bird = one giant card).
    policy = button.sizePolicy()
    policy.setVerticalPolicy(QSizePolicy.Policy.Fixed)
    button.setSizePolicy(policy)
    thumbnail = None
    photo = media.resolve(card.photo_path)
    if photo is not None:
        source = QPixmap(str(photo))
        if not source.isNull():
            scaled = source.scaled(
                THUMBNAIL_PX,
                THUMBNAIL_PX,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            left = (scaled.width() - THUMBNAIL_PX) // 2
            top = (scaled.height() - THUMBNAIL_PX) // 2
            thumbnail = scaled.copy(QRect(left, top, THUMBNAIL_PX, THUMBNAIL_PX))
    lines = [card.common_name, subtitle] if subtitle else [card.common_name]
    button.add_thumbnail_row(thumbnail, lines, "choice")
    return button
