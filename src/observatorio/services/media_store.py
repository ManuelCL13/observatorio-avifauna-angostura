"""Media files (photos, songs, contingency videos) stored under ``data.media_dir``.

The database only keeps paths relative to the media dir, so the whole ``data/`` folder
can be backed up or moved between machines.
"""

from __future__ import annotations

import logging
import shutil
import uuid
from enum import StrEnum
from pathlib import Path

log = logging.getLogger(__name__)


class MediaKind(StrEnum):
    PHOTO = "photos"
    AUDIO = "audio"
    VIDEO = "video"


ALLOWED_EXTENSIONS: dict[MediaKind, frozenset[str]] = {
    MediaKind.PHOTO: frozenset({".jpg", ".jpeg", ".png", ".webp"}),
    MediaKind.AUDIO: frozenset({".mp3", ".wav", ".ogg"}),
    MediaKind.VIDEO: frozenset({".mp4"}),
}


class MediaError(ValueError):
    pass


class MediaStore:
    def __init__(self, media_dir: Path) -> None:
        self.root = media_dir.resolve()

    def import_file(self, source: Path, kind: MediaKind) -> str:
        """Copy ``source`` into the store under a unique name; returns its relative path."""
        extension = source.suffix.lower()
        if extension not in ALLOWED_EXTENSIONS[kind]:
            allowed = ", ".join(sorted(ALLOWED_EXTENSIONS[kind]))
            raise MediaError(f"'{source.name}': unsupported file type (allowed: {allowed})")
        if not source.is_file():
            raise MediaError(f"'{source}' does not exist")
        relative = f"{kind.value}/{uuid.uuid4().hex}{extension}"
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        log.info("Imported %s as %s", source.name, relative)
        return relative

    def install(self, source: Path, relative: str) -> bool:
        """Copy a bundled file (seed photos and songs) to ``relative`` unless already there.
        False if the source is missing."""
        target = (self.root / relative).resolve()
        if not target.is_relative_to(self.root):
            raise MediaError(f"'{relative}': outside the media store")
        if target.is_file():
            return True
        if not source.is_file():
            log.warning("Bundled media file missing: %s", source)
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        log.info("Installed bundled media %s", relative)
        return True

    def resolve(self, relative: str | None) -> Path | None:
        """Absolute path of a stored file, or ``None`` if unset, missing or outside the
        store (paths come from an editable database: never trust them blindly)."""
        if not relative:
            return None
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            log.warning("Rejected media path outside the store: %s", relative)
            return None
        if not path.is_file():
            log.warning("Missing media file: %s", relative)
            return None
        return path

    def delete(self, relative: str) -> None:
        path = self.resolve(relative)
        if path is not None:
            path.unlink()
