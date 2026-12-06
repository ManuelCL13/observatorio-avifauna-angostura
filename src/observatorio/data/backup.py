"""Daily copy of the SQLite database, kept for ``data.backup_keep`` days (Guía 2.4).

The database is the only thing that changes in daily use (cards and quiz edited by the
staff, sightings, admin accounts, audit log); the program lives in git and the media
files are never overwritten. A copy a day protects against a damaged file or a
mistaken edit: at most one day of changes is lost. A copy on the same disk does not
survive a dead disk, so ``scripts/backup.py export`` takes copies + media to a USB
drive or a network folder (monthly procedure).
"""

from __future__ import annotations

import logging
import re
import shutil
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

log = logging.getLogger(__name__)

SQLITE_SIDECARS = ("-wal", "-shm")  # WAL mode (see db.py): part of the live database
SAFETY_PREFIX = "antes-de-restaurar-"  # the database as it was before a restore


class BackupError(Exception):
    pass


def copy_database(source: Path, target: Path) -> None:
    """Consistent copy via SQLite's backup API (safe while the app is writing)."""
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")  # a single self-contained file, no -wal


def check_database(path: Path) -> None:
    """Raise ``BackupError`` unless ``path`` is a healthy database of this app."""
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as conn:
            (result,) = conn.execute("PRAGMA quick_check").fetchone()
            has_schema = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='alembic_version'"
            ).fetchone()
    except sqlite3.DatabaseError as error:
        raise BackupError(f"{path.name}: {error}") from error
    if result != "ok":
        raise BackupError(f"{path.name}: {result}")
    if not has_schema:
        raise BackupError(f"{path.name}: not an Observatorio database")


class DatabaseBackup:
    def __init__(
        self,
        db_path: Path,
        backup_dir: Path,
        keep: int,
        today: Callable[[], date] = date.today,
    ) -> None:
        self.db_path = db_path
        self.backup_dir = backup_dir
        self.keep = keep
        self._today = today
        self._daily = re.compile(rf"^{re.escape(db_path.stem)}-\d{{4}}-\d\d-\d\d\.db$")

    def backups(self) -> list[Path]:
        """Daily copies, oldest first (the date in the name sorts them)."""
        if not self.backup_dir.is_dir():
            return []
        return sorted(p for p in self.backup_dir.iterdir() if self._daily.match(p.name))

    def safety_copies(self) -> list[Path]:
        """Databases saved just before each restore (to undo one), oldest first."""
        if not self.backup_dir.is_dir():
            return []
        return sorted(self.backup_dir.glob(f"{SAFETY_PREFIX}*.db"))

    def backup_if_due(self) -> Path | None:
        """Today's copy, if there is a database and it was not made yet. Never raises:
        a failed backup must not stop the kiosk (it is logged and retried later)."""
        return self._daily_copy(replace=False)

    def backup_now(self) -> Path | None:
        """Today's copy with the data as it is now ("Back up now" in the admin panel),
        replacing this morning's. Never raises (None on failure, logged)."""
        return self._daily_copy(replace=True)

    def _daily_copy(self, replace: bool) -> Path | None:
        target = self.backup_dir / f"{self.db_path.stem}-{self._today().isoformat()}.db"
        if not self.db_path.exists() or (target.exists() and not replace):
            return None
        try:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(".partial")
            copy_database(self.db_path, partial)
            check_database(partial)
            partial.replace(target)  # a half-written copy never looks like a good one
        except (OSError, sqlite3.Error, BackupError):
            log.exception("Database backup failed; retrying later")
            return None
        log.info("Database backup: %s (%.0f KB)", target.name, target.stat().st_size / 1024)
        self._prune()
        return target

    def _prune(self) -> None:
        for old in self.backups()[: -self.keep]:
            old.unlink()
            log.info("Old backup removed: %s", old.name)

    def restore(self, backup: Path) -> Path | None:
        """Replace the database with ``backup`` (the app must be closed). The current
        database is kept beside the copies first (returned), so a restore can be undone."""
        check_database(backup)
        safety = None
        if self.db_path.exists():
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            safety = self.backup_dir / f"{SAFETY_PREFIX}{stamp}.db"
            copy_database(self.db_path, safety)  # includes what was still in the WAL
        for suffix in SQLITE_SIDECARS:
            self.db_path.with_name(self.db_path.name + suffix).unlink(missing_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(backup, self.db_path)
        log.info("Database restored from %s (previous one kept: %s)", backup, safety)
        return safety
