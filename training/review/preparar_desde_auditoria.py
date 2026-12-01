"""Arma un paquete de revisión en Label Studio con las fotos que marcó training/audit_labels.py.

    uv run python training/review/preparar_desde_auditoria.py \
        --data <data.yaml auditado> --auditoria <carpeta de audit_labels> \
        --clases <clases.json final> --out <carpeta del paquete> --proyecto "Dataset Seba" \
        --coco models/weights/yolo11l_openvino_model --species <modelo de especies> \
        --device intel:gpu

Grupo B = fotos dudosas: llevan sus etiquetas + un recuadro "¿Ave?" (clase "pendiente" de
clases.json) en cada ave que la IA cree que falta, y arriba el motivo. Grupo A = la muestra al
azar (sirve para medir cuántos errores quedan sin marcar). Las etiquetas se pasan de las clases
del data.yaml a las de clases.json por nombre ("key"). Las fotos se enlazan (enlace duro), no se
copian. El paquete se abre con sus .bat igual que los de training/review/empaquetar.py.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
from pathlib import Path

import yaml  # type: ignore[import-untyped]

KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT.parent))
from audit_labels import Box, Finding, check, label_path, predict, read_labels  # noqa: E402
from ultralytics import YOLO  # noqa: E402

GROUP_A, GROUP_B = "A_una_ave", "B_revisar"


def copy_bat(src: Path, dst: Path) -> None:
    """The repo keeps LF; cmd.exe needs CRLF to find labels such as "call :uv"."""
    lines = src.read_text(encoding="utf-8").splitlines()
    dst.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))


def link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        try:
            os.link(src, dst)
        except OSError:  # another drive: copy instead
            shutil.copy2(src, dst)


def yolo(box: Box, cls: int) -> str:
    w, h = box.x1 - box.x0, box.y1 - box.y0
    return f"{cls} {box.x0 + w / 2:.6f} {box.y0 + h / 2:.6f} {w:.6f} {h:.6f}"


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--auditoria", type=Path, required=True)
    ap.add_argument("--clases", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--proyecto", required=True)
    ap.add_argument("--coco", type=Path, required=True)
    ap.add_argument("--species", type=Path, required=True)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--species-conf", type=float, default=0.6)
    args = ap.parse_args()

    src_names = {
        int(k): v for k, v in yaml.safe_load(args.data.read_text(encoding="utf-8"))["names"].items()
    }
    classes = json.loads(args.clases.read_text(encoding="utf-8"))
    by_key = {c["key"]: c for c in classes}
    pending = next(c["id"] for c in classes if c.get("pendiente"))
    missing = sorted(set(src_names.values()) - set(by_key))
    if missing:
        sys.exit(f"Clases del dataset sin equivalente en {args.clases}: {missing}")
    remap = {i: by_key[n]["id"] for i, n in src_names.items()}
    spoken = {i: by_key[n]["nombre"] for i, n in src_names.items()}  # species-model ids

    if args.out.exists():
        sys.exit(
            f"{args.out} ya existe: no se sobrescribe un paquete (puede tener revisión hecha)."
        )
    flagged = rows(args.auditoria / "fotos_dudosas.csv")
    flagged_names = {r["foto"] for r in flagged}
    sample = [
        r for r in rows(args.auditoria / "muestra_al_azar.csv") if r["foto"] not in flagged_names
    ]

    coco = YOLO(str(args.coco), task="detect")
    species = YOLO(str(args.species), task="detect")
    notes: dict[str, str] = {}
    for group, items in ((GROUP_B, flagged), (GROUP_A, sample)):
        for r in items:
            img = Path(r["ruta"])
            labels = read_labels(label_path(img))
            lines = [yolo(b, remap[b.cls]) for b in labels]
            stem = Path(r["foto"]).stem
            if group == GROUP_B:
                f = Finding(img, r["division"], labels)
                sp = predict(species, img, 0.1, args.imgsz, args.device)
                check(
                    f,
                    predict(coco, img, 0.1, args.imgsz, args.device),
                    sp,
                    src_names,
                    args.species_conf,
                )
                lines += [yolo(b, pending) for b in f.extra_boxes]
                parts = []
                if f.extra_boxes:
                    parts.append(f"IA: {len(f.extra_boxes)} ave(s) sin recuadro (¿Ave?)")
                for d in f.details:
                    if "->" in d:  # "a -> IA: b 0.84": say it with the reviewer's names
                        guess = d.split("IA: ")[1].rsplit(" ", 1)
                        name = next(
                            (spoken[i] for i, n in src_names.items() if n == guess[0]), guess[0]
                        )
                        parts.append(f"IA cree que un recuadro es {name} ({guess[1]})")
                if "recuadro_sin_ave" in f.reasons:
                    parts.append("IA no ve ave en algún recuadro")
                notes[stem] = " · ".join(parts) or "dudosa"
            else:
                notes[stem] = "muestra al azar: revisar que todo esté bien"
            dest = args.out / group / args.proyecto
            link(img, dest / "images" / img.name)
            lab = dest / "labels" / f"{stem}.txt"
            lab.parent.mkdir(parents=True, exist_ok=True)
            lab.write_text("\n".join(lines), encoding="utf-8")

    (args.out / "labelstudio").mkdir(parents=True, exist_ok=True)
    shutil.copy2(KIT / "revisar.py", args.out / "labelstudio" / "revisar.py")
    copy_bat(KIT / "Iniciar revision.bat", args.out / "1 - Iniciar revision.bat")
    copy_bat(KIT / "Exportar revision.bat", args.out / "2 - Exportar revision.bat")
    shutil.copy2(args.clases, args.out / "clases.json")
    with (args.out / "notas.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["foto", "nota"])
        w.writerows(sorted(notes.items()))
    print(
        f"Paquete: {args.out}\n  grupo B (dudosas): {len(flagged)} · "
        f"grupo A (muestra): {len(sample)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
