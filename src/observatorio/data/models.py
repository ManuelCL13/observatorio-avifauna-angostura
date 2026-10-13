"""SQLAlchemy ORM models. Translatable text lives in ``*_translation`` tables (one row per
language) so content editors can fix any language without schema changes.

Schema changes always go through Alembic: edit here, then
``uv run alembic revision --autogenerate -m "..."``.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, MetaData, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Deterministic constraint names: required for SQLite batch migrations.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

LANG_LENGTH = 5
CREDIT_LENGTH = 160


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Species(Base):
    __tablename__ = "species"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)  # stable slug, e.g. "tagua"
    scientific_name: Mapped[str] = mapped_column(String(128))
    # Class name produced by the detection model; links a detection to this card.
    model_class_name: Mapped[str | None] = mapped_column(String(64), unique=True)
    size_cm_min: Mapped[float | None]
    size_cm_max: Mapped[float | None]
    conservation_status: Mapped[str] = mapped_column(String(2))  # IUCN code: LC, NT, VU...
    photo_path: Mapped[str | None] = mapped_column(String(255))  # relative to media dir
    audio_path: Mapped[str | None] = mapped_column(String(255))
    # Author and licence shown on the card (photos/songs under free licences need credit).
    photo_credit: Mapped[str | None] = mapped_column(String(CREDIT_LENGTH))
    audio_credit: Mapped[str | None] = mapped_column(String(CREDIT_LENGTH))
    in_catalog: Mapped[bool] = mapped_column(default=True)  # False for the generic "bird"
    active: Mapped[bool] = mapped_column(default=True)  # soft delete
    sort_order: Mapped[int] = mapped_column(default=0)

    translations: Mapped[list[SpeciesTranslation]] = relationship(
        back_populates="species", cascade="all, delete-orphan", lazy="selectin"
    )


class SpeciesTranslation(Base):
    __tablename__ = "species_translation"

    species_id: Mapped[int] = mapped_column(
        ForeignKey("species.id", ondelete="CASCADE"), primary_key=True
    )
    lang: Mapped[str] = mapped_column(String(LANG_LENGTH), primary_key=True)
    common_name: Mapped[str] = mapped_column(String(128))
    habitat: Mapped[str] = mapped_column(Text)
    diet: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)

    species: Mapped[Species] = relationship(back_populates="translations")


class QuizQuestion(Base):
    __tablename__ = "quiz_question"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    active: Mapped[bool] = mapped_column(default=True)
    sort_order: Mapped[int] = mapped_column(default=0)

    translations: Mapped[list[QuizQuestionTranslation]] = relationship(
        back_populates="question", cascade="all, delete-orphan", lazy="selectin"
    )
    options: Mapped[list[QuizOption]] = relationship(
        back_populates="question",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="QuizOption.sort_order",
    )


class QuizQuestionTranslation(Base):
    __tablename__ = "quiz_question_translation"

    question_id: Mapped[int] = mapped_column(
        ForeignKey("quiz_question.id", ondelete="CASCADE"), primary_key=True
    )
    lang: Mapped[str] = mapped_column(String(LANG_LENGTH), primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text)  # formative feedback shown after answering

    question: Mapped[QuizQuestion] = relationship(back_populates="translations")


class QuizOption(Base):
    __tablename__ = "quiz_option"

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("quiz_question.id", ondelete="CASCADE"))
    is_correct: Mapped[bool] = mapped_column(default=False)
    sort_order: Mapped[int] = mapped_column(default=0)

    question: Mapped[QuizQuestion] = relationship(back_populates="options")
    translations: Mapped[list[QuizOptionTranslation]] = relationship(
        back_populates="option", cascade="all, delete-orphan", lazy="selectin"
    )


class QuizOptionTranslation(Base):
    __tablename__ = "quiz_option_translation"

    option_id: Mapped[int] = mapped_column(
        ForeignKey("quiz_option.id", ondelete="CASCADE"), primary_key=True
    )
    lang: Mapped[str] = mapped_column(String(LANG_LENGTH), primary_key=True)
    text: Mapped[str] = mapped_column(Text)

    option: Mapped[QuizOption] = relationship(back_populates="translations")


class SightingRecord(Base):
    """A presence episode of one species (see vision/sightings.py)."""

    __tablename__ = "sighting"
    __table_args__ = (UniqueConstraint("class_name", "first_seen"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    class_name: Mapped[str] = mapped_column(String(64), index=True)
    first_seen: Mapped[datetime] = mapped_column(index=True)
    last_seen: Mapped[datetime]
    max_count: Mapped[int]
    best_conf: Mapped[float]


# --- Administration (Phase 7) ------------------------------------------------------------


class AdminUser(Base):
    __tablename__ = "admin_user"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(32), unique=True)  # stored lowercase
    password_hash: Mapped[str] = mapped_column(String(255))  # argon2id, never the password
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime]


class AuditEntry(Base):
    """Who changed what from the admin panel."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(index=True)
    username: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(64))  # e.g. "species.save"
    target: Mapped[str] = mapped_column(String(128))  # e.g. the species key


class AppSetting(Base):
    """Content settings editable from the admin panel (e.g. the contingency video).
    Technical settings stay in config.toml."""

    __tablename__ = "app_setting"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
