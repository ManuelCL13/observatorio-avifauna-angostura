from pathlib import Path

import pytest
from pydantic import ValidationError

from observatorio.config import PROJECT_ROOT, load_settings


def write_config(tmp_path: Path, content: str) -> Path:
    config_file = tmp_path / "config.toml"
    config_file.write_text(content, encoding="utf-8")
    return config_file


def test_missing_file_uses_defaults(tmp_path: Path) -> None:
    settings = load_settings(tmp_path / "missing.toml")

    assert settings.video.source == "mock"
    assert settings.vision.backend == "fake"
    assert settings.vision.conf == pytest.approx(0.70)
    assert settings.video.failover_timeout_s == pytest.approx(2.5)
    assert settings.ui.inactivity_s == 60
    assert settings.kiosk.enabled is False


def test_relative_paths_resolve_against_project_root(tmp_path: Path) -> None:
    settings = load_settings(tmp_path / "missing.toml")

    assert settings.video.mock_path == PROJECT_ROOT / "assets" / "test_video.mp4"
    assert settings.logging.dir == PROJECT_ROOT / "logs"


def test_toml_overrides_defaults(tmp_path: Path) -> None:
    config_file = write_config(
        tmp_path,
        '[video]\nsource = "rtsp"\nrtsp_url = "rtsp://cam"\n[vision]\nbackend = "openvino"\n',
    )

    settings = load_settings(config_file)

    assert settings.video.source == "rtsp"
    assert settings.video.rtsp_url == "rtsp://cam"
    assert settings.vision.backend == "openvino"


def test_webcam_source_is_accepted(tmp_path: Path) -> None:
    config_file = write_config(tmp_path, '[video]\nsource = "webcam"\nwebcam_index = 1\n')

    video = load_settings(config_file).video

    assert (video.source, video.webcam_index) == ("webcam", 1)
    assert (video.webcam_width, video.webcam_height) == (1280, 720)


def test_env_overrides_toml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_file = write_config(tmp_path, '[vision]\nbackend = "openvino"\n')
    monkeypatch.setenv("OBS_VISION__BACKEND", "fake")

    assert load_settings(config_file).vision.backend == "fake"


@pytest.mark.parametrize(
    "content",
    [
        '[vision]\nbackend = "rocm"\n',
        "[vision]\nconf = 1.5\n",
        "[video]\nunknown_key = 1\n",
    ],
)
def test_invalid_values_are_rejected(tmp_path: Path, content: str) -> None:
    with pytest.raises(ValidationError):
        load_settings(write_config(tmp_path, content))


@pytest.mark.parametrize("example", ["config.example.toml", "config.prod.example.toml"])
def test_example_configs_are_valid(example: str) -> None:
    load_settings(PROJECT_ROOT / example)
