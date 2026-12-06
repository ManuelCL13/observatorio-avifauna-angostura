"""The admin panel inside the console: its pages plus the on-screen keyboard, which
appears whenever a text field gets the focus and shrinks the page above it (never
covering the field being edited)."""

from __future__ import annotations

import logging

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QLineEdit,
    QPlainTextEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from observatorio.ui.admin.account_pages import (
    AccountsPage,
    AdminHomePage,
    LoginPage,
    SetupPage,
)
from observatorio.ui.admin.backup_page import BackupPage
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.contingency_page import ContingencyPage
from observatorio.ui.admin.page import (
    ACCOUNTS,
    BACKUP,
    CONTINGENCY,
    EXIT,
    HOME,
    LOGIN,
    QUIZ_EDIT,
    QUIZ_LIST,
    SETUP,
    SPECIES_EDIT,
    SPECIES_LIST,
    AdminPage,
)
from observatorio.ui.admin.quiz_pages import QuizEditPage, QuizListPage
from observatorio.ui.admin.species_pages import SpeciesEditPage, SpeciesListPage
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.virtual_keyboard import VirtualKeyboard

log = logging.getLogger(__name__)

PAGES: dict[str, type[AdminPage]] = {
    SETUP: SetupPage,
    LOGIN: LoginPage,
    HOME: AdminHomePage,
    SPECIES_LIST: SpeciesListPage,
    SPECIES_EDIT: SpeciesEditPage,
    QUIZ_LIST: QuizListPage,
    QUIZ_EDIT: QuizEditPage,
    CONTINGENCY: ContingencyPage,
    ACCOUNTS: AccountsPage,
    BACKUP: BackupPage,
}


class AdminArea(QWidget):
    exit_requested = Signal()

    def __init__(self, ctx: AdminContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.pages: dict[str, AdminPage] = {name: page(ctx) for name, page in PAGES.items()}
        self.current = LOGIN
        self._stack = QStackedWidget()
        for page in self.pages.values():
            self._stack.addWidget(page)
            page.navigate.connect(self.show_page)
        self.keyboard = VirtualKeyboard(ctx.t)
        self.keyboard.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._stack, 1)
        layout.addWidget(self.keyboard)

        ctx.state.language_changed.connect(self._retranslate)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.focusChanged.connect(self._on_focus_changed)

    @property
    def page(self) -> AdminPage:
        return self.pages[self.current]

    def open(self) -> None:
        """Lock icon tapped: the panel if logged in, else login (or first-use setup)."""
        if self.ctx.session.active:
            self.show_page(HOME)
        elif self.ctx.auth.needs_setup():
            self.show_page(SETUP)
        else:
            self.show_page(LOGIN)

    def show_page(self, name: str, argument: str = "") -> None:
        if name == EXIT:
            self.close_panel()
            self.exit_requested.emit()
            return
        if self.pages[name].requires_session and not self.ctx.session.active:
            name, argument = SETUP, ""  # becomes LOGIN below once an admin exists
        if name == SETUP and not self.ctx.auth.needs_setup():
            name = LOGIN
        self.close_panel()
        self.current = name
        self._stack.setCurrentWidget(self.page)
        self.page.open(argument)

    def close_panel(self) -> None:
        """Leave the current page: stop previews and songs, hide the keyboard."""
        self.page.leave()
        self.keyboard.attach(None)
        self.keyboard.hide()

    def _retranslate(self, _language: str = "") -> None:
        self.keyboard.retranslate(self.ctx.t)
        if self.isVisible():
            self.page.retranslate()

    def _on_focus_changed(self, _old: QWidget | None, new: QWidget | None) -> None:
        if isinstance(new, QLineEdit | QPlainTextEdit) and self.isAncestorOf(new):
            self.keyboard.attach(new)
            self.keyboard.show()
            # After the keyboard took its space: scroll so the field stays in sight.
            QTimer.singleShot(0, lambda: self._reveal(new))

    def _reveal(self, field: QWidget) -> None:
        page = self.page
        if field in page.form.fields.values() and field.isVisible():
            page.scroll_area.ensureWidgetVisible(field, 0, tokens.PADDING_PX * 2)
