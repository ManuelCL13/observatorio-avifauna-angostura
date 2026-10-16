from pathlib import Path

from fakes import make_question, make_species
from observatorio.data.db import Database
from observatorio.data.repositories import QuizRepository, SpeciesRepository
from observatorio.data.schemas import SeedData
from observatorio.data.seed import SEED_MEDIA_DIR, apply_seed, load_seed, seed_if_empty
from observatorio.services.media_store import MediaStore


def test_bundled_seed_loads_into_an_empty_database(db: Database) -> None:
    species, quiz = SpeciesRepository(db), QuizRepository(db)
    seed = load_seed()

    seed_if_empty(seed, species, quiz)

    assert species.count() == len(seed.species)
    assert quiz.count() == len(seed.questions)
    card = species.card_for_class("bird", "es")
    assert card is not None
    assert card.common_name == "Ave del humedal"


def test_seeding_never_overwrites_staff_edits(db: Database) -> None:
    species, quiz = SpeciesRepository(db), QuizRepository(db)
    seed = SeedData(species=[make_species("tagua", "Tagua")], questions=[make_question("q")])
    seed_if_empty(seed, species, quiz)
    species.upsert(make_species("tagua", "Tagua editada por el parque"))

    seed_if_empty(seed, species, quiz)  # next app start

    card = species.get_card("tagua", "es")
    assert card is not None
    assert card.common_name == "Tagua editada por el parque"


def test_forced_seed_overwrites_seed_keys_only(db: Database) -> None:
    species, quiz = SpeciesRepository(db), QuizRepository(db)
    species.upsert(make_species("tagua", "Editada"))
    species.upsert(make_species("propia", "Especie agregada por el parque"))

    apply_seed(SeedData(species=[make_species("tagua", "Tagua")]), species, quiz)

    tagua, propia = species.get_card("tagua", "es"), species.get_card("propia", "es")
    assert tagua is not None and propia is not None
    assert (tagua.common_name, propia.common_name) == ("Tagua", "Especie agregada por el parque")


def test_guide_species_come_with_photo_song_and_credits(db: Database, tmp_path: Path) -> None:
    species, quiz = SpeciesRepository(db), QuizRepository(db)
    media = MediaStore(tmp_path / "media")

    seed_if_empty(load_seed(), species, quiz, media)

    cards = species.list_cards("es")
    assert [c.key for c in cards] == [
        "cisne_cuello_negro",
        "gaviota_franklin",
        "huala",
        "pato_cuchara",
        "pato_jergon_chico",
        "pato_rana_pico_delgado",
        "tagua",
        "yeco",
    ]
    for card in cards:
        assert media.resolve(card.photo_path) is not None, card.key
        assert card.photo_credit, card.key
        assert media.resolve(card.audio_path) is not None, card.key  # every one has a song
        assert card.audio_credit, card.key
    # off the guide, can be reactivated
    for key in ("queltehue", "gaviota_dominicana", "garza_grande"):
        assert species.get_card(key, "es") is None


def test_every_seed_media_file_is_bundled_and_credited() -> None:
    credits = (SEED_MEDIA_DIR / "CREDITS.md").read_text(encoding="utf-8")
    for item in load_seed().species:
        for relative, credit in (
            (item.photo_path, item.photo_credit),
            (item.audio_path, item.audio_credit),
        ):
            if relative is None:
                continue
            assert (SEED_MEDIA_DIR / relative).is_file(), relative
            assert credit and credit.split(" (")[0] in credits, item.key


def test_bundled_media_is_installed_once_and_never_overwritten(tmp_path: Path) -> None:
    media = MediaStore(tmp_path / "media")
    source = tmp_path / "foto.jpg"
    source.write_bytes(b"seed")

    assert media.install(source, "photos/tagua.jpg")
    (tmp_path / "media" / "photos" / "tagua.jpg").write_bytes(b"replaced by the park")
    assert media.install(source, "photos/tagua.jpg")

    assert (tmp_path / "media" / "photos" / "tagua.jpg").read_bytes() == b"replaced by the park"
    assert not media.install(tmp_path / "missing.jpg", "photos/other.jpg")
