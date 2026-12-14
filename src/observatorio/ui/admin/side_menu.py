"""Side menu of the admin panel: every section one tap away, and who is logged in."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QButtonGroup, QVBoxLayout, QWidget

from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import sections
from observatorio.ui.console.common import icon_pixmap, make_label
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.touch_button import TouchButton


class SideMenu(QWidget):
    section_requested = Signal(str)
    logout_requested = Signal()

    def __init__(self, ctx: AdminContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.setObjectName("adminMenu")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(tokens.ADMIN_MENU_WIDTH_PX)
        layout = QVBoxLayout(self)
        margin = tokens.SPACING_PX * 3 // 4
        layout.setContentsMargins(margin, margin, margin, margin)
        layout.setSpacing(tokens.SPACING_PX // 4)

        self._keys: dict[TouchButton, str] = {}  # text of each button, for the language
        self.buttons: dict[str, TouchButton] = {}
        group = QButtonGroup(self)
        for section in sections(ctx):
            button = self._button(section.label, section.icon, f"menu:{section.page}")
            button.setCheckable(True)
            button.clicked.connect(
                lambda _=False, page=section.page: self.section_requested.emit(page)
            )
            group.addButton(button)
            layout.addWidget(button)
            self.buttons[section.page] = button
        layout.addStretch(1)
        self._user = make_label("", "muted")
        self._user.setObjectName("menuUser")
        self._user.setIndent(tokens.PADDING_PX // 2)  # in line with the buttons
        layout.addWidget(self._user)
        logout = self._button("admin.logout", "log-out", "menu:logout")
        logout.clicked.connect(lambda _=False: self.logout_requested.emit())
        layout.addWidget(logout)
        self.retranslate()

    def _button(self, key: str, icon: str, name: str) -> TouchButton:
        button = TouchButton(variant="menu")
        button.setObjectName(name)
        ratio = self.devicePixelRatioF()
        size = tokens.ADMIN_ICON_PX
        drawing = QIcon(icon_pixmap(icon, size, tokens.TEXT_MUTED, ratio))
        drawing.addPixmap(
            icon_pixmap(icon, size, tokens.ON_PRIMARY, ratio), QIcon.Mode.Normal, QIcon.State.On
        )
        button.setIcon(drawing)
        button.setIconSize(QSize(size, size))
        self._keys[button] = key
        return button

    def show_section(self, page: str) -> None:
        if page in self.buttons:
            self.buttons[page].setChecked(True)
        self._update_user()

    def retranslate(self) -> None:
        for button, key in self._keys.items():
            button.setText(f" {self.ctx.t(key)}")  # the space sets the text off the icon
        self._update_user()

    def _update_user(self) -> None:
        self._user.setText(self.ctx.t("admin.menu.user", user=self.ctx.session.user or ""))
