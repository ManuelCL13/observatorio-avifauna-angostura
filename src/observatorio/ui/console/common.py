"""Small building blocks shared by the console views."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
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
