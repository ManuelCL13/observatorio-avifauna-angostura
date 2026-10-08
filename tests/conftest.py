import os
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np
import pytest

from fakes import FRAME_SHAPE, TINY_VIDEO_FPS, TINY_VIDEO_FRAMES
from observatorio.data.db import Database

# Run Qt tests headless (no window pops up, works on CI and on any dev machine).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's OBS_* environment variables out of the tests."""
    for name in list(os.environ):
        if name.startswith("OBS_"):
            monkeypatch.delenv(name)


@pytest.fixture(scope="session")
def tiny_video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A 5-frame 64x48 mp4 generated on the fly (real assets are not in git)."""
    path = tmp_path_factory.mktemp("video") / "tiny.mp4"
    fourcc = cv2.VideoWriter.fourcc(*"mp4v")
    height, width = FRAME_SHAPE[:2]
    writer = cv2.VideoWriter(str(path), fourcc, TINY_VIDEO_FPS, (width, height))
    for i in range(TINY_VIDEO_FRAMES):
        writer.write(np.full(FRAME_SHAPE, i * 40, dtype=np.uint8))
    writer.release()
    assert path.stat().st_size > 0
    return path


@pytest.fixture
def db(tmp_path: Path) -> Iterator[Database]:
    """A fresh, fully migrated SQLite database per test."""
    database = Database(tmp_path / "test.db")
    database.migrate()
    yield database
    database.dispose()
