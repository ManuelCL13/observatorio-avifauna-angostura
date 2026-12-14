"""Contingency video (RF-13): what visitors see while the camera is down.

The new file is checked (it must decode) and copied into the media store on a worker
thread: videos can weigh hundreds of MB and the GUI thread never decodes video. The
change applies at once, without restarting.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from PySide6.QtCore import QThread, QUrl, Signal
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QApplication

from observatorio.services.media_store import MediaError, MediaKind, MediaStore
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import CONTINGENCY, HOME, AdminPage
from observatorio.ui.admin.species_pages import file_filter
from observatorio.ui.theme import tokens
from observatorio.video.sources import probe_video

log = logging.getLogger(__name__)


class VideoImportWorker(QThread):
    imported = Signal(str)  # media-store path
    failed = Signal(str)  # i18n key of the reason

    def __init__(self, media: MediaStore, source: Path) -> None:
        super().__init__()
        self.setObjectName("VideoImportWorker")
        self._media = media
        self._source = source

    def run(self) -> None:
        threading.current_thread().name = self.objectName()
        if not probe_video(self._source):
            log.warning("Rejected contingency video (cannot decode): %s", self._source.name)
            self.failed.emit("admin.error.video_invalid")
            return
        try:
            self.imported.emit(self._media.import_file(self._source, MediaKind.VIDEO))
        except (MediaError, OSError) as error:
            log.warning("Contingency video import failed: %s", error)
            self.failed.emit("admin.error.media")

    def stop(self) -> None:
        self.wait()  # a copy in progress finishes; there is nothing to interrupt


class ContingencyPage(AdminPage):
    section = CONTINGENCY

    def __init__(self, ctx: AdminContext) -> None:
        super().__init__(ctx)
        self.worker: VideoImportWorker | None = None
        self._error_key = ""
        self.preview = QVideoWidget()
        self.preview.setObjectName("contingencyPreview")
        self.preview.setFixedHeight(tokens.VIDEO_PREVIEW_HEIGHT_PX)
        self.preview.setMaximumWidth(tokens.VIDEO_PREVIEW_WIDTH_PX)
        self.player = QMediaPlayer(self)
        self.player.setVideoOutput(self.preview)  # no audio output: the preview is silent
        self.player.setLoops(QMediaPlayer.Loops.Infinite)

    def refresh(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        busy = self.worker is not None
        self.preview.setParent(None)  # keep the preview alive across rebuilds
        self.clear()
        self.add_header(t("admin.contingency.title"), t("admin.contingency.intro"), back=HOME)
        left, right = self.add_columns(to=self.add_card())
        path = ctx.contingency.path()
        name = (
            path.name if ctx.contingency.custom else t("admin.contingency.default", name=path.name)
        )
        self.add_text(t("admin.contingency.current", name=name), to=right)
        left.addWidget(self.preview)
        self.preview.show()
        if busy:
            self.add_text(t("admin.contingency.importing"), "fieldLabel", right)
        else:
            self.add_button("admin.contingency.pick", "primary", self._pick, "pickVideo", right)
            if ctx.contingency.custom:
                self.add_button(
                    "admin.contingency.reset", "secondary", self._reset, "resetVideo", right
                )
        self.finish()
        if self.isVisible():
            self._play(path)

    def _play(self, path: Path) -> None:
        url = QUrl.fromLocalFile(str(path))
        if self.player.source() != url:
            self.player.setSource(url)
        self.player.play()

    def leave(self) -> None:
        self.player.stop()

    def _pick(self) -> None:
        ctx = self.ctx
        source = ctx.pick_file(
            self, ctx.t("admin.contingency.pick"), file_filter(ctx, MediaKind.VIDEO)
        )
        if source is None or not ctx.session.active:
            return
        worker = VideoImportWorker(ctx.media, source)
        worker.imported.connect(self._imported)
        worker.failed.connect(self._failed)
        worker.finished.connect(self._worker_done)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(worker.stop)
        self.worker = worker
        worker.start()
        self.refresh()

    def _imported(self, stored: str) -> None:
        self.player.stop()
        self.ctx.contingency.set_video(stored)
        self.ctx.audit("contingency.set", Path(stored).name)

    def _failed(self, key: str) -> None:
        self._error_key = key

    def _worker_done(self) -> None:
        self.worker = None
        error, self._error_key = self._error_key, ""
        self.refresh()
        if error:
            self.show_error(error)

    def _reset(self) -> None:
        self.player.stop()
        self.ctx.contingency.reset()
        self.ctx.audit("contingency.reset", self.ctx.contingency.default_path.name)
        self.refresh()
