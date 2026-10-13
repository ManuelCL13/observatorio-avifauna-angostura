"""Arranque automático del kiosco al iniciar sesión en Windows (Fase 8).

    uv run python scripts/autostart.py install     # la app se abre sola al iniciar sesión
    uv run python scripts/autostart.py uninstall   # vuelve a la normalidad
    uv run python scripts/autostart.py status
    uv run python scripts/autostart.py start       # lo lanza ahora, como al iniciar sesión

Solo afecta al usuario de Windows actual y no requiere permisos de administrador. Lo que
se ejecuta es el supervisor, que vuelve a abrir la app si se cierra inesperadamente.
"""

from __future__ import annotations

import argparse
import subprocess
import sys

from observatorio.config import PROJECT_ROOT
from observatorio.kiosk import autostart


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["install", "uninstall", "status", "start"])
    action = parser.parse_args().action
    if sys.platform != "win32":
        print("El arranque automático solo existe en Windows.", file=sys.stderr)
        return 1

    command = autostart.supervisor_command()
    if action == "install":
        autostart.install(command)
        print(f"Instalado. Al iniciar sesión se ejecutará:\n  {command}")
        print("Para quitarlo: uv run python scripts/autostart.py uninstall")
    elif action == "uninstall":
        removed = autostart.uninstall()
        print("Quitado." if removed else "No estaba instalado.")
    elif action == "status":
        current = autostart.installed_command()
        print(f"Instalado:\n  {current}" if current else "No instalado.")
    else:
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(command, cwd=PROJECT_ROOT, creationflags=flags)
        print("Supervisor lanzado; la app se abrirá en unos segundos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
