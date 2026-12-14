"""Home page of the admin panel: a card per section, how the system is doing and the
latest changes."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from observatorio.services.backups import taken_at
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import (
    ACCOUNTS,
    BACKUP,
    CONTINGENCY,
    EXIT,
    HOME,
    QUIZ_LIST,
    SETTINGS,
    SPECIES_LIST,
    AdminPage,
    Section,
    sections,
)
from observatorio.ui.console.common import BirdPhoto, icon_pixmap, quibar_label
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.content_button import ContentButton

RECENT_CHANGES = 4
STATUS_POLL_MS = 2000  # the camera may come back while the page is open
CAMERA_OK = ("live", "mock")


@dataclass(frozen=True)
class Status:
    ok: bool
    text: str


class AdminHomePage(AdminPage):
    section = HOME

    def __init__(self, ctx: AdminContext) -> None:
        super().__init__(ctx)
        self._shown: list[Status] = []
        self._poll = QTimer(self)
        self._poll.setInterval(STATUS_POLL_MS)
        self._poll.timeout.connect(self._check_status)

    def refresh(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        self.clear()
        self.add_header(
            t("admin.home.hello", user=ctx.session.user or ""), t("admin.home.question")
        )
        # With the side menu, accounts and settings (rarely used) need no card here.
        hidden = {HOME, ACCOUNTS, SETTINGS} if self.has_menu else {HOME}
        cards: list[QWidget] = [self._card(s) for s in sections(ctx) if s.page not in hidden]
        if self.columns >= len(cards):
            per_row = len(cards)
        else:
            per_row = min(self.columns, 2 if len(cards) == 4 else 3)  # never 3 + 1
        self.add_grid(cards, per_row)

        direction = (
            QBoxLayout.Direction.LeftToRight if self.wide else QBoxLayout.Direction.TopToBottom
        )
        row = QBoxLayout(direction)
        row.setSpacing(tokens.SPACING_PX)
        self.body.addLayout(row)
        self._shown = self._status()
        status = self.add_card(t("admin.home.status"), row)
        for item in self._shown:
            self._add_status(status, item)
        self._add_recent(self.add_card(t("admin.home.recent"), row))
        for index in range(row.count()):
            row.setStretch(index, 1 if self.wide else 0)

        if not self.has_menu:
            self.add_button("admin.logout", "secondary", self._logout, "logout")
        self.finish()
        self._poll.start()

    def leave(self) -> None:
        self._poll.stop()

    # --- Section cards ---------------------------------------------------------------

    def _card(self, section: Section) -> ContentButton:
        card = ContentButton("entry")
        card.setObjectName(f"go:{section.page}")
        card.add_widget(self._picture(section))
        card.add_label(self.ctx.t(section.label), "heading")
        if detail := self._detail(section.page):
            card.add_label(detail, "muted")
        card.body.addStretch()
        card.clicked.connect(partial(self._go, section.page))
        return card

    def _go(self, page: str, _checked: bool = False) -> None:
        self.navigate.emit(page, "")

    def _picture(self, section: Section) -> QWidget:
        ctx, height = self.ctx, tokens.ADMIN_TILE_HEIGHT_PX
        if section.page == SPECIES_LIST:
            photos = [s.photo_path for s in ctx.species.summaries(ctx.state.language) if s.active]
            photo = next((p for p in photos if ctx.media.resolve(p) is not None), None)
            if photo is not None:
                return BirdPhoto(ctx.media, photo, "", height, fill=True)
        if section.page == QUIZ_LIST:
            tile = quibar_label(height - tokens.SPACING_PX, self.devicePixelRatioF())
        else:
            tile = QLabel()
            tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if tile.pixmap().isNull():
            tile.setPixmap(self._icon(section.icon, tokens.ADMIN_TILE_ICON_PX, tokens.PRIMARY))
        tile.setProperty("role", "iconTile")
        tile.setFixedHeight(height)
        return tile

    def _icon(self, name: str, size: int, color: str) -> QPixmap:
        return icon_pixmap(name, size, color, self.devicePixelRatioF())

    def _detail(self, page: str) -> str:
        ctx, t = self.ctx, self.ctx.t
        if page == SPECIES_LIST:
            n = sum(s.active for s in ctx.species.summaries(ctx.state.language))
            return t("admin.home.species.count", n=n)
        if page == QUIZ_LIST:
            return t("admin.home.quiz.count", n=len(ctx.quiz.active_keys()))
        if page == CONTINGENCY:
            return t("admin.home.contingency.hint")
        if page == BACKUP:
            return self._last_backup().text
        return ""

    # --- Status ----------------------------------------------------------------------

    def _last_backup(self) -> Status:
        copies = self.ctx.backup.backups() if self.ctx.backup is not None else []
        if not copies:
            return Status(False, self.ctx.t("admin.status.backup.none"))
        day = taken_at(copies[-1]).date()
        if day == self.ctx.now().date():
            return Status(True, self.ctx.t("admin.status.backup.today"))
        return Status(False, self.ctx.t("admin.status.backup.old", date=f"{day:%d-%m-%Y}"))

    def _status(self) -> list[Status]:
        ctx, t = self.ctx, self.ctx.t
        found = []
        if ctx.camera_status is not None:
            camera = ctx.camera_status()
            found.append(Status(camera in CAMERA_OK, t(f"admin.status.camera.{camera}")))
        if ctx.backup is not None:
            found.append(self._last_backup())
        voice = ctx.announcements is not None
        found.append(Status(voice, t(f"admin.status.voice.{'on' if voice else 'off'}")))
        return found

    def _add_status(self, card: QVBoxLayout, status: Status) -> None:
        row = QHBoxLayout()
        row.setSpacing(tokens.SPACING_PX * 3 // 4)
        icon = QLabel()
        name, color = (
            ("circle-check", tokens.SUCCESS) if status.ok else ("triangle-alert", tokens.WARNING)
        )
        icon.setPixmap(self._icon(name, tokens.ADMIN_ICON_PX, color))
        row.addWidget(icon, 0)
        label = self.add_text(status.text, to=row)
        row.setStretchFactor(label, 1)
        card.addLayout(row)

    def _check_status(self) -> None:
        if not self.isVisible() or not self.ctx.session.active:
            self._poll.stop()
        elif self._status() != self._shown:
            self.refresh()

    # --- Latest changes ----------------------------------------------------------------

    def _add_recent(self, card: QVBoxLayout) -> None:
        ctx, t = self.ctx, self.ctx.t
        changes = ctx.audit_log.recent(RECENT_CHANGES)
        if not changes:
            self.add_text(t("admin.home.recent.empty"), "muted", card)
        for change in changes:
            what = t(f"admin.audit.{change.action}", target=change.target)
            text = t(
                "admin.home.recent.item",
                when=change.at.strftime("%d-%m %H:%M"),
                user=change.username,
                what=what,
            )
            self.add_text(text, "muted", card)

    def _logout(self) -> None:
        self.ctx.session.logout()
        self.navigate.emit(EXIT, "")
