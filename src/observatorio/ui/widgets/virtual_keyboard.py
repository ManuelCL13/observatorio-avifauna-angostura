"""On-screen keyboard for the touch kiosk (admin login and content editing).

Spanish layout with ñ and accented vowels, plus a symbols page. Keys never take the
focus: they type straight into the attached field (``QLineEdit`` or ``QPlainTextEdit``),
so the field keeps its cursor. Every key is at least 44x44 px (WCAG 2.5.5).
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from observatorio.ui.theme import tokens

TextField = QLineEdit | QPlainTextEdit

# Special keys (any other key types its own label).
BACKSPACE, SHIFT, ENTER, SPACE, SYMBOLS, LETTERS, HIDE = (
    "BACKSPACE",
    "SHIFT",
    "ENTER",
    "SPACE",
    "SYMBOLS",
    "LETTERS",
    "HIDE",
)

LETTER_ROWS: list[list[str]] = [
    [*"1234567890", BACKSPACE],
    [*"qwertyuiop"],
    [*"asdfghjklñ"],
    [SHIFT, *"zxcvbnm", ",", ".", "-"],
    [*"áéíóúü", "¿", "?", "¡", "!"],
    [SYMBOLS, SPACE, ENTER, HIDE],
]
SYMBOL_ROWS: list[list[str]] = [
    [*"1234567890", BACKSPACE],
    [*"@#$%&*()+="],
    [*":;\"'/_<>[]"],
    [*"°ºª·~|{}^`"],
    [LETTERS, SPACE, ENTER, HIDE],
]
# Relative width of the wide keys (a letter key is 1).
KEY_STRETCH = {SPACE: 5, BACKSPACE: 2, SHIFT: 2, ENTER: 2, HIDE: 2, SYMBOLS: 2, LETTERS: 2}


class KeyButton(QPushButton):
    def __init__(self, key: str) -> None:
        super().__init__()
        self.key = key
        self.setObjectName(f"key:{key}")
        self.setProperty("variant", "key")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the field keeps the focus
        self.setAutoRepeat(key == BACKSPACE)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumSize(tokens.TOUCH_MIN_PX, tokens.KEY_HEIGHT_PX)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        return QSize(tokens.TOUCH_MIN_PX, tokens.KEY_HEIGHT_PX)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        return self.sizeHint()


class VirtualKeyboard(QWidget):
    hidden_by_user = Signal()

    def __init__(self, t: Callable[[str], str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("virtualKeyboard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._t = t
        self.target: TextField | None = None
        self.shift = False
        self.keys: dict[str, list[KeyButton]] = {}

        self._pages = QStackedWidget()
        self._pages.addWidget(self._build_page(LETTER_ROWS))
        self._pages.addWidget(self._build_page(SYMBOL_ROWS))
        outer = QHBoxLayout(self)
        gap = tokens.SPACING_PX // 2
        outer.setContentsMargins(gap, gap, gap, gap)
        outer.addStretch()
        self._pages.setMaximumWidth(tokens.KEYBOARD_MAX_WIDTH_PX)
        outer.addWidget(self._pages, 100)
        outer.addStretch()
        self.retranslate(t)

    def _build_page(self, rows: list[list[str]]) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(tokens.SPACING_PX // 4)
        for row in rows:
            line = QHBoxLayout()
            line.setSpacing(tokens.SPACING_PX // 4)
            for key in row:
                button = KeyButton(key)
                if key == SHIFT:
                    button.setCheckable(True)
                button.clicked.connect(lambda _=False, k=key: self.press(k))
                line.addWidget(button, KEY_STRETCH.get(key, 1))
                self.keys.setdefault(key, []).append(button)
            layout.addLayout(line)
        return page

    def retranslate(self, t: Callable[[str], str]) -> None:
        self._t = t
        labels = {
            BACKSPACE: "⌫",
            SHIFT: "⇧",
            ENTER: "↵",
            SPACE: t("keyboard.space"),
            SYMBOLS: "#+=",
            LETTERS: "abc",
            HIDE: t("keyboard.hide"),
        }
        for key, buttons in self.keys.items():
            for button in buttons:
                button.setText(labels.get(key, key))
                if key in labels and key not in (SYMBOLS, LETTERS):
                    button.setAccessibleName(t(f"keyboard.{key.lower()}"))
        self._update_letters()

    def attach(self, field: TextField | None) -> None:
        self.target = field

    def press(self, key: str) -> None:
        if key == SHIFT:
            self.shift = not self.shift
            self._update_letters()
        elif key == SYMBOLS:
            self._pages.setCurrentIndex(1)
        elif key == LETTERS:
            self._pages.setCurrentIndex(0)
        elif key == HIDE:
            if self.target is not None:
                self.target.clearFocus()  # tapping the field again brings the keyboard back
            self.hide()
            self.hidden_by_user.emit()
        elif key == BACKSPACE:
            self._backspace()
        elif key == ENTER:
            self._enter()
        else:
            text = " " if key == SPACE else key
            if self.shift and len(text) == 1:
                text = text.upper()
                self.shift = False  # one-shot, like phone keyboards
                self._update_letters()
            self._insert(text)

    def _update_letters(self) -> None:
        for key, buttons in self.keys.items():
            if len(key) == 1 and key.isalpha():
                for button in buttons:
                    button.setText(key.upper() if self.shift else key)
        for button in self.keys.get(SHIFT, []):
            button.setChecked(self.shift)

    def _insert(self, text: str) -> None:
        field = self.target
        if isinstance(field, QLineEdit):
            field.insert(text)
        elif isinstance(field, QPlainTextEdit):
            field.insertPlainText(text)

    def _backspace(self) -> None:
        field = self.target
        if isinstance(field, QLineEdit):
            field.backspace()
        elif isinstance(field, QPlainTextEdit):
            cursor = field.textCursor()
            cursor.deletePreviousChar()
            field.setTextCursor(cursor)

    def _enter(self) -> None:
        field = self.target
        if isinstance(field, QLineEdit):
            field.returnPressed.emit()  # forms move to the next field or submit
        elif isinstance(field, QPlainTextEdit):
            field.insertPlainText("\n")
