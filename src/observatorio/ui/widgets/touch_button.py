"""Touch-friendly push button: enforces the WCAG minimum target size and acts on
press-release like any button, styled by the ``variant`` property."""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from observatorio.ui.theme import tokens

Variant = Literal["primary", "secondary", "nav", "card"]


class TouchButton(QPushButton):
    def __init__(
        self, text: str = "", variant: Variant = "primary", parent: QWidget | None = None
    ) -> None:
        super().__init__(text, parent)
        self.setProperty("variant", variant)
        self.setMinimumSize(tokens.TOUCH_MIN_PX, tokens.TOUCH_MIN_PX)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # touch kiosk: no focus rectangles
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
