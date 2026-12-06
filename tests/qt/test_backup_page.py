"""Backups page of the admin panel: back up now, copy to a USB drive, restore."""

import dataclasses
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QPushButton
from pytestqt.qtbot import QtBot
from test_admin_panel import (  # noqa: F401 (fixtures)
    admin_ctx,
    click,
    default_video,
    log_in,
    page,
    picker,
    texts,
    visible,
)

from observatorio.core.now_on_screen import NowOnScreen
from observatorio.data.backup import DatabaseBackup
from observatorio.data.db import Database
from observatorio.services.backups import PENDING_DB, PENDING_INFO, RemovableDrive
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import BACKUP
from observatorio.ui.console.console_panel import ConsolePanel
from observatorio.ui.console.views import ConsoleContext
from observatorio.ui.theme.fonts import load_brand_fonts
from observatorio.ui.theme.stylesheet import build_stylesheet

WAIT_MS = 5000


class Drives:
    """Stands in for the USB drive detection: the test plugs drives in and out."""

    def __init__(self) -> None:
        self.plugged: list[RemovableDrive] = []

    def __call__(self) -> list[RemovableDrive]:
        return list(self.plugged)


class Restarts:
    def __init__(self) -> None:
        self.count = 0

    def __call__(self) -> None:
        self.count += 1


@pytest.fixture
def drives() -> Drives:
    return Drives()


@pytest.fixture
def restarts() -> Restarts:
    return Restarts()


@pytest.fixture
def backup(db: Database, tmp_path: Path) -> DatabaseBackup:
    return DatabaseBackup(db.path, tmp_path / "backups", 7, today=lambda: date(2026, 12, 5))


@pytest.fixture
def ctx(
    admin_ctx: AdminContext,  # noqa: F811 (fixture from test_admin_panel)
    backup: DatabaseBackup,
    drives: Drives,
    restarts: Restarts,
) -> AdminContext:
    return dataclasses.replace(admin_ctx, backup=backup, find_drives=drives, restart_app=restarts)


@pytest.fixture
def panel(qtbot: QtBot, ctx: AdminContext) -> Iterator[ConsolePanel]:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    load_brand_fonts()
    app.setStyleSheet(build_stylesheet())
    console = ConsolePanel(
        ConsoleContext(
            state=ctx.state,
            species=ctx.species,
            media=ctx.media,
            audio=ctx.audio,
            now_on_screen=NowOnScreen(hold_s=60),
            sightings_today=list,
            quiz=ctx.quiz,
            questions_per_game=3,
        ),
        ctx,
    )
    qtbot.addWidget(console)
    console.resize(780, 560)
    console.show()
    log_in(qtbot, console, ctx)
    click(qtbot, console, "go:backup")
    assert page(console) == BACKUP
    yield console
    if console.admin is not None:
        worker = console.admin.pages[BACKUP].worker  # type: ignore[attr-defined]
        if worker is not None:
            worker.wait()
        console.admin.close_panel()
    app.setStyleSheet("")


def wait_idle(qtbot: QtBot, panel: ConsolePanel) -> None:
    assert panel.admin is not None
    backup_page = panel.admin.pages[BACKUP]
    qtbot.waitUntil(lambda: backup_page.worker is None, timeout=WAIT_MS)  # type: ignore[attr-defined]


def test_without_a_drive_the_copy_button_is_off_and_says_why(panel: ConsolePanel) -> None:
    assert not visible(panel, QPushButton, "export").isEnabled()
    assert "Conecta un pendrive para copiar los respaldos o para restaurar desde él." in texts(
        panel
    )


def test_back_up_now_makes_todays_copy_and_records_it(
    qtbot: QtBot, panel: ConsolePanel, ctx: AdminContext, backup: DatabaseBackup
) -> None:
    click(qtbot, panel, "backupNow")
    wait_idle(qtbot, panel)

    assert [p.name for p in backup.backups()] == ["test-2026-12-05.db"]
    assert any(text.startswith("Listo: la copia de hoy quedó al día") for text in texts(panel))
    assert ctx.audit_log.recent(1)[0].action == "backup.now"
    visible(panel, QPushButton, "restore:test-2026-12-05.db")  # and it can be restored


def test_a_plugged_drive_receives_the_backup_and_offers_it_back(
    qtbot: QtBot, panel: ConsolePanel, ctx: AdminContext, drives: Drives, tmp_path: Path
) -> None:
    root = tmp_path / "pendrive"
    root.mkdir()
    drives.plugged.append(RemovableDrive(root, "KINGSTON", 8_000_000_000))
    qtbot.waitUntil(lambda: visible(panel, QPushButton, "export").isEnabled(), timeout=WAIT_MS)

    click(qtbot, panel, "export")
    wait_idle(qtbot, panel)

    folders = [p for p in root.iterdir() if p.name.startswith("observatorio-respaldo-")]
    assert len(folders) == 1
    assert any(text.startswith("Listo: respaldo copiado en") for text in texts(panel))
    assert ctx.audit_log.recent(1)[0].action == "backup.export"
    visible(panel, QPushButton, f"restore:{folders[0].name}")


def test_restore_asks_twice_then_stages_it_and_restarts(
    qtbot: QtBot,
    panel: ConsolePanel,
    backup: DatabaseBackup,
    restarts: Restarts,
) -> None:
    click(qtbot, panel, "backupNow")
    wait_idle(qtbot, panel)
    name = "restore:test-2026-12-05.db"

    click(qtbot, panel, name)
    assert not (backup.backup_dir / PENDING_DB).exists()  # first tap only asks
    click(qtbot, panel, name)
    wait_idle(qtbot, panel)

    assert (backup.backup_dir / PENDING_DB).exists()
    assert (backup.backup_dir / PENDING_INFO).exists()
    assert any(text.startswith("Listo. El programa se reinicia") for text in texts(panel))
    qtbot.waitUntil(lambda: restarts.count == 1, timeout=WAIT_MS)
