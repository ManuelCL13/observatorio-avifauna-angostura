from fakes import make_question, make_species
from observatorio.data.db import Database
from observatorio.data.repositories import QuizRepository, SpeciesRepository
from observatorio.data.schemas import SeedData
from observatorio.data.seed import apply_seed, load_seed, seed_if_empty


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
