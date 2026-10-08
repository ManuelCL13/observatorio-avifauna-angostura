from pathlib import Path

import pytest

from fakes import TINY_VIDEO_FPS, TINY_VIDEO_FRAMES
from observatorio.video.sources import FileSource, RtspSource


def test_reads_and_loops_forever(tiny_video: Path) -> None:
    source = FileSource(tiny_video)
    assert source.open()
    try:
        frames = [source.read() for _ in range(TINY_VIDEO_FRAMES * 3)]
    finally:
        source.release()

    assert all(frame is not None for frame in frames)
    assert source.pace_fps == pytest.approx(TINY_VIDEO_FPS)


def test_missing_file_fails_to_open(tmp_path: Path) -> None:
    source = FileSource(tmp_path / "nope.mp4")

    assert not source.open()
    assert source.read() is None


def test_rtsp_without_url_fails_to_open() -> None:
    source = RtspSource("", timeout_s=1.0)

    assert not source.open()
    assert source.pace_fps is None
