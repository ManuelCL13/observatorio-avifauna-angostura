"""Fase C: junta nuestro dataset (4 aves) con el de Seba (8 aves + otras + fondos), ya revisados.

    uv run python training/merge_dataset.py --out "<Dataset mejorado>/Entrenamiento 9 clases"

Fuentes (rutas por defecto en Documentos):
- nuestro: "Dataset aves/_entrenamiento/Entrenamiento aves/dataset" (ids ya como en clases.json)
  + la revisión "Dataset mejorado/Revision nuestras/revisado".
- Seba: "Dataset Seba/Dataset" (ids en su orden: se pasan a clases.json por nombre)
  + "Revision Seba/revisado" y "Revision especies Seba/revisado".

Una foto revisada usa las etiquetas exportadas (ids de clases.json); una descartada (Skip) no entra.
Nuestras fotos quedan en la división (train/val/test) que ya tenían, así la prueba sigue siendo
comparable con el modelo de 4 aves. Las de Seba se dividen de nuevo 80/10/10 por especie (semilla
42): su división de prueba casi no traía sus 8 especies. Exclusiones decididas en la Fase C:
todos los pato rana de Seba (son Oxyura ferruginea, no la especie de la guía) y toda foto de Seba
que aún traiga ese recuadro, las fotos "extra" de Seba de pato cuchara, tagua y yeco, la bandada
de gaviotas 674f9a4c y dos duplicados. Los recuadros repetidos (misma clase, IoU > 0,9) se juntan.
Las fotos sin recuadros solo entran si son fondos (fondo_*). Sale dataset/ + el kit de
entrenamiento + <out>.zip; nada de esto va a git.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from build_dataset import KIT, KIT_FILES, PROJECT_ROOT, SPLITS, copy_image, read_boxes

DOCS = Path.home() / "Documents"
MEJORADO = DOCS / "Dataset mejorado"

# Seba's class ids -> clases.json ids (his pato_jergon = jergón grande: joint jergón class)
SEBA_TO_OURS = {0: 0, 1: 1, 2: 2, 3: 4, 4: 3, 5: 5, 6: 6, 7: 7, 8: 8}
SEBA_RANA = 5  # Oxyura ferruginea in Seba's data: never trained as "pato rana de pico delgado"
EXCLUDE_PREFIXES = {
    "pato_rana__": "pato rana de Seba (pico ancho, otra especie)",
    "pato_cuchara__extra_": "extra de Seba sin especie confirmada",
    "tagua_comun__extra_": "extra de Seba sin especie confirmada",
    "yeco__extra_": "extra de Seba sin especie confirmada",
}
EXCLUDE_STEMS = {
    "gaviota_de_franklin__extra_d956f80e398f9892674f9a4c": "bandada imposible de marcar",
    "otra_garza_cuca_760008881": "duplicado de otra_garza_cuca_752970503",
    "otra_garza_grande_763685576": "duplicado de otra_garza_grande_760570147",
}


@dataclass
class Photo:
    stem: str
    image: Path
    split: str
    lines: list[str]
    origin: str  # "nuestro" | "seba"
    source: str  # where the final labels came from


def read_review(folder: Path) -> tuple[dict[str, str], dict[str, Path]]:
    """(photo -> estado, photo -> exported label file) of one exported Label Studio review."""
    summary = next(folder.glob("resumen_*.csv"))
    with summary.open(encoding="utf-8-sig") as fh:
        states = {row["foto"]: row["estado"] for row in csv.DictReader(fh, delimiter=";")}
    labels = {p.stem: p for p in folder.glob("*/labels/*.txt")}
    return states, labels


def remap(lines: list[str], table: dict[int, int]) -> list[str]:
    out = []
    for line in lines:
        c, rest = line.split(" ", 1)
        out.append(f"{table[int(c)]} {rest}")
    return out


def iou(a: list[float], b: list[float]) -> float:
    ax0, ay0, ax1, ay1 = a[0] - a[2] / 2, a[1] - a[3] / 2, a[0] + a[2] / 2, a[1] + a[3] / 2
    bx0, by0, bx1, by1 = b[0] - b[2] / 2, b[1] - b[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    iw, ih = max(0.0, min(ax1, bx1) - max(ax0, bx0)), max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def dedupe(lines: list[str]) -> tuple[list[str], int]:
    kept: list[tuple[int, list[float]]] = []
    out = []
    for line in lines:
        c, *xywh = line.split()
        box = [float(v) for v in xywh]
        if any(kc == int(c) and iou(kb, box) > 0.9 for kc, kb in kept):
            continue
        kept.append((int(c), box))
        out.append(line)
    return out, len(lines) - len(out)


def collect(
    root: Path, origin: str, reviews: list[Path], n_classes: int, table: dict[int, int] | None
) -> tuple[list[Photo], list[tuple[str, str, str]]]:
    states: dict[str, str] = {}
    exported: dict[str, tuple[Path, str]] = {}
    for rev in reviews:
        s, labels = read_review(rev)
        states.update(s)
        exported.update({k: (v, rev.parent.name) for k, v in labels.items()})

    photos, dropped = [], []
    seen: set[str] = set()
    for split in SPLITS:
        for image in sorted((root / "images" / split).glob("*.jpg")):
            stem = image.stem
            if stem in seen:  # Seba's data has a few photos in both train and val: keep train only
                dropped.append((origin, stem, f"repetida en train y {split}"))
                continue
            seen.add(stem)
            why = EXCLUDE_STEMS.get(stem) or next(
                (w for p, w in EXCLUDE_PREFIXES.items() if origin == "seba" and stem.startswith(p)),
                None,
            )
            if why:
                dropped.append((origin, stem, why))
                continue
            state = states.get(stem)
            if state == "descartada":
                dropped.append((origin, stem, "descartada en la revisión"))
                continue
            if state and state.startswith("revisada") and stem in exported:
                lbl, source = exported[stem]
                lines = read_boxes(lbl, n_classes)  # already in clases.json ids
            else:
                lbl = root / "labels" / split / f"{stem}.txt"
                source = "original"
                raw = read_boxes(lbl, 99) if lbl.exists() else []
                if table is not None and any(int(x.split()[0]) == SEBA_RANA for x in raw):
                    dropped.append((origin, stem, "trae un pato rana de Seba (pico ancho)"))
                    continue
                lines = remap(raw, table) if table is not None else raw
                lines = [x for x in lines if int(x.split()[0]) < n_classes]
            if origin == "seba" and any(int(x.split()[0]) == SEBA_RANA for x in lines):
                dropped.append((origin, stem, "revisada pero trae un pato rana de Seba"))
                continue
            if not lines and not stem.startswith("fondo_"):
                dropped.append((origin, stem, "sin recuadros"))
                continue
            photos.append(Photo(stem, image, split, lines, origin, source))
    return photos, dropped


def group_of(stem: str) -> str:
    """cisne_cuello_negro__1_2 -> cisne_cuello_negro · otra_garza_cuca_123 -> otra_garza_cuca."""
    return stem.split("__")[0] if "__" in stem else stem.rsplit("_", 1)[0]


def resplit(photos: list[Photo], seed: int, val: float = 0.10, test: float = 0.10) -> None:
    """New 80/10/10 split per group (Seba's own test split has almost none of his 8 species)."""
    groups: dict[str, list[Photo]] = {}
    for p in sorted(photos, key=lambda p: p.stem):
        groups.setdefault(group_of(p.stem), []).append(p)
    rng = random.Random(seed)
    for items in groups.values():
        rng.shuffle(items)
        n_val, n_test = round(len(items) * val), round(len(items) * test)
        for i, p in enumerate(items):
            p.split = "test" if i < n_test else "val" if i < n_test + n_val else "train"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ours_dir = DOCS / "Dataset aves/_entrenamiento/Entrenamiento aves/dataset"
    ap.add_argument("--nuestro", type=Path, default=ours_dir)
    ap.add_argument("--seba", type=Path, default=DOCS / "Dataset Seba/Dataset")
    ap.add_argument("--clases", type=Path, default=MEJORADO / "clases.json")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--horas", type=float, default=6.0, help="tiempo máximo de entrenamiento")
    ap.add_argument("--nombre", default="modelo_aves9", help="prefijo del modelo entrenado")
    ap.add_argument("--pesos", nargs="*", default=["yolo11s.pt"])
    ap.add_argument("--sin-zip", action="store_true")
    args = ap.parse_args()

    all_classes = json.loads(args.clases.read_text(encoding="utf-8"))
    classes = [c for c in all_classes if not c.get("pendiente")]
    n = len(classes)
    if [c["id"] for c in classes] != list(range(n)):
        sys.exit("clases.json: los ids deben ser 0..n-1 (sin contar la clase pendiente)")
    names = {c["id"]: c["nombre"] for c in classes}

    ours, dropped = collect(
        args.nuestro, "nuestro", [MEJORADO / "Revision nuestras/revisado"], n, None
    )
    seba, dropped_seba = collect(
        args.seba,
        "seba",
        [MEJORADO / "Revision Seba/revisado", MEJORADO / "Revision especies Seba/revisado"],
        n,
        SEBA_TO_OURS,
    )
    dropped += dropped_seba
    resplit(seba, seed=42)
    photos = ours + seba
    stems = Counter(p.stem for p in photos)
    if clash := [s for s, k in stems.items() if k > 1]:
        sys.exit(f"Fotos con el mismo nombre en ambos datasets: {clash[:5]}")

    out = args.out
    if out.exists():
        shutil.rmtree(out)
    ds = out / "dataset"
    for split in SPLITS:
        (ds / "images" / split).mkdir(parents=True)
        (ds / "labels" / split).mkdir(parents=True)

    merged_boxes = 0
    per_split: Counter[tuple[str, str]] = Counter()
    boxes: Counter[tuple[str, int]] = Counter()
    photos_with: Counter[tuple[str, int]] = Counter()
    manifest = []
    for p in photos:
        lines, removed = dedupe(p.lines)
        merged_boxes += removed
        copy_image(p.image, ds / "images" / p.split / p.image.name)
        (ds / "labels" / p.split / f"{p.stem}.txt").write_text(
            "".join(f"{x}\n" for x in lines), encoding="utf-8"
        )
        per_split[(p.origin, p.split)] += 1
        for c in {int(x.split()[0]) for x in lines}:
            photos_with[(p.split, c)] += 1
        for x in lines:
            boxes[(p.split, int(x.split()[0]))] += 1
        kind = "fondo" if not lines else "aves"
        manifest.append([p.image.name, p.origin, p.split, kind, len(lines), p.source])

    (ds / "clases.json").write_text(json.dumps(classes, ensure_ascii=False, indent=2), "utf-8")
    with (ds / "manifiesto.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["foto", "origen", "division", "tipo", "recuadros", "etiquetas"])
        w.writerows(manifest)
    with (ds / "descartadas.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["origen", "foto", "motivo"])
        w.writerows(dropped)
    fuentes = DOCS / "Dataset aves/_entrenamiento/Entrenamiento aves/dataset/fuentes"
    if fuentes.is_dir():
        shutil.copytree(fuentes, ds / "fuentes")

    for name in KIT_FILES:
        src = KIT / name
        if name.endswith(".bat"):  # cmd needs CRLF line endings
            text = src.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", "\r\n")
            (out / name).write_bytes(text.encode("utf-8"))
        else:
            shutil.copy2(src, out / name)
    (out / "ajustes.json").write_text(
        json.dumps({"horas": args.horas, "nombre": args.nombre}, indent=2) + "\n", "utf-8"
    )
    for weights in args.pesos:
        src = PROJECT_ROOT / "models" / "weights" / weights
        if src.exists():
            shutil.copy2(src, out / weights)

    report = [f"{'Origen':<10}{'train':>7}{'val':>6}{'test':>6}"]
    for origin in ("nuestro", "seba"):
        report.append(f"{origin:<10}" + "".join(f"{per_split[(origin, s)]:>{w}}"
                      for s, w in zip(SPLITS, (7, 6, 6), strict=True)))  # fmt: skip
    report.append("\nFotos / recuadros por clase (train · val · test):")
    for cid in range(n):
        cells = "  ·  ".join(f"{photos_with[(s, cid)]}/{boxes[(s, cid)]}" for s in SPLITS)
        report.append(f"  {cid} {names[cid]:<28}{cells}")
    bg = Counter(m[2] for m in manifest if m[3] == "fondo")
    report.append(f"  fondos (sin aves): {bg['train']} · {bg['val']} · {bg['test']}")
    report.append(f"\nRecuadros repetidos juntados: {merged_boxes}")
    why = Counter(d[2] for d in dropped)
    report.append(f"Fotos fuera del dataset: {len(dropped)} (detalle en dataset/descartadas.csv)")
    report += [f"  {k}: {v}" for k, v in why.most_common()]
    text = "\n".join(report)
    (out / "DATASET.txt").write_text(text + "\n", encoding="utf-8")
    print(text)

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
