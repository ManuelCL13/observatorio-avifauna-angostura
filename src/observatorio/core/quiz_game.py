"""Quiz de Quíbar game state (RF-09), independent of the UI and of the language.

A game stores question *keys* and, per question, the order in which its choices are
shown. Texts are fetched in the current language every time a question is rendered, so
switching language mid-game keeps the same question, choice order and answers.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from observatorio.data.schemas import QuizChoice, QuizItem

QuizItemsLoader = Callable[[Sequence[str]], list[QuizItem]]  # e.g. QuizRepository.items


@dataclass
class QuizGame:
    keys: list[str]
    choice_orders: list[list[int]] = field(default_factory=list)  # shown pos -> stored index
    answers: list[int | None] = field(default_factory=list)  # shown index chosen
    correct: list[bool] = field(default_factory=list)
    current: int = 0

    @classmethod
    def new(
        cls,
        available_keys: Sequence[str],
        count: int,
        items_for: QuizItemsLoader,
        rng: random.Random | None = None,
    ) -> QuizGame:
        """Pick ``count`` random questions and shuffle each one's choices.
        ``items_for(keys)`` loads the questions (in any language: only the number of
        choices is used here)."""
        rng = rng or random.Random()
        keys = rng.sample(list(available_keys), min(count, len(available_keys)))
        items = items_for(keys)
        keys = [item.key for item in items]  # a question may have been deactivated meanwhile
        orders = []
        for item in items:
            order = list(range(len(item.choices)))
            rng.shuffle(order)
            orders.append(order)
        return cls(keys, orders, [None] * len(keys), [False] * len(keys))

    @property
    def total(self) -> int:
        return len(self.keys)

    @property
    def finished(self) -> bool:
        return self.current >= self.total

    @property
    def answered(self) -> bool:
        return not self.finished and self.answers[self.current] is not None

    @property
    def score(self) -> int:
        return sum(self.correct)

    def displayed_choices(self, item: QuizItem) -> list[QuizChoice]:
        return [item.choices[i] for i in self.choice_orders[self.current]]

    def answer(self, item: QuizItem, shown_index: int) -> bool:
        """Record the visitor's choice for the current question; only the first answer
        counts. Returns whether the recorded answer is correct."""
        if self.answers[self.current] is None:
            self.answers[self.current] = shown_index
            self.correct[self.current] = self.displayed_choices(item)[shown_index].correct
        return self.correct[self.current]

    def next(self) -> None:
        if self.answered:
            self.current += 1
