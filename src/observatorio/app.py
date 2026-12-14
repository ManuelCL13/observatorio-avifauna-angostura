"""Application entry point: settings → logging → Qt application → main window."""

from __future__ import annotations

import logging
import os
import platform
import sys
from collections.abc import MutableMapping
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLockFile, QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtWidgets import QApplication

from observatorio import __version__
from observatorio.config import config_file_path, load_settings
from observatorio.core.admin_session import AdminSession
from observatorio.core.health import HealthLog
from observatorio.core.inactivity import InactivityWatcher
from observatorio.core.now_on_screen import NowOnScreen
from observatorio.core.state import AppState
from observatorio.data.backup import DatabaseBackup
from observatorio.data.db import Database
from observatorio.data.repositories import (
    AdminUserRepository,
    AuditRepository,
    QuizRepository,
    SettingsRepository,
    SightingRepository,
    SpeciesRepository,
)
from observatorio.data.seed import load_seed, seed_if_empty
from observatorio.kiosk.keyboard_hook import KeyboardHook
from observatorio.launcher.supervisor import EXIT_RESTART, SUPERVISED_ENV
from observatorio.logging_setup import setup_logging
from observatorio.services.announcements import DetectionAnnouncements
from observatorio.services.audio import AudioService
from observatorio.services.auth import AuthService
from observatorio.services.backups import apply_pending_restore
from observatorio.services.contingency import ContingencyVideo
from observatorio.services.i18n import I18n
from observatorio.services.media_store import MediaStore
from observatorio.services.screen_layout import ScreenLayout
from observatorio.services.speech import PiperEngine, SpeechCache, SpeechService
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.console.console_panel import ConsolePanel
from observatorio.ui.console.views import ConsoleContext
from observatorio.ui.screen_manager import (
    SIMULATE_SINGLE_SCREEN_KEY,
    DisplayMode,
    ScreenManager,
)
from observatorio.ui.theme.fonts import load_brand_fonts
from observatorio.ui.theme.stylesheet import build_stylesheet
from observatorio.ui.video_panel import VideoPanel
from observatorio.video.frame_slot import SourceKind
from observatorio.video.pipeline import VideoPipeline
from observatorio.vision.pipeline import VisionPipeline

log = logging.getLogger(__name__)

INSTANCE_LOCK_NAME = "observatorio.lock"
BACKUP_CHECK_INTERVAL_MS = 60 * 60 * 1000
# A restart without the supervisor launches the new copy before this one ends: it waits
# this long for the single-instance lock instead of exiting at once.
RESTART_ENV = "OBSERVATORIO_RESTARTED"
RESTART_LOCK_WAIT_MS = 30_000
# Set by opencv-python's Linux wheels on `import cv2`, pointing at their bundled Qt 5.
OPENCV_QT_VARS = ("QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_FONTDIR")


def drop_opencv_qt_overrides(environ: MutableMapping[str, str] = os.environ) -> list[str]:
    """Undo cv2's Qt overrides so PySide6 (Qt 6) uses its own plugins and fonts (Linux)."""
    dropped = []
    for var in OPENCV_QT_VARS:
        parts = environ.get(var, "").replace("\\", "/").split("/")
        if "cv2" in parts:
            del environ[var]
            dropped.append(var)
    return dropped


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    setup_logging(settings.logging)

    config_file = config_file_path()
    log.info("Observatorio v%s on %s, Python %s", __version__, platform.platform(), sys.version)
    if config_file.exists():
        log.info("Config: %s", config_file)
    else:
        log.warning("Config file %s not found; using defaults", config_file)
    log.info(
        "video.source=%s vision.backend=%s vision.device=%s kiosk=%s",
        settings.video.source,
        settings.vision.backend,
        settings.vision.device,
        settings.kiosk.enabled,
    )

    if dropped := drop_opencv_qt_overrides():
        log.info("Ignoring OpenCV's Qt settings: %s", ", ".join(dropped))
    app = QApplication(argv if argv is not None else sys.argv)
    # One kiosk at a time (autostart + a manual launch would fight over camera and screens).
    # Qt detects the lock of a killed process as stale, so a relaunch is never blocked.
    instance_lock = QLockFile(str(settings.logging.dir / INSTANCE_LOCK_NAME))
    restarted = os.environ.pop(RESTART_ENV, None) is not None
    if not instance_lock.tryLock(RESTART_LOCK_WAIT_MS if restarted else 0):
        log.warning("The app is already running; exiting")
        return 0  # on purpose: the supervisor must not relaunch it
    state = AppState(I18n(settings.ui.language), settings.ui.language)
    app.setApplicationName(state.i18n.t("app.title"))
    # The console is always light (brand colours). With Windows in dark mode, dialogs (the
    # admin file picker) would get a dark background under the console's dark text.
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    load_brand_fonts()  # before the stylesheet, which names the brand font
    app.setStyleSheet(build_stylesheet())

    db = Database(settings.data.db_path)
    backup = DatabaseBackup(
        settings.data.db_path, settings.data.backup_dir, settings.data.backup_keep
    )
    restored = apply_pending_restore(backup)  # staged in the admin panel, before restarting
    backup.backup_if_due()  # before migrating, so a failed upgrade can be undone
    db.migrate()
    if restored is not None and restored.user:
        AuditRepository(db).record(restored.user, "backup.restore", restored.source, datetime.now())
    # The park PC may stay on for days: check again every hour (one copy per day).
    backup_timer = QTimer(app)
    backup_timer.setInterval(BACKUP_CHECK_INTERVAL_MS)
    backup_timer.timeout.connect(backup.backup_if_due)
    backup_timer.start()
    species = SpeciesRepository(db)
    quiz = QuizRepository(db)
    media = MediaStore(settings.data.media_dir)
    seed_if_empty(load_seed(), species, quiz, media)

    video = VideoPipeline(settings.video)
    # The admin panel may have chosen another contingency video (applies without restart).
    contingency = ContingencyVideo(SettingsRepository(db), media, settings.video.contingency_path)
    video.set_contingency_path(contingency.path())
    contingency.changed.connect(video.set_contingency_path)
    vision = VisionPipeline(
        settings.vision, settings.sightings, video.active_frame, SightingRepository(db)
    )

    keyboard_hook = KeyboardHook() if settings.kiosk.enabled else None

    def shutdown() -> None:
        if keyboard_hook is not None:
            keyboard_hook.stop()
        vision.stop()  # consumer first, then the producers it reads from
        video.stop()
        db.dispose()

    app.aboutToQuit.connect(shutdown)
    video.start()
    vision.start()

    def quit_app() -> None:
        log.info("Program closed from the admin panel")
        app.exit(0)  # exit code 0: the supervisor does not relaunch it

    def restart_app() -> None:
        """Start again (to load a restored database): the supervisor relaunches on
        EXIT_RESTART; without it, this process launches its own successor first."""
        if os.environ.get(SUPERVISED_ENV):
            log.info("Restarting (supervisor)")
            app.exit(EXIT_RESTART)
            return
        process = QProcess()
        process.setProgram(sys.executable)
        process.setArguments(["-m", "observatorio", *sys.argv[1:]])
        process.setWorkingDirectory(str(Path.cwd()))
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert(RESTART_ENV, "1")
        process.setProcessEnvironment(environment)
        if not process.startDetached():
            log.error("Could not restart the program; it stays open")
            return
        log.info("Restarting (new process)")
        app.exit(0)

    def camera_status() -> str:
        """For the admin panel (texts in admin.status.camera.*)."""
        if video.connecting:
            return "connecting"
        if video.active_source is SourceKind.CONTINGENCY:
            return "contingency"
        return "mock" if settings.video.source == "mock" else "live"

    audio = AudioService()
    speech: SpeechService | None = None
    if settings.speech.enabled:
        engine = PiperEngine(settings.speech.voices, settings.speech.threads)
        if engine.languages():
            cache = SpeechCache(settings.speech.cache_dir, settings.speech.cache_max_files)
            speech = SpeechService(engine, cache, audio)
            speech.start()
            app.aboutToQuit.connect(speech.shutdown)
    screen_layout = ScreenLayout(SettingsRepository(db))  # console/video screens swap (admin)
    now_on_screen = NowOnScreen(settings.ui.now_on_screen_hold_s)
    vision.detections_changed.connect(now_on_screen.update)
    announcements = None
    if speech is not None:
        announcements = DetectionAnnouncements(
            SettingsRepository(db),
            state,
            speech,
            audio,
            species,
            now_on_screen,
            settings.speech.announce_cooldown_s,
        )
    console = ConsolePanel(
        ConsoleContext(
            state=state,
            species=species,
            media=media,
            audio=audio,
            now_on_screen=now_on_screen,
            sightings_today=vision.registry.today,
            quiz=quiz,
            questions_per_game=settings.quiz.questions_per_game,
            speech=speech,
        ),
        AdminContext(
            state=state,
            session=AdminSession(),
            auth=AuthService(AdminUserRepository(db), settings.admin),
            species=species,
            quiz=quiz,
            media=media,
            audio=audio,
            audit_log=AuditRepository(db),
            contingency=contingency,
            quit_app=quit_app,
            screens=screen_layout,
            backup=backup,
            restart_app=restart_app,
            announcements=announcements,
            announce_cooldown_min=round(settings.speech.announce_cooldown_s / 60),
            camera_status=camera_status,
        ),
    )
    vision.sightings_changed.connect(console.on_sightings_changed)
    if announcements is not None:
        announcements.busy = lambda: console.in_admin  # never while the admin panel is open
    inactivity = InactivityWatcher(settings.ui.inactivity_s)
    inactivity.timed_out.connect(console.reset)
    if speech is not None:  # someone listening is not idle
        speech.speaking_changed.connect(inactivity.set_paused)
    inactivity.start()

    video_panel = VideoPanel(
        state,
        video,
        vision,
        species,
        debug=settings.debug,
        box_max_age_s=settings.vision.box_max_age_s,
        max_boxes_per_species=settings.vision.max_boxes_per_species,
    )
    video_panel.species_tapped.connect(console.open_species)  # tap a bird on the video
    health = HealthLog(
        settings.logging.health_interval_s,
        display_fps=video_panel.video_view.display_fps,
        inference_fps=vision.inference_fps,
        source=lambda: str(video.active_source),
    )
    health.start()
    screens = ScreenManager(
        video_panel,
        console,
        state.i18n.t("app.title"),
        settings.ui.touch_screen_name,
        debug=settings.debug,
        kiosk=settings.kiosk.enabled,
        swapped=lambda: screen_layout.swapped,
        full_screen=settings.ui.start_fullscreen,
    )
    screen_layout.changed.connect(screens.apply_current)
    # Windows signing out or shutting down: let it close the kiosk windows.
    app.commitDataRequest.connect(lambda _manager: screens.unlock())
    if settings.debug:
        video_panel.add_hud_line(
            lambda: state.i18n.t(
                "hud.screens.forced" if screens.force_single_screen else "hud.screens.hint",
                key=SIMULATE_SINGLE_SCREEN_KEY,
            )
        )
    console.admin_mode_changed.connect(screens.set_console_only)
    screens.mode_changed.connect(
        lambda mode: console.set_side_panel_allowed(mode == DisplayMode.DUAL)
    )
    screens.apply_current()  # and again by itself whenever a monitor is (un)plugged
    if keyboard_hook is not None:
        keyboard_hook.start()

    exit_code = app.exec()
    log.info("Exiting with code %d", exit_code)
    return exit_code
