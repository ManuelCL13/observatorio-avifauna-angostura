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
from sqlalchemy.orm import Session

from observatorio.config import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, Language
from observatorio.data.db import Database
from observatorio.data.models import (
    AdminUser,
    AppSetting,
    AuditEntry,
    QuizOption,
    QuizOptionTranslation,
    QuizQuestion,
    QuizQuestionTranslation,
    SightingRecord,
    Species,
    SpeciesTranslation,
)
from observatorio.data.schemas import (
    AdminAccount,
    AuditRecord,
    ContentSummary,
    QuestionText,
    QuizChoice,
    QuizItem,
    QuizOptionIn,
    QuizQuestionIn,
    SpeciesCard,
    SpeciesIn,
    SpeciesText,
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


class DuplicateModelClassError(ValueError):
    """Another species is already linked to this detection-model class."""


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
            if data.model_class_name is not None:
                owner = session.scalar(
                    select(Species.key).where(
                        Species.model_class_name == data.model_class_name, Species.key != data.key
                    )
                )
                if owner is not None:
                    raise DuplicateModelClassError(owner)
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
            species.photo_credit = data.photo_credit
            species.audio_credit = data.audio_credit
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
        self.set_active(key, False)

    def set_active(self, key: str, active: bool) -> None:
        with self._db.new_session() as session, session.begin():
            species = session.scalar(select(Species).where(Species.key == key))
            if species is None:
                raise KeyError(key)
            species.active = active
        self.content_changed.emit(SPECIES)

    def exists(self, key: str) -> bool:
        with self._db.new_session() as session:
            return session.scalar(select(Species.id).where(Species.key == key)) is not None

    def summaries(self, lang: str) -> list[ContentSummary]:
        """Every species for the admin list, inactive ones included."""
        query = select(Species).order_by(Species.sort_order, Species.key)
        with self._db.new_session() as session:
            return [
                ContentSummary(
                    species.key,
                    pick_translation(species.translations, lang).common_name,
                    species.scientific_name,
                    species.active,
                    species.photo_path,
                )
                for species in session.scalars(query)
            ]

    def editable(self, key: str) -> SpeciesIn | None:
        """The stored species as an input model for the admin editor (inactive ones
        included); a missing language is pre-filled from the fallback."""
        with self._db.new_session() as session:
            species = session.scalar(select(Species).where(Species.key == key))
            if species is None:
                return None
            texts: dict[Language, SpeciesText] = {}
            for lang in SUPPORTED_LANGUAGES:
                text = pick_translation(species.translations, lang)
                texts[lang] = SpeciesText(
                    common_name=text.common_name,
                    habitat=text.habitat,
                    diet=text.diet,
                    description=text.description,
                )
            return SpeciesIn.model_validate(
                {
                    "key": species.key,
                    "scientific_name": species.scientific_name,
                    "model_class_name": species.model_class_name,
                    "size_cm_min": species.size_cm_min,
                    "size_cm_max": species.size_cm_max,
                    "conservation_status": species.conservation_status,
                    "photo_path": species.photo_path,
                    "audio_path": species.audio_path,
                    "photo_credit": species.photo_credit,
                    "audio_credit": species.audio_credit,
                    "in_catalog": species.in_catalog,
                    "active": species.active,
                    "sort_order": species.sort_order,
                    "texts": texts,
                }
            )

    def next_sort_order(self) -> int:
        with self._db.new_session() as session:
            return (session.scalar(select(func.max(Species.sort_order))) or 0) + 1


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
        photo_credit=species.photo_credit,
        audio_credit=species.audio_credit,
        in_catalog=species.in_catalog,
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
        self.set_active(key, False)

    def set_active(self, key: str, active: bool) -> None:
        with self._db.new_session() as session, session.begin():
            question = session.scalar(select(QuizQuestion).where(QuizQuestion.key == key))
            if question is None:
                raise KeyError(key)
            question.active = active
        self.content_changed.emit(QUIZ)

    def exists(self, key: str) -> bool:
        query = select(QuizQuestion.id).where(QuizQuestion.key == key)
        with self._db.new_session() as session:
            return session.scalar(query) is not None

    def summaries(self, lang: str) -> list[ContentSummary]:
        """Every question for the admin list (with its right answer), inactive included."""
        query = select(QuizQuestion).order_by(QuizQuestion.sort_order, QuizQuestion.key)
        with self._db.new_session() as session:
            summaries = []
            for question in session.scalars(query):
                item = _to_quiz_item(question, lang)
                answer = next((choice.text for choice in item.choices if choice.correct), "")
                summaries.append(ContentSummary(item.key, item.text, answer, question.active))
            return summaries

    def editable(self, key: str) -> QuizQuestionIn | None:
        with self._db.new_session() as session:
            question = session.scalar(select(QuizQuestion).where(QuizQuestion.key == key))
            if question is None:
                return None
            texts: dict[Language, QuestionText] = {}
            for lang in SUPPORTED_LANGUAGES:
                text = pick_translation(question.translations, lang)
                texts[lang] = QuestionText(text=text.text, explanation=text.explanation)
            options = [
                QuizOptionIn(
                    correct=option.is_correct,
                    texts={
                        lang: pick_translation(option.translations, lang).text
                        for lang in SUPPORTED_LANGUAGES
                    },
                )
                for option in question.options
            ]
            return QuizQuestionIn(
                key=question.key,
                active=question.active,
                sort_order=question.sort_order,
                texts=texts,
                options=options,
            )

    def next_sort_order(self) -> int:
        with self._db.new_session() as session:
            return (session.scalar(select(func.max(QuizQuestion.sort_order))) or 0) + 1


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


class AdminUserRepository:
    """Admin accounts. Usernames are stored lowercase; only argon2 hashes are kept."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def count_active(self) -> int:
        query = select(func.count()).select_from(AdminUser).where(AdminUser.active)
        with self._db.new_session() as session:
            return session.scalar(query) or 0

    def password_hash(self, username: str) -> str | None:
        """Hash of an *active* account, or ``None``."""
        query = select(AdminUser.password_hash).where(
            AdminUser.username == username, AdminUser.active
        )
        with self._db.new_session() as session:
            return session.scalar(query)

    def exists(self, username: str) -> bool:
        query = select(AdminUser.id).where(AdminUser.username == username)
        with self._db.new_session() as session:
            return session.scalar(query) is not None

    def add(self, username: str, password_hash: str, now: datetime) -> None:
        with self._db.new_session() as session, session.begin():
            session.add(AdminUser(username=username, password_hash=password_hash, created_at=now))

    def set_password_hash(self, username: str, password_hash: str) -> None:
        with self._db.new_session() as session, session.begin():
            self._get(session, username).password_hash = password_hash

    def set_active(self, username: str, active: bool) -> None:
        with self._db.new_session() as session, session.begin():
            self._get(session, username).active = active

    def accounts(self) -> list[AdminAccount]:
        query = select(AdminUser).order_by(AdminUser.username)
        with self._db.new_session() as session:
            return [AdminAccount(user.username, user.active) for user in session.scalars(query)]

    @staticmethod
    def _get(session: Session, username: str) -> AdminUser:
        user = session.scalar(select(AdminUser).where(AdminUser.username == username))
        if user is None:
            raise KeyError(username)
        return user


class AuditRepository:
    """Who changed what from the admin panel."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def record(self, username: str, action: str, target: str, now: datetime) -> None:
        with self._db.new_session() as session, session.begin():
            session.add(AuditEntry(at=now, username=username, action=action, target=target))

    def recent(self, limit: int) -> list[AuditRecord]:
        query = select(AuditEntry).order_by(AuditEntry.at.desc(), AuditEntry.id.desc())
        with self._db.new_session() as session:
            return [
                AuditRecord(entry.at, entry.username, entry.action, entry.target)
                for entry in session.scalars(query.limit(limit))
            ]


class SettingsRepository:
    """Content settings edited from the admin panel (see ``AppSetting``)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def get(self, key: str) -> str | None:
        with self._db.new_session() as session:
            setting = session.get(AppSetting, key)
            return setting.value if setting else None

    def set(self, key: str, value: str | None) -> None:
        """Store ``value``; ``None`` removes the setting (back to the default)."""
        with self._db.new_session() as session, session.begin():
            setting = session.get(AppSetting, key)
            if value is None:
                if setting is not None:
                    session.delete(setting)
            elif setting is None:
                session.add(AppSetting(key=key, value=value))
            else:
                setting.value = value
