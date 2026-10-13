"""Initial content from ``seed/*.json``.

On startup, content is seeded only into *empty* tables, so edits made by park staff
in the admin panel are never overwritten. To re-import the files on purpose:
    uv run python -m observatorio.data.seed --force
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

from observatorio.config import PROJECT_ROOT, load_settings
from observatorio.data.db import Database
from observatorio.data.repositories import QuizRepository, SpeciesRepository
from observatorio.data.schemas import SeedData, SpeciesIn
from observatorio.services.media_store import MediaStore

log = logging.getLogger(__name__)

SEED_DIR = PROJECT_ROOT / "seed"
SEED_FILES = ("species.json", "quiz.json")
# Photos and songs of the seed species (free licences, credits in seed/media/CREDITS.md),
# copied into data/media/ at the same relative path when the species are seeded.
SEED_MEDIA_DIR = SEED_DIR / "media"


def _without_comments(data: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in data.items() if not key.startswith("_")}


def load_seed(seed_dir: Path = SEED_DIR) -> SeedData:
    merged: dict[str, Any] = {}
    for name in SEED_FILES:
        path = seed_dir / name
        if path.is_file():
            merged |= _without_comments(json.loads(path.read_text(encoding="utf-8")))
    return SeedData.model_validate(merged)


def install_media(
    items: list[SpeciesIn], media: MediaStore, media_dir: Path = SEED_MEDIA_DIR
) -> None:
    for item in items:
        for relative in (item.photo_path, item.audio_path):
            if relative:
                media.install(media_dir / relative, relative)


def seed_if_empty(
    seed: SeedData,
    species: SpeciesRepository,
    quiz: QuizRepository,
    media: MediaStore | None = None,
) -> None:
    if species.count() == 0:
        if media is not None:
            install_media(seed.species, media)
        for item in seed.species:
            species.upsert(item)
        log.info("Seeded %d species", len(seed.species))
    if quiz.count() == 0:
        for question in seed.questions:
            quiz.upsert(question)
        log.info("Seeded %d quiz questions", len(seed.questions))


def apply_seed(
    seed: SeedData,
    species: SpeciesRepository,
    quiz: QuizRepository,
    media: MediaStore | None = None,
) -> None:
    """Upsert every seed item (overwrites edits to those keys; other rows untouched)."""
    if media is not None:
        install_media(seed.species, media)
    for item in seed.species:
        species.upsert(item)
    for question in seed.questions:
        quiz.upsert(question)


def main() -> None:
    parser = argparse.ArgumentParser(description="Load seed/*.json into the database")
    parser.add_argument(
        "--force", action="store_true", help="overwrite existing rows with the seed content"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)

    settings = load_settings()
    db = Database(settings.data.db_path)
    db.migrate()
    seed = load_seed()
    species, quiz = SpeciesRepository(db), QuizRepository(db)
    media = MediaStore(settings.data.media_dir)
    if args.force:
        apply_seed(seed, species, quiz, media)
        print(f"Applied {len(seed.species)} species and {len(seed.questions)} questions")
    else:
        seed_if_empty(seed, species, quiz, media)
    db.dispose()


if __name__ == "__main__":
    main()
