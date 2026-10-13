from pathlib import Path

from observatorio.data.db import Database
from observatorio.data.repositories import SettingsRepository
from observatorio.services.contingency import ContingencyVideo
from observatorio.services.media_store import MediaKind, MediaStore


def test_admin_video_replaces_the_default_until_reset(db: Database, tmp_path: Path) -> None:
    media = MediaStore(tmp_path / "media")
    default = tmp_path / "default.mp4"
    upload = tmp_path / "parque.mp4"
    upload.write_bytes(b"fake video")
    contingency = ContingencyVideo(SettingsRepository(db), media, default)
    changes: list[Path] = []
    contingency.changed.connect(changes.append)
    assert contingency.path() == default

    stored = media.import_file(upload, MediaKind.VIDEO)
    contingency.set_video(stored)
    assert contingency.path() == media.resolve(stored)

    contingency.reset()
    assert contingency.path() == default
    assert changes == [media.resolve(stored), default]


def test_missing_chosen_video_falls_back_to_the_default(db: Database, tmp_path: Path) -> None:
    default = tmp_path / "default.mp4"
    contingency = ContingencyVideo(SettingsRepository(db), MediaStore(tmp_path), default)

    contingency.set_video("video/borrado.mp4")

    assert contingency.path() == default
