"""Touch-friendly push button: never smaller than the WCAG minimum target nor than its
own text, styled by the ``variant`` property."""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from observatorio.ui.theme import tokens

Variant = Literal["primary", "secondary", "nav", "card", "menu"]


class TouchButton(QPushButton):
    def __init__(
        self, text: str = "", variant: Variant = "primary", parent: QWidget | None = None
    ) -> None:
        super().__init__(text, parent)
        self.setProperty("variant", variant)
        # Only the height is pinned: an explicit minimum *width* would make layouts ignore
        # minimumSizeHint() and squeeze the button below its text on narrow screens.
        self.setMinimumHeight(tokens.TOUCH_MIN_PX)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # touch kiosk: no focus rectangles
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        """Qt underestimates stylesheet-styled buttons (bold font, padding); measure the
        text with the stylesheet's own tokens instead."""
        hint = super().sizeHint()
        font = QFont(self.font())
        font.setPixelSize(tokens.FONT_BUTTON_PX)
        font.setWeight(QFont.Weight(tokens.WEIGHT_BUTTON))
        metrics = QFontMetrics(font)
        lines = self.text().split("\n")
        text_width = max(metrics.horizontalAdvance(line) for line in lines)
        icon_width = 0 if self.icon().isNull() else self.iconSize().width() + tokens.SPACING_PX
        width = text_width + icon_width + 2 * (tokens.PADDING_PX + tokens.OUTLINE_PX)
        return QSize(max(hint.width(), width, tokens.TOUCH_MIN_PX), hint.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        return self.sizeHint()  # text is never clipped
