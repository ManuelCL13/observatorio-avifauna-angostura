"""Descarga fotos de iNaturalist para el dataset de la Fase 9 (una carpeta por ave).

    uv run --group tools python training/fetch_inat.py --species pato_cuchara tagua \
        --per-species 650 --out "C:/Users/Manuel/Documents/Dataset aves"

Las aves se nombran por su clave de seed/species.json (de ahí salen el nombre científico y
el nombre de la carpeta). Solo observaciones de grado investigación, silvestres, sin marca
de "muerta" y con licencia libre sin "ND" (uso académico).

Para que haya variedad: la cuota se reparte entre los 12 meses (luz, plumaje, juveniles),
se busca primero en Chile y luego en el resto del mundo, se toma una foto por observación
(las demás suelen ser ráfagas) y como máximo --per-observer fotos por fotógrafo.

Cada carpeta queda con <clave>_0001.jpg…, fuentes.xlsx (autor, licencia y enlace de cada
foto: es el registro obligatorio de las fuentes) y muestra.jpg (miniaturas al azar para
revisar la variedad). La selección se guarda en .seleccion.json: si la descarga se corta,
volver a correr el mismo comando solo baja lo que falta. Las fotos nunca van a git.

Rondas siguientes (cualquier especie, también las que no están en la guía), con un plan JSON:

    uv run --group tools python training/fetch_inat.py --plan training/ronda2.json \
        --out "C:/Users/Manuel/Documents/Dataset ronda 2/descargas" \
        --excluir "C:/Users/Manuel/Documents/Dataset aves" "C:/Users/Manuel/Documents/Dataset Seba"

Cada entrada del plan: carpeta, prefijo (nombre de los archivos), taxon (nombre científico), n
y, opcional, anotacion = [term_id, term_value_id] de iNaturalist (p. ej. [9, 10] = hembra).
--excluir no repite observaciones ni fotos que ya estén en esas carpetas (sus .seleccion.json
y los números de iNaturalist en los nombres de archivo) ni entre carpetas del mismo plan.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from PIL import Image, ImageOps

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SPECIES_SEED = PROJECT_ROOT / "seed" / "species.json"
API = "https://api.inaturalist.org/v1/observations"
USER_AGENT = "ObservatorioAvifauna/0.1 (proyecto academico; dataset de aves)"
LICENSES = ("cc0", "cc-by", "cc-by-sa", "cc-by-nc", "cc-by-nc-sa")
CHILE_PLACE_ID = 7182
ALIVE_OR_DEAD, DEAD_VALUE_ID = 17, 19  # annotation "Alive or Dead" = Dead
EVIDENCE = 22  # annotation "Evidence of Presence"
TRACE_VALUE_IDS = {23, 25, 26, 27, 28, 30, 35}  # feather, scat, track, bone, molt, egg, nest
LARGE_SIDE = 1024  # iNaturalist "large" size: long side in px
API_PAUSE_S = 1.1  # iNaturalist asks for at most ~1 request per second
PAGES_PER_QUERY = 5
SELECTION_FILE = ".seleccion.json"


def load_species() -> dict[str, dict[str, str]]:
    data = json.loads(SPECIES_SEED.read_text(encoding="utf-8"))
    return {
        s["key"]: {"scientific": s["scientific_name"], "folder": s["texts"]["es"]["common_name"]}
        for s in data["species"]
        if s["key"] != "ave"
    }


def get_json(params: dict[str, Any]) -> dict[str, Any]:
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                result: dict[str, Any] = json.load(resp)
            time.sleep(API_PAUSE_S)
            return result
        except OSError as exc:
            wait = 5 * (attempt + 1)
            print(f"  aviso: la API falló ({exc}); reintento en {wait} s", flush=True)
            time.sleep(wait)
    raise SystemExit("La API de iNaturalist no responde; vuelve a intentarlo más tarde.")


def not_live_bird(obs: dict[str, Any]) -> bool:
    """Dead bird or only a trace (feather, nest, egg...), annotated with any vote score.

    The API filter without_term_value_id lets through "Dead" annotations nobody voted on
    (12 of the first 2,600 photos were dead birds), so the annotations are checked here too.
    """
    for a in obs.get("annotations") or []:
        term, value = a.get("controlled_attribute_id"), a.get("controlled_value_id")
        if (term == ALIVE_OR_DEAD and value == DEAD_VALUE_ID) or (
            term == EVIDENCE and value in TRACE_VALUE_IDS and a.get("vote_score", 0) >= 0
        ):
            return True
    return False


def usable_photo(obs: dict[str, Any], min_side: int) -> dict[str, Any] | None:
    """First photo of the observation with an allowed license and a large enough size."""
    for photo in obs.get("photos") or []:
        if photo.get("license_code") not in LICENSES or not photo.get("url"):
            continue
        dims = photo.get("original_dimensions") or {}
        w, h = dims.get("width") or 0, dims.get("height") or 0
        if not w or not h:
            continue
        scale = min(1.0, LARGE_SIDE / max(w, h))
        if min(w, h) * scale < min_side:
            continue
        return photo
    return None


def obs_id(row: dict[str, Any]) -> int:
    return int(str(row["observation"]).rstrip("/").rsplit("/", 1)[-1])


class Seen:
    """Observations and photos already used (other folders, earlier rounds, Seba's dataset)."""

    def __init__(self) -> None:
        self.obs: set[int] = set()
        self.photo: set[int] = set()

    def add_rows(self, rows: list[dict[str, Any]]) -> None:
        for r in rows:
            self.photo.add(int(r["photo_id"]))
            self.obs.add(obs_id(r))

    def add_folder(self, root: Path) -> None:
        for sel in root.rglob(SELECTION_FILE):
            self.add_rows(json.loads(sel.read_text(encoding="utf-8")))
        for img in root.rglob("*.jpg"):
            m = re.search(r"__(\d+)_(\d+)$", img.stem)  # Seba: <ave>__<observación>_<foto>
            if m:
                self.obs.add(int(m.group(1)))
                self.photo.add(int(m.group(2)))
                continue
            for n in re.findall(r"(?<![0-9a-f])(\d{6,})(?![0-9a-f])", img.stem):
                self.obs.add(int(n))  # unknown which one: skip it as either
                self.photo.add(int(n))


def select(
    scientific: str,
    target: int,
    per_observer: int,
    min_side: int,
    extra: dict[str, Any] | None = None,
    seen: Seen | None = None,
) -> list[dict[str, Any]]:
    seen = seen or Seen()
    base = {
        "taxon_name": scientific,
        "quality_grade": "research",
        "photos": "true",
        "captive": "false",
        "photo_license": ",".join(LICENSES),
        "without_term_value_id": DEAD_VALUE_ID,
        "per_page": 200,
        **(extra or {}),
    }
    chosen: list[dict[str, Any]] = []
    seen_obs, seen_photo = seen.obs, seen.photo
    by_observer: Counter[str] = Counter()

    def take(params: dict[str, Any], quota: int, origin: str, cap: int) -> int:
        got = 0
        for page in range(1, PAGES_PER_QUERY + 1):
            data = get_json({**base, **params, "page": page})
            for obs in data["results"]:
                if got >= quota:
                    return got
                user = obs.get("user") or {}
                login = user.get("login") or "?"
                if obs["id"] in seen_obs or by_observer[login] >= cap or not_live_bird(obs):
                    continue
                photo = usable_photo(obs, min_side)
                if photo is None or photo["id"] in seen_photo:
                    continue
                seen_obs.add(obs["id"])
                seen_photo.add(photo["id"])
                by_observer[login] += 1
                got += 1
                chosen.append(
                    {
                        "photo_id": photo["id"],
                        "url": photo["url"].replace("/square.", "/large."),
                        "license": photo["license_code"],
                        "attribution": photo.get("attribution") or "",
                        "author": user.get("name") or login,
                        "login": login,
                        "observation": obs.get("uri")
                        or f"https://www.inaturalist.org/observations/{obs['id']}",
                        "date": obs.get("observed_on") or "",
                        "place": obs.get("place_guess") or "",
                        "origin": origin,
                    }
                )
            if page * 200 >= data["total_results"]:
                break
        return got

    per_month = math.ceil(target / 12)
    for month in range(1, 13):
        quota = min(per_month, target - len(chosen))
        if quota <= 0:
            break
        got = take({"month": month, "place_id": CHILE_PLACE_ID}, quota, "Chile", per_observer)
        if got < quota:
            take({"month": month}, quota - got, "Otros países", per_observer)
        print(f"  mes {month:2d}: {len(chosen)} fotos elegidas", flush=True)
    # Sparse months leave a gap: fill it from any month, first respecting the cap, then relaxing it
    for cap in (per_observer, per_observer * 2):
        if len(chosen) < target:
            take({"order_by": "votes"}, target - len(chosen), "Otros países", cap)
    return chosen


def download(url: str, dest: Path) -> bool:
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            tmp = dest.with_suffix(".part")
            tmp.write_bytes(data)
            with Image.open(tmp) as img:
                img.verify()
            tmp.replace(dest)
            return True
        except Exception as exc:  # network error or broken image: retry, then skip it
            print(f"  aviso: {dest.name}: {exc}", flush=True)
            time.sleep(3 * (attempt + 1))
    dest.with_suffix(".part").unlink(missing_ok=True)
    return False


def write_sources(folder: Path, rows: list[dict[str, Any]]) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Fuentes"
    headers = [
        "Archivo",
        "Autor",
        "Licencia",
        "Atribución",
        "Observación (URL)",
        "Foto (URL)",
        "Fecha",
        "Lugar",
        "Búsqueda",
    ]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="C8102E")
        c.alignment = Alignment(horizontal="center", vertical="center")
    for r in rows:
        ws.append(
            [
                r["file"],
                r["author"],
                r["license"].upper(),
                r["attribution"],
                r["observation"],
                r["url"],
                r["date"],
                r["place"],
                r["origin"],
            ]
        )
    for col, width in zip("ABCDEFGHI", (24, 26, 13, 50, 46, 60, 12, 40, 13), strict=True):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(folder / "fuentes.xlsx")


def contact_sheet(folder: Path, files: list[Path], count: int = 48, cols: int = 8) -> None:
    """Random thumbnails, letterboxed (not cropped) so the real framing of each photo shows."""
    pick = random.Random(0).sample(files, min(count, len(files)))
    cell_w, cell_h, gap = 240, 180, 4
    rows = math.ceil(len(pick) / cols)
    sheet = Image.new("RGB", (cols * (cell_w + gap) + gap, rows * (cell_h + gap) + gap), "#DDDDDD")
    for i, path in enumerate(pick):
        with Image.open(path) as img:
            thumb = ImageOps.contain(img.convert("RGB"), (cell_w, cell_h))
        x = gap + (i % cols) * (cell_w + gap) + (cell_w - thumb.width) // 2
        y = gap + (i // cols) * (cell_h + gap) + (cell_h - thumb.height) // 2
        sheet.paste(thumb, (x, y))
    sheet.save(folder / "muestra.jpg", quality=85)


def run(
    folder_name: str,
    prefix: str,
    scientific: str,
    target: int,
    args: argparse.Namespace,
    extra: dict[str, Any] | None = None,
    seen: Seen | None = None,
) -> None:
    folder = args.out / folder_name
    folder.mkdir(parents=True, exist_ok=True)
    selection_path = folder / SELECTION_FILE
    print(f"\n== {folder_name} ({scientific})", flush=True)
    if selection_path.exists():
        rows: list[dict[str, Any]] = json.loads(selection_path.read_text(encoding="utf-8"))
        print(f"  retomando: {len(rows)} fotos ya elegidas", flush=True)
    else:
        rows = select(scientific, target, args.per_observer, args.min_side, extra, seen)
        for i, row in enumerate(rows, start=1):
            row["file"] = f"{prefix}_{i:04d}.jpg"
        selection_path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    ok: list[dict[str, Any]] = []
    for i, row in enumerate(rows, start=1):
        dest = folder / row["file"]
        if dest.exists() or download(row["url"], dest):
            ok.append(row)
        if i % 50 == 0:
            print(f"  {i}/{len(rows)} descargadas", flush=True)
        time.sleep(args.pause)
    write_sources(folder, ok)
    contact_sheet(folder, [folder / r["file"] for r in ok])
    authors = len({r["login"] for r in ok})
    chile = sum(r["origin"] == "Chile" for r in ok)
    print(f"  listo: {len(ok)} fotos, {authors} fotógrafos, {chile} de Chile", flush=True)


def main() -> int:
    species = load_species()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--species", nargs="+", choices=sorted(species))
    what.add_argument("--plan", type=Path, help="JSON con las especies de una ronda nueva")
    parser.add_argument(
        "--excluir", type=Path, nargs="*", default=[], help="datasets cuyas fotos no se repiten"
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="carpeta donde se crea una subcarpeta por ave"
    )
    parser.add_argument("--per-species", type=int, default=650)
    parser.add_argument("--per-observer", type=int, default=4, help="máximo de fotos por fotógrafo")
    parser.add_argument("--min-side", type=int, default=500, help="lado corto mínimo en px")
    parser.add_argument(
        "--pause", type=float, default=0.3, help="pausa entre descargas, en segundos"
    )
    args = parser.parse_args()
    if args.species:
        for key in args.species:
            info = species[key]
            run(info["folder"], key, info["scientific"], args.per_species, args)
        return 0
    seen = Seen()
    for root in args.excluir:
        seen.add_folder(root)
    print(f"Excluidas: {len(seen.obs)} observaciones y {len(seen.photo)} fotos ya usadas")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    for e in plan["fotos"]:  # earlier entries first: their picks are excluded from later ones
        sel = args.out / e["carpeta"] / SELECTION_FILE
        if sel.exists():
            seen.add_rows(json.loads(sel.read_text(encoding="utf-8")))
    for e in plan["fotos"]:
        term = e.get("anotacion")
        extra = {"term_id": term[0], "term_value_id": term[1]} if term else None
        run(e["carpeta"], e["prefijo"], e["taxon"], e["n"], args, extra, seen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
