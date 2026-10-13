"""Prueba larga (soak test, Fase 8): deja la app corriendo varias horas y revisa que la
memoria no crezca (criterio: < 5 % en 8 h) ni se caiga.

    uv run python scripts/soak_test.py --hours 8
    uv run python scripts/soak_test.py --hours 0.5 --fake      # prueba corta, sin modelo
    uv run python scripts/soak_test.py --analyze               # solo juzgar el log existente

La app escribe una línea "Health:" por minuto en logs/observatorio.log (memoria, hilos,
FPS y fuente de video); este script la lanza, espera, la cierra y juzga esas líneas.
Deja un CSV en logs/ para graficar. Cerrar la app antes: solo puede haber una abierta.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import psutil

from observatorio.config import load_settings
from observatorio.core.health import HealthSample, parse_health, summarize
from observatorio.launcher.supervisor import app_command
from observatorio.logging_setup import LOG_FILE_NAME

PROGRESS_EVERY_S = 600


def log_lines(log_dir: Path) -> list[str]:
    """All lines of the app log, oldest rotated file first (a long run may rotate it)."""
    files = sorted(log_dir.glob(f"{LOG_FILE_NAME}*"), key=lambda p: p.stat().st_mtime)
    lines: list[str] = []
    for path in files:
        lines.extend(path.read_text(encoding="utf-8", errors="replace").splitlines())
    return lines


def write_csv(samples: list[HealthSample], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["at", "rss_mb", "threads", "display_fps", "inference_fps", "source"])
        for s in samples:
            writer.writerow(
                [s.at.isoformat(), s.rss_mb, s.threads, s.display_fps, s.inference_fps, s.source]
            )


def run_app(hours: float, fake: bool, interval_s: float) -> bool:
    """Run the app for ``hours``; False if it ended by itself before that."""
    env = dict(os.environ, OBS_LOGGING__HEALTH_INTERVAL_S=str(interval_s))
    if fake:
        env["OBS_VISION__BACKEND"] = "fake"
    app = subprocess.Popen(app_command(), env=env)
    end = time.monotonic() + hours * 3600
    next_progress = time.monotonic() + PROGRESS_EVERY_S
    print(f"App abierta (PID {app.pid}); termina a las {_clock_after(hours)}. Ctrl+C la corta.")
    try:
        while time.monotonic() < end:
            if app.poll() is not None:
                print(f"La app se cerró sola (código {app.returncode}).", file=sys.stderr)
                return False
            if time.monotonic() >= next_progress:
                left = (end - time.monotonic()) / 3600
                print(f"{datetime.now():%H:%M} sigue corriendo; faltan {left:.1f} h")
                next_progress += PROGRESS_EVERY_S
            time.sleep(5)
    except KeyboardInterrupt:
        print("Cortada a mano; se juzga lo registrado hasta ahora.")
    finally:
        _kill_tree(app.pid)
    return True


def _kill_tree(pid: int) -> None:
    try:
        root = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    for process in [*root.children(recursive=True), root]:
        with contextlib.suppress(psutil.NoSuchProcess):
            process.kill()


def _clock_after(hours: float) -> str:
    return datetime.fromtimestamp(time.time() + hours * 3600).strftime("%H:%M")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hours", type=float, default=8.0)
    parser.add_argument("--fake", action="store_true", help="IA simulada (sin modelo)")
    parser.add_argument("--interval", type=float, default=60.0, help="segundos entre medidas")
    parser.add_argument("--warmup", type=float, default=10.0, help="minutos que no se juzgan")
    parser.add_argument("--analyze", action="store_true", help="solo juzgar el log existente")
    parser.add_argument("--since", help='con --analyze: desde "AAAA-MM-DD HH:MM"')
    args = parser.parse_args()

    log_dir = load_settings().logging.dir
    started = datetime.now().replace(microsecond=0)
    if args.analyze:
        since = datetime.strptime(args.since, "%Y-%m-%d %H:%M") if args.since else None
        survived = True
    else:
        since = started
        survived = run_app(args.hours, args.fake, args.interval)

    samples = parse_health(log_lines(log_dir), since)
    csv_path = log_dir / f"soak_{started:%Y%m%d_%H%M}.csv"
    write_csv(samples, csv_path)
    summary = summarize(samples, args.warmup)
    if summary is None:
        print(
            f"Muy pocas medidas ({len(samples)}) para juzgar: la prueba debe durar más "
            f"que el calentamiento ({args.warmup:g} min).",
            file=sys.stderr,
        )
        return 1

    print(f"\nMedidas: {summary.samples} en {summary.hours:.1f} h  (CSV: {csv_path})")
    print(
        f"Memoria: {summary.rss_start_mb:.0f} MB → {summary.rss_end_mb:.0f} MB "
        f"({summary.rss_growth_pct:+.1f} %; límite +5 %)"
    )
    print(f"Hilos: {summary.threads_min} a {summary.threads_max}")
    print(f"FPS video (mediana): {summary.display_fps_median:.1f}")
    print(
        f"FPS IA: mediana {summary.inference_fps_median:.1f}, mínimo "
        f"{summary.inference_fps_min:.1f}"
    )
    ok = survived and summary.passed
    if not survived:
        print("RESULTADO: FALLA — la app se cerró sola durante la prueba.")
    else:
        print("RESULTADO: OK" if ok else "RESULTADO: FALLA — la memoria creció demasiado.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
