"""Building blocks of the admin pages: scrolling page base, form fields and buttons."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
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
BACKUP, SETTINGS = "backup", "settings"
EXIT = "exit"  # leave the admin panel (back to the visitor console)


@dataclass(frozen=True)
class Section:
    """An entry of the side menu."""

    page: str
    label: str  # i18n key
    icon: str  # file in assets/ui/icons


def sections(ctx: AdminContext) -> list[Section]:
    found = [
        Section(HOME, "admin.menu.home", "layout-dashboard"),
        Section(SPECIES_LIST, "admin.home.species", "bird"),
        Section(QUIZ_LIST, "admin.home.quiz", "messages-square"),
        Section(CONTINGENCY, "admin.home.contingency", "monitor"),
    ]
    if ctx.backup is not None:
        found.append(Section(BACKUP, "admin.home.backup", "hard-drive"))
    found.append(Section(ACCOUNTS, "admin.home.accounts", "users"))
    found.append(Section(SETTINGS, "admin.home.settings", "settings"))
    return found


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

    def __init__(
        self,
        on_submit: Callable[[], None] | None = None,
        reveal: Callable[[str], None] | None = None,
    ) -> None:
        self.fields: dict[str, TextField] = {}
        self._on_submit = on_submit
        self._reveal = reveal  # shows a field that is behind another tab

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
        field.setCursorPosition(0)  # a long value shows its beginning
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
                field.setCursorPosition(0)
            elif isinstance(field, QPlainTextEdit):
                field.setPlainText(value)

    def clear(self) -> None:
        self.fields.clear()

    def _next(self, name: str) -> None:
        """Enter in a single-line field: go to the next field, or submit after the last."""
        names = list(self.fields)
        index = names.index(name)
        if index + 1 < len(names):
            following = names[index + 1]
            if self._reveal is not None:
                self._reveal(following)
            self.fields[following].setFocus()
        elif self._on_submit is not None:
            self._on_submit()


class AdminPage(QWidget):
    """A scrolling admin page rebuilt by ``refresh()``. Pages move with
    ``navigate(page, argument)``; ``AdminArea`` does the switching and says how much room
    there is (``set_space``): pages lay out their cards in columns accordingly."""

    navigate = Signal(str, str)
    requires_session = True
    section = ""  # side menu entry that stays highlighted

    def __init__(self, ctx: AdminContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.argument = ""
        self.has_menu = False  # the side menu is beside the page
        self.wide = False  # room for two columns
        self.columns = 1  # of a grid of cards
        self.show_inactive = False  # lists: deactivated entries stay folded away
        self.form = Form(on_submit=self.submit, reveal=self.reveal_field)
        content = QWidget()
        content.setMaximumWidth(tokens.ADMIN_CONTENT_MAX_PX)
        self.body = QVBoxLayout(content)
        self.body.setContentsMargins(tokens.PADDING_PX, tokens.PADDING_PX, tokens.PADDING_PX, 0)
        self.body.setSpacing(tokens.SPACING_PX)
        self._columns: list[QVBoxLayout] = []  # cards and columns, closed by finish()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll_area = make_scroll(content)
        outer.addWidget(self.scroll_area)
        self.error = make_label("", "error")

    def set_space(self, width: int, has_menu: bool) -> bool:
        """Room for the page; True if its cards have to be laid out again."""
        inner = min(width, tokens.ADMIN_CONTENT_MAX_PX) - 2 * tokens.PADDING_PX
        space = (
            has_menu,
            width >= tokens.ADMIN_WIDE_MIN_PX,
            max(1, inner // tokens.ADMIN_CARD_MIN_PX),
        )
        changed = space != (self.has_menu, self.wide, self.columns)
        self.has_menu, self.wide, self.columns = space
        return changed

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

    def reveal_field(self, name: str) -> None:
        """A field is about to get the focus; pages with tabs show its tab."""

    def leave(self) -> None:
        """Called when another page is shown (stop previews, etc.)."""

    # --- Helpers for subclasses ------------------------------------------------------

    def clear(self) -> None:
        clear_layout(self.body)
        self._columns.clear()
        self.form.clear()
        self.error = make_label("", "error")
        self.error.hide()

    def add_header(
        self,
        title: str,
        subtitle: str = "",
        *,
        back: str = "",
        action: tuple[str, Callable[[], None], str] | None = None,
    ) -> None:
        """Back button, title and the main action of the page in one row, with the error
        message (if any) right below. With the side menu, "back" to the home page would
        be redundant. ``action``: (text key, callback, object name)."""
        row = QHBoxLayout()
        row.setSpacing(tokens.SPACING_PX)
        if back and not (back == HOME and self.has_menu):
            self.add_button(
                "species.back", "secondary", lambda: self.navigate.emit(back, ""), "back", to=row
            )
        column = QVBoxLayout()
        column.setSpacing(0)
        column.addWidget(make_label(title, "title"))
        if subtitle:
            column.addWidget(make_label(subtitle, "muted"))
        row.addLayout(column, 1)
        if action is not None:
            key, on_click, name = action
            self.add_button(key, "primary", on_click, name, to=row)
        self.body.addLayout(row)
        self.body.addWidget(self.error)

    def add_card(
        self, title: str = "", to: QBoxLayout | None = None, width: int = 0
    ) -> QVBoxLayout:
        """A white card, as wide as its column unless ``width`` is given; returns its
        layout."""
        frame = QFrame()
        if width:
            frame.setFixedWidth(width)
        frame.setProperty("role", "adminCard")
        card = QVBoxLayout(frame)
        card.setContentsMargins(*(tokens.PADDING_PX,) * 4)
        card.setSpacing(tokens.SPACING_PX // 2)
        if title:
            card.addWidget(make_label(title, "heading"))
        (self.body if to is None else to).addWidget(frame)
        self._columns.append(card)
        return card

    def add_columns(
        self, stretches: tuple[int, ...] = (1, 1), to: QBoxLayout | None = None
    ) -> list[QVBoxLayout]:
        """Columns side by side; on a narrow page, one after the other."""
        direction = (
            QBoxLayout.Direction.LeftToRight if self.wide else QBoxLayout.Direction.TopToBottom
        )
        row = QBoxLayout(direction)
        row.setSpacing(tokens.SPACING_PX)
        columns = []
        for stretch in stretches:
            column = QVBoxLayout()
            column.setSpacing(tokens.SPACING_PX if to is None else tokens.SPACING_PX // 2)
            row.addLayout(column, stretch if self.wide else 0)
            columns.append(column)
        (self.body if to is None else to).addLayout(row)
        self._columns += columns
        return columns

    def add_grid(self, widgets: list[QWidget], columns: int) -> None:
        """Equal columns, even when the last row is not full."""
        grid = QGridLayout()
        grid.setSpacing(tokens.SPACING_PX)
        for index, widget in enumerate(widgets):
            grid.addWidget(widget, *divmod(index, columns))
        for column in range(columns):
            grid.setColumnStretch(column, 1)
        self.body.addLayout(grid)

    def add_text(self, text: str, role: str = "body", to: QBoxLayout | None = None) -> QLabel:
        label = make_label(text, role)
        (self.body if to is None else to).addWidget(label)
        return label

    def add_button(
        self,
        key: str,
        variant: Variant,
        on_click: Callable[[], None],
        name: str = "",
        to: QBoxLayout | None = None,
        full_width: bool = False,
    ) -> TouchButton:
        """As wide as its text, unless ``full_width`` (narrow cards)."""
        button = TouchButton(self.ctx.t(key), variant)
        if name:
            button.setObjectName(name)
        button.clicked.connect(lambda _=False: on_click())
        self._place(button, to, full_width)
        return button

    def _place(self, button: TouchButton, to: QBoxLayout | None, full_width: bool) -> None:
        layout = self.body if to is None else to
        if full_width:
            layout.addWidget(button)
        else:
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def add_entries(
        self,
        summaries: list[ContentSummary],
        make_entry: Callable[[ContentSummary], QWidget],
        columns: int,
    ) -> None:
        """Active entries first; deactivated ones (kept so they can be reactivated) behind
        a "show deactivated (n)" toggle, so they never mix with what visitors see."""
        inactive = [s for s in summaries if not s.active]
        self.add_grid([make_entry(s) for s in summaries if s.active], columns)
        if not inactive:
            return
        key = "admin.inactive.hide" if self.show_inactive else "admin.inactive.show"
        toggle = TouchButton(self.ctx.t(key, n=len(inactive)), "secondary")
        toggle.setObjectName("toggleInactive")
        toggle.clicked.connect(lambda _=False: self._toggle_inactive())
        self._place(toggle, None, full_width=False)
        if self.show_inactive:
            self.add_grid([make_entry(s) for s in inactive], columns)

    def _toggle_inactive(self) -> None:
        self.show_inactive = not self.show_inactive
        self.rebuild()

    def add_confirm_button(
        self,
        key: str,
        confirm_key: str,
        on_confirm: Callable[[], None],
        name: str,
        to: QBoxLayout | None = None,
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
        self._place(button, to, full_width=False)
        return button

    def show_error(self, key: str = "", **params: object) -> None:
        self.error.setText(self.ctx.t(key, **params) if key else "")
        self.error.setVisible(bool(key))
        if key:
            self.scroll_area.ensureWidgetVisible(self.error)

    def finish(self) -> None:
        """Spare room goes below the content, in the page and in every card."""
        for column in self._columns:
            column.addStretch(1)
        self.body.addStretch(1)
