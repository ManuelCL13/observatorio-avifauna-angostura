from typing import Any

import pytest
from pydantic import ValidationError

from fakes import make_question, make_species
from observatorio.data.schemas import QuizQuestionIn, SpeciesIn
from observatorio.data.seed import load_seed


def test_bundled_seed_files_are_valid_and_complete() -> None:
    seed = load_seed()

    keys = {s.key for s in seed.species}
    assert {"ave", "tagua", "pato_jergon_chico", "pato_maicero", "garza_grande"} <= keys
    assert len(seed.questions) >= 8
    # The generic card must exist for the COCO model's "bird" class.
    assert any(s.model_class_name == "bird" for s in seed.species)
    # Phase 9 species model: its classes are the keys of the guide species, so every active
    # catalog card is linked to the class with its own key.
    guide = [s for s in seed.species if s.active and s.in_catalog]
    assert len(guide) == 8
    assert all(s.model_class_name == s.key for s in guide)


def test_species_requires_every_language() -> None:
    data: dict[str, Any] = make_species().model_dump()
    del data["texts"]["en"]

    with pytest.raises(ValidationError, match="missing translations"):
        SpeciesIn.model_validate(data)


def test_species_size_range_must_be_ordered() -> None:
    with pytest.raises(ValidationError, match="size_cm_min > size_cm_max"):
        make_species(size_cm_min=60, size_cm_max=40)


@pytest.mark.parametrize("key", ["Tagua", "tagua común", "tagua-1", ""])
def test_species_key_must_be_a_slug(key: str) -> None:
    with pytest.raises(ValidationError):
        make_species(key=key)


def test_unknown_conservation_status_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_species(conservation_status="XX")


def test_question_needs_exactly_one_correct_option() -> None:
    data: dict[str, Any] = make_question().model_dump()
    data["options"][1]["correct"] = True

    with pytest.raises(ValidationError, match="exactly 1 correct"):
        QuizQuestionIn.model_validate(data)


@pytest.mark.parametrize("options", [1, 5])
def test_question_option_count_is_bounded(options: int) -> None:
    with pytest.raises(ValidationError):
        make_question(options=options)
