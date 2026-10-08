"""Temporary single window (Phases 0 to 5). Replaced by ScreenManager + Wall/Console windows
in Phase 6."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QMainWindow

from observatorio.services.i18n import I18n
from observatorio.ui.widgets.video_view import Overlay, OverlayBox, VideoView
from observatorio.video.failover import SourceKind
from observatorio.video.pipeline import VideoPipeline
from observatorio.vision.detector import Detection, DetectionResult
from observatorio.vision.inference_worker import InferenceStatus
from observatorio.vision.pipeline import VisionPipeline

INITIAL_SIZE = (1280, 720)
HUD_REFRESH_MS = 500
SIMULATE_OUTAGE_KEY = "F9"


class MainWindow(QMainWindow):
    def __init__(
        self,
        i18n: I18n,
        video: VideoPipeline,
        vision: VisionPipeline,
        debug: bool,
        box_max_age_s: float,
    ) -> None:
        super().__init__()
        self._i18n = i18n
        self._video = video
        self._vision = vision
        self._debug = debug
        self.setWindowTitle(i18n.t("app.title"))
        self.resize(*INITIAL_SIZE)

        self.video_view = VideoView(video.active_frame, box_max_age_s)
        self.setCentralWidget(self.video_view)
        vision.detections_changed.connect(self.show_detections)

        if debug:
            shortcut = QShortcut(QKeySequence(SIMULATE_OUTAGE_KEY), self)
            shortcut.activated.connect(self.toggle_simulated_outage)
            self._hud_timer = QTimer(self)
            self._hud_timer.setInterval(HUD_REFRESH_MS)
            self._hud_timer.timeout.connect(self.refresh_hud)
            self._hud_timer.start()
            video.source_changed.connect(self.refresh_hud)
            vision.status_changed.connect(self.refresh_hud)
            self.refresh_hud()

    def label_for(self, detection: Detection) -> str:
        key = f"vision.class.{detection.class_name}"
        name = self._i18n.t(key) if self._i18n.has(key) else detection.class_name
        if not self._debug:
            return name
        track = f" #{detection.track_id}" if detection.track_id is not None else ""
        return f"{name} {detection.conf:.0%}{track}"

    def show_detections(self, result: DetectionResult) -> None:
        boxes = [OverlayBox(d.x1, d.y1, d.x2, d.y2, self.label_for(d)) for d in result.detections]
        self.video_view.set_overlay(Overlay(result.frame_timestamp, boxes))

    def toggle_simulated_outage(self) -> None:
        self._video.simulate_outage(not self._video.outage_simulated)
        self.refresh_hud()

    def refresh_hud(self) -> None:
        t = self._i18n.t
        live = self._video.active_source is SourceKind.LIVE
        outage_key = "hud.outage.on" if self._video.outage_simulated else "hud.outage.hint"
        self.video_view.set_hud_lines(
            [
                t("hud.source.live" if live else "hud.source.contingency"),
                t("hud.fps", fps=self.video_view.display_fps()),
                self._ai_status_line(live),
                t(
                    "hud.birds",
                    now=len(self.video_view.visible_boxes()),
                    today=len(self._vision.registry.today()),
                ),
                t(outage_key, key=SIMULATE_OUTAGE_KEY),
            ]
        )

    def _ai_status_line(self, live: bool) -> str:
        t = self._i18n.t
        status = self._vision.status
        if status is InferenceStatus.LOADING:
            return t("hud.ai.loading")
        if status is InferenceStatus.ERROR:
            return t("hud.ai.error")
        if not live:
            return t("hud.ai.paused")
        result = self._vision.latest_result
        return t(
            "hud.ai.ready",
            device=self._vision.device,
            fps=self._vision.inference_fps(),
            ms=result.inference_ms if result else 0.0,
        )
