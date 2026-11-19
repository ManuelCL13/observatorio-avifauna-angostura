import pytest

from observatorio.config import VideoSettings
from observatorio.video.pipeline import VideoPipeline
from observatorio.video.sources import FileSource, RtspSource, WebcamSource


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        (VideoSettings(source="mock"), FileSource),
        (VideoSettings(source="rtsp", rtsp_url="rtsp://cam"), RtspSource),
        (VideoSettings(source="webcam", webcam_index=1), WebcamSource),
    ],
)
def test_live_source_follows_the_config(settings: VideoSettings, expected: type) -> None:
    source = VideoPipeline(settings)._make_live_source()  # built, never started: no camera used

    assert isinstance(source, expected)
