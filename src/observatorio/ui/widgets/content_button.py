"""Touch target whose content is a layout of labels (and images).

QPushButton text never wraps, so a long quiz answer would force the whole console to
grow wider. ContentButton hosts word-wrapping labels instead and reports a height for
the width it is given, so it adapts to narrow screens while staying >= 44 px tall.
Child widgets ignore the mouse, so the whole card is one tap target.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from observatorio.ui.theme import tokens


class ContentButton(QPushButton):
    def __init__(self, variant: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("variant", variant)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumHeight(tokens.TOUCH_MIN_PX)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.body = QVBoxLayout(self)
        padding = tokens.PADDING_PX // 2 + tokens.OUTLINE_PX
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(tokens.SPACING_PX // 4)

    def add_label(self, text: str, role: str, align: Qt.AlignmentFlag | None = None) -> QLabel:
        label = QLabel(text)
        label.setProperty("role", role)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        if align is not None:
            label.setAlignment(align)
        self.add_widget(label)
        return label

    def add_widget(self, widget: QWidget) -> None:
        widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.body.addWidget(widget)

    def add_icon_label(self, icon: QPixmap, text: str, role: str, icon_name: str) -> QLabel:
        """A row with a small icon before a wrapping label."""
        row = QHBoxLayout()
        row.setSpacing(tokens.SPACING_PX // 2)
        icon_label = QLabel()
        icon_label.setObjectName(icon_name)
        icon_label.setPixmap(icon)
        icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignTop)
        label = QLabel(text)
        label.setProperty("role", role)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(label, 1)
        self.body.addLayout(row)
        return label

    def add_thumbnail_row(self, thumbnail: QPixmap | None, lines: list[str], role: str) -> None:
        """A picture (optional) beside lines of wrapping text, vertically centred."""
        row = QHBoxLayout()
        row.setSpacing(tokens.SPACING_PX // 2)
        if thumbnail is not None:
            picture = QLabel()
            picture.setPixmap(thumbnail)
            picture.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(picture, 0, Qt.AlignmentFlag.AlignVCenter)
        column = QVBoxLayout()
        column.setSpacing(0)
        column.addStretch(1)  # the lines stay together, centred, in a tall card
        for line in lines:
            label = QLabel(line)
            label.setProperty("role", role)
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            column.addWidget(label)
        column.addStretch(1)
        row.addLayout(column, 1)
        self.body.addLayout(row)

    def set_state(self, state: str) -> None:
        """Visual state for the stylesheet (e.g. quiz "correct"/"wrong"); re-polishes the
        button and its labels so the new colours apply immediately."""
        self.setProperty("state", state)
        for widget in (self, *self.findChildren(QLabel)):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    # The layout, not the (empty) button text, defines the size.
    def sizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        hint = self.body.sizeHint()
        return QSize(hint.width(), max(hint.height(), tokens.TOUCH_MIN_PX))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        return QSize(tokens.TOUCH_MIN_PX, tokens.TOUCH_MIN_PX)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt override)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt override)
        return max(self.body.totalHeightForWidth(width), tokens.TOUCH_MIN_PX)
