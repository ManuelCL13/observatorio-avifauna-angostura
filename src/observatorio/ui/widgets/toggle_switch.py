"""On/off switch drawn like the ones of a phone: the knob's side (not only the colour)
tells the state. Pages put the state in words beside it."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QPushButton, QWidget

from observatorio.ui.theme import tokens

KNOB_MARGIN_PX = 5


class ToggleSwitch(QPushButton):
    def __init__(self, checked: bool, accessible_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setAccessibleName(accessible_name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(tokens.SWITCH_WIDTH_PX, tokens.SWITCH_HEIGHT_PX)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.SUCCESS if self.isChecked() else tokens.OUTLINE))
        radius = self.height() / 2
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
        painter.setBrush(QColor(tokens.ON_PRIMARY))
        x = self.width() - radius if self.isChecked() else radius
        knob = radius - KNOB_MARGIN_PX
        painter.drawEllipse(QPointF(x, radius), knob, knob)
        painter.end()
