"""Live video with detection boxes, species names, the contingency banner and the
debug HUD.

A plain widget so the ScreenManager can place it on the wall display (dual mode) or
beside the console in one window (single-monitor 70/30 mode).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QVBoxLayout, QWidget

from observatorio.core.state import AppState
from observatorio.data.repositories import SpeciesRepository
from observatorio.ui.widgets.video_view import Overlay, OverlayBox, VideoView
from observatorio.video.failover import SourceKind
from observatorio.video.pipeline import VideoPipeline
from observatorio.vision.detector import Detection, DetectionResult
from observatorio.vision.inference_worker import InferenceStatus
from observatorio.vision.pipeline import VisionPipeline

HUD_REFRESH_MS = 500
SIMULATE_OUTAGE_KEY = "F9"
TOGGLE_HUD_KEY = "F8"  # shows/hides the performance data (debug only; starts hidden)


class VideoPanel(QWidget):
    species_tapped = Signal(str)  # species key of a tapped detection box

    def __init__(
        self,
        state: AppState,
        video: VideoPipeline,
        vision: VisionPipeline,
        species: SpeciesRepository,
        debug: bool,
        box_max_age_s: float,
        max_boxes_per_species: int = 10,
    ) -> None:
        super().__init__()
        self._i18n = state.i18n
        self._video = video
        self._vision = vision
        self._species = species
        self._debug = debug
        self._max_boxes = max_boxes_per_species
        # Debug data (HUD, confidence and tracker id on the boxes): hidden until F8, so a
        # demo starts clean (user decision).
        self.hud_visible = False
        self._names: dict[str, str] = {}  # model class -> display name (current language)
        self._extra_hud: list[Callable[[], str]] = []

        self.video_view = VideoView(video.active_frame, box_max_age_s)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.video_view)

        vision.detections_changed.connect(self.show_detections)
        species.content_changed.connect(self._on_names_changed)
        state.language_changed.connect(self._on_names_changed)
        self.video_view.box_tapped.connect(self._on_box_tapped)
        # Visitors must never take the recorded birds for live ones (shown in every mode).
        video.source_changed.connect(self.refresh_banner)
        state.language_changed.connect(self.refresh_banner)
        self.refresh_banner()

        if debug:
            # Application-wide: works whichever window (wall or console) has focus.
            shortcut = QShortcut(QKeySequence(SIMULATE_OUTAGE_KEY), self)
            shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            shortcut.activated.connect(self.toggle_simulated_outage)
            hud_shortcut = QShortcut(QKeySequence(TOGGLE_HUD_KEY), self)
            hud_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            hud_shortcut.activated.connect(self.toggle_hud)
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
        if not (self._debug and self.hud_visible):
            return name
        track = f" #{detection.track_id}" if detection.track_id is not None else ""
        return f"{name} {detection.conf:.0%}{track}"

    def show_detections(self, result: DetectionResult) -> None:
        if self._debug and self.hud_visible:  # F8: every bird with its % and tracker id
            boxes = [
                OverlayBox(d.x1, d.y1, d.x2, d.y2, self.label_for(d), d.class_name)
                for d in result.detections
            ]
        else:
            boxes = self.flock_boxes(result.detections)
        self.video_view.set_overlay(Overlay(result.frame_timestamp, boxes))

    def flock_boxes(self, detections: list[Detection]) -> list[OverlayBox]:
        """A flock must not fill the screen with labels: per species, only the most
        confident bird is labelled ("Name x N" with the total), the rest get a thin box,
        and at most ``max_boxes_per_species`` boxes are drawn (the most confident)."""
        by_class: dict[str, list[Detection]] = defaultdict(list)
        for detection in detections:
            by_class[detection.class_name].append(detection)
        boxes = []
        for class_name, group in by_class.items():
            group.sort(key=lambda d: d.conf, reverse=True)
            name = self.species_name(class_name)
            if len(group) > 1:
                name = self._i18n.t("video.flock", name=name, count=len(group))
            for index, d in enumerate(group[: self._max_boxes]):
                lead = index == 0
                label = name if lead else ""
                boxes.append(OverlayBox(d.x1, d.y1, d.x2, d.y2, label, class_name, lead))
        return boxes

    def _on_box_tapped(self, class_name: str) -> None:
        card = self._species.card_for_class(class_name, self._i18n.language)
        if card is not None:
            self.species_tapped.emit(card.key)

    def refresh_banner(self, *_args: object) -> None:
        if self._video.active_source is not SourceKind.LIVE:
            self.video_view.set_banner(self._i18n.t("video.contingency_banner"))
        elif self._video.connecting:
            self.video_view.set_banner(self._i18n.t("video.connecting"))
        else:
            self.video_view.set_banner("")

    def toggle_simulated_outage(self) -> None:
        self._video.simulate_outage(not self._video.outage_simulated)
        self.refresh_hud()

    def toggle_hud(self) -> None:
        """F8: show or hide the performance data over the video (boxes relabel from the
        next detection)."""
        self.hud_visible = not self.hud_visible
        self.refresh_hud()

    def refresh_hud(self) -> None:
        if not self.hud_visible:
            self.video_view.set_hud_lines([])
            return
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
                t("hud.toggle.hint", key=TOGGLE_HUD_KEY),
                *(line() for line in self._extra_hud),
            ]
        )

    def add_hud_line(self, line: Callable[[], str]) -> None:
        """Extra debug HUD line, re-evaluated on every HUD refresh."""
        self._extra_hud.append(line)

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
