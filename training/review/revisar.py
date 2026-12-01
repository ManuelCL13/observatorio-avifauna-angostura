"""Revisión de los recuadros pre-etiquetados (Fase 9) con Label Studio, en el PC de cada revisor.

Va en la carpeta labelstudio/ del paquete de cada revisor (lo arma empaquetar.py), al lado de
A_una_ave/, B_revisar/ y clases.json con solo sus aves. Lo lanzan los .bat de la raíz del paquete:

    uvx --python 3.12 --from label-studio==1.23.2 python labelstudio/revisar.py [exportar]

Sin argumento: arranca Label Studio solo para este PC (localhost), con datos en labelstudio/datos.
La primera vez crea el usuario con una clave al azar (labelstudio/datos/acceso.json) y un proyecto
por ave con las fotos del grupo B primero y los recuadros como sugerencia. Luego muestra el usuario
y la clave (que deja copiada para pegarla con Ctrl+V) y abre el navegador.

"exportar": baja lo revisado y escribe revisado/<ave>/labels/<foto>.txt (formato YOLO) y
revisado/resumen_<ave>.csv. Reglas: una foto enviada usa lo revisado; una saltada ("Skip") queda
descartada; una del grupo A sin abrir usa el recuadro sugerido; una del grupo B sin abrir queda
pendiente y no se usa.
"""

from __future__ import annotations

import csv
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = HERE / "datos"
ACCESS = DATA / "acceso.json"
OUT = ROOT / "revisado"
PORT = 8080
URL = f"http://localhost:{PORT}"
EMAIL = "revisor@aves.local"
GROUP_A, GROUP_B = "A_una_ave", "B_revisar"
MODEL_VERSION = "yolo11l-coco"


def load_classes() -> list[dict[str, Any]]:
    classes: list[dict[str, Any]] = json.loads((ROOT / "clases.json").read_text(encoding="utf-8"))
    return classes


def label_config(classes: list[dict[str, Any]]) -> str:
    labels = "\n".join(
        f'    <Label value="{c["nombre"]}" hotkey="{c.get("tecla", c["id"] + 1)}"/>'
        for c in classes
    )
    return (
        "<View>\n"
        '  <Header value="$foto · grupo $grupo $nota"/>\n'
        '  <Image name="image" value="$image" zoom="true" zoomControl="true"/>\n'
        '  <RectangleLabels name="label" toName="image">\n'
        f"{labels}\n"
        "  </RectangleLabels>\n"
        "</View>"
    )


def birds_present() -> list[str]:
    """Carpetas de aves copiadas a este PC (en cualquiera de los dos grupos)."""
    names = {
        p.name for g in (GROUP_A, GROUP_B) if (ROOT / g).is_dir() for p in (ROOT / g).iterdir()
    }
    return sorted(
        n for n in names if any((ROOT / g / n / "images").glob("*.jpg") for g in (GROUP_A, GROUP_B))
    )


def load_notes() -> dict[str, str]:
    """Optional notas.csv (foto;nota): why a photo needs a look, shown above it."""
    path = ROOT / "notas.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return {row["foto"]: row["nota"] for row in csv.DictReader(fh, delimiter=";")}


def build_tasks(bird: str, classes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names = {c["id"]: c["nombre"] for c in classes}
    notes = load_notes()
    tasks = []
    for group in (GROUP_B, GROUP_A):  # B first: those are the photos that need work
        for img in sorted((ROOT / group / bird / "images").glob("*.jpg")):
            with Image.open(img) as src:
                width, height = ImageOps.exif_transpose(src).size
            result = []
            label_file = ROOT / group / bird / "labels" / f"{img.stem}.txt"
            lines = (
                label_file.read_text(encoding="utf-8").split("\n") if label_file.exists() else []
            )
            for k, line in enumerate(x for x in lines if x.strip()):
                cls, cx, cy, w, h = line.split()
                fx, fy, fw, fh = (float(v) for v in (cx, cy, w, h))
                result.append(
                    {
                        "id": f"{img.stem}_{k}",
                        "from_name": "label",
                        "to_name": "image",
                        "type": "rectanglelabels",
                        "original_width": width,
                        "original_height": height,
                        "image_rotation": 0,
                        "value": {
                            "x": (fx - fw / 2) * 100,
                            "y": (fy - fh / 2) * 100,
                            "width": fw * 100,
                            "height": fh * 100,
                            "rotation": 0,
                            "rectanglelabels": [names[int(cls)]],
                        },
                    }
                )
            relative = urllib.parse.quote(f"{group}/{bird}/images/{img.name}")
            tasks.append(
                {
                    "data": {
                        "image": f"/data/local-files/?d={relative}",
                        "foto": img.stem,
                        "grupo": "A" if group == GROUP_A else "B",
                        "nota": f"· {notes[img.stem]}" if img.stem in notes else "",
                    },
                    "predictions": [{"model_version": MODEL_VERSION, "result": result}],
                }
            )
    return tasks


def api(token: str, method: str, path: str, body: Any = None) -> Any:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(URL + path, data=data, method=method)
    req.add_header("Authorization", f"Token {token}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(
            f"Label Studio respondió {err.code} a {method} {path}: {detail}"
        ) from err
    return json.loads(raw) if raw else None


def access() -> dict[str, str]:
    if not ACCESS.exists():
        DATA.mkdir(parents=True, exist_ok=True)
        info = {
            "email": EMAIL,
            "password": secrets.token_urlsafe(9),
            "token": secrets.token_hex(20),
        }
        ACCESS.write_text(json.dumps(info, indent=2), encoding="utf-8")
    saved: dict[str, str] = json.loads(ACCESS.read_text(encoding="utf-8"))
    return saved


def running() -> bool:
    try:
        with urllib.request.urlopen(URL + "/api/version", timeout=3):
            return True
    except (urllib.error.URLError, OSError):
        return False


def start_server(info: dict[str, str]) -> subprocess.Popen[bytes]:
    exe = Path(sys.executable).parent / "label-studio.exe"
    command = str(exe) if exe.exists() else shutil.which("label-studio")
    if not command:
        sys.exit("No se encontró Label Studio: ejecutar con el .bat (usa uvx).")
    env = dict(os.environ)
    env["LABEL_STUDIO_LOCAL_FILES_SERVING_ENABLED"] = "true"
    env["LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT"] = str(ROOT)
    env["COLLECT_ANALYTICS"] = "false"
    env["LABEL_STUDIO_ENABLE_LEGACY_API_TOKEN"] = "true"
    env["LOG_LEVEL"] = "WARNING"
    DATA.mkdir(parents=True, exist_ok=True)
    log = (DATA / "label_studio.log").open("ab")  # keeps the window clean for the login data
    proc = subprocess.Popen(
        [
            command, "start", "--no-browser", "--data-dir", str(DATA), "--port", str(PORT),
            "--internal-host", "localhost", "--username", info["email"],
            "--password", info["password"], "--user-token", info["token"],
            "--enable-legacy-api-token",  # 1.23 disables fixed tokens unless asked
        ],
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )  # fmt: skip
    print("Iniciando Label Studio (la primera vez tarda unos minutos)...", flush=True)
    deadline = time.monotonic() + 600
    while not running():
        if proc.poll() is not None or time.monotonic() > deadline:
            sys.exit(f"Label Studio no arrancó; el detalle está en {DATA / 'label_studio.log'}")
        time.sleep(2)
    return proc


def projects(token: str) -> dict[str, int]:
    data = api(token, "GET", "/api/projects?page_size=100")
    items = data["results"] if isinstance(data, dict) else data
    return {p["title"]: p["id"] for p in items}


def create_projects(token: str) -> None:
    classes = load_classes()
    existing = projects(token)
    for bird in birds_present():
        if bird in existing:
            continue
        print(f"Creando el proyecto «{bird}»...", flush=True)
        project = api(
            token,
            "POST",
            "/api/projects",
            {
                "title": bird,
                "label_config": label_config(classes),
                "show_collab_predictions": True,
                "show_skip_button": True,
            },
        )
        for group in (GROUP_A, GROUP_B):  # the storage may not be the document root itself
            if (ROOT / group).is_dir():
                api(
                    token,
                    "POST",
                    "/api/storages/localfiles",
                    {
                        "project": project["id"],
                        "title": group,
                        "path": str(ROOT / group),
                        "use_blob_urls": False,
                    },
                )
        tasks = build_tasks(bird, classes)
        api(token, "POST", f"/api/projects/{project['id']}/import", tasks)
        api(token, "PATCH", f"/api/projects/{project['id']}", {"model_version": MODEL_VERSION})
        print(f"  {len(tasks)} fotos cargadas", flush=True)


def boxes_from(
    result: list[dict[str, Any]], ids: dict[str, int], undecided: frozenset[int] = frozenset()
) -> tuple[list[str], int]:
    """YOLO lines plus how many boxes were left on an "undecided" class (an AI suggestion the
    reviewer never turned into a species or deleted); those are not written."""
    lines, left = [], 0
    for r in result:
        if r.get("type") != "rectanglelabels":
            continue
        v = r["value"]
        x, y, w, h = (max(0.0, min(100.0, v[k])) / 100 for k in ("x", "y", "width", "height"))
        w, h = min(w, 1 - x), min(h, 1 - y)
        if w <= 0 or h <= 0:
            continue
        cls = ids[v["rectanglelabels"][0]]
        if cls in undecided:
            left += 1
            continue
        lines.append(f"{cls} {x + w / 2:.6f} {y + h / 2:.6f} {w:.6f} {h:.6f}")
    return lines, left


def export(token: str) -> None:
    classes = load_classes()
    ids = {c["nombre"]: c["id"] for c in classes}
    undecided = frozenset(c["id"] for c in classes if c.get("pendiente"))
    for bird, project_id in projects(token).items():
        tasks = api(
            token,
            "GET",
            f"/api/projects/{project_id}/export?exportType=JSON&download_all_tasks=true",
        )
        folder = OUT / bird / "labels"
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        (OUT / f"{bird}_export.json").write_text(
            json.dumps(tasks, ensure_ascii=False), encoding="utf-8"
        )
        counts: dict[str, int] = {}
        rows = []
        for task in tasks:
            data = task["data"]
            done = sorted(task.get("annotations", []), key=lambda a: a.get("updated_at") or "")
            if done and done[-1].get("was_cancelled"):
                state, lines = "descartada", None
            elif done:
                lines, left = boxes_from(done[-1]["result"], ids, undecided)
                state = "revisada_con_sugerencias_sin_decidir" if left else "revisada"
            elif data["grupo"] == "A":  # the export lists predictions by id: read the suggestion
                suggested = ROOT / GROUP_A / bird / "labels" / f"{data['foto']}.txt"
                text = suggested.read_text(encoding="utf-8") if suggested.exists() else ""
                rows_a = [x for x in text.split("\n") if x.strip()]
                state = "aceptada_sin_abrir"
                lines = [x for x in rows_a if int(x.split()[0]) not in undecided]
            else:
                state, lines = "pendiente", None
            if lines is not None:
                (folder / f"{data['foto']}.txt").write_text("\n".join(lines), encoding="utf-8")
            counts[state] = counts.get(state, 0) + 1
            rows.append([data["foto"], data["grupo"], state, len(lines or [])])
        with (OUT / f"resumen_{bird}.csv").open("w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh, delimiter=";")
            writer.writerow(["foto", "grupo", "estado", "recuadros"])
            writer.writerows(rows)
        print(f"{bird}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print(f"\nListo. Enviar la carpeta completa: {OUT}")


def main() -> int:
    if not (ROOT / "clases.json").exists():
        sys.exit(
            f"Falta clases.json en {ROOT}: la carpeta labelstudio va dentro de la del dataset."
        )
    info = access()
    proc = None if running() else start_server(info)
    if sys.argv[1:] == ["exportar"]:
        export(info["token"])
        if proc:
            proc.terminate()
        return 0
    create_projects(info["token"])
    # local-only throwaway account: showing it here is what lets the reviewer log in
    subprocess.run(["clip"], input=info["password"].encode("ascii"), check=False)
    print(
        "\n" + "=" * 60 + "\n"
        f"  Label Studio está abierto en {URL}\n\n"
        f"  Email:      {info['email']}\n"
        f"  Contraseña: {info['password']}   (ya está copiada: pégala con Ctrl+V)\n\n"
        "  El navegador ofrece recordarla; acepta y no se vuelve a pedir.\n"
        "  Para terminar, cierra esta ventana. Lo revisado queda guardado.\n" + "=" * 60,
        flush=True,
    )
    webbrowser.open(URL)
    if proc:
        proc.wait()
    return 0


if __name__ == "__main__":
    sys.exit(main())
