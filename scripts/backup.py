"""Respaldos de la base de datos (la app ya hace una copia diaria sola al iniciar).

    uv run python scripts/backup.py list                # copias disponibles
    uv run python scripts/backup.py now                 # copia de hoy, si aún no existe
    uv run python scripts/backup.py export E:\\         # copias + fotos/cantos/videos al pendrive
    uv run python scripts/backup.py restore 2026-10-22  # vuelve a esa copia (programa cerrado)
    uv run python scripts/backup.py restore <ruta a un .db exportado>

Las copias quedan en ``data.backup_dir`` (``data/backups``). ``restore`` guarda antes la
base actual como ``antes-de-restaurar-<fecha>.db``, así que se puede deshacer. Nunca copia
``config.toml``: tiene la clave de la cámara.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date
from pathlib import Path

from PySide6.QtCore import QLockFile

from observatorio.app import INSTANCE_LOCK_NAME
from observatorio.config import Settings, load_settings
from observatorio.data.backup import BackupError, DatabaseBackup


def app_is_running(settings: Settings) -> bool:
    lock = QLockFile(str(settings.logging.dir / INSTANCE_LOCK_NAME))
    if lock.tryLock(0):
        lock.unlock()
        return False
    return True


def find_backup(backup: DatabaseBackup, which: str) -> Path:
    """``which`` = a date (YYYY-MM-DD) of a daily copy, or a path to a .db file."""
    try:
        day = date.fromisoformat(which)
    except ValueError:
        return Path(which)
    return backup.backup_dir / f"{backup.db_path.stem}-{day.isoformat()}.db"


def export(backup: DatabaseBackup, media_dir: Path, destination: Path) -> Path:
    target = destination / f"observatorio-respaldo-{date.today().isoformat()}"
    (target / "backups").mkdir(parents=True, exist_ok=True)
    for copy in backup.backups():
        shutil.copy2(copy, target / "backups" / copy.name)
    if media_dir.is_dir():
        shutil.copytree(media_dir, target / "media", dirs_exist_ok=True)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="copias disponibles")
    sub.add_parser("now", help="copia de hoy, si aún no existe")
    export_parser = sub.add_parser("export", help="copias + medios a otra carpeta o pendrive")
    export_parser.add_argument("destination", type=Path)
    restore_parser = sub.add_parser("restore", help="vuelve a una copia (programa cerrado)")
    restore_parser.add_argument("backup", help="fecha AAAA-MM-DD o ruta a un archivo .db")
    args = parser.parse_args()

    settings = load_settings()
    backup = DatabaseBackup(
        settings.data.db_path, settings.data.backup_dir, settings.data.backup_keep
    )

    if args.action == "list":
        copies = backup.backups()
        for copy in copies:
            print(f"{copy.name}  ({copy.stat().st_size / 1024:.0f} KB)")
        if not copies:
            print(f"No hay copias en {backup.backup_dir}")
        return 0

    if args.action == "now":
        made = backup.backup_if_due()
        print(f"Copia creada: {made}" if made else "La copia de hoy ya existe (o no hay base).")
        return 0

    if args.action == "export":
        if not args.destination.is_dir():
            print(f"No existe la carpeta {args.destination}", file=sys.stderr)
            return 1
        backup.backup_if_due()  # the export always carries today's state
        target = export(backup, settings.data.media_dir, args.destination)
        print(f"Respaldo exportado a {target}")
        return 0

    # restore
    if app_is_running(settings):
        print("Cierre primero el programa (panel admin → Cerrar el programa).", file=sys.stderr)
        return 1
    source = find_backup(backup, args.backup)
    if not source.is_file():
        print(f"No existe la copia {source}", file=sys.stderr)
        return 1
    try:
        safety = backup.restore(source)
    except BackupError as error:
        print(f"La copia no sirve, no se cambió nada: {error}", file=sys.stderr)
        return 1
    print(f"Base restaurada desde {source.name}.")
    if safety is not None:
        print(f"La base anterior quedó en {safety} (para deshacer: restore con esa ruta).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
