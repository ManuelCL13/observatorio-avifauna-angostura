"""Application settings loaded from ``config.toml`` with ``OBS_*`` environment overrides.

Priority (highest first): environment variables > config.toml > defaults.
Relative paths are resolved against the project root so the app works regardless of
the working directory (e.g. when launched by Windows autostart).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_FILE = PROJECT_ROOT / "config.toml"
CONFIG_ENV_VAR = "OBS_CONFIG"

Language = Literal["es", "en"]
SUPPORTED_LANGUAGES: tuple[Language, ...] = ("es", "en")
DEFAULT_LANGUAGE: Language = "es"


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else PROJECT_ROOT / path


ProjectPath = Annotated[Path, AfterValidator(_resolve)]
"""A path that, when relative, is resolved against the project root."""


class _Section(BaseModel):
    model_config = {"extra": "forbid", "validate_default": True}


class VideoSettings(_Section):
    source: Literal["mock", "rtsp", "webcam"] = "mock"
    rtsp_url: str = ""
    # Test/demo source only (the park uses rtsp): a local camera by its device number.
    webcam_index: int = Field(default=0, ge=0)
    webcam_width: int = Field(default=1280, gt=0)  # requested; the camera uses its nearest mode
    webcam_height: int = Field(default=720, gt=0)
    mock_path: ProjectPath = Path("assets/test_video.mp4")
    contingency_path: ProjectPath = Path("assets/contingency.mp4")
    # The switch lands ~0.15 s after this (check timer + last frame): 2.5 keeps it ≤ 3 s
    # (RNF-03: 3.0 measured 3.08-3.15 s, 2.5 measured 2.52-2.60 s).
    failover_timeout_s: float = Field(default=2.5, gt=0)
    recovery_s: float = Field(default=2.0, ge=0)
    # At startup the camera is still connecting (not an outage): wait this long for its
    # first frame before the contingency video, showing "Connecting to the camera…".
    startup_grace_s: float = Field(default=10.0, ge=0)
    open_timeout_s: float = Field(default=5.0, gt=0)
    reconnect_max_s: float = Field(default=10.0, gt=0)


class VisionSettings(_Section):
    backend: Literal["torch", "openvino", "fake"] = "fake"
    weights: ProjectPath = Path("models/weights/yolov8n.pt")
    device: Literal["auto", "cpu", "cuda", "intel:gpu"] = "auto"
    conf: float = Field(default=0.70, ge=0.0, le=1.0)
    # Lower threshold fed to the tracker so tracks survive brief confidence dips;
    # only detections >= ``conf`` are shown/counted.
    track_conf: float = Field(default=0.25, ge=0.0, le=1.0)
    imgsz: int = Field(default=640, ge=32)
    # Model class names to keep; empty = all. COCO model: only "bird".
    classes: list[str] = Field(default_factory=lambda: ["bird"])
    # Boxes older than this are no longer drawn (inference runs slower than video).
    box_max_age_s: float = Field(default=0.5, gt=0)
    # Flocks: one labelled box per species ("Name x N"), the rest thin and unlabelled, and
    # at most this many boxes per species (the most confident). Counting is unaffected.
    max_boxes_per_species: int = Field(default=10, ge=1)


class SightingsSettings(_Section):
    cooldown_min: float = Field(default=10.0, ge=0)


class UiSettings(_Section):
    language: Language = DEFAULT_LANGUAGE
    inactivity_s: int = Field(default=60, ge=5)
    touch_screen_name: str = ""
    # A species stays in "On screen now" this long after its last detection, so a child
    # reaching for it can still tap it.
    now_on_screen_hold_s: float = Field(default=4.0, ge=0)
    # Open the console window full screen (no taskbar) without kiosk mode; F11 toggles it.
    start_fullscreen: bool = False


class QuizSettings(_Section):
    questions_per_game: int = Field(default=5, ge=1)


class AdminSettings(_Section):
    max_login_attempts: int = Field(default=5, ge=1)  # failed tries before the lockout
    lockout_min: float = Field(default=5.0, ge=0)
    min_password_length: int = Field(default=8, ge=4)


class KioskSettings(_Section):
    # Full screen, windows that cannot be closed and a keyboard hook that swallows
    # Win, Alt+Tab, Alt+F4, Ctrl+Esc... Exit = admin panel. Off on development PCs.
    enabled: bool = False
    # Supervisor (python -m observatorio.launcher): relaunch delay after an unexpected
    # exit, doubled on each quick crash up to the max; a run this long resets it.
    restart_delay_s: float = Field(default=2.0, gt=0)
    restart_max_delay_s: float = Field(default=60.0, gt=0)
    stable_run_s: float = Field(default=60.0, gt=0)


class DataSettings(_Section):
    db_path: ProjectPath = Path("data/observatorio.db")
    media_dir: ProjectPath = Path("data/media")
    # One copy of the database a day (data/backup.py), the last ``backup_keep`` kept.
    backup_dir: ProjectPath = Path("data/backups")
    backup_keep: int = Field(default=7, ge=1)


class SpeechSettings(_Section):
    # Read aloud (accessibility): offline Piper voices, one per language. Download with
    # uv run python -m piper_tts.download_voices <voz> --data-dir models/voices
    enabled: bool = True
    voices: dict[Language, ProjectPath] = {
        "es": Path("models/voices/es_MX-claude-high.onnx"),
        "en": Path("models/voices/en_US-amy-medium.onnx"),
    }
    # CPU threads for the voice; the rest stay with video and inference.
    threads: int = Field(default=2, ge=1)
    # Every spoken sentence is kept as a WAV: what was heard before speaks instantly.
    cache_dir: ProjectPath = Path("data/cache/voz")
    cache_max_files: int = Field(default=3000, ge=10)
    # Announce detected birds (admin switch, off by default): the same species is not
    # announced again within this time.
    announce_cooldown_s: float = Field(default=120.0, ge=0)


class LoggingSettings(_Section):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    dir: ProjectPath = Path("logs")
    # Memory, threads and FPS logged this often (leak detection, scripts/soak_test.py).
    health_interval_s: float = Field(default=60.0, ge=1)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OBS_",
        env_nested_delimiter="__",
        extra="forbid",
    )

    debug: bool = False
    video: VideoSettings = VideoSettings()
    vision: VisionSettings = VisionSettings()
    sightings: SightingsSettings = SightingsSettings()
    ui: UiSettings = UiSettings()
    quiz: QuizSettings = QuizSettings()
    admin: AdminSettings = AdminSettings()
    kiosk: KioskSettings = KioskSettings()
    data: DataSettings = DataSettings()
    speech: SpeechSettings = SpeechSettings()
    logging: LoggingSettings = LoggingSettings()

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (init_settings, env_settings, TomlConfigSettingsSource(settings_cls))


def config_file_path() -> Path:
    """Config file to use: ``$OBS_CONFIG`` if set, else ``<project>/config.toml``."""
    env_value = os.environ.get(CONFIG_ENV_VAR)
    return Path(env_value) if env_value else DEFAULT_CONFIG_FILE


def load_settings(config_file: Path | None = None) -> Settings:
    """Load settings; a missing config file silently falls back to defaults."""
    toml_file = config_file or config_file_path()

    class _FileSettings(Settings):
        model_config = SettingsConfigDict(toml_file=toml_file)

    return _FileSettings()
