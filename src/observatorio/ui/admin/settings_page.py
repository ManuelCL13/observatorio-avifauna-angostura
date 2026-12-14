"""Settings of the kiosk: announce birds aloud, swap the screens, close the program."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from observatorio.ui.admin.page import HOME, SETTINGS, AdminPage
from observatorio.ui.console.common import make_label
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.toggle_switch import ToggleSwitch


class SettingsPage(AdminPage):
    section = SETTINGS

    def refresh(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        self.clear()
        self.add_header(t("admin.home.settings"), back=HOME)
        if ctx.announcements is not None:
            on = ctx.announcements.enabled
            row = self._add_row(
                t("admin.settings.announce"),
                t("admin.home.announce.hint", minutes=ctx.announce_cooldown_min),
            )
            state = t("admin.settings.on" if on else "admin.settings.off")
            row.addWidget(make_label(state, "entryName", wrap=False))
            switch = ToggleSwitch(on, t("admin.settings.announce"))
            switch.setObjectName("announce")
            switch.clicked.connect(lambda _=False: self._toggle_announce())
            row.addWidget(switch)
        if ctx.screens is not None:
            can_swap = ctx.screens.can_swap()
            hint = "admin.home.screens.hint" if can_swap else "admin.home.screens.single"
            row = self._add_row(t("admin.settings.screens"), t(hint))
            swap = self.add_button(
                "admin.home.screens", "secondary", self._swap_screens, "swapScreens", row
            )
            swap.setEnabled(can_swap)
        if ctx.quit_app is not None:
            row = self._add_row(t("admin.settings.quit"), t("admin.home.quit.hint"))
            self.add_confirm_button("admin.home.quit", "admin.confirm", self._quit, "quit", row)
        self.finish()

    def _add_row(self, title: str, hint: str) -> QHBoxLayout:
        """One setting per card: what it does, and its control at the end of the row."""
        row = QHBoxLayout()
        row.setSpacing(tokens.SPACING_PX)
        column = QVBoxLayout()
        column.setSpacing(tokens.SPACING_PX // 4)
        column.addWidget(make_label(title, "entryName"))
        column.addWidget(make_label(hint, "muted"))
        row.addLayout(column, 1)
        self.add_card().addLayout(row)
        return row

    def _toggle_announce(self) -> None:
        if self.ctx.announcements is not None:
            on = not self.ctx.announcements.enabled
            self.ctx.announcements.set_enabled(on)
            self.ctx.audit("announce.on" if on else "announce.off", "")
            self.rebuild()

    def _swap_screens(self) -> None:
        if self.ctx.screens is not None:
            self.ctx.screens.toggle()
            self.ctx.audit("screens.swap", "")
            self.rebuild()

    def _quit(self) -> None:
        self.ctx.audit("app.quit", "")
        self.ctx.session.logout()
        if self.ctx.quit_app is not None:
            self.ctx.quit_app()
