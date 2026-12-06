"""Backups from the admin panel: copy to a USB drive and restore (also from a USB drive).

The database copies themselves live in ``data/backup.py``. Here:

- ``find_removable_drives``: USB drives plugged in (Windows: removable drive letters;
  Linux: volumes mounted under /media or /run/media).
- ``export_backup``: the daily copies + a fresh copy of right now + the media files
  (photos, songs, contingency videos) to ``<drive>/observatorio-respaldo-<date>_<time>/``.
  Written as ``.parcial`` and renamed at the end, so a pulled-out drive never leaves
  something that looks like a complete backup. Never copies ``config.toml`` (it holds
  the camera password).
- ``find_exported_backups``: what ``export_backup`` left on a drive, newest first.
- ``stage_restore`` / ``apply_pending_restore``: the running app has the database open,
  so a restore is staged (checked copy + who asked) and applied at the next start, before
  the database is opened; the app restarts by itself right after staging.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QStorageInfo

from observatorio.data.backup import DatabaseBackup, check_database, copy_database

log = logging.getLogger(__name__)

EXPORT_PREFIX = "observatorio-respaldo-"
PARTIAL_SUFFIX = ".parcial"
PENDING_DB = "restaurar-al-iniciar.db"
PENDING_INFO = "restaurar-al-iniciar.json"
LINUX_MEDIA_ROOTS = ("/media/", "/run/media/")
DRIVE_REMOVABLE = 2  # GetDriveTypeW
_STAMP = re.compile(r"(\d{4}-\d\d-\d\d)(?:_(\d\d)(\d\d))?")

Progress = Callable[[int, int], None]  # bytes done, bytes total


@dataclass(frozen=True, slots=True)
class RemovableDrive:
    root: Path
    label: str
    free_bytes: int


@dataclass(frozen=True, slots=True)
class ExportedBackup:
    database: Path  # the .db to restore
    media: Path | None  # media folder exported with it
    taken: datetime


@dataclass(frozen=True, slots=True)
class PendingRestore:
    source: str  # what was restored (file name), for the audit log
    user: str  # who asked for it


def _is_removable(root: str) -> bool:
    if sys.platform == "win32":
        import ctypes

        return bool(ctypes.windll.kernel32.GetDriveTypeW(root) == DRIVE_REMOVABLE)
    return root.startswith(LINUX_MEDIA_ROOTS)


def find_removable_drives() -> list[RemovableDrive]:
    drives = []
    for volume in QStorageInfo.mountedVolumes():
        root = volume.rootPath()
        if not volume.isValid() or not volume.isReady() or volume.isReadOnly():
            continue
        if not _is_removable(root.replace("/", "\\") if sys.platform == "win32" else root):
            continue
        drives.append(RemovableDrive(Path(root), volume.name(), volume.bytesAvailable()))
    return drives


def _taken(text: str, fallback: Path) -> datetime:
    """Date (and time) in a backup name, else the file's modification time."""
    match = _STAMP.search(text)
    if match:
        day, hour, minute = match.groups()
        stamp = datetime.fromisoformat(day)
        if hour is not None:
            stamp = stamp.replace(hour=int(hour), minute=int(minute))
        return stamp
    return datetime.fromtimestamp(fallback.stat().st_mtime)


def taken_at(path: Path) -> datetime:
    """When a database copy was taken (from its name: daily, restore or export copies)."""
    return _taken(path.name, path)


def _files(folder: Path) -> list[Path]:
    return [p for p in folder.rglob("*") if p.is_file()] if folder.is_dir() else []


def export_backup(
    backup: DatabaseBackup,
    media_dir: Path,
    destination: Path,
    now: datetime,
    progress: Progress = lambda _done, _total: None,
) -> Path:
    """Copy everything needed to rebuild the data on another computer to ``destination``.
    Returns the backup folder. Raises ``OSError`` (drive full or pulled out)."""
    name = f"{EXPORT_PREFIX}{now:%Y-%m-%d_%H%M}"
    target = destination / name
    work = destination / (name + PARTIAL_SUFFIX)
    shutil.rmtree(work, ignore_errors=True)
    (work / "backups").mkdir(parents=True)
    # Right now, not this morning's copy: what a restore from the drive brings back.
    copy_database(
        backup.db_path, work / "backups" / f"{backup.db_path.stem}-{now:%Y-%m-%d_%H%M}.db"
    )
    copies = backup.backups()
    media = _files(media_dir)
    total = sum(p.stat().st_size for p in [*copies, *media]) or 1
    done = 0
    for copy in copies:
        shutil.copy2(copy, work / "backups" / copy.name)
        done += copy.stat().st_size
        progress(done, total)
    for file in media:
        dest = work / "media" / file.relative_to(media_dir)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(file, dest)
        done += file.stat().st_size
        progress(done, total)
    if target.exists():
        shutil.rmtree(target)
    work.rename(target)
    log.info("Backup exported to %s (%.1f MB)", target, done / 1e6)
    return target


def find_exported_backups(root: Path) -> list[ExportedBackup]:
    """The newest database copy of each backup folder on a drive, newest first."""
    found = []
    try:
        folders = [p for p in root.iterdir() if p.is_dir() and p.name.startswith(EXPORT_PREFIX)]
    except OSError:
        return []
    for folder in folders:
        if folder.name.endswith(PARTIAL_SUFFIX):
            continue
        databases = sorted((folder / "backups").glob("*.db"), key=lambda p: _taken(p.name, p))
        if not databases:
            continue
        media = folder / "media"
        latest = databases[-1]
        found.append(
            ExportedBackup(latest, media if media.is_dir() else None, _taken(latest.name, latest))
        )
    return sorted(found, key=lambda b: b.taken, reverse=True)


def stage_restore(
    backup: DatabaseBackup,
    source: Path,
    user: str,
    media_from: Path | None = None,
    media_dir: Path | None = None,
) -> None:
    """Check ``source`` and leave it ready for the next start. Media files from a drive
    backup are copied now, but only the missing ones: nothing in use is overwritten.
    Raises ``BackupError`` (not a healthy database) or ``OSError``."""
    check_database(source)
    if media_from is not None and media_dir is not None:
        for file in _files(media_from):
            dest = media_dir / file.relative_to(media_from)
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(file, dest)
    backup.backup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, backup.backup_dir / PENDING_DB)
    info = {"source": source.name, "user": user}
    (backup.backup_dir / PENDING_INFO).write_text(json.dumps(info), encoding="utf-8")
    log.info("Restore of %s staged for the next start", source.name)


def apply_pending_restore(backup: DatabaseBackup) -> PendingRestore | None:
    """At startup, before the database is opened: apply a staged restore, if any. A bad
    staged file is dropped (logged) and the current database stays."""
    pending = backup.backup_dir / PENDING_DB
    info_file = backup.backup_dir / PENDING_INFO
    if not pending.exists():
        return None
    try:
        info = json.loads(info_file.read_text(encoding="utf-8")) if info_file.exists() else {}
        backup.restore(pending)
        return PendingRestore(str(info.get("source", pending.name)), str(info.get("user", "")))
    except Exception:  # never stop the kiosk: keep the current database
        log.exception("Staged restore failed; the current database stays")
        return None
    finally:
        pending.unlink(missing_ok=True)
        info_file.unlink(missing_ok=True)
