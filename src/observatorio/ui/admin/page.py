"""Building blocks of the admin pages: scrolling page base, form fields and buttons."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from observatorio.data.schemas import ContentSummary, slugify
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.console.common import clear_layout, make_label, make_scroll
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.touch_button import TouchButton, Variant
from observatorio.ui.widgets.virtual_keyboard import TextField

# Page names for ``AdminPage.navigate``.
SETUP, LOGIN, HOME = "setup", "login", "home"
SPECIES_LIST, SPECIES_EDIT = "species", "species_edit"
QUIZ_LIST, QUIZ_EDIT = "quiz", "quiz_edit"
CONTINGENCY, ACCOUNTS = "contingency", "accounts"
BACKUP = "backup"
EXIT = "exit"  # leave the admin panel (back to the visitor console)


def new_key(name: str, fallback: str, exists: Callable[[str], bool]) -> str:
    """A unique slug for new content: "Garza grande" -> "garza_grande" (or "_2", ...)."""
    base = slugify(name) or fallback
    key, n = base, 1
    while exists(key):
        n += 1
        key = f"{base}_{n}"
    return key


class Form:
    """Named text fields with their labels. Values can be snapshotted and restored, so a
    page can rebuild itself (language switch, one more quiz option) without losing what
    the admin already typed."""

    def __init__(self, on_submit: Callable[[], None] | None = None) -> None:
        self.fields: dict[str, TextField] = {}
        self._on_submit = on_submit

    def line(
        self,
        body: QVBoxLayout,
        name: str,
        label: str,
        value: str = "",
        *,
        password: bool = False,
        hint: str = "",
        max_length: int = 128,
    ) -> QLineEdit:
        field = QLineEdit(value)
        field.setMaxLength(max_length)
        if password:
            field.setEchoMode(QLineEdit.EchoMode.Password)
        field.returnPressed.connect(lambda: self._next(name))
        self._add(body, name, label, hint, field)
        return field

    def area(self, body: QVBoxLayout, name: str, label: str, value: str = "") -> QPlainTextEdit:
        field = QPlainTextEdit(value)
        field.setTabChangesFocus(True)
        field.setFixedHeight(tokens.TEXT_AREA_HEIGHT_PX)
        self._add(body, name, label, "", field)
        return field

    def _add(self, body: QVBoxLayout, name: str, label: str, hint: str, field: TextField) -> None:
        field.setObjectName(f"field:{name}")
        field.setAccessibleName(label)
        caption = make_label(label, "fieldLabel")
        caption.setBuddy(field)
        body.addWidget(caption)
        if hint:
            body.addWidget(make_label(hint, "muted"))
        body.addWidget(field)
        self.fields[name] = field

    def __getitem__(self, name: str) -> str:
        field = self.fields[name]
        text = field.text() if isinstance(field, QLineEdit) else field.toPlainText()
        if isinstance(field, QLineEdit) and field.echoMode() == QLineEdit.EchoMode.Password:
            return text  # passwords are taken exactly as typed
        return text.strip()

    def snapshot(self) -> dict[str, str]:
        return {
            name: field.text() if isinstance(field, QLineEdit) else field.toPlainText()
            for name, field in self.fields.items()
        }

    def restore(self, values: dict[str, str]) -> None:
        for name, value in values.items():
            field = self.fields.get(name)
            if isinstance(field, QLineEdit):
                field.setText(value)
            elif isinstance(field, QPlainTextEdit):
                field.setPlainText(value)

    def clear(self) -> None:
        self.fields.clear()

    def _next(self, name: str) -> None:
        """Enter in a single-line field: go to the next field, or submit after the last."""
        names = list(self.fields)
        index = names.index(name)
        if index + 1 < len(names):
            self.fields[names[index + 1]].setFocus()
        elif self._on_submit is not None:
            self._on_submit()


class AdminPage(QWidget):
    """A scrolling admin page rebuilt by ``refresh()``. Pages move with
    ``navigate(page, argument)``; ``AdminArea`` does the switching."""

    navigate = Signal(str, str)
    requires_session = True

    def __init__(self, ctx: AdminContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.argument = ""
        self.show_inactive = False  # lists: deactivated entries stay folded away
        self.form = Form(on_submit=self.submit)
        content = QWidget()
        self.body = QVBoxLayout(content)
        self.body.setContentsMargins(tokens.PADDING_PX, tokens.PADDING_PX, tokens.PADDING_PX, 0)
        self.body.setSpacing(tokens.SPACING_PX // 2)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll_area = make_scroll(content)
        outer.addWidget(self.scroll_area)
        self.error = make_label("", "error")

    def open(self, argument: str = "") -> None:
        self.argument = argument
        self.show_inactive = False
        self.refresh()
        self.scroll_area.verticalScrollBar().setValue(0)

    def refresh(self) -> None:
        raise NotImplementedError

    def retranslate(self) -> None:
        """Language switch: rebuild in the new language, keeping what was typed."""
        self.rebuild()

    def rebuild(self) -> None:
        values = self.form.snapshot()
        self.refresh()
        self.form.restore(values)

    def submit(self) -> None:
        """Enter in the last field of the form; pages with a main action override it."""

    def leave(self) -> None:
        """Called when another page is shown (stop previews, etc.)."""

    # --- Helpers for subclasses ------------------------------------------------------

    def clear(self) -> None:
        clear_layout(self.body)
        self.form.clear()
        self.error = make_label("", "error")
        self.error.hide()

    def add_back(self, target: str) -> None:
        back = self.add_button("species.back", "secondary", lambda: self.navigate.emit(target, ""))
        back.setObjectName("back")

    def add_title(self, key: str, **params: object) -> QLabel:
        label = make_label(self.ctx.t(key, **params), "title")
        self.body.addWidget(label)
        return label

    def add_text(self, text: str, role: str = "body") -> QLabel:
        label = make_label(text, role)
        self.body.addWidget(label)
        return label

    def add_button(
        self, key: str, variant: Variant, on_click: Callable[[], None], name: str = ""
    ) -> TouchButton:
        button = TouchButton(self.ctx.t(key), variant)
        if name:
            button.setObjectName(name)
        button.clicked.connect(lambda _=False: on_click())
        self.body.addWidget(button)
        return button

    def add_entries(
        self, summaries: list[ContentSummary], add_entry: Callable[[ContentSummary], None]
    ) -> None:
        """Active entries first; deactivated ones (kept so they can be reactivated) behind
        a "show deactivated (n)" toggle, so they never mix with what visitors see."""
        inactive = [s for s in summaries if not s.active]
        for summary in summaries:
            if summary.active:
                add_entry(summary)
        if not inactive:
            return
        self.body.addSpacing(self.body.spacing())
        key = "admin.inactive.hide" if self.show_inactive else "admin.inactive.show"
        toggle = TouchButton(self.ctx.t(key, n=len(inactive)), "secondary")
        toggle.setObjectName("toggleInactive")
        toggle.clicked.connect(lambda _=False: self._toggle_inactive())
        self.body.addWidget(toggle)
        if self.show_inactive:
            for summary in inactive:
                add_entry(summary)

    def _toggle_inactive(self) -> None:
        self.show_inactive = not self.show_inactive
        self.rebuild()

    def add_confirm_button(
        self, key: str, confirm_key: str, on_confirm: Callable[[], None], name: str
    ) -> TouchButton:
        """Two-tap button for actions that are hard to undo: the first tap asks
        "Are you sure?", the second one acts."""
        button = TouchButton(self.ctx.t(key), "secondary")
        button.setObjectName(name)

        def clicked() -> None:
            if button.property("armed"):
                on_confirm()
            else:
                button.setProperty("armed", True)
                button.setProperty("variant", "danger")
                button.setText(self.ctx.t(confirm_key))
                button.style().unpolish(button)
                button.style().polish(button)

        button.clicked.connect(lambda _=False: clicked())
        self.body.addWidget(button)
        return button

    def add_error_label(self) -> None:
        self.body.addWidget(self.error)

    def show_error(self, key: str = "", **params: object) -> None:
        self.error.setText(self.ctx.t(key, **params) if key else "")
        self.error.setVisible(bool(key))
        if key:
            self.scroll_area.ensureWidgetVisible(self.error)

    def finish(self) -> None:
        self.body.addStretch()
