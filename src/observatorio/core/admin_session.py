"""Who is logged in to the admin panel (if anyone). Closed by the inactivity timeout."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)


class AdminSession(QObject):
    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.user: str | None = None

    @property
    def active(self) -> bool:
        return self.user is not None

    def login(self, username: str) -> None:
        self.user = username
        self.changed.emit()

    def logout(self) -> None:
        if self.user is None:
            return
        log.info("Admin session closed: %s", self.user)
        self.user = None
        self.changed.emit()
