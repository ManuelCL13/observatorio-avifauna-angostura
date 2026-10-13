"""Small building blocks shared by the console views."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QLayout, QScrollArea, QScroller, QWidget

from observatorio.data.schemas import SpeciesCard
from observatorio.services.media_store import MediaStore
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.touch_button import TouchButton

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


def silhouette_pixmap(height: int) -> QPixmap:
    """Generic bird drawing tinted with the palette, for species without a photo."""
    renderer = QSvgRenderer(str(tokens.BIRD_SILHOUETTE))
    pixmap = QPixmap(height, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QColor(tokens.SILHOUETTE))
    painter.end()
    return pixmap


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


def bird_picture(media: MediaStore, relative: str | None, height: int, alt_text: str) -> QLabel:
    """Species photo scaled to ``height``, or the bird silhouette when there is none."""
    label = QLabel()
    label.setProperty("role", "photo")
    label.setFixedHeight(height)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    path = media.resolve(relative)
    if path is None:
        label.setPixmap(silhouette_pixmap(round(height * 0.8)))
        label.setAccessibleName(alt_text)
    else:
        label.setPixmap(
            QPixmap(str(path)).scaledToHeight(height, Qt.TransformationMode.SmoothTransformation)
        )
    return label


def catalog_numbers(cards: list[SpeciesCard]) -> dict[str, int]:
    """Guide entry numbers (N.º 001...) follow the catalog order."""
    return {card.key: number for number, card in enumerate(cards, start=1)}


def format_size(card: SpeciesCard) -> tuple[str, str] | None:
    if card.size_cm_min is None or card.size_cm_max is None:
        return None
    return f"{card.size_cm_min:g}", f"{card.size_cm_max:g}"


def species_button(card: SpeciesCard, media: MediaStore, subtitle: str = "") -> TouchButton:
    """Large tappable card: thumbnail (if any), common name and a second line."""
    second_line = subtitle or card.scientific_name
    button = TouchButton(f"{card.common_name}\n{second_line}", variant="card")
    button.setObjectName(f"species:{card.key}")
    photo = media.resolve(card.photo_path)
    if photo is not None:
        pixmap = QPixmap(str(photo)).scaled(
            THUMBNAIL_PX,
            THUMBNAIL_PX,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        button.setIcon(QIcon(pixmap))
        button.setIconSize(QSize(THUMBNAIL_PX, THUMBNAIL_PX))
    button.setMinimumHeight(tokens.CARD_HEIGHT_PX)
    return button
