"""Start the kiosk when the Windows user signs in: a value in the user's ``Run`` registry
key (``HKCU``, no administrator rights needed) that launches the supervisor.

Installed and removed on purpose with ``scripts/autostart.py``; the app never touches it.
"""

from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "ObservatorioAvifauna"


def supervisor_command(python: Path | None = None) -> str:
    """``pythonw`` (no console window) from the project's environment running the
    supervisor. Paths are quoted: the project folder may contain spaces."""
    exe = Path(python or sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return f'"{pythonw if pythonw.exists() else exe}" -m observatorio.launcher'


def install(command: str, key_path: str = RUN_KEY, name: str = VALUE_NAME) -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)


def uninstall(key_path: str = RUN_KEY, name: str = VALUE_NAME) -> bool:
    """Remove the entry; False if it was not installed."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
    except FileNotFoundError:
        return False
    return True


def installed_command(key_path: str = RUN_KEY, name: str = VALUE_NAME) -> str | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _type = winreg.QueryValueEx(key, name)
    except FileNotFoundError:
        return None
    return str(value)
