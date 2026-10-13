"""scripts/build_videos.py: manifest checks and the cut-and-join pipeline."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import cv2
import numpy as np
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_videos.py"
GUIDE = {"tagua", "queltehue"}


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_videos", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_videos"] = module  # dataclasses need the module registered
    spec.loader.exec_module(module)
    return module


bv = load_script()


def write_manifest(tmp_path: Path, rows: list[str]) -> Path:
    path = tmp_path / "videos.csv"
    header = "id,use,species,segments,channel,title\n"
    path.write_text(header + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_manifest_is_read_and_species_alternate_in_the_playlist(tmp_path: Path) -> None:
    manifest = write_manifest(
        tmp_path,
        [
            "a1,demo,tagua,0-5;10-12.5,Canal A,Tagua",
            "b2,demo,queltehue,3-4,Canal B,Queltehue",
            "c3,contingency,tagua|queltehue,0-9,Canal C,Humedal",
        ],
    )
    sources = bv.load_manifest(manifest)

    assert sources[0].segments == ((0, 5), (10, 12.5))
    assert sources[2].species == ("tagua", "queltehue")
    assert bv.validate(sources, GUIDE) == []
    order = [(s.id, a) for s, a, _ in bv.playlist(sources, "demo")]
    assert order == [("a1", 0), ("b2", 3), ("a1", 10)]


@pytest.mark.parametrize(
    "rows",
    [
        ["a1,demo,tagua,0-5,C,T", "a1,contingency,tagua,6-9,C,T"],  # one source, two uses
        ["a1,training,tagua,0-5,C,T"],  # unknown use
        ["a1,demo,condor,0-5,C,T"],  # not a guide species
    ],
)
def test_invalid_manifests_are_rejected(tmp_path: Path, rows: list[str]) -> None:
    sources = bv.load_manifest(write_manifest(tmp_path, rows))
    with pytest.raises(bv.ManifestError):
        bv.validate(sources, GUIDE)


def test_bad_segments_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(bv.ManifestError):
        bv.load_manifest(write_manifest(tmp_path, ["a1,demo,tagua,9-3,C,T"]))


def test_a_species_missing_from_an_output_is_reported(tmp_path: Path) -> None:
    sources = bv.load_manifest(write_manifest(tmp_path, ["a1,demo,tagua,0-5,C,T"]))
    warnings = bv.validate(sources, GUIDE)
    assert "demo: faltan queltehue" in warnings
    assert "contingency: faltan queltehue, tagua" in warnings


def test_segments_are_cut_normalized_and_joined(tmp_path: Path) -> None:
    pytest.importorskip("imageio_ffmpeg")
    raw = tmp_path / "raw"
    raw.mkdir()
    writer = cv2.VideoWriter(str(raw / "a1.mp4"), cv2.VideoWriter.fourcc(*"mp4v"), 30, (64, 48))
    for i in range(90):  # 3 s
        writer.write(np.full((48, 64, 3), i * 2, dtype=np.uint8))
    writer.release()
    sources = bv.load_manifest(write_manifest(tmp_path, ["a1,demo,tagua,0-1;1.5-3,C,T"]))
    output = tmp_path / "out.mp4"

    seconds = bv.build(bv.playlist(sources, "demo"), output, raw_dir=raw)

    assert seconds == 2.5
    cap = cv2.VideoCapture(str(output))
    size = (cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps, frames = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    assert size == (bv.WIDTH, bv.HEIGHT)
    assert fps == bv.FPS
    assert abs(frames - 2.5 * bv.FPS) <= 2
