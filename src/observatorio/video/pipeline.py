"""Wires capture workers, frame slots and the failover supervisor from settings."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from observatorio.config import VideoSettings
from observatorio.video.failover import FailoverSupervisor, SourceKind
from observatorio.video.frame_slot import Frame, LatestFrameSlot
from observatorio.video.sources import FileSource, FrameSource, RtspSource, WebcamSource
from observatorio.video.video_worker import VideoWorker

log = logging.getLogger(__name__)


class VideoPipeline(QObject):
    source_changed = Signal(SourceKind)

    def __init__(self, settings: VideoSettings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self.contingency_path: Path = settings.contingency_path
        self.live_slot = LatestFrameSlot()
        self.contingency_slot = LatestFrameSlot()

        self._live_worker = VideoWorker(
            self._make_live_source, self.live_slot, settings.reconnect_max_s, "VideoWorker-live"
        )
        self._contingency_worker = VideoWorker(
            lambda: FileSource(self.contingency_path),
            self.contingency_slot,
            settings.reconnect_max_s,
            "VideoWorker-contingency",
            kind=SourceKind.CONTINGENCY,
        )
        self._contingency_worker.set_paused(True)  # only decode it while it is shown

        self.supervisor = FailoverSupervisor(
            self.live_slot,
            self.contingency_slot,
            settings.failover_timeout_s,
            settings.recovery_s,
            parent=self,
            startup_grace_s=settings.startup_grace_s,
        )
        self.supervisor.source_changed.connect(self._on_source_changed)

    def _make_live_source(self) -> FrameSource:
        s = self._settings
        if s.source == "rtsp":
            return RtspSource(s.rtsp_url, s.open_timeout_s)
        if s.source == "webcam":
            return WebcamSource(s.webcam_index, s.webcam_width, s.webcam_height)
        return FileSource(s.mock_path)

    @property
    def active_source(self) -> SourceKind:
        return self.supervisor.active

    @property
    def connecting(self) -> bool:
        return self.supervisor.connecting

    @property
    def outage_simulated(self) -> bool:
        return self._live_worker.paused

    def active_frame(self) -> Frame | None:
        return self.supervisor.active_frame()

    def start(self) -> None:
        log.info("Starting video pipeline (source=%s)", self._settings.source)
        self._live_worker.start()
        self._contingency_worker.start()
        self.supervisor.start()

    def stop(self) -> None:
        self.supervisor.stop()
        self._live_worker.stop()
        self._contingency_worker.stop()
        log.info("Video pipeline stopped")

    def simulate_outage(self, enabled: bool) -> None:
        """Debug aid: freeze the live feed as if the camera link were cut."""
        log.warning("Simulated live outage: %s", enabled)
        self._live_worker.set_paused(enabled)

    def set_contingency_path(self, path: Path) -> None:
        """Play another contingency video from now on (admin panel), without restart."""
        if path == self.contingency_path:
            return
        log.info("Contingency video: %s", path.name)
        self.contingency_path = path
        self._contingency_worker.reopen()

    def _on_source_changed(self, kind: SourceKind) -> None:
        self._contingency_worker.set_paused(kind is SourceKind.LIVE)
        self.source_changed.emit(kind)
