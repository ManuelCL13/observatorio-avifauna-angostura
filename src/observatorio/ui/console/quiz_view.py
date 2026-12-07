"""Quiz de Quíbar (RF-09): intro with the mascot, one question at a time with immediate
formative feedback, and a final score with an educational message.

Texts are fetched in the current language on every render, so switching language
mid-game keeps the question, the order of the answers and the score.
"""

from __future__ import annotations

import random

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel

from observatorio.core.quiz_game import QuizGame
from observatorio.data.schemas import QuizItem
from observatorio.ui.console.common import (
    answer_mark,
    clear_layout,
    make_label,
    quibar_label,
)
from observatorio.ui.console.views import ConsoleContext, ScrollView
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.content_button import ContentButton
from observatorio.ui.widgets.touch_button import TouchButton

GOOD_SCORE_RATIO = 0.6  # "¡Muy bien!" from 60 % correct answers


class QuizView(ScrollView):
    navigate = Signal(str)

    def __init__(self, ctx: ConsoleContext, rng: random.Random | None = None) -> None:
        super().__init__(ctx)
        self._rng = rng or random.Random()
        self.game: QuizGame | None = None
        self._listen: TouchButton | None = None
        if ctx.speech is not None:
            ctx.speech.speaking_changed.connect(self._update_listen_button)

    # --- Game flow ---------------------------------------------------------------------

    def start(self) -> None:
        ctx = self.ctx
        self.game = QuizGame.new(
            ctx.quiz.active_keys(),
            ctx.questions_per_game,
            lambda keys: ctx.quiz.items(keys, ctx.state.language),
            self._rng,
        )
        self.refresh()
        self.announce()

    def reset(self) -> None:
        self.game = None

    def answer(self, shown_index: int) -> None:
        item = self._current_item()
        if self.game is not None and item is not None:
            self.game.answer(item, shown_index)
            self.refresh()
            self.announce()

    def next_question(self) -> None:
        if self.game is not None:
            self.game.next()
            self.refresh()
            self.scroll_to_top()
            self.announce()

    # --- Rendering ---------------------------------------------------------------------

    # --- Read aloud: Quíbar speaks ------------------------------------------------------

    def speech_text(self) -> str:
        """What is on screen, as Quíbar would say it."""
        ctx, game = self.ctx, self.game
        if game is None:
            available = len(ctx.quiz.active_keys())
            if available == 0:
                return ctx.t("quiz.empty")
            count = min(ctx.questions_per_game, available)
            return f"{ctx.t('quiz.title')}.\n{ctx.t('quiz.intro', n=count)}"
        if game.finished:
            return "\n".join(
                [
                    ctx.t("quiz.result.title"),
                    ctx.t("quiz.result.score", score=game.score, total=game.total) + ".",
                    ctx.t(self._result_message(game)),
                ]
            )
        item = self._current_item()
        if item is None:
            return ""
        if game.answers[game.current] is None:
            # "Alternativa 1: ..." so a listener hears where each answer starts.
            choices = [
                ctx.t("speech.choice", n=number, text=choice.text)
                for number, choice in enumerate(game.displayed_choices(item), start=1)
            ]
            return "\n".join(
                [
                    ctx.t("quiz.progress", i=game.current + 1, n=game.total) + ".",
                    item.text,
                    *choices,
                ]
            )
        correct = game.correct[game.current]
        parts = [ctx.t("quiz.correct" if correct else "quiz.wrong")]
        if not correct:
            right = next(c.text for c in item.choices if c.correct)
            parts.append(ctx.t("quiz.answer_was", answer=right) + ".")
        parts.append(item.explanation)
        return "\n".join(parts)

    def announce(self) -> None:
        if self.ctx.state.reading_mode:
            self.ctx.say(self.speech_text())

    def _toggle_listen(self) -> None:
        speech = self.ctx.speech
        if speech is not None and speech.speaking:
            speech.stop()
        else:
            self.ctx.say(self.speech_text())

    def _add_listen_button(self, answered: bool) -> None:
        if not self.ctx.can_speak:
            return
        self.body.addSpacing(tokens.SPACING_PX)  # apart from the answers
        self._listen = TouchButton("", "secondary")
        self._listen.setObjectName("quizListen")
        self._listen.setProperty("answered", answered)
        self._listen.clicked.connect(self._toggle_listen)
        self.body.addWidget(self._listen)
        self._update_listen_button()

    def _update_listen_button(self, _speaking: bool = False) -> None:
        if self._listen is None or self.ctx.speech is None:
            return
        if self.ctx.speech.speaking:
            key = "speech.stop"
        elif self._listen.property("answered"):
            key = "quiz.listen.answer"
        else:
            key = "quiz.listen.question"
        self._listen.setText(self.ctx.t(key))

    # --- Rendering ---------------------------------------------------------------------

    def refresh(self) -> None:
        clear_layout(self.body)
        self._listen = None
        if self.game is None:
            self._render_intro()
        elif self.game.finished:
            self._render_result(self.game)
        else:
            self._render_question(self.game)
        self.body.addStretch()

    def _current_item(self) -> QuizItem | None:
        if self.game is None or self.game.finished:
            return None
        items = self.ctx.quiz.items([self.game.keys[self.game.current]], self.ctx.state.language)
        return items[0] if items else None

    def _quibar(self, height: int) -> QLabel:
        return quibar_label(height, self.devicePixelRatioF())

    def _render_intro(self) -> None:
        ctx, body = self.ctx, self.body
        body.addWidget(make_label(ctx.t("quiz.title"), "title"))
        body.addWidget(self._quibar(tokens.QUIBAR_HEIGHT_PX))
        available = len(ctx.quiz.active_keys())
        if available == 0:
            body.addWidget(make_label(ctx.t("quiz.empty"), "body"))
            return
        count = min(ctx.questions_per_game, available)
        body.addWidget(make_label(ctx.t("quiz.intro", n=count), "body"))
        start = TouchButton(ctx.t("quiz.start"), "primary")
        start.setObjectName("quizStart")
        start.clicked.connect(self.start)
        body.addWidget(start)

    def _render_question(self, game: QuizGame) -> None:
        ctx, body = self.ctx, self.body
        item = self._current_item()
        if item is None:  # deactivated by an admin mid-game: start a fresh game
            self.game = None
            self._render_intro()
            return

        body.addWidget(
            make_label(ctx.t("quiz.progress", i=game.current + 1, n=game.total), "muted")
        )
        # Quíbar asks the question: the mascot stays with the visitor through the game.
        question_row = QHBoxLayout()
        question_row.setSpacing(tokens.SPACING_PX)
        question_row.addWidget(make_label(item.text, "heading"), 1)
        question_row.addWidget(self._quibar(tokens.QUIBAR_QUESTION_HEIGHT_PX), 0)
        body.addLayout(question_row)
        chosen = game.answers[game.current]
        mark_px = tokens.FONT_BUTTON_PX
        for index, choice in enumerate(game.displayed_choices(item)):
            button = ContentButton("choice")
            button.setObjectName(f"choice:{index}")
            if chosen is None:
                button.clicked.connect(lambda _=False, i=index: self.answer(i))
                button.add_label(choice.text, "choice")
            else:
                button.setEnabled(False)
                if choice.correct or index == chosen:
                    button.add_icon_label(
                        answer_mark(choice.correct, mark_px),
                        choice.text,
                        "choice",
                        "markCorrect" if choice.correct else "markWrong",
                    )
                    button.set_state("correct" if choice.correct else "wrong")
                else:
                    button.add_label(choice.text, "choice")
            body.addWidget(button)

        if chosen is None:
            self._add_listen_button(answered=False)  # below the answers: never mistaken for one
            return
        correct = game.correct[game.current]
        body.addWidget(
            make_label(
                ctx.t("quiz.correct" if correct else "quiz.wrong"),
                "correct" if correct else "wrong",
            )
        )
        if not correct:
            right = next(c.text for c in item.choices if c.correct)
            body.addWidget(make_label(ctx.t("quiz.answer_was", answer=right), "body"))
        body.addWidget(make_label(item.explanation, "body"))
        self._add_listen_button(answered=True)
        last = game.current + 1 == game.total
        next_button = TouchButton(ctx.t("quiz.finish" if last else "quiz.next"), "primary")
        next_button.setObjectName("quizNext")
        next_button.clicked.connect(self.next_question)
        body.addWidget(next_button)

    @staticmethod
    def _result_message(game: QuizGame) -> str:
        if game.score == game.total:
            return "quiz.result.perfect"
        if game.score >= GOOD_SCORE_RATIO * game.total:
            return "quiz.result.good"
        return "quiz.result.try"

    def _render_result(self, game: QuizGame) -> None:
        ctx, body = self.ctx, self.body
        body.addWidget(make_label(ctx.t("quiz.result.title"), "title"))
        body.addWidget(self._quibar(tokens.QUIBAR_SMALL_HEIGHT_PX))
        body.addWidget(
            make_label(ctx.t("quiz.result.score", score=game.score, total=game.total), "heading")
        )
        body.addWidget(make_label(ctx.t(self._result_message(game)), "body"))
        again = TouchButton(ctx.t("quiz.again"), "primary")
        again.setObjectName("quizAgain")
        again.clicked.connect(self.start)
        guide = TouchButton(ctx.t("quiz.to_guide"), "secondary")
        guide.setObjectName("quizToGuide")
        guide.clicked.connect(lambda: self.navigate.emit("catalog"))
        body.addWidget(again)
        body.addWidget(guide)
