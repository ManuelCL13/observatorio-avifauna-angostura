import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

from fakes import make_species
from observatorio.data.backup import BackupError, DatabaseBackup, check_database
from observatorio.data.db import Database
from observatorio.data.repositories import SpeciesRepository


class Calendar:
    def __init__(self) -> None:
        self.day = date(2026, 10, 23)

    def __call__(self) -> date:
        return self.day

    def next_day(self) -> None:
        self.day += timedelta(days=1)


@pytest.fixture
def calendar() -> Calendar:
    return Calendar()


def make_backup(db: Database, tmp_path: Path, calendar: Calendar, keep: int = 3) -> DatabaseBackup:
    return DatabaseBackup(db.path, tmp_path / "backups", keep, today=calendar)


def species_keys(path: Path) -> list[str]:
    database = Database(path)
    try:
        return sorted(item.key for item in SpeciesRepository(database).summaries("es"))
    finally:
        database.dispose()


def test_one_copy_a_day_with_the_current_content(
    db: Database, tmp_path: Path, calendar: Calendar
) -> None:
    SpeciesRepository(db).upsert(make_species("tagua"))
    backup = make_backup(db, tmp_path, calendar)

    first = backup.backup_if_due()

    assert first is not None
    assert first.name == "test-2026-10-23.db"
    assert backup.backup_if_due() is None  # already done today
    assert sorted(p.name for p in first.parent.iterdir()) == [first.name]  # one file, no -wal
    assert species_keys(first) == ["tagua"]


def test_only_the_last_copies_are_kept(db: Database, tmp_path: Path, calendar: Calendar) -> None:
    backup = make_backup(db, tmp_path, calendar, keep=3)
    for _ in range(5):
        backup.backup_if_due()
        calendar.next_day()

    assert [p.name for p in backup.backups()] == [
        "test-2026-10-25.db",
        "test-2026-10-26.db",
        "test-2026-10-27.db",
    ]


def test_no_database_yet_means_no_copy(tmp_path: Path, calendar: Calendar) -> None:
    backup = DatabaseBackup(tmp_path / "missing.db", tmp_path / "backups", 7, today=calendar)

    assert backup.backup_if_due() is None
    assert backup.backups() == []


def test_a_failed_copy_never_raises_and_leaves_no_file(
    db: Database, tmp_path: Path, calendar: Calendar
) -> None:
    blocker = tmp_path / "backups"
    blocker.write_text("a file where the folder should be")
    backup = make_backup(db, tmp_path, calendar)

    assert backup.backup_if_due() is None


def test_restore_brings_back_the_old_content_and_keeps_the_current_one(
    db: Database, tmp_path: Path, calendar: Calendar
) -> None:
    repo = SpeciesRepository(db)
    repo.upsert(make_species("tagua"))
    backup = make_backup(db, tmp_path, calendar)
    yesterday = backup.backup_if_due()
    assert yesterday is not None
    repo.upsert(make_species("huala", "Huala", "Great grebe"))  # a later edit
    db.dispose()  # the app is closed during a restore

    safety = backup.restore(yesterday)

    assert species_keys(db.path) == ["tagua"]
    assert safety is not None
    assert species_keys(safety) == ["huala", "tagua"]  # the restore can be undone
    assert safety not in backup.backups()  # never pruned as a daily copy


def test_restore_refuses_a_file_that_is_not_one_of_our_databases(
    db: Database, tmp_path: Path, calendar: Calendar
) -> None:
    SpeciesRepository(db).upsert(make_species("tagua"))
    db.dispose()
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database at all" * 100)
    foreign = tmp_path / "foreign.db"
    with sqlite3.connect(foreign) as conn:
        conn.execute("CREATE TABLE notes (text TEXT)")
    backup = make_backup(db, tmp_path, calendar)

    for bad in (junk, foreign):
        with pytest.raises(BackupError):
            backup.restore(bad)

    assert species_keys(db.path) == ["tagua"]  # untouched


def test_check_database_accepts_a_healthy_copy(db: Database) -> None:
    check_database(db.path)
