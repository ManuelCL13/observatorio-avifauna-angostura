"""Keeps the kiosk app running (RNF-03): a light parent process that relaunches it when
it ends unexpectedly (crash, killed from the Task Manager) with an increasing delay.

Exit code 0 means "closed on purpose" (admin panel, Windows signing out): the supervisor
stops too. ``EXIT_RESTART`` (a restore from the admin panel) relaunches it at once. The app
knows it runs under the supervisor by ``SUPERVISED_ENV``. Started by Windows autostart
(``kiosk/autostart.py``) as ``pythonw -m observatorio.launcher``; it does not import Qt,
so it stays small.
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path

from observatorio.config import PROJECT_ROOT, KioskSettings, LoggingSettings, load_settings

log = logging.getLogger("observatorio.supervisor")

LOG_FILE_NAME = "supervisor.log"
MUTEX_NAME = "Local\\ObservatorioAvifaunaSupervisor"
ERROR_ALREADY_EXISTS = 183
EXIT_ON_PURPOSE = 0
EXIT_RESTART = 75  # the app asks to be started again (e.g. to load a restored database)
SUPERVISED_ENV = "OBSERVATORIO_SUPERVISED"


@dataclass(frozen=True, slots=True)
class RestartPolicy:
    first_delay_s: float
    max_delay_s: float
    stable_run_s: float

    @classmethod
    def from_settings(cls, kiosk: KioskSettings) -> RestartPolicy:
        return cls(kiosk.restart_delay_s, kiosk.restart_max_delay_s, kiosk.stable_run_s)

    def next_delay(self, uptime_s: float, previous_delay_s: float | None) -> float:
        """Delay before relaunching: short after a long run, doubled after each quick crash
        (a crash loop must not hog the CPU nor flood the log)."""
        if previous_delay_s is None or uptime_s >= self.stable_run_s:
            return self.first_delay_s
        return min(previous_delay_s * 2, self.max_delay_s)


def app_command(python: Path | None = None) -> list[str]:
    """The kiosk app, run with the same interpreter as the supervisor (``pythonw`` under
    autostart: no console window)."""
    return [str(python or sys.executable), "-m", "observatorio"]


class Supervisor:
    def __init__(
        self,
        policy: RestartPolicy,
        run_app: Callable[[], int],
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._policy = policy
        self._run_app = run_app
        self._clock = clock
        self._sleep = sleep
        self.launches = 0

    def run(self) -> int:
        delay: float | None = None
        while True:
            self.launches += 1
            log.info("Starting the app (launch #%d)", self.launches)
            started = self._clock()
            code = self._run_app()
            uptime = self._clock() - started
            if code == EXIT_ON_PURPOSE:
                log.info("App closed on purpose after %.0f s; supervisor stops", uptime)
                return 0
            if code == EXIT_RESTART:
                log.info("App asked to be restarted; relaunching now")
                delay = None
                continue
            delay = self._policy.next_delay(uptime, delay)
            log.error(
                "App ended unexpectedly (exit code %d) after %.0f s; relaunching in %.0f s",
                code,
                uptime,
                delay,
            )
            self._sleep(delay)


def _run_subprocess() -> int:
    env = {**os.environ, SUPERVISED_ENV: "1"}
    return subprocess.call(app_command(), cwd=PROJECT_ROOT, env=env)


def _single_instance() -> bool:
    """False if another supervisor is already running (autostart + a manual launch).
    The named mutex is released by Windows when this process ends, even if killed."""
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW(None, False, MUTEX_NAME)  # handle kept until the process exits
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def _setup_logging(settings: LoggingSettings) -> None:
    settings.dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        settings.dir / LOG_FILE_NAME, maxBytes=1024 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if sys.stderr is not None:  # None under pythonw
        root.addHandler(logging.StreamHandler())


def main() -> int:
    settings = load_settings()
    _setup_logging(settings.logging)
    if not _single_instance():
        log.warning("Another supervisor is already running; exiting")
        return 0
    log.info("Supervisor started (python: %s)", sys.executable)
    return Supervisor(RestartPolicy.from_settings(settings.kiosk), _run_subprocess).run()
