"""Application entry point: settings → logging → Qt application → main window."""

from __future__ import annotations

import logging
import platform
import sys

from PySide6.QtWidgets import QApplication

from observatorio import __version__
from observatorio.config import config_file_path, load_settings
from observatorio.logging_setup import setup_logging
from observatorio.services.i18n import I18n
from observatorio.ui.main_window import MainWindow
from observatorio.video.pipeline import VideoPipeline

log = logging.getLogger(__name__)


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

    app = QApplication(argv if argv is not None else sys.argv)
    i18n = I18n(settings.ui.language)
    app.setApplicationName(i18n.t("app.title"))

    pipeline = VideoPipeline(settings.video)
    app.aboutToQuit.connect(pipeline.stop)
    pipeline.start()

    window = MainWindow(i18n, pipeline, debug=settings.debug)
    window.show()

    exit_code = app.exec()
    log.info("Exiting with code %d", exit_code)
    return exit_code
