"""Temporary single window (Phases 0 to 5). Replaced by ScreenManager + Wall/Console windows
in Phase 6."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QMainWindow

from observatorio.services.i18n import I18n
from observatorio.ui.widgets.video_view import VideoView
from observatorio.video.failover import SourceKind
from observatorio.video.pipeline import VideoPipeline

INITIAL_SIZE = (1280, 720)
HUD_REFRESH_MS = 500
SIMULATE_OUTAGE_KEY = "F9"


class MainWindow(QMainWindow):
    def __init__(self, i18n: I18n, pipeline: VideoPipeline, debug: bool) -> None:
        super().__init__()
        self._i18n = i18n
        self._pipeline = pipeline
        self.setWindowTitle(i18n.t("app.title"))
        self.resize(*INITIAL_SIZE)

        self.video_view = VideoView(pipeline.active_frame)
        self.setCentralWidget(self.video_view)

        if debug:
            shortcut = QShortcut(QKeySequence(SIMULATE_OUTAGE_KEY), self)
            shortcut.activated.connect(self.toggle_simulated_outage)
            self._hud_timer = QTimer(self)
            self._hud_timer.setInterval(HUD_REFRESH_MS)
            self._hud_timer.timeout.connect(self.refresh_hud)
            self._hud_timer.start()
            pipeline.source_changed.connect(self.refresh_hud)
            self.refresh_hud()

    def toggle_simulated_outage(self) -> None:
        self._pipeline.simulate_outage(not self._pipeline.outage_simulated)
        self.refresh_hud()

    def refresh_hud(self) -> None:
        t = self._i18n.t
        source_key = (
            "hud.source.live"
            if self._pipeline.active_source is SourceKind.LIVE
            else "hud.source.contingency"
        )
        outage_key = "hud.outage.on" if self._pipeline.outage_simulated else "hud.outage.hint"
        self.video_view.set_hud_lines(
            [
                t(source_key),
                t("hud.fps", fps=self.video_view.display_fps()),
                t(outage_key, key=SIMULATE_OUTAGE_KEY),
            ]
        )
