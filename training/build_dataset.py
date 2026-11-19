"""Arma el paquete de entrenamiento (Fase 9): dataset YOLO + kit para el PC con GPU NVIDIA.

    uv run python training/build_dataset.py \
        --revisado "<Dataset aves>/_revision/Revision aves - Manuel/revisado" \
        --revisado "<Dataset aves>/_revision/revisado - Diego" \
        --revisado "<Dataset aves>/_revision/revisado - Michael" \
        --out "<Dataset aves>/_entrenamiento/Entrenamiento aves"

(<Dataset aves> = C:/Users/Manuel/Documents/Dataset aves, que es también el valor de --fotos.)

Cada --revisado es una carpeta "revisado" exportada de Label Studio (<Ave>/labels/<foto>.txt).
Solo entran las fotos con archivo de etiquetas (enviadas o del grupo A sin abrir); las saltadas,
las pendientes, las de _prelabel/excluir.csv y las que quedaron sin ningún recuadro no entran.
Las fotos se toman de <fotos>/<Ave>/<foto>.jpg y se dividen por ave en entrenamiento/validación/
prueba (80/10/10, semilla fija: volver a correrlo da la misma división).

Sale <out>/ con dataset/ (images, labels, clases.json, manifiesto.csv, fuentes/), el kit de
training/kit (entrenar.py, .bat, ENTRENAMIENTO.md, pyproject + uv.lock), los pesos base y
<out>.zip para llevarlo al otro PC. Nada de esto va a git.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageOps

PROJECT_ROOT = Path(__file__).resolve().parents[1]
KIT = Path(__file__).resolve().parent / "kit"
KIT_FILES = (
    "entrenar.py",
    "pyproject.toml",
    "uv.lock",
    "ENTRENAMIENTO.md",
    "1 - Probar instalacion.bat",
    "2 - Entrenar.bat",
)
SPLITS = ("train", "val", "test")


def read_boxes(path: Path, n_classes: int) -> list[str]:
    """Valid YOLO lines (class in range, box inside the image, clipped to [0, 1])."""
    out = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        parts = raw.split()
        if len(parts) != 5:
            continue
        c, x, y, w, h = int(parts[0]), *map(float, parts[1:])
        x0, y0 = max(0.0, x - w / 2), max(0.0, y - h / 2)
        x1, y1 = min(1.0, x + w / 2), min(1.0, y + h / 2)
        if not 0 <= c < n_classes or x1 - x0 <= 0.001 or y1 - y0 <= 0.001:
            continue
        out.append(f"{c} {(x0 + x1) / 2:.6f} {(y0 + y1) / 2:.6f} {x1 - x0:.6f} {y1 - y0:.6f}")
    return out


def copy_image(src: Path, dst: Path) -> None:
    """Copy as is, or bake in the EXIF rotation (the boxes were drawn on the rotated view)."""
    with Image.open(src) as im:
        if im.getexif().get(0x0112, 1) == 1:
            shutil.copy2(src, dst)
        else:
            ImageOps.exif_transpose(im).convert("RGB").save(dst, quality=95)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--revisado", type=Path, action="append", required=True)
    ap.add_argument("--fotos", type=Path, default=Path("C:/Users/Manuel/Documents/Dataset aves"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--val", type=float, default=0.10)
    ap.add_argument("--test", type=float, default=0.10)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--pesos", nargs="*", default=["yolo11s.pt"])
    ap.add_argument("--sin-zip", action="store_true")
    args = ap.parse_args()

    prelabel = args.fotos / "_prelabel"
    classes = json.loads((prelabel / "clases.json").read_text(encoding="utf-8"))
    names = {c["id"]: c["nombre"] for c in classes}
    excluded: dict[str, str] = {}
    with (prelabel / "excluir.csv").open(encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh, delimiter=";"):
            excluded[Path(row["foto"]).stem] = row["motivo"]

    # bird folder -> [(photo stem, yolo lines, source folder)]
    birds: dict[str, list[tuple[str, list[str], str]]] = defaultdict(list)
    dropped: list[tuple[str, str]] = []
    for rev in args.revisado:
        for bird_dir in sorted(p for p in rev.iterdir() if (p / "labels").is_dir()):
            for lbl in sorted((bird_dir / "labels").glob("*.txt")):
                if lbl.stem in excluded:
                    dropped.append((lbl.stem, excluded[lbl.stem]))
                    continue
                if not (args.fotos / bird_dir.name / f"{lbl.stem}.jpg").exists():
                    dropped.append((lbl.stem, "falta la foto"))
                    continue
                lines = read_boxes(lbl, len(classes))
                if not lines:
                    dropped.append((lbl.stem, "enviada sin recuadros"))
                    continue
                birds[bird_dir.name].append((lbl.stem, lines, rev.parent.name + "/" + rev.name))
    if not birds:
        sys.exit("No se encontraron etiquetas en las carpetas --revisado.")

    out = args.out
    if out.exists():
        shutil.rmtree(out)
    ds = out / "dataset"
    for split in SPLITS:
        (ds / "images" / split).mkdir(parents=True)
        (ds / "labels" / split).mkdir(parents=True)
    (ds / "fuentes").mkdir()

    rng = random.Random(args.seed)
    manifest = []
    split_photos: Counter[tuple[str, str]] = Counter()
    split_boxes: Counter[tuple[str, int]] = Counter()
    for bird, items in sorted(birds.items()):
        items.sort()
        rng.shuffle(items)
        n_val, n_test = round(len(items) * args.val), round(len(items) * args.test)
        parts = {"test": items[:n_test], "val": items[n_test : n_test + n_val],
                 "train": items[n_test + n_val :]}  # fmt: skip
        for split, chunk in parts.items():
            for stem, lines, source in chunk:
                copy_image(args.fotos / bird / f"{stem}.jpg", ds / "images" / split / f"{stem}.jpg")
                (ds / "labels" / split / f"{stem}.txt").write_text(
                    "\n".join(lines) + "\n", encoding="utf-8"
                )
                split_photos[(bird, split)] += 1
                for line in lines:
                    split_boxes[(split, int(line.split()[0]))] += 1
                manifest.append([f"{stem}.jpg", bird, split, len(lines), source])
        fuentes = args.fotos / bird / "fuentes.xlsx"
        if fuentes.exists():
            shutil.copy2(fuentes, ds / "fuentes" / f"{bird}.xlsx")

    shutil.copy2(prelabel / "clases.json", ds / "clases.json")
    with (ds / "manifiesto.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["foto", "ave", "division", "recuadros", "revision"])
        w.writerows(manifest)
    with (ds / "descartadas.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["foto", "motivo"])
        w.writerows(dropped)

    for name in KIT_FILES:
        src = KIT / name
        if name.endswith(".bat"):  # cmd needs CRLF line endings
            text = src.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", "\r\n")
            (out / name).write_bytes(text.encode("utf-8"))
        else:
            shutil.copy2(src, out / name)
    for weights in args.pesos:
        src = PROJECT_ROOT / "models" / "weights" / weights
        if src.exists():
            shutil.copy2(src, out / weights)

    print(f"{'Ave':<28}{'train':>7}{'val':>6}{'test':>6}")
    for bird in sorted(birds):
        cells = (f"{split_photos[(bird, s)]:>{w}}" for s, w in zip(SPLITS, (7, 6, 6), strict=True))
        print(f"{bird:<28}" + "".join(cells))
    print("\nRecuadros por especie (train / val / test):")
    for cid in sorted({c for _, c in split_boxes}):
        counts = " / ".join(str(split_boxes[(s, cid)]) for s in SPLITS)
        print(f"  {cid} {names[cid]:<28}{counts}")
    print(f"\nFuera del dataset: {len(dropped)} (detalle en dataset/descartadas.csv)")
    for stem, why in dropped:
        print(f"  {stem}: {why}")

    if not args.sin_zip:
        zip_path = out.with_suffix(".zip")
        zip_path.unlink(missing_ok=True)
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as zf:  # jpg/pt do not compress
            for f in sorted(out.rglob("*")):
                if f.is_file():
                    zf.write(f, Path(out.name) / f.relative_to(out))
        print(f"\nZip: {zip_path} ({zip_path.stat().st_size / 1024**2:.0f} MB)")
    print(f"Paquete: {out}")


if __name__ == "__main__":
    main()
