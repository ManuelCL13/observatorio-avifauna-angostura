"""Arma los videos de demostración a partir de videos de YouTube (uso académico).

    uv run --group tools python scripts/build_videos.py              # descarga lo que falte y arma
    uv run --group tools python scripts/build_videos.py --no-download

Lee assets/videos.csv. Cada fila es un video fuente, con:
- id de YouTube;
- uso: demo = "cámara en vivo" simulada (assets/test_video.mp4), o contingency
  (assets/contingency.mp4);
- especies que aparecen (claves de la guía);
- tramos en segundos ("56-71;76-84").

Los tramos se normalizan a 1280x720, 25 fps, H.264 y sin audio. Cada tramo entra y sale
con un fundido corto, y se alternan las fuentes para que se intercalen las especies. Un
video fuente va a un solo uso: la contingencia muestra escenas distintas. Los videos se
descargan con yt-dlp (vía uvx) en videos/raw/ (fuera de git); los mp4 resultantes
tampoco van a git. Las fuentes quedan listadas en docs/VIDEOS.md.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from itertools import zip_longest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = PROJECT_ROOT / "assets" / "videos.csv"
RAW_DIR = PROJECT_ROOT / "videos" / "raw"
CREDITS = PROJECT_ROOT / "docs" / "VIDEOS.md"
OUTPUTS = {
    "demo": PROJECT_ROOT / "assets" / "test_video.mp4",
    "contingency": PROJECT_ROOT / "assets" / "contingency.mp4",
}
WIDTH, HEIGHT, FPS = 1280, 720, 25
FADE_S = 0.4


class ManifestError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Source:
    id: str
    use: str
    species: tuple[str, ...]
    segments: tuple[tuple[float, float], ...]
    channel: str
    title: str

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.id}"


def _segments(text: str, video_id: str) -> tuple[tuple[float, float], ...]:
    result = []
    for part in text.split(";"):
        try:
            start, end = (float(x) for x in part.split("-"))
        except ValueError as error:
            raise ManifestError(f"{video_id}: tramo inválido {part!r}") from error
        if not 0 <= start < end:
            raise ManifestError(f"{video_id}: tramo inválido {part!r}")
        result.append((start, end))
    return tuple(result)


def load_manifest(path: Path = MANIFEST) -> list[Source]:
    sources: list[Source] = []
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            sources.append(
                Source(
                    id=row["id"].strip(),
                    use=row["use"].strip(),
                    species=tuple(s.strip() for s in row["species"].split("|") if s.strip()),
                    segments=_segments(row["segments"], row["id"]),
                    channel=row["channel"].strip(),
                    title=row["title"].strip(),
                )
            )
    return sources


def validate(sources: list[Source], guide_species: set[str]) -> list[str]:
    """Raises on errors; returns warnings (e.g. a guide species missing from the demo)."""
    seen: set[str] = set()
    for source in sources:
        if source.use not in OUTPUTS:
            raise ManifestError(f"{source.id}: uso desconocido {source.use!r}")
        if source.id in seen:
            raise ManifestError(f"{source.id}: un video fuente va a un solo uso")
        seen.add(source.id)
        unknown = set(source.species) - guide_species
        if unknown:
            raise ManifestError(f"{source.id}: especies fuera de la guía {sorted(unknown)}")
    warnings = []
    for use in OUTPUTS:
        present = {s for source in sources if source.use == use for s in source.species}
        if missing := sorted(guide_species - present):
            warnings.append(f"{use}: faltan {', '.join(missing)}")
    return warnings


def playlist(sources: list[Source], use: str) -> list[tuple[Source, float, float]]:
    """Segments of one output, taking one from each source in turn so species alternate."""
    per_source = [[(s, a, b) for a, b in s.segments] for s in sources if s.use == use]
    return [item for group in zip_longest(*per_source) for item in group if item is not None]


def ffmpeg_exe() -> str:
    import imageio_ffmpeg  # tools group only: never needed by the kiosk

    return str(imageio_ffmpeg.get_ffmpeg_exe())


def download(sources: list[Source], raw_dir: Path = RAW_DIR) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    missing = [s.id for s in sources if not (raw_dir / f"{s.id}.mp4").is_file()]
    if missing:
        print(f"Descargando {len(missing)} video(s) con yt-dlp…")
        subprocess.run(
            [
                "uvx",
                "yt-dlp",
                "-q",
                "-f",
                "bv*[height<=1080][ext=mp4]/bv*[height<=1080]",
                "--remux-video",
                "mp4",
                "-o",
                str(raw_dir / "%(id)s.%(ext)s"),
                *missing,
            ],
            check=True,
        )


def cut(ffmpeg: str, source_file: Path, start: float, end: float, target: Path) -> None:
    length = end - start
    filters = ",".join(
        [
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease",
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2",
            f"fps={FPS}",
            f"fade=t=in:st=0:d={FADE_S}",
            f"fade=t=out:st={length - FADE_S:.2f}:d={FADE_S}",
        ]
    )
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-ss",
            f"{start}",
            "-t",
            f"{length}",
            "-i",
            str(source_file),
            "-vf",
            filters,
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            str(target),
        ],
        check=True,
    )


def build(items: list[tuple[Source, float, float]], output: Path, raw_dir: Path = RAW_DIR) -> float:
    """Cut every segment and join them into ``output``; returns the total seconds."""
    ffmpeg = ffmpeg_exe()
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for index, (source, start, end) in enumerate(items):
            part = Path(tmp) / f"part_{index:03d}.mp4"
            cut(ffmpeg, raw_dir / f"{source.id}.mp4", start, end, part)
            parts.append(part)
        listing = Path(tmp) / "parts.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        output.parent.mkdir(parents=True, exist_ok=True)
        join = ["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy"]
        subprocess.run(
            [ffmpeg, "-v", "error", "-y", *join, "-movflags", "+faststart", str(output)],
            check=True,
        )
    return sum(end - start for _, start, end in items)


def write_credits(sources: list[Source], path: Path = CREDITS) -> None:
    lines = [
        "# Fuentes de los videos de demostración",
        "",
        "Videos de YouTube usados **solo con fines académicos** (proyecto de título) para "
        "armar `assets/test_video.mp4` (cámara en vivo simulada) y `assets/contingency.mp4`. "
        "No se redistribuyen ni se usan para entrenar el modelo. Antes de un uso real por "
        "Colbún hay que pedir permiso a los autores o reemplazarlos. Generado por "
        "`scripts/build_videos.py` a partir de `assets/videos.csv`.",
        "",
        "| Uso | Especies | Canal | Video | Tramos (s) |",
        "|---|---|---|---|---|",
    ]
    for s in sources:
        segments = ", ".join(f"{a:g}–{b:g}" for a, b in s.segments)  # noqa: RUF001
        lines.append(
            f"| {s.use} | {', '.join(s.species)} | {s.channel} | "
            f"[{s.title.replace('|', '/')}]({s.url}) | {segments} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def guide_species() -> set[str]:
    from observatorio.data.seed import load_seed

    return {s.key for s in load_seed().species if s.active and s.in_catalog}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-download", action="store_true")
    args = parser.parse_args()

    sources = load_manifest()
    for warning in validate(sources, guide_species()):
        print(f"Aviso: {warning}")
    if not args.no_download:
        download(sources)
    for use, output in OUTPUTS.items():
        backup = output.with_name(f"{output.stem}_old{output.suffix}")
        if output.is_file() and not backup.exists():
            shutil.copy2(output, backup)
            print(f"Respaldo del video anterior: {backup.name}")
        seconds = build(playlist(sources, use), output)
        print(f"{output.name}: {seconds / 60:.1f} min")
    write_credits(sources)
    print(f"Fuentes: {CREDITS.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
