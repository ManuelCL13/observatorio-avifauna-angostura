"""Arma el paquete de revisión de cada persona: solo sus aves, los .bat y las instrucciones.

    uv run python training/review/empaquetar.py \
        --src "C:/Users/Manuel/Documents/Dataset aves/_prelabel" \
        --out "C:/Users/Manuel/Documents/Dataset aves/_revision" \
        --persona "Diego=Pato cuchara" --persona "Michael=Yeco" \
        --persona "Manuel=Pato rana de pico delgado,Tagua común" --sin-zip Manuel

Cada paquete es la carpeta "Revision aves - <nombre>" (y su .zip para enviarlo):
  1 - Iniciar revision.bat · 2 - Exportar revision.bat · INSTRUCCIONES.txt (con sus aves)
  clases.json · labelstudio/revisar.py · A_una_ave/<ave>/ · B_revisar/<ave>/
Las personas de --sin-zip quedan solo como carpeta (para usarla en este mismo PC).
"""

from __future__ import annotations

import argparse
import shutil
import sys
import zipfile
from pathlib import Path

KIT = Path(__file__).resolve().parent
GROUPS = ("B_revisar", "A_una_ave")


def copy_bat(src: Path, dst: Path) -> None:
    """The repo keeps LF; cmd.exe needs CRLF to find labels such as "call :uv"."""
    lines = src.read_text(encoding="utf-8").splitlines()
    dst.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))


def count(src: Path, group: str, bird: str) -> int:
    return len(list((src / group / bird / "images").glob("*.jpg")))


def build(src: Path, out: Path, name: str, birds: list[str]) -> Path:
    root = out / f"Revision aves - {name}"
    if root.exists():
        shutil.rmtree(root)
    (root / "labelstudio").mkdir(parents=True)
    for group in GROUPS:
        for bird in birds:
            if (src / group / bird).is_dir():
                shutil.copytree(src / group / bird, root / group / bird)
    shutil.copy2(src / "clases.json", root / "clases.json")
    shutil.copy2(KIT / "revisar.py", root / "labelstudio" / "revisar.py")
    copy_bat(KIT / "Iniciar revision.bat", root / "1 - Iniciar revision.bat")
    copy_bat(KIT / "Exportar revision.bat", root / "2 - Exportar revision.bat")
    lines = [f"\nPaquete de {name}. Tus aves:"]
    for bird in birds:
        b, a = count(src, "B_revisar", bird), count(src, "A_una_ave", bird)
        lines.append(f"  - {bird}: {b} fotos del grupo B (revisar con calma) y {a} del grupo A")
    text = (KIT / "INSTRUCCIONES.txt").read_text(encoding="utf-8")
    (root / "INSTRUCCIONES.txt").write_text(
        text.replace("{encabezado}", "\n".join(lines) + "\n"), encoding="utf-8", newline="\r\n"
    )
    return root


def zip_folder(root: Path) -> Path:
    target = root.with_suffix(".zip")
    with zipfile.ZipFile(target, "w") as zf:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                # JPEG is already compressed: storing it is as small and much faster
                method = zipfile.ZIP_STORED if path.suffix == ".jpg" else zipfile.ZIP_DEFLATED
                zf.write(path, path.relative_to(root.parent), compress_type=method)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--src", type=Path, required=True, help="salida de prelabel.py")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--persona", action="append", required=True, help='"Nombre=Ave1,Ave2"')
    parser.add_argument(
        "--sin-zip", nargs="*", default=[], help="nombres que quedan solo como carpeta"
    )
    args = parser.parse_args()

    plan = {}
    for item in args.persona:
        name, _, birds = item.partition("=")
        plan[name.strip()] = [b.strip() for b in birds.split(",") if b.strip()]
    for name, birds in plan.items():
        missing = [b for b in birds if not any((args.src / g / b).is_dir() for g in GROUPS)]
        if missing or not birds:
            sys.exit(f"{name}: aves no encontradas en {args.src}: {missing or 'ninguna indicada'}")
    args.out.mkdir(parents=True, exist_ok=True)
    for name, birds in plan.items():
        root = build(args.src, args.out, name, birds)
        if name in args.sin_zip:
            print(f"{name}: carpeta {root}")
            continue
        target = zip_folder(root)
        shutil.rmtree(root)
        print(f"{name}: {target} ({target.stat().st_size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
