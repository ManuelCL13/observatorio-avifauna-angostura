from datetime import date, datetime

import pytest
from pytestqt.qtbot import QtBot
from sqlalchemy import select

from fakes import make_question, make_species
from observatorio.data.db import Database
from observatorio.data.models import SpeciesTranslation
from observatorio.data.repositories import (
    AdminUserRepository,
    AuditRepository,
    QuizRepository,
    SettingsRepository,
    SightingRepository,
    SpeciesRepository,
)
from observatorio.vision.sightings import Sighting

# --- Species ----------------------------------------------------------------------------


def test_species_cards_are_localized(db: Database) -> None:
    repo = SpeciesRepository(db)
    repo.upsert(make_species("tagua", "Tagua común", "Red-gartered Coot"))

    es = repo.get_card("tagua", "es")
    en = repo.get_card("tagua", "en")
    assert es is not None and en is not None
    assert (es.common_name, en.common_name) == ("Tagua común", "Red-gartered Coot")
    assert es.scientific_name == "Fulica armillata"


def test_missing_translation_falls_back_to_default_language(db: Database) -> None:
    repo = SpeciesRepository(db)
    repo.upsert(make_species("tagua", "Tagua", "Coot"))
    with db.new_session() as session, session.begin():
        en = session.scalar(select(SpeciesTranslation).where(SpeciesTranslation.lang == "en"))
        session.delete(en)

    card = repo.get_card("tagua", "en")
    assert card is not None
    assert card.common_name == "Tagua"


def test_upsert_updates_in_place_and_notifies(qtbot: QtBot, db: Database) -> None:
    repo = SpeciesRepository(db)
    repo.upsert(make_species("tagua", "Tagua", "Coot"))

    with qtbot.waitSignal(repo.content_changed) as blocker:
        repo.upsert(make_species("tagua", "Tagua común", "Coot"))

    assert blocker.args == ["species"]
    assert repo.count() == 1
    card = repo.get_card("tagua", "es")
    assert card is not None
    assert card.common_name == "Tagua común"


def test_catalog_hides_generic_and_inactive_species(db: Database) -> None:
    repo = SpeciesRepository(db)
    repo.upsert(make_species("ave", "Ave", "Bird", model_class_name="bird", in_catalog=False))
    repo.upsert(make_species("garza", "Garza", "Egret", sort_order=2))
    repo.upsert(make_species("tagua", "Tagua", "Coot", sort_order=1))
    repo.upsert(make_species("vieja", "Vieja", "Old", sort_order=3))
    repo.deactivate("vieja")

    assert [c.key for c in repo.list_cards("es")] == ["tagua", "garza"]
    assert [c.key for c in repo.list_cards("es", catalog_only=False)] == ["ave", "tagua", "garza"]
    assert repo.get_card("vieja", "es") is None


def test_card_for_model_class(db: Database) -> None:
    repo = SpeciesRepository(db)
    repo.upsert(make_species("ave", "Ave del humedal", "Wetland bird", model_class_name="bird"))

    card = repo.card_for_class("bird", "en")
    assert card is not None
    assert card.common_name == "Wetland bird"
    assert repo.card_for_class("tagua", "en") is None


def test_deactivating_unknown_species_raises(db: Database) -> None:
    with pytest.raises(KeyError):
        SpeciesRepository(db).deactivate("nope")


# --- Quiz -------------------------------------------------------------------------------


def test_items_are_localized_in_key_order_with_stored_choice_order(db: Database) -> None:
    repo = QuizRepository(db)
    for i in range(3):
        repo.upsert(make_question(f"q{i}", correct_index=1, options=3))

    items = repo.items(["q2", "q0"], "en")

    assert [item.key for item in items] == ["q2", "q0"]
    for item in items:
        assert item.text.endswith("?") and not item.text.startswith("¿")
        assert [choice.text for choice in item.choices] == ["opt0", "opt1", "opt2"]
        assert [choice.correct for choice in item.choices] == [False, True, False]


def test_inactive_questions_are_never_asked(db: Database) -> None:
    repo = QuizRepository(db)
    repo.upsert(make_question("keep"))
    repo.upsert(make_question("drop"))
    repo.deactivate("drop")

    assert repo.active_keys() == ["keep"]
    assert [item.key for item in repo.items(["drop", "keep"], "es")] == ["keep"]
    assert repo.count() == 2


def test_question_upsert_replaces_options(db: Database) -> None:
    repo = QuizRepository(db)
    repo.upsert(make_question("q", options=4))
    repo.upsert(make_question("q", correct_index=1, options=2))

    (item,) = repo.items(["q"], "es")
    assert [choice.text for choice in item.choices] == ["op0", "op1"]


# --- Sightings --------------------------------------------------------------------------


def test_sightings_are_saved_updated_and_loaded_by_day(db: Database) -> None:
    repo = SightingRepository(db)
    morning = datetime(2026, 10, 8, 9, 30)
    sighting = Sighting("bird", morning, morning, 1, 0.8)
    repo.save(sighting)
    assert sighting.id is not None

    sighting.max_count = 4
    repo.save(sighting)
    repo.save(Sighting("bird", datetime(2026, 10, 7, 18, 0), datetime(2026, 10, 7, 18, 5), 1, 0.9))

    (loaded,) = repo.for_day(date(2026, 10, 8))
    assert (loaded.id, loaded.max_count, loaded.first_seen) == (sighting.id, 4, morning)


# --- Admin editing --------------------------------------------------------------------


def test_species_editable_round_trips_and_lists_inactive_ones(db: Database) -> None:
    species = SpeciesRepository(db)
    original = make_species(size_cm_min=30, size_cm_max=40, sort_order=2)
    species.upsert(original)
    species.deactivate("tagua")

    editable = species.editable("tagua")
    assert editable is not None
    assert editable.model_dump() == {**original.model_dump(), "active": False}
    assert [(s.key, s.title, s.active) for s in species.summaries("en")] == [
        ("tagua", "Coot", False)
    ]
    assert species.next_sort_order() == 3

    species.set_active("tagua", True)
    assert species.get_card("tagua", "es") is not None


def test_question_editable_round_trips(db: Database) -> None:
    quiz = QuizRepository(db)
    original = make_question("q1", correct_index=2)
    quiz.upsert(original)

    assert quiz.editable("q1") == original
    assert quiz.editable("missing") is None
    [summary] = quiz.summaries("es")
    assert (summary.title, summary.subtitle, summary.active) == ("¿q1?", "op2", True)


def test_admin_accounts_audit_and_settings(db: Database) -> None:
    users, audit, settings = AdminUserRepository(db), AuditRepository(db), SettingsRepository(db)
    now = datetime(2026, 10, 13, 12, 0)
    users.add("ana", "hash-a", now)
    users.add("beto", "hash-b", now)
    users.set_active("beto", False)

    assert users.count_active() == 1
    assert users.password_hash("ana") == "hash-a"
    assert users.password_hash("beto") is None  # inactive accounts cannot log in
    assert [(a.username, a.active) for a in users.accounts()] == [("ana", True), ("beto", False)]

    audit.record("ana", "species.save", "tagua", now)
    audit.record("ana", "quiz.save", "q1", now)
    assert [r.action for r in audit.recent(5)] == ["quiz.save", "species.save"]

    assert settings.get("contingency_video") is None
    settings.set("contingency_video", "video/a.mp4")
    settings.set("contingency_video", "video/b.mp4")
    assert settings.get("contingency_video") == "video/b.mp4"
    settings.set("contingency_video", None)
    assert settings.get("contingency_video") is None
