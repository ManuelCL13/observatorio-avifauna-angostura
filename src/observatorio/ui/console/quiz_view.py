"""Quiz de Quíbar (RF-09): intro with the mascot, one question at a time with immediate
formative feedback, and a final score with an educational message.

Texts are fetched in the current language on every render, so switching language
mid-game keeps the question, the order of the answers and the score.
"""

from __future__ import annotations

import random

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel

from observatorio.core.quiz_game import QuizGame
from observatorio.data.schemas import QuizItem
from observatorio.ui.console.common import answer_mark, clear_layout, make_label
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

    def reset(self) -> None:
        self.game = None

    def answer(self, shown_index: int) -> None:
        item = self._current_item()
        if self.game is not None and item is not None:
            self.game.answer(item, shown_index)
            self.refresh()

    def next_question(self) -> None:
        if self.game is not None:
            self.game.next()
            self.refresh()
            self.scroll_to_top()

    # --- Rendering ---------------------------------------------------------------------

    def refresh(self) -> None:
        clear_layout(self.body)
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
        label = QLabel()
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(str(tokens.QUIBAR_IMAGE))
        if not pixmap.isNull():
            ratio = self.devicePixelRatioF()
            scaled = pixmap.scaledToHeight(
                round(height * ratio), Qt.TransformationMode.SmoothTransformation
            )
            scaled.setDevicePixelRatio(ratio)
            label.setPixmap(scaled)
        label.setAccessibleName("Quíbar")
        return label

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
        body.addWidget(make_label(item.text, "heading"))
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
        last = game.current + 1 == game.total
        next_button = TouchButton(ctx.t("quiz.finish" if last else "quiz.next"), "primary")
        next_button.setObjectName("quizNext")
        next_button.clicked.connect(self.next_question)
        body.addWidget(next_button)

    def _render_result(self, game: QuizGame) -> None:
        ctx, body = self.ctx, self.body
        body.addWidget(make_label(ctx.t("quiz.result.title"), "title"))
        body.addWidget(self._quibar(tokens.QUIBAR_SMALL_HEIGHT_PX))
        body.addWidget(
            make_label(ctx.t("quiz.result.score", score=game.score, total=game.total), "heading")
        )
        if game.score == game.total:
            message = "quiz.result.perfect"
        elif game.score >= GOOD_SCORE_RATIO * game.total:
            message = "quiz.result.good"
        else:
            message = "quiz.result.try"
        body.addWidget(make_label(ctx.t(message), "body"))
        again = TouchButton(ctx.t("quiz.again"), "primary")
        again.setObjectName("quizAgain")
        again.clicked.connect(self.start)
        guide = TouchButton(ctx.t("quiz.to_guide"), "secondary")
        guide.setObjectName("quizToGuide")
        guide.clicked.connect(lambda: self.navigate.emit("catalog"))
        body.addWidget(again)
        body.addWidget(guide)
