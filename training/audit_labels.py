"""Busca etiquetas dudosas en un dataset YOLO para revisarlas a mano (Fase 9).

    uv run python training/audit_labels.py --data <data.yaml> --out <carpeta> \
        --coco models/weights/yolo11l_openvino_model --species <modelo de especies> \
        [--muestra 100]

Un dataset etiquetado con IA y "aprobado" en bloque suele traer: aves sin recuadro (sobre todo
las del fondo), recuadros que no encierran un ave y especies cambiadas. Revisar miles de fotos a
mano es caro; esto compara las etiquetas con dos opiniones independientes y lista solo las fotos
donde no calzan:

  - un detector COCO grande (clase "bird"): no sabe de especies, pero no se entrenó con estas
    fotos, así que sirve para encontrar aves sin recuadro y recuadros vacíos;
  - un modelo de especies: si se entrenó con estas mismas fotos tiende a repetir sus errores,
    por eso solo cuenta cuando está MUY seguro de otra especie.

Además saca una muestra al azar (--muestra) para estimar cuántos errores hay en total, también
en las fotos que nadie marcó. Escribe en --out: fotos_dudosas.csv (una fila por foto, con los
motivos), muestra_al_azar.csv, resumen.txt y hojas de contacto (JPG) por motivo.
No modifica el dataset.
"""

from __future__ import annotations

import argparse
import csv
import os
import random
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

os.environ.setdefault("YOLO_AUTOINSTALL", "false")
os.environ.setdefault("YOLO_OFFLINE", "true")

import yaml  # type: ignore[import-untyped]
from PIL import Image, ImageDraw
from ultralytics import YOLO

COCO_BIRD = 14
MIN_AREA = 0.001  # boxes smaller than 0.1 % of the photo are too small to judge


@dataclass
class Box:
    cls: int
    x0: float
    y0: float
    x1: float
    y1: float
    conf: float = 1.0

    @property
    def area(self) -> float:
        return max(0.0, self.x1 - self.x0) * max(0.0, self.y1 - self.y0)


@dataclass
class Finding:
    image: Path
    split: str
    labels: list[Box]
    reasons: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)
    extra_boxes: list[Box] = field(default_factory=list)


def iou(a: Box, b: Box) -> float:
    inter = Box(0, max(a.x0, b.x0), max(a.y0, b.y0), min(a.x1, b.x1), min(a.y1, b.y1)).area
    union = a.area + b.area - inter
    return inter / union if union else 0.0


def covered(a: Box, b: Box) -> float:
    """Fraction of a inside b (a small box inside a big one is the same bird, e.g. head only)."""
    inter = Box(0, max(a.x0, b.x0), max(a.y0, b.y0), min(a.x1, b.x1), min(a.y1, b.y1)).area
    return inter / a.area if a.area else 0.0


def same_bird(a: Box, b: Box) -> bool:
    return iou(a, b) >= 0.3 or covered(a, b) >= 0.6 or covered(b, a) >= 0.6


def read_labels(path: Path) -> list[Box]:
    boxes = []
    if path.exists():
        for row in path.read_text().splitlines():
            parts = row.split()
            if len(parts) == 5:
                c, x, y, w, h = int(parts[0]), *map(float, parts[1:])
                boxes.append(Box(c, x - w / 2, y - h / 2, x + w / 2, y + h / 2))
    return boxes


def predict(model: YOLO, image: Path, conf: float, imgsz: int, device: str) -> list[Box]:
    r = model.predict(str(image), conf=conf, imgsz=imgsz, device=device, verbose=False)[0]
    out = []
    for c, p, xyxy in zip(
        r.boxes.cls.tolist(), r.boxes.conf.tolist(), r.boxes.xyxyn.tolist(), strict=True
    ):
        x0, y0, x1, y1 = xyxy
        out.append(Box(int(c), x0, y0, x1, y1, conf=p))
    return out


def dataset_images(data: Path) -> list[tuple[Path, str]]:
    cfg = yaml.safe_load(data.read_text(encoding="utf-8"))
    root = Path(cfg.get("path") or data.parent)
    out: list[tuple[Path, str]] = []
    for split in ("train", "val", "test"):
        if split not in cfg:
            continue
        src = root / cfg[split]
        if src.is_dir():
            imgs = sorted(src.rglob("*.jpg"))
        else:
            imgs = [
                root / line.strip()
                for line in src.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        out += [(p, split) for p in imgs]
    unique: dict[Path, str] = {}
    for p, s in out:
        unique.setdefault(p, s)  # an image listed twice keeps its first split
    return list(unique.items())


def label_path(image: Path) -> Path:
    parts = list(image.parts)
    i = len(parts) - 1 - parts[::-1].index("images")
    parts[i] = "labels"
    return Path(*parts).with_suffix(".txt")


def check(
    f: Finding, coco: list[Box], species: list[Box], names: dict[int, str], species_conf: float
) -> None:
    birds = [b for b in coco if b.cls == COCO_BIRD]  # every COCO bird down to conf 0.1
    # 1) A bird the labels miss. COCO alone calls butterflies, snails or flowers "bird", so in a
    #    photo WITHOUT labelled birds both models must agree. In a photo that already has birds
    #    a confident COCO bird is enough: the species model, trained on these same labels, has
    #    learnt to ignore what the labels ignore (chicks, birds in the background).
    candidates = [b for b in birds if b.conf >= 0.4] + [
        s for s in species if s.conf >= species_conf
    ]
    for b in candidates:
        known = f.labels + f.extra_boxes
        if b.area < MIN_AREA or any(same_bird(b, k) for k in known):
            continue
        other = species if b in birds else birds
        agreed = any(same_bird(b, o) and o.conf >= 0.25 for o in other)
        if agreed or (f.labels and b in birds and b.conf >= 0.5):
            f.extra_boxes.append(b)
    if f.extra_boxes:
        f.reasons.append("ave_sin_recuadro")
        f.details.append(f"{len(f.extra_boxes)} ave(s) sin recuadro")
    # 2) A box where neither model sees a bird (only boxes big enough to judge).
    empty = [
        lab
        for lab in f.labels
        if lab.area >= 0.005
        and not any(same_bird(lab, b) for b in birds)
        and not any(same_bird(lab, s) for s in species)
    ]
    if empty:
        f.reasons.append("recuadro_sin_ave")
        f.details.append(f"{len(empty)} recuadro(s) sin ave visible para la IA")
    # 3) Species: the species model is very sure of ANOTHER class on a labelled box.
    for lab in f.labels:
        match = [s for s in species if iou(s, lab) >= 0.5]
        if not match:
            continue
        best = max(match, key=lambda s: s.conf)
        same = max((s.conf for s in match if s.cls == lab.cls), default=0.0)
        if best.cls != lab.cls and best.conf >= species_conf and best.conf > same + 0.2:
            f.reasons.append("especie_dudosa")
            f.details.append(
                f"{names.get(lab.cls, lab.cls)} -> IA: {names.get(best.cls, best.cls)} "
                f"{best.conf:.2f}"
            )
            break


def sheet(
    findings: list[Finding], names: dict[int, str], out: Path, title: str, per_sheet: int = 24
) -> int:
    """Contact sheets: green = label, red dashed = bird the labels miss."""
    w, cols = 320, 6
    n = 0
    for start in range(0, len(findings), per_sheet):
        chunk = findings[start : start + per_sheet]
        rows = (len(chunk) + cols - 1) // cols
        canvas = Image.new("RGB", (cols * w, rows * (w + 34)), "white")
        draw_c = ImageDraw.Draw(canvas)
        for i, f in enumerate(chunk):
            im = Image.open(f.image).convert("RGB")
            im.thumbnail((w, w))
            d = ImageDraw.Draw(im)
            iw, ih = im.size
            for lab in f.labels:
                d.rectangle(
                    [lab.x0 * iw, lab.y0 * ih, lab.x1 * iw, lab.y1 * ih],
                    outline=(0, 220, 0),
                    width=2,
                )
                d.text(
                    (lab.x0 * iw + 2, lab.y0 * ih + 1),
                    names.get(lab.cls, str(lab.cls))[:14],
                    fill=(255, 255, 0),
                )
            for b in f.extra_boxes:
                d.rectangle(
                    [b.x0 * iw, b.y0 * ih, b.x1 * iw, b.y1 * ih], outline=(255, 0, 0), width=3
                )
            x, y = (i % cols) * w, (i // cols) * (w + 34)
            canvas.paste(im, (x, y))
            draw_c.text((x + 2, y + w + 2), f.image.name[:44], fill=(0, 0, 0))
            draw_c.text((x + 2, y + w + 16), "; ".join(f.details)[:50], fill=(160, 0, 0))
        n += 1
        canvas.save(out / f"{title}_{n:02d}.jpg", quality=82)
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument(
        "--data", type=Path, required=True, help="data.yaml del dataset (rutas train/val/test)"
    )
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument(
        "--coco", type=Path, required=True, help="detector COCO (.pt o *_openvino_model)"
    )
    ap.add_argument(
        "--species", type=Path, required=True, help="modelo de especies con las MISMAS clases"
    )
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--species-imgsz", type=int, default=None)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--species-conf", type=float, default=0.6)
    ap.add_argument("--muestra", type=int, default=100)
    ap.add_argument("--semilla", type=int, default=42)
    args = ap.parse_args()

    names = {
        int(k): v for k, v in yaml.safe_load(args.data.read_text(encoding="utf-8"))["names"].items()
    }
    coco, species = YOLO(str(args.coco), task="detect"), YOLO(str(args.species), task="detect")
    images = dataset_images(args.data)
    args.out.mkdir(parents=True, exist_ok=True)
    findings: list[Finding] = []
    for i, (img, split) in enumerate(images, 1):
        f = Finding(img, split, read_labels(label_path(img)))
        coco_boxes = predict(coco, img, 0.1, args.imgsz, args.device)
        species_boxes = predict(species, img, 0.1, args.species_imgsz or args.imgsz, args.device)
        # Low confidence (0.1) so a faint bird still counts as "a bird is there" for check 2.
        check(f, coco_boxes, species_boxes, names, args.species_conf)
        findings.append(f)
        if i % 200 == 0:
            print(
                f"{i}/{len(images)} fotos · dudosas: {sum(bool(x.reasons) for x in findings)}",
                flush=True,
            )

    flagged = [f for f in findings if f.reasons]
    random.seed(args.semilla)
    sample = random.sample(findings, min(args.muestra, len(findings)))

    def group(p: Path) -> str:
        n = p.name
        return n.split("__")[0] if "__" in n else n.split("_")[0]

    with (args.out / "fotos_dudosas.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["foto", "division", "grupo", "motivos", "detalle", "ruta"])
        for f in flagged:
            w.writerow(
                [
                    f.image.name,
                    f.split,
                    group(f.image),
                    ",".join(f.reasons),
                    "; ".join(f.details),
                    str(f.image),
                ]
            )
    with (args.out / "muestra_al_azar.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(
            [
                "foto",
                "division",
                "grupo",
                "marcada_por_ia",
                "error_encontrado (llenar: no / falta ave / especie / recuadro)",
                "ruta",
            ]
        )
        for f in sample:
            w.writerow(
                [
                    f.image.name,
                    f.split,
                    group(f.image),
                    ",".join(f.reasons) or "no",
                    "",
                    str(f.image),
                ]
            )

    reasons = Counter(r for f in flagged for r in f.reasons)
    by_group = Counter(group(f.image) for f in flagged)
    totals = Counter(group(f.image) for f in findings)
    lines = [
        f"Fotos revisadas por la IA: {len(findings)} · dudosas: {len(flagged)} "
        f"({100 * len(flagged) / len(findings):.0f} %)",
        "Por motivo: " + ", ".join(f"{k} {v}" for k, v in reasons.most_common()),
        "Por grupo (dudosas / total):",
        *[f"  {g}: {by_group[g]} / {totals[g]}" for g in sorted(totals)],
    ]
    for reason in reasons:
        chosen = [f for f in flagged if reason in f.reasons]
        lines.append(f"Hojas '{reason}': {sheet(chosen, names, args.out, reason)}")
    lines.append(
        f"Muestra al azar: {len(sample)} fotos -> hojas 'muestra': "
        f"{sheet(sample, names, args.out, 'muestra')}"
    )
    (args.out / "resumen.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
