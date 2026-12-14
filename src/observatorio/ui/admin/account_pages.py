"""Admin access: first-use setup, login and account management."""

from __future__ import annotations

import math
from functools import partial

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from observatorio.data.schemas import AdminAccount
from observatorio.services.auth import AuthError, LoginOutcome
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import ACCOUNTS, EXIT, HOME, AdminPage
from observatorio.ui.theme import tokens


class AccessPage(AdminPage):
    """A single narrow card in the middle of the page (login and first use)."""

    requires_session = False

    def add_access_card(self) -> QVBoxLayout:
        row = QHBoxLayout()
        row.addStretch(1)
        card = self.add_card(to=row, width=tokens.ADMIN_LOGIN_WIDTH_PX)
        row.addStretch(1)
        self.body.addLayout(row)
        return card

    def add_access_buttons(self, card: QVBoxLayout, submit_key: str) -> None:
        card.addWidget(self.error)
        card.addSpacing(card.spacing())
        self.add_button(submit_key, "primary", self.submit, "submit", card, full_width=True)
        self.add_button(
            "admin.cancel",
            "secondary",
            lambda: self.navigate.emit(EXIT, ""),
            to=card,
            full_width=True,
        )


class SetupPage(AccessPage):
    """First use: no admin exists yet, so whoever reaches the lock creates the first one
    (the decision of the park staff; ``scripts/create_admin.py`` is the alternative)."""

    def refresh(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        self.clear()
        card = self.add_access_card()
        self.add_text(t("admin.setup.title"), "title", card)
        self.add_text(t("admin.setup.intro"), "muted", card)
        self.form.line(
            card, "username", t("admin.field.username"), hint=t("admin.field.username_hint")
        )
        self.form.line(
            card,
            "password",
            t("admin.field.password"),
            password=True,
            hint=t("admin.field.password_hint", n=ctx.auth.min_password_length),
        )
        self.form.line(card, "confirm", t("admin.field.confirm"), password=True)
        self.add_access_buttons(card, "admin.setup.create")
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


class LoginPage(AccessPage):
    def refresh(self) -> None:
        t = self.ctx.t
        self.clear()
        card = self.add_access_card()
        self.add_text(t("admin.login.title"), "title", card)
        self.form.line(card, "username", t("admin.field.username"))
        self.form.line(card, "password", t("admin.field.password"), password=True)
        self.add_access_buttons(card, "admin.login.submit")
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


class AccountsPage(AdminPage):
    """Several admin accounts (decision of the park staff): list, add, deactivate, and
    change one's own password."""

    section = ACCOUNTS

    def __init__(self, ctx: AdminContext) -> None:
        super().__init__(ctx)
        self._message = ""

    def open(self, argument: str = "") -> None:
        self._message = ""
        super().open(argument)

    def refresh(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        self.clear()
        self.add_header(t("admin.accounts.title"), back=HOME)
        if self._message:
            self.add_text(self._message, "success")

        left, right = self.add_columns()
        accounts = self.add_card(t("admin.accounts.list"), left)
        for account in ctx.auth.accounts():
            self._add_account(accounts, account)

        new = self.add_card(t("admin.accounts.new"), right)
        self.form.line(
            new, "username", t("admin.field.username"), hint=t("admin.field.username_hint")
        )
        self.form.line(
            new,
            "password",
            t("admin.field.password"),
            password=True,
            hint=t("admin.field.password_hint", n=ctx.auth.min_password_length),
        )
        self.form.line(new, "confirm", t("admin.field.confirm"), password=True)
        self.add_button("admin.accounts.create", "primary", self.submit, "create", new)

        password = self.add_card(t("admin.accounts.change_password"), left)
        self.form.line(password, "current", t("admin.field.current_password"), password=True)
        self.form.line(password, "new", t("admin.field.new_password"), password=True)
        self.form.line(password, "new_confirm", t("admin.field.confirm"), password=True)
        self.add_button(
            "admin.accounts.change_password",
            "primary",
            self._change_password,
            "changePassword",
            password,
        )
        self.finish()

    def _add_account(self, card: QVBoxLayout, account: AdminAccount) -> None:
        t, me = self.ctx.t, self.ctx.session.user
        row = QHBoxLayout()
        row.setSpacing(tokens.SPACING_PX)
        if account.username == me:
            text = t("admin.accounts.me", user=account.username)
        elif account.active:
            text = account.username
        else:
            text = t("admin.accounts.inactive", user=account.username)
        label = self.add_text(text, "entryName" if account.active else "muted", row)
        row.setStretchFactor(label, 1)
        if account.active and account.username != me:
            self.add_confirm_button(
                "admin.accounts.deactivate",
                "admin.confirm",
                partial(self._deactivate, account.username),
                f"deactivate:{account.username}",
                row,
            )
        card.addLayout(row)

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
