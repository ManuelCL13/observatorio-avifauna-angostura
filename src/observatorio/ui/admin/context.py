"""Services the admin panel works with, handed in by the app (and by the tests)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QWidget

from observatorio.core.admin_session import AdminSession
from observatorio.core.state import AppState
from observatorio.data.backup import DatabaseBackup
from observatorio.data.repositories import AuditRepository, QuizRepository, SpeciesRepository
from observatorio.services.announcements import DetectionAnnouncements
from observatorio.services.audio import AudioService
from observatorio.services.auth import AuthService
from observatorio.services.backups import RemovableDrive, find_removable_drives
from observatorio.services.contingency import ContingencyVideo
from observatorio.services.media_store import MediaStore
from observatorio.services.screen_layout import ScreenLayout

FilePicker = Callable[[QWidget, str, str], Path | None]
FILE_DIALOG_SCALE = 0.8  # of the window


def pick_file(parent: QWidget, title: str, name_filter: str) -> Path | None:
    """Qt's own file dialog (not the native one): its taps reach the inactivity watcher,
    and it can browse a USB drive plugged in by the staff."""
    dialog = QFileDialog(parent, title, str(Path.home()), name_filter)
    dialog.setOption(QFileDialog.Option.DontUseNativeDialog)
    dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
    # Large: the console's big touch fonts apply inside it, so a small dialog cramps the list.
    window = parent.window().size()
    dialog.resize(
        round(window.width() * FILE_DIALOG_SCALE), round(window.height() * FILE_DIALOG_SCALE)
    )
    if dialog.exec() and dialog.selectedFiles():
        return Path(dialog.selectedFiles()[0])
    return None


@dataclass(frozen=True)
class AdminContext:
    state: AppState
    session: AdminSession
    auth: AuthService
    species: SpeciesRepository
    quiz: QuizRepository
    media: MediaStore
    audio: AudioService
    audit_log: AuditRepository
    contingency: ContingencyVideo
    pick_file: FilePicker = pick_file
    now: Callable[[], datetime] = field(default=datetime.now)
    # Closes the program on purpose (the supervisor does not relaunch it); the only way
    # out in kiosk mode. None hides the button.
    quit_app: Callable[[], None] | None = None
    # Swaps the console and video screens (two screens connected). None hides the button.
    screens: ScreenLayout | None = None
    # Backups page: database copies, USB drives, restore. None hides it.
    backup: DatabaseBackup | None = None
    find_drives: Callable[[], list[RemovableDrive]] = find_removable_drives
    # Starts the program again (a restore is applied at startup). None: restart by hand.
    restart_app: Callable[[], None] | None = None
    # Spoken announcement of detected birds (needs a voice). None hides the switch.
    announcements: DetectionAnnouncements | None = None
    announce_cooldown_min: int = 2
    # What the wall shows: "live", "mock" (test video), "connecting" or "contingency"
    # (texts in admin.status.camera.*). None hides it from the status card.
    camera_status: Callable[[], str] | None = None

    def t(self, key: str, /, **params: object) -> str:
        return self.state.i18n.t(key, **params)

    def audit(self, action: str, target: str) -> None:
        """Record who made a content change."""
        if self.session.user is not None:
            self.audit_log.record(self.session.user, action, target, self.now())
