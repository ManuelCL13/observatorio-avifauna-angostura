"""Evalúa un modelo de especies (Fase 9) sobre los videos de demostración, tramo por tramo.

    uv run python scripts/eval_video.py --weights models/weights/modelo_aves_yolo11s_openvino_model
    uv run python scripts/eval_video.py --weights ... --video contingency --cada 5

Los videos los arma scripts/build_videos.py desde assets/videos.csv, que también dice qué
especies aparecen en cada tramo. Por tramo se cuenta en qué % de los cuadros analizados el
modelo vio cada especie, con la misma confianza mínima del kiosco (vision.conf). Así se ve:
- en tramos de especies que el modelo conoce: si las encuentra y con qué otras las confunde;
- en tramos de especies que aún no conoce (--conocidas): si inventa especies (falsas alarmas).

Los videos son de YouTube, no de las fotos del dataset: una prueba independiente. NUNCA se
entrena con ellos. Escribe la tabla en consola y un CSV en videos/eval/ (fuera de git).
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

os.environ.setdefault("YOLO_AUTOINSTALL", "false")

import cv2
from ultralytics import YOLO

from observatorio.config import PROJECT_ROOT, load_settings
from observatorio.vision.device import resolve_device

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_videos import OUTPUTS, load_manifest, playlist

EDGE_S = 0.6  # skip the fade in/out at both ends of every segment
OUT_DIR = PROJECT_ROOT / "videos" / "eval"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--weights", type=Path, required=True, help=".pt o carpeta *_openvino_model")
    ap.add_argument("--video", choices=sorted(OUTPUTS), default="demo")
    ap.add_argument("--cada", type=int, default=5, help="analizar 1 de cada N cuadros (25 fps)")
    ap.add_argument(
        "--conocidas",
        default="pato_cuchara,pato_rana_pico_delgado,tagua,yeco",
        help="especies con fotos en el entrenamiento (las demás cuentan como desconocidas)",
    )
    args = ap.parse_args()

    vision = load_settings().vision
    known = set(args.conocidas.split(","))
    backend = "openvino" if args.weights.is_dir() else "torch"
    device = resolve_device(backend, vision.device)
    model = YOLO(str(args.weights), task="detect")
    print(f"Modelo: {args.weights.name} · {device} · conf {vision.conf} · imgsz {vision.imgsz}")

    items = playlist(load_manifest(), args.video)
    planned = sum(end - start for _, start, end in items)
    cap = cv2.VideoCapture(str(OUTPUTS[args.video]))
    fps = cap.get(cv2.CAP_PROP_FPS)
    real = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
    scale = real / planned  # the joined cuts drift a few frames from the CSV times

    bounds, t = [], 0.0
    for source, start, end in items:
        bounds.append((source, t * scale, (t + end - start) * scale))
        t += end - start

    rows = []
    frame_no = -1
    for index, (source, t0, t1) in enumerate(bounds, 1):
        analysed, seen = 0, Counter[str]()
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame_no += 1
            now = frame_no / fps
            if now >= t1:
                break
            if now < t0 + EDGE_S or now > t1 - EDGE_S or frame_no % args.cada:
                continue
            result = model.predict(
                frame, conf=vision.conf, imgsz=vision.imgsz, device=device, verbose=False
            )[0]
            names = {result.names[int(c)] for c in result.boxes.cls} if result.boxes else set()
            analysed += 1
            seen.update(names)
        expected = set(source.species)
        hit = max((seen[s] for s in expected & known), default=0)
        others = Counter({k: v for k, v in seen.items() if k not in expected})
        rows.append(
            {
                "tramo": index,
                "inicio": f"{int(t0 // 60)}:{t0 % 60:04.1f}",
                "especies": "+".join(source.species),
                "conocida": "sí" if expected & known else "no",
                "cuadros": analysed,
                "acierto_%": round(100 * hit / analysed) if analysed and expected & known else "",
                "otras": ", ".join(f"{k} {100 * v // analysed}%" for k, v in others.most_common())
                if analysed
                else "",
            }
        )
        r = rows[-1]
        score = f"{r['acierto_%']}%" if r["acierto_%"] != "" else "-"
        print(
            f"{r['tramo']:>3} {r['inicio']:>7}  {r['especies']:<28} {r['conocida']:<3}"
            f" acierto {score:>5}  otras: {r['otras'] or '-'}"
        )
    cap.release()

    def avg(sel: list[dict[str, object]], key: str) -> float:
        vals = [float(str(r[key])) for r in sel if r[key] != ""]
        return sum(vals) / len(vals) if vals else 0.0

    known_rows = [r for r in rows if r["conocida"] == "sí"]
    unknown_rows = [r for r in rows if r["conocida"] == "no"]
    print(f"\nTramos de especies conocidas: acierto medio {avg(known_rows, 'acierto_%'):.0f}%")
    print(
        f"Tramos de especies desconocidas con alguna detección (falsas alarmas): "
        f"{sum(1 for r in unknown_rows if r['otras'])}/{len(unknown_rows)}"
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"{args.video}_{args.weights.stem}_{datetime.now():%Y%m%d_%H%M}.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    print(f"CSV: {out}")


if __name__ == "__main__":
    main()
