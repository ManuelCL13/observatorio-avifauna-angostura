from pathlib import Path

import pytest

from observatorio.services.media_store import MediaError, MediaKind, MediaStore


@pytest.fixture
def store(tmp_path: Path) -> MediaStore:
    return MediaStore(tmp_path / "media")


def make_file(tmp_path: Path, name: str, content: bytes = b"data") -> Path:
    path = tmp_path / name
    path.write_bytes(content)
    return path


def test_imports_and_resolves_a_file(store: MediaStore, tmp_path: Path) -> None:
    relative = store.import_file(make_file(tmp_path, "Garza.JPG", b"img"), MediaKind.PHOTO)

    assert relative.startswith("photos/")
    assert relative.endswith(".jpg")
    resolved = store.resolve(relative)
    assert resolved is not None
    assert resolved.read_bytes() == b"img"


def test_imported_names_are_unique(store: MediaStore, tmp_path: Path) -> None:
    source = make_file(tmp_path, "canto.mp3")

    assert store.import_file(source, MediaKind.AUDIO) != store.import_file(source, MediaKind.AUDIO)


def test_rejects_wrong_file_type(store: MediaStore, tmp_path: Path) -> None:
    with pytest.raises(MediaError, match="unsupported"):
        store.import_file(make_file(tmp_path, "virus.exe"), MediaKind.AUDIO)


def test_rejects_missing_source(store: MediaStore, tmp_path: Path) -> None:
    with pytest.raises(MediaError, match="does not exist"):
        store.import_file(tmp_path / "nope.mp3", MediaKind.AUDIO)


@pytest.mark.parametrize("relative", [None, "", "photos/missing.jpg"])
def test_resolve_returns_none_for_unset_or_missing(store: MediaStore, relative: str | None) -> None:
    assert store.resolve(relative) is None


def test_resolve_refuses_paths_outside_the_store(store: MediaStore, tmp_path: Path) -> None:
    make_file(tmp_path, "secret.txt")

    assert store.resolve("../secret.txt") is None


def test_delete_removes_the_file(store: MediaStore, tmp_path: Path) -> None:
    relative = store.import_file(make_file(tmp_path, "v.mp4"), MediaKind.VIDEO)
    store.delete(relative)

    assert store.resolve(relative) is None
