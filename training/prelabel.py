"""Pre-etiqueta las fotos del dataset de la Fase 9: recuadros de "ave" con la especie de la carpeta.

    uv run python training/prelabel.py --src "C:/Users/Manuel/Documents/Dataset aves" \
        --out "C:/Users/Manuel/Documents/Dataset aves/_piloto" --sample 100

Un detector COCO genérico (clase "bird") busca las aves de cada foto y cada recuadro recibe la
especie de la carpeta (las fotos son de iNaturalist con grado investigación). El resultado es una
SUGERENCIA para revisar a mano en Label Studio o Roboflow, nunca un dataset final: en una foto
puede haber otras especies, o el detector puede saltarse aves de una bandada.

Las fotos quedan en dos grupos, cada uno con una carpeta por ave:
  A_una_ave/  una sola ave detectada con certeza ≥ 0,5: casi siempre correcta, basta mirarla
  B_revisar/  varias aves, certeza baja, recuadros duplicados o ninguna ave: revisar en la
              herramienta (borrar especies ajenas, corregir la especie, agregar aves faltantes)
Formato YOLO (lo mismo que exporta Roboflow), en <grupo>/<ave>/:
  images/<foto>.jpg · labels/<foto>.txt ("clase cx cy ancho alto", relativos a la foto)
En la raíz: data.yaml (número → nombre de clase), clases.json (lo mismo con el nombre en
español, para la revisión en training/review/), revision.csv (una fila por foto, con su grupo
y alertas) y revision/A_<ave>_NN.jpg (miniaturas del grupo A con los recuadros, para mirarlas).

Mejora sobre la detección cruda: se borra un recuadro que queda casi entero dentro de otro
(cabeza y cuerpo de la misma ave); esas fotos igual van al grupo B por si eran dos aves.

Los números de clase son fijos para las 8 aves activas de seed/species.json (orden del archivo),
así agregar aves después no renumera lo ya etiquetado. Las fotos nunca van a git.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from ultralytics import YOLO

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SPECIES_SEED = PROJECT_ROOT / "seed" / "species.json"
COCO_BIRD = 14
LOW_CONF = 0.5  # below this the box is flagged for review
CONTAINED = 0.85  # a box with this share of its area inside a bigger box is a duplicate
GROUP_A, GROUP_B = "A_una_ave", "B_revisar"
Box = tuple[float, float, float, float, float]  # cx cy w h conf, relative to the photo
SHEET_COLS, SHEET_ROWS, CELL = 6, 5, 300


@dataclass
class Result:
    file: str
    species: str
    raw: list[Box] = field(default_factory=list)  # as detected
    boxes: list[Box] = field(default_factory=list)  # without duplicates

    @property
    def flags(self) -> list[str]:
        out = []
        if not self.raw:
            out.append("sin_ave")
        if len(self.raw) > 1:
            out.append("varias")
        if any(b[4] < LOW_CONF for b in self.raw):
            out.append("baja_certeza")
        if len(self.boxes) < len(self.raw):
            out.append("duplicado")
        return out

    @property
    def group(self) -> str:
        return GROUP_B if self.flags else GROUP_A


def load_classes() -> list[tuple[str, str]]:
    """(key, carpeta) de las aves activas, sin la ficha genérica, en el orden de la semilla."""
    data = json.loads(SPECIES_SEED.read_text(encoding="utf-8"))
    return [
        (s["key"], s["texts"]["es"]["common_name"])
        for s in data["species"]
        if s["key"] != "ave" and s.get("active", True)
    ]


def write_classes(out: Path, classes: list[tuple[str, str]]) -> None:
    """clases.json: número, clave y nombre en español (lo usa la revisión en Label Studio)."""
    rows = [{"id": i, "key": key, "nombre": name} for i, (key, name) in enumerate(classes)]
    (out / "clases.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def drop_contained(boxes: list[Box]) -> list[Box]:
    """Quita los recuadros que quedan casi enteros dentro de uno más grande."""

    def corners(b: Box) -> tuple[float, float, float, float]:
        return b[0] - b[2] / 2, b[1] - b[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2

    kept: list[Box] = []
    for box in sorted(boxes, key=lambda b: b[2] * b[3], reverse=True):
        x0, y0, x1, y1 = corners(box)
        inside = False
        for big in kept:
            a0, b0, a1, b1 = corners(big)
            overlap = max(0.0, min(x1, a1) - max(x0, a0)) * max(0.0, min(y1, b1) - max(y0, b0))
            if overlap >= CONTAINED * box[2] * box[3]:
                inside = True
                break
        if not inside:
            kept.append(box)
    return kept


def detect(model: YOLO, path: Path, imgsz: int, conf: float) -> list[Box]:
    res = model.predict(str(path), imgsz=imgsz, conf=conf, classes=[COCO_BIRD], verbose=False)[0]
    return [
        (*(round(v, 6) for v in box.xywhn[0].tolist()), round(float(box.conf[0]), 3))
        for box in res.boxes
    ]


def draw(path: Path, result: Result) -> Image.Image:
    with Image.open(path) as src:
        img = ImageOps.exif_transpose(src).convert("RGB")
    w, h = img.size
    pen = ImageDraw.Draw(img)
    width = max(3, w // 200)
    font = ImageFont.load_default(size=max(18, w // 30))
    for cx, cy, bw, bh, c in result.boxes:
        color = "#00E000" if c >= LOW_CONF else "#FF8C00"
        x0, y0, x1, y1 = (cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h
        pen.rectangle((x0, y0, x1, y1), outline=color, width=width)
        pen.text(
            (x0 + width, y0 + width),
            f"{c:.2f}",
            fill=color,
            font=font,
            stroke_width=2,
            stroke_fill="black",
        )
    return img


def review_sheets(out: Path, folder_name: str, items: list[tuple[Path, Result]]) -> None:
    """Miniaturas numeradas (el número de la foto va arriba de cada una)."""
    per_sheet = SHEET_COLS * SHEET_ROWS
    font = ImageFont.load_default(size=16)
    for n in range(math.ceil(len(items) / per_sheet)):
        chunk = items[n * per_sheet : (n + 1) * per_sheet]
        rows = math.ceil(len(chunk) / SHEET_COLS)
        sheet = Image.new("RGB", (SHEET_COLS * (CELL + 4) + 4, rows * (CELL + 24) + 4), "#DDDDDD")
        pen = ImageDraw.Draw(sheet)
        for i, (path, result) in enumerate(chunk):
            thumb = ImageOps.contain(draw(path, result), (CELL, CELL))
            x = 4 + (i % SHEET_COLS) * (CELL + 4)
            y = 4 + (i // SHEET_COLS) * (CELL + 24)
            sheet.paste(thumb, (x + (CELL - thumb.width) // 2, y + 20 + (CELL - thumb.height) // 2))
            label = f"{path.stem.rsplit('_', 1)[-1]} {' '.join(result.flags)}"
            pen.text((x + 2, y + 1), label, fill="#B00000" if result.flags else "black", font=font)
        sheet.save(out / "revision" / f"A_{folder_name}_{n + 1:02d}.jpg", quality=85)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--src", type=Path, required=True, help="carpeta con una subcarpeta por ave"
    )
    parser.add_argument("--out", type=Path, required=True, help="carpeta nueva para el resultado")
    parser.add_argument("--sample", type=int, default=0, help="fotos al azar por ave (0 = todas)")
    parser.add_argument(
        "--weights", default=str(PROJECT_ROOT / "models" / "weights" / "yolo11l.pt")
    )
    parser.add_argument("--imgsz", type=int, default=960)
    parser.add_argument("--conf", type=float, default=0.25)
    args = parser.parse_args()

    classes = load_classes()
    present = [
        (i, key, name) for i, (key, name) in enumerate(classes) if (args.src / name).is_dir()
    ]
    if not present:
        sys.exit(f"No hay carpetas de aves en {args.src}")
    (args.out / "revision").mkdir(parents=True, exist_ok=True)
    model = YOLO(args.weights)
    rows: list[Result] = []
    start = time.perf_counter()
    for class_id, key, name in present:
        files = sorted(p for p in (args.src / name).glob(f"{key}_*.jpg"))
        if args.sample:
            files = sorted(random.Random(0).sample(files, min(args.sample, len(files))))
        print(f"== {name}: {len(files)} fotos", flush=True)
        for group in (GROUP_A, GROUP_B):
            for sub in ("images", "labels"):
                (args.out / group / name / sub).mkdir(parents=True, exist_ok=True)
        clean = []
        for path in files:
            raw = detect(model, path, args.imgsz, args.conf)
            result = Result(path.name, key, raw, drop_contained(raw))
            dest = args.out / result.group / name
            shutil.copy2(path, dest / "images" / path.name)
            lines = [f"{class_id} {cx} {cy} {w} {h}" for cx, cy, w, h, _ in result.boxes]
            (dest / "labels" / f"{path.stem}.txt").write_text("\n".join(lines), encoding="utf-8")
            rows.append(result)
            if result.group == GROUP_A:
                clean.append((path, result))
        review_sheets(args.out, name, clean)

    names = "\n".join(f"  {i}: {key}" for i, (key, _) in enumerate(classes))
    (args.out / "data.yaml").write_text(
        f"# Clases fijas; la división en entrenamiento y validación se arma al entrenar\n"
        f"names:\n{names}\n",
        encoding="utf-8",
    )
    write_classes(args.out, classes)
    with (args.out / "revision.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(["foto", "ave", "grupo", "recuadros", "certeza_min", "alertas"])
        for r in rows:
            low = min((b[4] for b in r.raw), default="")
            writer.writerow([r.file, r.species, r.group, len(r.boxes), low, " ".join(r.flags)])

    elapsed = time.perf_counter() - start
    print(
        f"\n{len(rows)} fotos en {elapsed / 60:.1f} min ({elapsed / max(len(rows), 1):.2f} s/foto)"
    )
    for _, key, name in present:
        mine = [r for r in rows if r.species == key]
        flagged = {
            f: sum(f in r.flags for r in mine)
            for f in ("sin_ave", "varias", "baja_certeza", "duplicado")
        }
        in_a = sum(r.group == GROUP_A for r in mine)
        print(
            f"{name:28s} grupo A {in_a:3d}/{len(mine)}  "
            + "  ".join(f"{k} {v}" for k, v in flagged.items())
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
