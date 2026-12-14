"""Validated input models (seed files, and later the admin forms) and the localized,
read-only views handed to the UI."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from observatorio.config import SUPPORTED_LANGUAGES, Language
from observatorio.data.models import CREDIT_LENGTH

# IUCN Red List categories.
ConservationStatus = Literal["LC", "NT", "VU", "EN", "CR", "EW", "EX", "DD", "NE"]

SLUG_PATTERN = r"^[a-z0-9_]+$"
MIN_OPTIONS = 2
MAX_OPTIONS = 4


def slugify(text: str, max_length: int = 48) -> str:
    """Stable key from a name: "Garza grande" -> "garza_grande" (accents removed)."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")
    return slug[:max_length].rstrip("_")


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _require_all_languages(texts: Mapping[Language, object], what: str) -> None:
    missing = [lang for lang in SUPPORTED_LANGUAGES if lang not in texts]
    if missing:
        raise ValueError(f"{what}: missing translations for {missing}")


# --- Species -----------------------------------------------------------------------------


class SpeciesText(_Input):
    common_name: str = Field(min_length=1, max_length=128)
    habitat: str = Field(min_length=1)
    diet: str = Field(min_length=1)
    description: str = Field(min_length=1)


class SpeciesIn(_Input):
    key: str = Field(pattern=SLUG_PATTERN, max_length=64)
    scientific_name: str = Field(min_length=1, max_length=128)
    model_class_name: str | None = Field(default=None, max_length=64)
    size_cm_min: float | None = Field(default=None, gt=0)
    size_cm_max: float | None = Field(default=None, gt=0)
    conservation_status: ConservationStatus
    photo_path: str | None = None
    audio_path: str | None = None
    photo_credit: str | None = Field(default=None, max_length=CREDIT_LENGTH)  # "author · licence"
    audio_credit: str | None = Field(default=None, max_length=CREDIT_LENGTH)
    in_catalog: bool = True
    active: bool = True
    sort_order: int = 0
    texts: dict[Language, SpeciesText]

    @model_validator(mode="after")
    def _check(self) -> Self:
        _require_all_languages(self.texts, f"species '{self.key}'")
        if (
            self.size_cm_min is not None
            and self.size_cm_max is not None
            and self.size_cm_min > self.size_cm_max
        ):
            raise ValueError(f"species '{self.key}': size_cm_min > size_cm_max")
        return self


# --- Quiz --------------------------------------------------------------------------------


class QuestionText(_Input):
    text: str = Field(min_length=1)
    explanation: str = Field(min_length=1)


class QuizOptionIn(_Input):
    correct: bool = False
    texts: dict[Language, str]

    @model_validator(mode="after")
    def _check(self) -> Self:
        _require_all_languages(self.texts, "quiz option")
        return self


class QuizQuestionIn(_Input):
    key: str = Field(pattern=SLUG_PATTERN, max_length=64)
    active: bool = True
    sort_order: int = 0
    texts: dict[Language, QuestionText]
    options: list[QuizOptionIn] = Field(min_length=MIN_OPTIONS, max_length=MAX_OPTIONS)

    @model_validator(mode="after")
    def _check(self) -> Self:
        _require_all_languages(self.texts, f"question '{self.key}'")
        correct = sum(option.correct for option in self.options)
        if correct != 1:
            raise ValueError(
                f"question '{self.key}': needs exactly 1 correct option, has {correct}"
            )
        return self


class SeedData(_Input):
    species: list[SpeciesIn] = []
    questions: list[QuizQuestionIn] = []


# --- Localized read models for the UI ----------------------------------------------------


@dataclass(frozen=True, slots=True)
class SpeciesCard:
    key: str
    common_name: str
    scientific_name: str
    habitat: str
    diet: str
    description: str
    size_cm_min: float | None
    size_cm_max: float | None
    conservation_status: str
    model_class_name: str | None
    photo_path: str | None
    audio_path: str | None
    photo_credit: str | None = None
    audio_credit: str | None = None
    in_catalog: bool = True  # False for the generic "Wetland bird" card ("bird" class)


@dataclass(frozen=True, slots=True)
class ContentSummary:
    """One row of an admin list (species or question), inactive ones included."""

    key: str
    title: str
    subtitle: str
    active: bool
    photo_path: str | None = None


@dataclass(frozen=True, slots=True)
class AdminAccount:
    username: str
    active: bool


@dataclass(frozen=True, slots=True)
class AuditRecord:
    at: datetime
    username: str
    action: str
    target: str


@dataclass(frozen=True, slots=True)
class QuizChoice:
    text: str
    correct: bool


@dataclass(frozen=True, slots=True)
class QuizItem:
    key: str
    text: str
    explanation: str
    choices: list[QuizChoice]
