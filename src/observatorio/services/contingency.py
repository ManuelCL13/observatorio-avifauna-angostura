"""Which video plays while the camera is down (RF-13).

``video.contingency_path`` in config.toml is the default; the admin panel can store
another video in the media store, recorded as a content setting. Changes apply at once
(the app connects ``changed`` to ``VideoPipeline.set_contingency_path``).
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from observatorio.data.repositories import SettingsRepository
from observatorio.services.media_store import MediaStore

log = logging.getLogger(__name__)

SETTING_KEY = "contingency_video"


class ContingencyVideo(QObject):
    changed = Signal(Path)

    def __init__(
        self,
        settings: SettingsRepository,
        media: MediaStore,
        default_path: Path,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._media = media
        self.default_path = default_path

    @property
    def custom(self) -> str | None:
        """Media-store path of the video chosen in the admin panel, if any."""
        return self._settings.get(SETTING_KEY)

    def path(self) -> Path:
        """The video to play: the admin's choice if its file still exists, else the
        default from config.toml."""
        chosen = self._media.resolve(self.custom)
        if self.custom and chosen is None:
            log.warning("Chosen contingency video is missing; using the default")
        return chosen or self.default_path

    def set_video(self, relative: str) -> None:
        self._settings.set(SETTING_KEY, relative)
        self.changed.emit(self.path())

    def reset(self) -> None:
        """Back to the default video of config.toml."""
        self._settings.set(SETTING_KEY, None)
        self.changed.emit(self.path())
