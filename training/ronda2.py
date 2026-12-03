"""Pre-etiqueta las fotos de una ronda nueva y arma un paquete de revisión por grupo (Fase 9).

    uv run python training/ronda2.py --plan training/ronda2.json \
        --descargas "C:/Users/Manuel/Documents/Dataset ronda 2/descargas" \
        --clases "C:/Users/Manuel/Documents/Dataset mejorado/clases.json" \
        --out "C:/Users/Manuel/Documents/Dataset ronda 2" \
        --coco models/weights/yolo11l_openvino_model \
        --species models/weights/modelo_aves9_yolo11s_openvino_model --device intel:gpu

Las fotos vienen de training/fetch_inat.py --plan: cada carpeta es una especie de iNaturalist y
el plan dice a qué clase va (una de nuestras 8 aves o "bird" = otra ave) y en qué paquete y
proyecto de Label Studio se revisa.

Dos opiniones arman la sugerencia de cada foto:
  - un detector COCO grande ("bird"): pone los recuadros, con la clase que dice el plan;
  - nuestro modelo de especies: si está seguro (--species-conf) de OTRA de nuestras aves sobre un
    recuadro, ese recuadro queda como "¿Ave?" (clase pendiente: el revisor decide), y si ve un
    ave que COCO no marcó, la agrega como "¿Ave?".
Grupo A = una sola ave, segura, sin dudas de la IA. Grupo B = todo lo demás.
Cada foto lleva una nota (notas.csv) con la especie registrada en iNaturalist y lo que vio la IA.

Resultado en --out: "<paquete>/" con los .bat, INSTRUCCIONES.txt, clases.json, notas.csv,
labelstudio/revisar.py y A_una_ave|B_revisar/<proyecto>/images|labels, más su .zip.
No modifica las descargas (copia las fotos).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

os.environ.setdefault("YOLO_AUTOINSTALL", "false")
os.environ.setdefault("YOLO_OFFLINE", "true")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_labels import COCO_BIRD, Box, covered, predict, same_bird
from review.empaquetar import copy_bat, zip_folder
from ultralytics import YOLO

KIT = Path(__file__).resolve().parent / "review"
GROUP_A, GROUP_B = "A_una_ave", "B_revisar"
COCO_CONF = 0.25  # COCO boxes kept as suggestions
SURE = 0.5  # a single COCO bird at least this sure (and no doubts) goes to group A
DUPLICATE = 0.85  # a box with this share inside a bigger one is the same bird (head, body)
JERGON_NAME = "Pato jergón (chico o grande)"  # teacher: both in one class


def yolo(box: Box, cls: int) -> str:
    cx, cy = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
    w, h = box.x1 - box.x0, box.y1 - box.y0
    return f"{cls} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}"


def drop_duplicates(boxes: list[Box]) -> tuple[list[Box], bool]:
    keep = sorted(boxes, key=lambda b: b.area, reverse=True)
    out: list[Box] = []
    for b in keep:
        if any(covered(b, k) >= DUPLICATE for k in out):
            continue
        out.append(b)
    return out, len(out) < len(boxes)


def suggest(
    coco: list[Box],
    species: list[Box],
    target: int,
    pending: int,
    names: dict[int, str],
    species_conf: float,
) -> tuple[list[str], str, list[str]]:
    """Label lines, group and the AI part of the note for one photo."""
    birds, duplicated = drop_duplicates([b for b in coco if b.cls == COCO_BIRD])
    lines: list[str] = []
    notes: list[str] = []
    doubts = 0
    for b in birds:
        match = max((s for s in species if same_bird(b, s)), key=lambda s: s.conf, default=None)
        if match is not None and match.cls != target and match.conf >= species_conf:
            lines.append(yolo(b, pending))
            notes.append(f"IA: parece {names[match.cls]} ({match.conf:.2f})")
            doubts += 1
        else:
            lines.append(yolo(b, target))
    missing = [
        s for s in species if s.conf >= species_conf and not any(same_bird(s, b) for b in birds)
    ]
    for s in missing:
        lines.append(yolo(s, pending))
    if missing:
        notes.append(f"IA ve {len(missing)} ave(s) sin recuadro")
        doubts += len(missing)
    flags = []
    if not birds:
        flags.append("no se detectó ningún ave")
    elif len(birds) > 1:
        flags.append(f"{len(birds)} aves")
    if any(b.conf < SURE for b in birds):
        flags.append("certeza baja")
    if duplicated:
        flags.append("recuadros encimados")
    group = GROUP_A if len(birds) == 1 and not flags and not doubts else GROUP_B
    return lines, group, flags + notes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--plan", type=Path, required=True)
    ap.add_argument("--descargas", type=Path, required=True)
    ap.add_argument("--clases", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--coco", type=Path, required=True)
    ap.add_argument("--species", type=Path, required=True)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--species-conf", type=float, default=0.6)
    ap.add_argument("--sin-zip", action="store_true", help="dejar solo las carpetas")
    args = ap.parse_args()

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    classes = json.loads(args.clases.read_text(encoding="utf-8"))
    by_key = {c["key"]: c for c in classes}
    for c in classes:
        if c["key"] == "pato_jergon_chico":
            c["nombre"] = JERGON_NAME
    pending = next(c["id"] for c in classes if c.get("pendiente"))
    unknown = sorted({e["clase"] for e in plan["fotos"]} - set(by_key))
    if unknown:
        sys.exit(f"Clases del plan que no están en {args.clases}: {unknown}")
    packages = {int(k): v for k, v in plan["paquetes"].items()}
    for name in packages.values():
        if (args.out / name).exists():
            sys.exit(
                f"{args.out / name} ya existe: no se sobrescribe (puede tener revisión hecha)."
            )

    coco_model = YOLO(str(args.coco), task="detect")
    species_model = YOLO(str(args.species), task="detect")
    # The species model was trained with the ids of clases.json (minus "revisar"): check it
    model_names = {int(i): n for i, n in species_model.names.items()}
    wrong = {i: n for i, n in model_names.items() if n not in by_key or by_key[n]["id"] != i}
    if wrong:
        sys.exit(f"El modelo de especies no usa los ids de {args.clases}: {wrong}")
    spoken = {i: by_key[n]["nombre"] for i, n in model_names.items()}

    notes: dict[int, dict[str, str]] = defaultdict(dict)
    stats: dict[tuple[int, str], Counter[str]] = defaultdict(Counter)
    for e in plan["fotos"]:
        folder = args.descargas / e["carpeta"]
        images = sorted(p for p in folder.glob("*.jpg") if p.name != "muestra.jpg")
        if not images:
            print(f"  aviso: {folder} sin fotos", flush=True)
            continue
        target = by_key[e["clase"]]["id"]
        common = e["carpeta"].removeprefix("Otra - ")
        root = args.out / packages[e["paquete"]]
        print(f"{e['carpeta']}: {len(images)} fotos", flush=True)
        for img in images:
            coco = predict(coco_model, img, COCO_CONF, args.imgsz, args.device)
            species = predict(species_model, img, 0.25, args.imgsz, args.device)
            lines, group, parts = suggest(coco, species, target, pending, spoken, args.species_conf)
            dest = root / group / e["proyecto"]
            (dest / "images").mkdir(parents=True, exist_ok=True)
            (dest / "labels").mkdir(parents=True, exist_ok=True)
            shutil.copy2(img, dest / "images" / img.name)
            (dest / "labels" / f"{img.stem}.txt").write_text("\n".join(lines), encoding="utf-8")
            head = f"iNaturalist: {common} ({e['taxon']})"
            notes[e["paquete"]][img.stem] = " · ".join([head, *parts])
            stats[(e["paquete"], e["proyecto"])][group] += 1

    for number, name in packages.items():
        root = args.out / name
        if not root.exists():
            continue
        (root / "labelstudio").mkdir(parents=True, exist_ok=True)
        shutil.copy2(KIT / "revisar.py", root / "labelstudio" / "revisar.py")
        copy_bat(KIT / "Iniciar revision.bat", root / "1 - Iniciar revision.bat")
        copy_bat(KIT / "Exportar revision.bat", root / "2 - Exportar revision.bat")
        (root / "clases.json").write_text(
            json.dumps(classes, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with (root / "notas.csv").open("w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["foto", "nota"])
            w.writerows(sorted(notes[number].items()))
        lines = [f"\n{name}. Proyectos de Label Studio:"]
        total = Counter[str]()
        for (pkg, project), count in sorted(stats.items()):
            if pkg == number:
                lines.append(
                    f"  - {project}: {count[GROUP_B]} fotos del grupo B (revisar con calma) "
                    f"y {count[GROUP_A]} del grupo A"
                )
                total.update(count)
        lines.append(f"  Total: {total[GROUP_B] + total[GROUP_A]} fotos")
        text = (KIT / "INSTRUCCIONES_ronda2.txt").read_text(encoding="utf-8")
        (root / "INSTRUCCIONES.txt").write_text(
            text.replace("{encabezado}", "\n".join(lines) + "\n"), encoding="utf-8", newline="\r\n"
        )
        print("\n".join(lines))
        if not args.sin_zip:
            target_zip = zip_folder(root)
            print(f"  zip: {target_zip} ({target_zip.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
