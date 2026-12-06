import sys
import uuid
from pathlib import Path

import pytest

from observatorio.launcher.supervisor import (
    EXIT_RESTART,
    RestartPolicy,
    Supervisor,
    app_command,
)

POLICY = RestartPolicy(first_delay_s=2.0, max_delay_s=10.0, stable_run_s=60.0)


def test_restart_delay_doubles_on_quick_crashes_and_resets_after_a_long_run() -> None:
    assert POLICY.next_delay(uptime_s=1, previous_delay_s=None) == 2.0
    assert POLICY.next_delay(uptime_s=1, previous_delay_s=2.0) == 4.0
    assert POLICY.next_delay(uptime_s=1, previous_delay_s=8.0) == 10.0  # capped
    assert POLICY.next_delay(uptime_s=3600, previous_delay_s=10.0) == 2.0


class FakeApp:
    """Each launch "runs" for the given seconds and ends with the given exit code."""

    def __init__(self, runs: list[tuple[float, int]]) -> None:
        self.runs = runs
        self.now = 0.0
        self.sleeps: list[float] = []

    def run(self) -> int:
        seconds, code = self.runs.pop(0)
        self.now += seconds
        return code

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_relaunches_after_unexpected_exits_until_closed_on_purpose() -> None:
    app = FakeApp([(5, 1), (5, 3221225477), (600, 1), (30, 0)])
    supervisor = Supervisor(POLICY, app.run, clock=lambda: app.now, sleep=app.sleep)

    assert supervisor.run() == 0
    assert supervisor.launches == 4
    assert app.sleeps == [2.0, 4.0, 2.0]  # the long run resets the backoff


def test_a_clean_exit_stops_the_supervisor_without_relaunch() -> None:
    app = FakeApp([(10, 0)])
    supervisor = Supervisor(POLICY, app.run, clock=lambda: app.now, sleep=app.sleep)

    assert supervisor.run() == 0
    assert supervisor.launches == 1
    assert app.sleeps == []


def test_a_restart_request_relaunches_at_once() -> None:
    app = FakeApp([(5, 1), (30, EXIT_RESTART), (10, 0)])
    supervisor = Supervisor(POLICY, app.run, clock=lambda: app.now, sleep=app.sleep)

    assert supervisor.run() == 0
    assert supervisor.launches == 3
    assert app.sleeps == [2.0]  # only after the crash, not after the restart


def test_app_command_runs_the_package_with_the_same_interpreter() -> None:
    assert app_command(Path("C:/env/pythonw.exe")) == ["C:\\env\\pythonw.exe", "-m", "observatorio"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_autostart_install_status_and_uninstall() -> None:
    import winreg

    from observatorio.kiosk import autostart

    key = rf"Software\ObservatorioTests\{uuid.uuid4().hex}"  # never the real Run key
    try:
        assert autostart.installed_command(key) is None
        autostart.install('"C:\\a b\\pythonw.exe" -m observatorio.launcher', key)
        assert autostart.installed_command(key) == '"C:\\a b\\pythonw.exe" -m observatorio.launcher'
        assert autostart.uninstall(key) is True
        assert autostart.installed_command(key) is None
        assert autostart.uninstall(key) is False
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\ObservatorioTests")


def test_supervisor_command_prefers_pythonw_and_quotes_the_path(tmp_path: Path) -> None:
    from observatorio.kiosk.autostart import supervisor_command

    folder = tmp_path / "con espacios"
    folder.mkdir()
    (folder / "python.exe").touch()
    assert supervisor_command(folder / "python.exe") == (
        f'"{folder / "python.exe"}" -m observatorio.launcher'
    )
    (folder / "pythonw.exe").touch()
    assert supervisor_command(folder / "python.exe") == (
        f'"{folder / "pythonw.exe"}" -m observatorio.launcher'
    )
