"""Admin access: first-use setup, login, the panel's home page and account management."""

from __future__ import annotations

import math
from functools import partial

from observatorio.services.auth import AuthError, LoginOutcome
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import (
    ACCOUNTS,
    BACKUP,
    CONTINGENCY,
    EXIT,
    HOME,
    QUIZ_LIST,
    SPECIES_LIST,
    AdminPage,
)
from observatorio.ui.console.common import make_label

RECENT_CHANGES = 6


class SetupPage(AdminPage):
    """First use: no admin exists yet, so whoever reaches the lock creates the first one
    (the decision of the park staff; ``scripts/create_admin.py`` is the alternative)."""

    requires_session = False

    def refresh(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        self.clear()
        self.add_title("admin.setup.title")
        self.add_text(t("admin.setup.intro"), "muted")
        self.form.line(
            self.body, "username", t("admin.field.username"), hint=t("admin.field.username_hint")
        )
        self.form.line(
            self.body,
            "password",
            t("admin.field.password"),
            password=True,
            hint=t("admin.field.password_hint", n=ctx.auth.min_password_length),
        )
        self.form.line(self.body, "confirm", t("admin.field.confirm"), password=True)
        self.add_error_label()
        self.add_button("admin.setup.create", "primary", self.submit, "submit")
        self.add_button("admin.cancel", "secondary", lambda: self.navigate.emit(EXIT, ""))
        self.finish()

    def submit(self) -> None:
        form = self.form
        try:
            name = self.ctx.auth.create_first_admin(
                form["username"], form["password"], form["confirm"]
            )
        except AuthError as error:
            self.show_error(error.key, **error.params)
            return
        self.ctx.session.login(name)
        self.ctx.audit("admin.create", name)
        self.navigate.emit(HOME, "")


class LoginPage(AdminPage):
    requires_session = False

    def refresh(self) -> None:
        t = self.ctx.t
        self.clear()
        self.add_title("admin.login.title")
        self.form.line(self.body, "username", t("admin.field.username"))
        self.form.line(self.body, "password", t("admin.field.password"), password=True)
        self.add_error_label()
        self.add_button("admin.login.submit", "primary", self.submit, "submit")
        self.add_button("admin.cancel", "secondary", lambda: self.navigate.emit(EXIT, ""))
        self.finish()

    def submit(self) -> None:
        result = self.ctx.auth.login(self.form["username"], self.form["password"])
        self.form.restore({"password": ""})
        if result.outcome is LoginOutcome.OK:
            self.ctx.session.login(result.username)
            self.navigate.emit(HOME, "")
        elif result.outcome is LoginOutcome.LOCKED:
            self.show_error("admin.login.locked", min=math.ceil(result.retry_in_s / 60))
        else:
            self.show_error("admin.login.invalid")


class AdminHomePage(AdminPage):
    def refresh(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        self.clear()
        self.add_title("admin.home.title")
        self.add_text(t("admin.home.user", user=ctx.session.user or ""), "muted")
        for key, target in (
            ("admin.home.species", SPECIES_LIST),
            ("admin.home.quiz", QUIZ_LIST),
            ("admin.home.contingency", CONTINGENCY),
            ("admin.home.accounts", ACCOUNTS),
        ):
            self.add_button(key, "primary", partial(self.navigate.emit, target, ""), f"go:{target}")
        if ctx.backup is not None:
            self.add_button(
                "admin.home.backup", "primary", partial(self.navigate.emit, BACKUP, ""), "go:backup"
            )
        if ctx.screens is not None:
            self.body.addSpacing(self.body.spacing())
            can_swap = ctx.screens.can_swap()
            hint = "admin.home.screens.hint" if can_swap else "admin.home.screens.single"
            self.add_text(t(hint), "muted")
            swap = self.add_button(
                "admin.home.screens", "secondary", self._swap_screens, "swapScreens"
            )
            swap.setEnabled(can_swap)
        if ctx.announcements is not None:
            self.body.addSpacing(self.body.spacing())
            minutes = ctx.announce_cooldown_min
            self.add_text(t("admin.home.announce.hint", minutes=minutes), "muted")
            state = "on" if ctx.announcements.enabled else "off"
            self.add_button(
                f"admin.home.announce.{state}", "secondary", self._toggle_announce, "announce"
            )

        self.body.addSpacing(self.body.spacing())
        self.body.addWidget(make_label(t("admin.home.recent"), "heading"))
        changes = ctx.audit_log.recent(RECENT_CHANGES)
        if not changes:
            self.add_text(t("admin.home.recent.empty"), "muted")
        for change in changes:
            what = t(f"admin.audit.{change.action}", target=change.target)
            self.add_text(
                t(
                    "admin.home.recent.item",
                    when=change.at.strftime("%d-%m %H:%M"),
                    user=change.username,
                    what=what,
                ),
                "muted",
            )
        self.body.addSpacing(self.body.spacing())
        self.add_button("admin.logout", "secondary", self._logout, "logout")
        if ctx.quit_app is not None:
            self.body.addSpacing(self.body.spacing())
            self.add_text(t("admin.home.quit.hint"), "muted")
            self.add_confirm_button("admin.home.quit", "admin.confirm", self._quit, "quit")
        self.finish()

    def _swap_screens(self) -> None:
        if self.ctx.screens is not None:
            self.ctx.screens.toggle()
            self.ctx.audit("screens.swap", "")
            self.rebuild()  # show it under "recent changes"

    def _toggle_announce(self) -> None:
        if self.ctx.announcements is not None:
            on = not self.ctx.announcements.enabled
            self.ctx.announcements.set_enabled(on)
            self.ctx.audit("announce.on" if on else "announce.off", "")
            self.rebuild()

    def _logout(self) -> None:
        self.ctx.session.logout()
        self.navigate.emit(EXIT, "")

    def _quit(self) -> None:
        self.ctx.audit("app.quit", "")
        self.ctx.session.logout()
        if self.ctx.quit_app is not None:
            self.ctx.quit_app()


class AccountsPage(AdminPage):
    """Several admin accounts (decision of the park staff): list, add, deactivate, and
    change one's own password."""

    def __init__(self, ctx: AdminContext) -> None:
        super().__init__(ctx)
        self._message = ""

    def open(self, argument: str = "") -> None:
        self._message = ""
        super().open(argument)

    def refresh(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        me = ctx.session.user
        self.clear()
        self.add_back(HOME)
        self.add_title("admin.accounts.title")
        for account in ctx.auth.accounts():
            if account.username == me:
                text = t("admin.accounts.me", user=account.username)
            elif account.active:
                text = account.username
            else:
                text = t("admin.accounts.inactive", user=account.username)
            self.add_text(text, "body" if account.active else "muted")
            if account.active and account.username != me:
                self.add_confirm_button(
                    "admin.accounts.deactivate",
                    "admin.confirm",
                    partial(self._deactivate, account.username),
                    f"deactivate:{account.username}",
                )
        if self._message:
            self.add_text(self._message, "success")

        self.body.addSpacing(self.body.spacing())
        self.body.addWidget(make_label(t("admin.accounts.new"), "heading"))
        self.form.line(
            self.body, "username", t("admin.field.username"), hint=t("admin.field.username_hint")
        )
        self.form.line(
            self.body,
            "password",
            t("admin.field.password"),
            password=True,
            hint=t("admin.field.password_hint", n=ctx.auth.min_password_length),
        )
        self.form.line(self.body, "confirm", t("admin.field.confirm"), password=True)
        self.add_button("admin.accounts.create", "primary", self.submit, "create")

        self.body.addSpacing(self.body.spacing())
        self.body.addWidget(make_label(t("admin.accounts.change_password"), "heading"))
        self.form.line(self.body, "current", t("admin.field.current_password"), password=True)
        self.form.line(self.body, "new", t("admin.field.new_password"), password=True)
        self.form.line(self.body, "new_confirm", t("admin.field.confirm"), password=True)
        self.add_button(
            "admin.accounts.change_password", "primary", self._change_password, "changePassword"
        )
        self.add_error_label()
        self.finish()

    def submit(self) -> None:
        form = self.form
        try:
            name = self.ctx.auth.create_admin(form["username"], form["password"], form["confirm"])
        except AuthError as error:
            self.show_error(error.key, **error.params)
            return
        self.ctx.audit("admin.create", name)
        self._done(self.ctx.t("admin.accounts.created", user=name))

    def _change_password(self) -> None:
        form, user = self.form, self.ctx.session.user or ""
        try:
            self.ctx.auth.change_password(user, form["current"], form["new"], form["new_confirm"])
        except AuthError as error:
            self.show_error(error.key, **error.params)
            return
        self.ctx.audit("admin.password", user)
        self._done(self.ctx.t("admin.accounts.password_changed"))

    def _deactivate(self, username: str) -> None:
        try:
            self.ctx.auth.deactivate(username, acting_user=self.ctx.session.user or "")
        except AuthError as error:
            self.show_error(error.key, **error.params)
            return
        self.ctx.audit("admin.deactivate", username)
        self._done(self.ctx.t("admin.accounts.deactivated", user=username))

    def _done(self, message: str) -> None:
        self._message = message
        self.refresh()  # empty fields: never leave passwords on screen
