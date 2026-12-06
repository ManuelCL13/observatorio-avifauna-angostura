"""Backups from the admin panel: export to a drive, find backups on it, staged restore."""

from datetime import date, datetime
from pathlib import Path

import pytest

from fakes import make_species
from observatorio.data.backup import BackupError, DatabaseBackup
from observatorio.data.db import Database
from observatorio.data.repositories import SpeciesRepository
from observatorio.services.backups import (
    PENDING_DB,
    PENDING_INFO,
    apply_pending_restore,
    export_backup,
    find_exported_backups,
    stage_restore,
)

NOW = datetime(2026, 12, 5, 15, 30)


def species_keys(path: Path) -> list[str]:
    database = Database(path)
    try:
        return sorted(item.key for item in SpeciesRepository(database).summaries("es"))
    finally:
        database.dispose()


@pytest.fixture
def backup(db: Database, tmp_path: Path) -> DatabaseBackup:
    return DatabaseBackup(db.path, tmp_path / "backups", 7, today=lambda: date(2026, 12, 5))


@pytest.fixture
def media(tmp_path: Path) -> Path:
    root = tmp_path / "media"
    (root / "photos").mkdir(parents=True)
    (root / "photos" / "tagua.jpg").write_bytes(b"photo" * 100)
    (root / "videos").mkdir()
    (root / "videos" / "contingencia.mp4").write_bytes(b"video" * 1000)
    return root


def test_back_up_now_refreshes_todays_copy(db: Database, backup: DatabaseBackup) -> None:
    repo = SpeciesRepository(db)
    repo.upsert(make_species("tagua"))
    morning = backup.backup_if_due()
    repo.upsert(make_species("huala", "Huala", "Great grebe"))

    now = backup.backup_now()

    assert now == morning
    assert now is not None
    assert species_keys(now) == ["huala", "tagua"]
    assert backup.backups() == [now]


def test_export_takes_copies_the_current_data_and_the_media(
    db: Database, backup: DatabaseBackup, media: Path, tmp_path: Path
) -> None:
    SpeciesRepository(db).upsert(make_species("tagua"))
    backup.backup_if_due()
    drive = tmp_path / "pendrive"
    drive.mkdir()
    steps: list[tuple[int, int]] = []

    folder = export_backup(
        backup, media, drive, NOW, lambda done, total: steps.append((done, total))
    )

    assert folder == drive / "observatorio-respaldo-2026-12-05_1530"
    assert sorted(p.name for p in drive.iterdir()) == [folder.name]  # no ".parcial" left
    assert sorted(p.name for p in (folder / "backups").iterdir()) == [
        "test-2026-12-05.db",
        "test-2026-12-05_1530.db",  # the data right now
    ]
    assert (folder / "media" / "videos" / "contingencia.mp4").read_bytes() == b"video" * 1000
    assert not list(folder.rglob("config.toml"))
    assert steps and steps[-1][0] == steps[-1][1]  # progress reaches 100 %


def test_backups_on_a_drive_are_found_newest_first(
    backup: DatabaseBackup, media: Path, tmp_path: Path
) -> None:
    drive = tmp_path / "pendrive"
    drive.mkdir()
    older = export_backup(backup, media, drive, datetime(2026, 11, 2, 9, 0))
    newer = export_backup(backup, media, drive, NOW)
    (drive / "observatorio-respaldo-2026-12-06_1000.parcial" / "backups").mkdir(parents=True)
    (drive / "Fotos de vacaciones").mkdir()

    found = find_exported_backups(drive)

    assert [b.database.parent.parent for b in found] == [newer, older]
    assert found[0].taken == NOW
    assert found[0].media == newer / "media"


def test_staged_restore_is_applied_at_the_next_start(
    db: Database, backup: DatabaseBackup, media: Path, tmp_path: Path
) -> None:
    repo = SpeciesRepository(db)
    repo.upsert(make_species("tagua"))
    drive = tmp_path / "pendrive"
    drive.mkdir()
    export_backup(backup, media, drive, NOW)
    exported = find_exported_backups(drive)[0]
    repo.upsert(make_species("huala", "Huala", "Great grebe"))  # a later edit
    (media / "photos" / "tagua.jpg").write_bytes(b"edited")  # in use: never overwritten
    (media / "videos" / "contingencia.mp4").unlink()  # lost: comes back from the drive

    stage_restore(backup, exported.database, "ana", exported.media, media)
    assert species_keys(db.path) == ["huala", "tagua"]  # nothing changes until restart
    db.dispose()  # the program closes
    restored = apply_pending_restore(backup)

    assert restored is not None
    assert (restored.user, restored.source) == ("ana", exported.database.name)
    assert species_keys(db.path) == ["tagua"]
    assert species_keys(backup.safety_copies()[-1]) == ["huala", "tagua"]  # can be undone
    assert (media / "photos" / "tagua.jpg").read_bytes() == b"edited"
    assert (media / "videos" / "contingencia.mp4").exists()
    assert not (backup.backup_dir / PENDING_DB).exists()
    assert not (backup.backup_dir / PENDING_INFO).exists()
    assert apply_pending_restore(backup) is None  # only once


def test_a_file_that_is_not_our_database_is_never_staged(
    backup: DatabaseBackup, tmp_path: Path
) -> None:
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database" * 100)

    with pytest.raises(BackupError):
        stage_restore(backup, junk, "ana")

    assert not (backup.backup_dir / PENDING_DB).exists()


def test_a_damaged_staged_restore_keeps_the_current_database(
    db: Database, backup: DatabaseBackup
) -> None:
    SpeciesRepository(db).upsert(make_species("tagua"))
    db.dispose()
    backup.backup_dir.mkdir(parents=True)
    (backup.backup_dir / PENDING_DB).write_bytes(b"damaged" * 100)

    assert apply_pending_restore(backup) is None
    assert species_keys(db.path) == ["tagua"]
    assert not (backup.backup_dir / PENDING_DB).exists()  # not retried on every start
