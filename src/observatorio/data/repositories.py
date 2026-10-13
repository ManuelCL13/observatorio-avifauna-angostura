"""Repositories: the only code that talks to the database.

Views get localized read models (``SpeciesCard``, ``QuizItem``) and listen to
``content_changed`` to refresh immediately after an admin edit (RF-14: no restart).
Queries are tiny local SQLite operations (sub-millisecond), safe on the GUI thread.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import Protocol

from PySide6.QtCore import QObject, Signal
from sqlalchemy import func, select

from observatorio.config import DEFAULT_LANGUAGE
from observatorio.data.db import Database
from observatorio.data.models import (
    QuizOption,
    QuizOptionTranslation,
    QuizQuestion,
    QuizQuestionTranslation,
    SightingRecord,
    Species,
    SpeciesTranslation,
)
from observatorio.data.schemas import (
    QuizChoice,
    QuizItem,
    QuizQuestionIn,
    SpeciesCard,
    SpeciesIn,
)
from observatorio.vision.sightings import Sighting

SPECIES = "species"
QUIZ = "quiz"


class _Translation(Protocol):
    lang: str


def pick_translation[T: _Translation](translations: Sequence[T], lang: str) -> T:
    """Requested language, else the default language, else whatever exists."""
    by_lang = {t.lang: t for t in translations}
    return by_lang.get(lang) or by_lang.get(DEFAULT_LANGUAGE) or translations[0]


class SpeciesRepository(QObject):
    content_changed = Signal(str)

    def __init__(self, db: Database, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._db = db

    def count(self) -> int:
        with self._db.new_session() as session:
            return session.scalar(select(func.count()).select_from(Species)) or 0

    def list_cards(self, lang: str, catalog_only: bool = True) -> list[SpeciesCard]:
        query = select(Species).where(Species.active).order_by(Species.sort_order, Species.key)
        if catalog_only:
            query = query.where(Species.in_catalog)
        with self._db.new_session() as session:
            return [_to_card(species, lang) for species in session.scalars(query)]

    def get_card(self, key: str, lang: str) -> SpeciesCard | None:
        with self._db.new_session() as session:
            species = session.scalar(select(Species).where(Species.key == key, Species.active))
            return _to_card(species, lang) if species else None

    def card_for_class(self, class_name: str, lang: str) -> SpeciesCard | None:
        """The card linked to a detection-model class (e.g. "bird")."""
        with self._db.new_session() as session:
            species = session.scalar(
                select(Species).where(Species.model_class_name == class_name, Species.active)
            )
            return _to_card(species, lang) if species else None

    def upsert(self, data: SpeciesIn) -> None:
        with self._db.new_session() as session, session.begin():
            species = session.scalar(select(Species).where(Species.key == data.key))
            if species is None:
                species = Species(key=data.key)
                session.add(species)
            species.scientific_name = data.scientific_name
            species.model_class_name = data.model_class_name
            species.size_cm_min = data.size_cm_min
            species.size_cm_max = data.size_cm_max
            species.conservation_status = data.conservation_status
            species.photo_path = data.photo_path
            species.audio_path = data.audio_path
            species.in_catalog = data.in_catalog
            species.active = data.active
            species.sort_order = data.sort_order
            species.translations = [
                SpeciesTranslation(lang=lang, **text.model_dump())
                for lang, text in data.texts.items()
            ]
        self.content_changed.emit(SPECIES)

    def deactivate(self, key: str) -> None:
        """Soft delete ("dar de baja"): hidden everywhere, history kept."""
        with self._db.new_session() as session, session.begin():
            species = session.scalar(select(Species).where(Species.key == key))
            if species is None:
                raise KeyError(key)
            species.active = False
        self.content_changed.emit(SPECIES)


def _to_card(species: Species, lang: str) -> SpeciesCard:
    text = pick_translation(species.translations, lang)
    return SpeciesCard(
        key=species.key,
        common_name=text.common_name,
        scientific_name=species.scientific_name,
        habitat=text.habitat,
        diet=text.diet,
        description=text.description,
        size_cm_min=species.size_cm_min,
        size_cm_max=species.size_cm_max,
        conservation_status=species.conservation_status,
        model_class_name=species.model_class_name,
        photo_path=species.photo_path,
        audio_path=species.audio_path,
    )


class QuizRepository(QObject):
    content_changed = Signal(str)

    def __init__(self, db: Database, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._db = db

    def count(self) -> int:
        with self._db.new_session() as session:
            return session.scalar(select(func.count()).select_from(QuizQuestion)) or 0

    def active_keys(self) -> list[str]:
        query = (
            select(QuizQuestion.key).where(QuizQuestion.active).order_by(QuizQuestion.sort_order)
        )
        with self._db.new_session() as session:
            return list(session.scalars(query))

    def items(self, keys: Sequence[str], lang: str) -> list[QuizItem]:
        """Questions in the order of ``keys`` (missing/inactive ones skipped), choices in
        their stored order. Shuffling is the game's job, so a game can re-fetch the same
        questions in another language without changing what the visitor sees."""
        with self._db.new_session() as session:
            found = {
                question.key: question
                for question in session.scalars(
                    select(QuizQuestion).where(QuizQuestion.key.in_(keys), QuizQuestion.active)
                )
            }
            return [_to_quiz_item(found[key], lang) for key in keys if key in found]

    def upsert(self, data: QuizQuestionIn) -> None:
        with self._db.new_session() as session, session.begin():
            question = session.scalar(select(QuizQuestion).where(QuizQuestion.key == data.key))
            if question is None:
                question = QuizQuestion(key=data.key)
                session.add(question)
            question.active = data.active
            question.sort_order = data.sort_order
            question.translations = [
                QuizQuestionTranslation(lang=lang, text=text.text, explanation=text.explanation)
                for lang, text in data.texts.items()
            ]
            question.options = [
                QuizOption(
                    is_correct=option.correct,
                    sort_order=order,
                    translations=[
                        QuizOptionTranslation(lang=lang, text=text)
                        for lang, text in option.texts.items()
                    ],
                )
                for order, option in enumerate(data.options)
            ]
        self.content_changed.emit(QUIZ)

    def deactivate(self, key: str) -> None:
        with self._db.new_session() as session, session.begin():
            question = session.scalar(select(QuizQuestion).where(QuizQuestion.key == key))
            if question is None:
                raise KeyError(key)
            question.active = False
        self.content_changed.emit(QUIZ)


def _to_quiz_item(question: QuizQuestion, lang: str) -> QuizItem:
    text = pick_translation(question.translations, lang)
    return QuizItem(
        key=question.key,
        text=text.text,
        explanation=text.explanation,
        choices=[
            QuizChoice(pick_translation(option.translations, lang).text, option.is_correct)
            for option in question.options
        ],
    )


class SightingRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def save(self, sighting: Sighting) -> None:
        """Insert or update; assigns ``sighting.id`` on first save."""
        with self._db.new_session() as session, session.begin():
            record = session.get(SightingRecord, sighting.id) if sighting.id else None
            if record is None:
                record = SightingRecord(class_name=sighting.class_name)
                session.add(record)
            record.first_seen = sighting.first_seen
            record.last_seen = sighting.last_seen
            record.max_count = sighting.max_count
            record.best_conf = sighting.best_conf
            session.flush()
            sighting.id = record.id

    def for_day(self, day: date) -> list[Sighting]:
        start = datetime.combine(day, time.min)
        query = (
            select(SightingRecord)
            .where(SightingRecord.first_seen >= start)
            .where(SightingRecord.first_seen < start + timedelta(days=1))
            .order_by(SightingRecord.first_seen)
        )
        with self._db.new_session() as session:
            return [
                Sighting(
                    class_name=record.class_name,
                    first_seen=record.first_seen,
                    last_seen=record.last_seen,
                    max_count=record.max_count,
                    best_conf=record.best_conf,
                    id=record.id,
                )
                for record in session.scalars(query)
            ]
