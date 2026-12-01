"""Entrena el detector de aves (Fase 9) en un PC con GPU NVIDIA. Lo lanzan los .bat del paquete.

    uv run python entrenar.py             entrena (o sigue donde quedó si se cortó)
    uv run python entrenar.py --prueba    prueba corta: confirma GPU, dataset e instalación
    uv run python entrenar.py --nuevo     parte de cero (guarda el intento anterior aparte)

Opciones: --modelo yolo11s|yolo11n|yolo11m · --epocas 120 · --horas 6 (tope de tiempo: reparte las
épocas para terminar a esa hora; reemplaza a --epocas) · --batch -1 (automático) · --imgsz 640
· --dispositivo 0 (primera GPU; "cpu" solo para probar el script).
Los valores por defecto de --horas y del nombre del modelo pueden venir en ajustes.json.

Al terminar evalúa con las fotos de prueba (que nunca vio), escribe RESULTADOS.txt y deja el
modelo como <nombre>_<modelo>.pt al lado de este archivo (nombre por defecto: modelo_aves).
Mientras entrena, Windows no se suspende (la pantalla sí puede apagarse).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATASET = HERE / "dataset"
DATA_YAML = HERE / "data.yaml"
RUNS = HERE / "resultados"
NAME = "aves"
DONE = HERE / "TERMINADO.txt"
AJUSTES = HERE / "ajustes.json"


def settings() -> dict[str, object]:
    """Package defaults from the dataset builder, e.g. {"horas": 6, "nombre": "modelo_aves9"}."""
    if AJUSTES.exists():
        return dict(json.loads(AJUSTES.read_text(encoding="utf-8")))
    return {}


def keep_awake(on: bool) -> None:
    """Pide a Windows no suspenderse mientras entrena (ES_CONTINUOUS | ES_SYSTEM_REQUIRED)."""
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x1 if on else 0))


def write_data_yaml() -> list[str]:
    classes = json.loads((DATASET / "clases.json").read_text(encoding="utf-8"))
    names = [c["key"] for c in sorted(classes, key=lambda c: c["id"])]
    lines = [
        f"path: {DATASET.as_posix()}",
        "train: images/train",
        "val: images/val",
        "test: images/test",
        "names:",
        *[f"  {i}: {n}" for i, n in enumerate(names)],
    ]
    DATA_YAML.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return names


def check_device(device: str) -> None:
    import torch

    if device == "cpu":
        print("Aviso: entrenando con CPU (solo para probar el script).")
        return
    if not torch.cuda.is_available():
        print(
            "\nERROR: no se encontró una GPU NVIDIA usable.\n"
            "  - Actualiza el driver de NVIDIA (NVIDIA App o nvidia.com/drivers) y reinicia.\n"
            "  - Revisa que la tarjeta aparezca en el Administrador de dispositivos.\n"
        )
        sys.exit(1)
    props = torch.cuda.get_device_properties(int(device))
    print(f"GPU: {props.name} · {props.total_memory / 1024**3:.1f} GB · torch {torch.__version__}")


def base_weights(modelo: str) -> str:
    local = HERE / f"{modelo}.pt"
    return str(local) if local.exists() else f"{modelo}.pt"  # si no está, Ultralytics lo baja


def finished(last: Path) -> bool:
    """Ultralytics marca epoch = -1 en last.pt cuando el entrenamiento terminó."""
    import torch

    ckpt = torch.load(last, map_location="cpu", weights_only=False)
    return bool(ckpt.get("epoch", -1) == -1)


def train(args: argparse.Namespace) -> Path:
    from ultralytics import YOLO

    run = RUNS / NAME
    last = run / "weights" / "last.pt"
    if args.nuevo and run.exists():
        old = RUNS / f"{NAME}_anterior_{datetime.now():%Y%m%d_%H%M}"
        run.rename(old)
        DONE.unlink(missing_ok=True)
        print(f"El intento anterior quedó en {old}")
    if last.exists() and finished(last):
        print("\nEl entrenamiento ya terminó antes; solo falta evaluarlo.\n")
    elif last.exists():
        print(f"\nSe encontró un entrenamiento a medias: sigue desde {last}\n")
        YOLO(str(last)).train(resume=True)
    else:
        YOLO(base_weights(args.modelo)).train(
            data=str(DATA_YAML),
            epochs=args.epocas,
            time=args.horas,  # None = by epochs; otherwise Ultralytics fits the epochs to the hours
            patience=30,  # para antes si 30 épocas seguidas no mejoran
            imgsz=args.imgsz,
            batch=args.batch,
            device=args.dispositivo,
            workers=4,
            project=str(RUNS),
            name=NAME,
            exist_ok=True,
            seed=0,
            plots=True,
        )
    return run / "weights" / "best.pt"


def evaluate(best: Path, args: argparse.Namespace, names: list[str]) -> str:
    from ultralytics import YOLO

    m = YOLO(str(best)).val(
        data=str(DATA_YAML),
        split="test",
        imgsz=args.imgsz,
        batch=8,
        device=args.dispositivo,
        project=str(RUNS),
        name="prueba_final",
        exist_ok=True,
    )
    box = m.box
    out = [
        "Resultados en las fotos de PRUEBA (no usadas al entrenar) · "
        f"{datetime.now():%d/%m/%Y %H:%M}",
        f"Modelo base: {args.modelo} · imgsz {args.imgsz}"
        + (f" · tope {args.horas:g} h" if args.horas else f" · {args.epocas} épocas máx."),
        "",
        f"{'Especie':<26}{'Precisión':>10}{'Recall':>9}{'mAP50':>8}{'mAP50-95':>10}",
    ]
    for i, c in enumerate(box.ap_class_index):
        p, r, ap50, ap = box.class_result(i)
        out.append(f"{names[int(c)]:<26}{p:>10.3f}{r:>9.3f}{ap50:>8.3f}{ap:>10.3f}")
    out += [
        f"{'TODAS':<26}{box.mp:>10.3f}{box.mr:>9.3f}{box.map50:>8.3f}{box.map:>10.3f}",
        "",
        "Precisión: de lo que detecta, cuánto es correcto · Recall: de las aves reales, cuántas",
        "encuentra · mAP50: calidad global (1,0 = perfecto). Gráficos en resultados/aves y",
        "resultados/prueba_final (confusion_matrix.png muestra qué especies se confunden).",
    ]
    return "\n".join(out)


def main() -> None:
    defaults = settings()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--modelo", default="yolo11s")
    ap.add_argument("--epocas", type=int, default=120)
    ap.add_argument("--horas", type=float, default=defaults.get("horas"))
    ap.add_argument("--nombre", default=defaults.get("nombre", "modelo_aves"))
    ap.add_argument("--batch", type=float, default=-1)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--dispositivo", default="0")
    ap.add_argument("--nuevo", action="store_true")
    ap.add_argument("--prueba", action="store_true")
    args = ap.parse_args()
    if args.batch >= 1:
        args.batch = int(args.batch)

    names = write_data_yaml()
    check_device(args.dispositivo)

    if args.prueba:
        from ultralytics import YOLO

        tmp = HERE / "_prueba"
        shutil.rmtree(tmp, ignore_errors=True)
        YOLO(base_weights(args.modelo)).train(
            data=str(DATA_YAML), epochs=1, fraction=0.05, imgsz=args.imgsz, batch=args.batch,
            device=args.dispositivo, workers=2, project=str(tmp), name="p", plots=False,
        )  # fmt: skip
        shutil.rmtree(tmp, ignore_errors=True)
        print("\nPRUEBA OK: la instalación funciona. Ahora abre '2 - Entrenar.bat'.")
        return

    if DONE.exists() and not args.nuevo:
        print(DONE.read_text(encoding="utf-8"))
        print("\nEl entrenamiento ya había terminado. Para repetirlo: Entrenar.bat --nuevo")
        return

    start = time.time()
    keep_awake(True)
    try:
        best = train(args)
    except RuntimeError as exc:
        if "out of memory" in str(exc).lower():
            print("\nERROR: la GPU se quedó sin memoria. Abre una consola en esta carpeta y usa:")
            print('  "2 - Entrenar.bat" --nuevo --batch 4')
            sys.exit(1)
        raise
    finally:
        keep_awake(False)

    report = evaluate(best, args, names)
    final = HERE / f"{args.nombre}_{args.modelo}.pt"
    shutil.copy2(best, final)
    hours = (time.time() - start) / 3600
    report += f"\n\nDuración: {hours:.1f} h · Modelo listo: {final.name}"
    (HERE / "RESULTADOS.txt").write_text(report, encoding="utf-8")
    DONE.write_text(report, encoding="utf-8")
    print("\n" + report)
    print("\nLISTO. Lleva al otro PC: el .pt, RESULTADOS.txt y la carpeta 'resultados'.")


if __name__ == "__main__":
    main()
