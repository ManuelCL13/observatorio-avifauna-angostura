"""Backups page: back up now, copy to a USB drive and restore (from this computer's copies
or from a backup on a USB drive). Copies run on a worker thread (media can weigh hundreds
of MB); a restore is staged and applied when the program starts again, by itself."""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Callable
from functools import partial
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout

from observatorio.data.backup import BackupError, DatabaseBackup
from observatorio.services.backups import (
    ExportedBackup,
    Progress,
    RemovableDrive,
    export_backup,
    find_exported_backups,
    stage_restore,
    taken_at,
)
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import BACKUP, HOME, AdminPage
from observatorio.ui.console.common import make_label
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.touch_button import TouchButton

log = logging.getLogger(__name__)

DRIVE_POLL_MS = 2000  # a USB drive plugged in or pulled out shows up by itself
RESTART_DELAY_MS = 1500  # long enough to read "restarting..."

Job = Callable[[Progress], str]  # returns the success message


class BackupWorker(QThread):
    progress = Signal(int)  # percent
    done = Signal(str)  # success message
    failed = Signal(str)  # i18n key of the reason

    def __init__(self, job: Job, error_key: str) -> None:
        super().__init__()
        self.setObjectName("BackupWorker")
        self._job = job
        self._error_key = error_key

    def run(self) -> None:
        threading.current_thread().name = self.objectName()
        try:
            message = self._job(lambda done, total: self.progress.emit(done * 100 // total))
        except BackupError as error:
            log.warning("Backup task rejected: %s", error)
            self.failed.emit("admin.backup.error.invalid")
        except OSError:
            log.exception("Backup task failed")
            self.failed.emit(self._error_key)
        else:
            self.done.emit(message)

    def stop(self) -> None:
        self.wait()  # a copy in progress finishes; there is nothing safe to interrupt


class BackupPage(AdminPage):
    section = BACKUP

    def __init__(self, ctx: AdminContext) -> None:
        super().__init__(ctx)
        self.worker: BackupWorker | None = None
        self._busy_key = ""
        self._percent = -1
        self._notice = ""
        self._error_key = ""
        self._restarting = False
        self._drive: Path | None = None  # the chosen one when several are plugged in
        self._drives: list[RemovableDrive] = []
        self._status = make_label("", "fieldLabel")
        self._poll = QTimer(self)
        self._poll.setInterval(DRIVE_POLL_MS)
        self._poll.timeout.connect(self._check_drives)

    @property
    def backup(self) -> DatabaseBackup:
        assert self.ctx.backup is not None  # the home page hides the link without it
        return self.ctx.backup

    # --- Building ----------------------------------------------------------------------

    def refresh(self) -> None:
        t = self.ctx.t
        self._drives = self.ctx.find_drives()
        self.clear()
        busy = self.worker is not None or self._restarting
        self.add_header(
            t("admin.backup.title"),
            t("admin.backup.intro", keep=self.backup.keep),
            back=HOME,
            action=None if busy else ("admin.backup.now", self._backup_now, "backupNow"),
        )
        if busy:
            self._status = make_label("", "fieldLabel")
            self._status.setObjectName("backupStatus")
            self.body.addWidget(self._status)
            self._show_status()
            self.finish()
            return
        if self._notice:
            notice = self.add_text(self._notice, "success")
            notice.setObjectName("backupNotice")
        left, right = self.add_columns()
        self._add_local_copies(self.add_card(t("admin.backup.local"), left))
        self._add_drive_section(self.add_card(t("admin.backup.drive"), right))
        self.finish()
        if self._error_key:
            self.show_error(self._error_key)
        if self.isVisible():
            self._poll.start()

    def _add_local_copies(self, card: QVBoxLayout) -> None:
        t = self.ctx.t
        copies = list(reversed(self.backup.backups()))
        if not copies:
            self.add_text(t("admin.backup.local.empty"), "muted", card)
        else:
            self.add_text(t("admin.backup.restore.hint"), "muted", card)
        for copy in copies:
            self._add_restore(
                card, f"{taken_at(copy):%d-%m-%Y}", copy.name, partial(self._restore, copy)
            )
        safety = self.backup.safety_copies()
        if safety:
            last = safety[-1]
            hint = t("admin.backup.undo.hint", when=f"{taken_at(last):%d-%m-%Y %H:%M}")
            self.add_text(hint, "muted", card)
            self.add_confirm_button(
                "admin.backup.undo",
                "admin.confirm",
                partial(self._restore, last),
                f"restore:{last.name}",
                card,
            )

    def _add_drive_section(self, card: QVBoxLayout) -> None:
        t = self.ctx.t
        drive = self._chosen_drive()
        if drive is None:
            self.add_text(t("admin.backup.drive.none"), "muted", card)
            button = self.add_button("admin.backup.export", "primary", lambda: None, "export", card)
            button.setEnabled(False)
            return
        if len(self._drives) > 1:
            self.add_text(t("admin.backup.drive.choose"), "muted", card)
            for option in self._drives:
                chosen = option.root == drive.root
                button = TouchButton(self._drive_name(option), "primary" if chosen else "secondary")
                button.setObjectName(f"drive:{option.root.as_posix()}")
                button.clicked.connect(lambda _=False, root=option.root: self._choose(root))
                card.addWidget(button)
        else:
            self.add_text(
                t("admin.backup.drive.found", name=self._drive_name(drive)), "muted", card
            )
        self.add_button(
            "admin.backup.export", "primary", lambda: self._export(drive), "export", card
        )
        exported = find_exported_backups(drive.root)
        if not exported:
            self.add_text(t("admin.backup.drive.empty"), "muted", card)
        else:
            self.add_text(t("admin.backup.drive.restore.hint"), "muted", card)
        for item in exported:
            self._add_restore(
                card,
                f"{item.taken:%d-%m-%Y %H:%M}",
                item.database.parent.parent.name,
                partial(self._restore_from_drive, item),
            )

    def _add_restore(
        self, card: QVBoxLayout, when: str, name: str, on_confirm: Callable[[], None]
    ) -> None:
        """One copy per row: its date and the button that restores it."""
        row = QHBoxLayout()
        row.setSpacing(tokens.SPACING_PX)
        row.addWidget(make_label(when, "entryName"), 1)
        self.add_confirm_button(
            "admin.backup.restore", "admin.confirm", on_confirm, f"restore:{name}", row
        )
        card.addLayout(row)

    def _drive_name(self, drive: RemovableDrive) -> str:
        """Short (buttons never wrap): "KINGSTON (E:)" on Windows; the label, or the last
        part of the mount point, on Linux (/media/<user>/<label>)."""
        if sys.platform == "win32":
            letter = str(drive.root).rstrip(r"\/")
            name = f"{drive.label} ({letter})" if drive.label else letter
        else:
            name = drive.label or drive.root.name or str(drive.root)
        return self.ctx.t("admin.backup.drive.item", name=name, free=drive.free_bytes / 1e9)

    def _chosen_drive(self) -> RemovableDrive | None:
        for drive in self._drives:
            if drive.root == self._drive:
                return drive
        return self._drives[0] if self._drives else None

    def _choose(self, root: Path) -> None:
        self._drive = root
        self._notice = ""
        self.rebuild()

    def _check_drives(self) -> None:
        if self.worker is not None or self._restarting or not self.isVisible():
            return
        roots = [d.root for d in self.ctx.find_drives()]
        if roots != [d.root for d in self._drives]:
            self.rebuild()

    def leave(self) -> None:
        self._poll.stop()
        self._notice = ""
        self._error_key = ""

    # --- Actions -----------------------------------------------------------------------

    def _backup_now(self) -> None:
        backup = self.backup

        def job(_progress: Progress) -> str:
            made = backup.backup_now()
            if made is None:
                raise OSError("backup failed (see log)")
            return self.ctx.t("admin.backup.now.done", name=made.name)

        done = partial(self._done, "backup.now", "")
        self._start(job, "admin.backup.working", "admin.backup.error.local", done)

    def _export(self, drive: RemovableDrive) -> None:
        backup, media, now = self.backup, self.ctx.media.root, self.ctx.now()

        def job(progress: Progress) -> str:
            folder = export_backup(backup, media, drive.root, now, progress)
            return self.ctx.t("admin.backup.export.done", folder=folder.name)

        done = partial(self._done, "backup.export", str(drive.root))
        self._start(job, "admin.backup.exporting", "admin.backup.error.drive", done)

    def _restore(self, source: Path) -> None:
        backup, user = self.backup, self.ctx.session.user or ""

        def job(_progress: Progress) -> str:
            stage_restore(backup, source, user)
            return ""

        done = partial(self._restored, source.name)
        self._start(job, "admin.backup.restoring", "admin.backup.error.local", done)

    def _restore_from_drive(self, item: ExportedBackup) -> None:
        backup, user, media = self.backup, self.ctx.session.user or "", self.ctx.media.root

        def job(_progress: Progress) -> str:
            stage_restore(backup, item.database, user, item.media, media)
            return ""

        done = partial(self._restored, item.database.name)
        self._start(job, "admin.backup.restoring", "admin.backup.error.drive", done)

    def _start(
        self, job: Job, busy_key: str, error_key: str, on_done: Callable[[str], None]
    ) -> None:
        if self.worker is not None or not self.ctx.session.active:
            return
        worker = BackupWorker(job, error_key)
        worker.progress.connect(self._progress)
        worker.done.connect(on_done)
        worker.failed.connect(self._failed)
        worker.finished.connect(self._worker_done)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(worker.stop)
        self._poll.stop()
        self._busy_key, self._percent, self._notice, self._error_key = busy_key, -1, "", ""
        self.worker = worker
        worker.start()
        self.refresh()

    def _progress(self, percent: int) -> None:
        self._percent = percent
        self._show_status()

    def _show_status(self) -> None:
        t = self.ctx.t
        if self._restarting:
            key = "admin.backup.restarting" if self.ctx.restart_app else "admin.backup.reopen"
            text = t(key)
        else:
            text = t(self._busy_key)
            if self._percent >= 0:
                text = f"{text} {self._percent} %"
        self._status.setText(text)

    def _done(self, audit: str, target: str, message: str) -> None:
        self._notice = message
        self.ctx.audit(audit, target)

    def _restored(self, source: str, _message: str = "") -> None:
        self.ctx.audit("backup.restore", source)  # kept in the copy saved before restoring
        self._restarting = True
        log.info("Restore of %s staged by %s; restarting", source, self.ctx.session.user)
        if self.ctx.restart_app is not None:
            QTimer.singleShot(RESTART_DELAY_MS, self.ctx.restart_app)

    def _failed(self, key: str) -> None:
        self._error_key = key

    def _worker_done(self) -> None:
        self.worker = None
        self.refresh()
