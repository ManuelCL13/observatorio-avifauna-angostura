"""Single-monitor window: live video (70 %) beside the touch console (30 %).

Phase 6 adds the dual-display mode (video on the wall, console on the touch screen) and
switches between both at runtime.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QWidget

from observatorio.core.state import AppState
from observatorio.data.repositories import SpeciesRepository
from observatorio.ui.widgets.video_view import Overlay, OverlayBox, VideoView
from observatorio.video.failover import SourceKind
from observatorio.video.pipeline import VideoPipeline
from observatorio.vision.detector import Detection, DetectionResult
from observatorio.vision.inference_worker import InferenceStatus
from observatorio.vision.pipeline import VisionPipeline

INITIAL_SIZE = (1600, 900)
VIDEO_STRETCH, CONSOLE_STRETCH = 7, 3  # 70 % / 30 % split (single-monitor mode)
HUD_REFRESH_MS = 500
SIMULATE_OUTAGE_KEY = "F9"


class MainWindow(QMainWindow):
    def __init__(
        self,
        state: AppState,
        video: VideoPipeline,
        vision: VisionPipeline,
        species: SpeciesRepository,
        console: QWidget,
        debug: bool,
        box_max_age_s: float,
    ) -> None:
        super().__init__()
        self._i18n = state.i18n
        self._video = video
        self._vision = vision
        self._species = species
        self._debug = debug
        self._names: dict[str, str] = {}  # model class -> display name (current language)
        self.setWindowTitle(self._i18n.t("app.title"))
        self.resize(*INITIAL_SIZE)

        self.video_view = VideoView(video.active_frame, box_max_age_s)
        self.console = console
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.video_view, VIDEO_STRETCH)
        layout.addWidget(console, CONSOLE_STRETCH)
        self.setCentralWidget(central)

        vision.detections_changed.connect(self.show_detections)
        species.content_changed.connect(self._on_names_changed)
        state.language_changed.connect(self._on_names_changed)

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

    def _on_names_changed(self, _what: str) -> None:
        """Language switch or admin edit: relabel boxes from the next frame."""
        self._names.clear()
        if self._debug:
            self.refresh_hud()

    def species_name(self, class_name: str) -> str:
        """Common name from the species card linked to the model class (cached: called
        for every box of every frame)."""
        if class_name not in self._names:
            card = self._species.card_for_class(class_name, self._i18n.language)
            self._names[class_name] = card.common_name if card else class_name
        return self._names[class_name]

    def label_for(self, detection: Detection) -> str:
        name = self.species_name(detection.class_name)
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
                self._ai_status_line(),
                t(
                    "hud.birds" if live else "hud.birds.contingency",
                    now=len(self.video_view.visible_boxes()),
                    today=len(self._vision.registry.today()),
                ),
                t(outage_key, key=SIMULATE_OUTAGE_KEY),
            ]
        )

    def _ai_status_line(self) -> str:
        t = self._i18n.t
        status = self._vision.status
        if status is InferenceStatus.LOADING:
            return t("hud.ai.loading")
        if status is InferenceStatus.ERROR:
            return t("hud.ai.error")
        result = self._vision.latest_result
        return t(
            "hud.ai.ready",
            device=self._vision.device,
            fps=self._vision.inference_fps(),
            ms=result.inference_ms if result else 0.0,
        )
