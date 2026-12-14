"""Quiz questions in the admin panel: list (inactive ones included) and editor."""

from __future__ import annotations

import logging

from pydantic import ValidationError
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QWidget

from observatorio.config import SUPPORTED_LANGUAGES
from observatorio.data.schemas import MAX_OPTIONS, MIN_OPTIONS, ContentSummary, QuizQuestionIn
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import HOME, QUIZ_EDIT, QUIZ_LIST, AdminPage, new_key
from observatorio.ui.console.common import make_label
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.content_button import ContentButton

log = logging.getLogger(__name__)

QUESTION_FIELDS = (("text", "admin.quiz.question"), ("explanation", "admin.quiz.explanation"))
DEFAULT_OPTIONS = 3
KEY_LENGTH = 40


class QuizListPage(AdminPage):
    section = QUIZ_LIST

    def refresh(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        self.clear()
        self.add_header(
            t("admin.quiz.title"),
            t("admin.quiz.intro"),
            back=HOME,
            action=("admin.quiz.new", lambda: self.navigate.emit(QUIZ_EDIT, ""), "new"),
        )
        summaries = ctx.quiz.summaries(ctx.state.language)
        self.add_entries(summaries, self._entry, 2 if self.wide else 1)
        self.finish()

    def _entry(self, summary: ContentSummary) -> QWidget:
        t = self.ctx.t
        entry = ContentButton("entry")
        entry.setObjectName(f"edit:{summary.key}")
        entry.add_label(summary.title, "entryName")
        entry.add_label(t("admin.quiz.answer", answer=summary.subtitle), "muted")
        if not summary.active:
            entry.add_label(t("admin.inactive"), "muted")
        entry.body.addStretch()
        entry.clicked.connect(lambda _=False, key=summary.key: self.navigate.emit(QUIZ_EDIT, key))
        return entry


class QuizEditPage(AdminPage):
    """Both languages side by side: question and explanation, then one card per choice."""

    section = QUIZ_LIST

    def __init__(self, ctx: AdminContext) -> None:
        super().__init__(ctx)
        self.draft: QuizQuestionIn | None = None  # None: a new question
        self.options = DEFAULT_OPTIONS
        self.correct = 0

    def open(self, argument: str = "") -> None:
        draft = self.ctx.quiz.editable(argument) if argument else None
        self.draft = draft
        self.options = len(draft.options) if draft else DEFAULT_OPTIONS
        self.correct = (
            next((i for i, o in enumerate(draft.options) if o.correct), 0) if draft else 0
        )
        super().open(argument)

    def refresh(self) -> None:
        t, draft = self.ctx.t, self.draft
        self.clear()
        self.add_header(
            t("admin.quiz.edit" if draft else "admin.quiz.new_title"),
            t("admin.inactive") if draft is not None and not draft.active else "",
            back=QUIZ_LIST,
            action=("admin.save", self.submit, "save"),
        )
        for lang, column in zip(SUPPORTED_LANGUAGES, self.add_columns(), strict=True):
            card = self.add_card(t(f"console.lang.{lang}"), column)
            texts = draft.texts[lang] if draft else None
            for field, label in QUESTION_FIELDS:
                value = getattr(texts, field) if texts else ""
                self.form.area(card, f"{lang}.{field}", t(label), value)

        for index in range(self.options):
            self._add_choice(index)

        choices = QHBoxLayout()
        choices.setSpacing(tokens.SPACING_PX)
        if self.options < MAX_OPTIONS:
            self.add_button(
                "admin.quiz.add_option", "secondary", self._add_option, "addOption", choices
            )
        if self.options > MIN_OPTIONS:
            self.add_button(
                "admin.quiz.remove_option",
                "secondary",
                self._remove_option,
                "removeOption",
                choices,
            )
        choices.addStretch(1)
        self.body.addLayout(choices)
        actions = QHBoxLayout()
        self.add_button("admin.save", "primary", self.submit, "saveBottom", actions)
        actions.addStretch(1)
        if draft is not None:
            self._add_activation(actions)
        self.body.addLayout(actions)
        self.finish()

    def _add_choice(self, index: int) -> None:
        t, draft = self.ctx.t, self.draft
        card = self.add_card()
        row = QHBoxLayout()
        row.setSpacing(tokens.SPACING_PX)
        row.addWidget(make_label(t("admin.quiz.option", n=index + 1), "heading"), 1)
        key = "admin.quiz.is_correct" if index == self.correct else "admin.quiz.mark_correct"
        correct = self.add_button(
            key, "secondary", lambda: self._mark_correct(index), f"correct:{index}", row
        )
        correct.setCheckable(True)
        correct.setChecked(index == self.correct)
        card.addLayout(row)
        option = draft.options[index] if draft and index < len(draft.options) else None
        for lang, column in zip(SUPPORTED_LANGUAGES, self.add_columns(to=card), strict=True):
            self.form.line(
                column,
                f"option{index}.{lang}",
                t(f"console.lang.{lang}"),
                option.texts[lang] if option else "",
            )

    def _add_activation(self, to: QBoxLayout) -> None:
        if self.draft is not None and self.draft.active:
            self.add_confirm_button(
                "admin.quiz.deactivate", "admin.confirm", self._deactivate, "deactivate", to
            )
        else:
            self.add_button(
                "admin.quiz.reactivate", "secondary", self._reactivate, "reactivate", to
            )

    def _mark_correct(self, index: int) -> None:
        self.correct = index
        self.rebuild()

    def _add_option(self) -> None:
        self.options += 1
        self.rebuild()

    def _remove_option(self) -> None:
        self.options -= 1
        if self.correct >= self.options:
            self.correct = 0
        self.rebuild()

    def submit(self) -> None:
        ctx, t, form, draft = self.ctx, self.ctx.t, self.form, self.draft
        missing = [
            f"{t(label)} ({t(f'console.lang.{lang}')})"
            for lang in SUPPORTED_LANGUAGES
            for field, label in QUESTION_FIELDS
            if not form[f"{lang}.{field}"]
        ]
        missing += [
            f"{t('admin.quiz.option', n=index + 1)} ({t(f'console.lang.{lang}')})"
            for index in range(self.options)
            for lang in SUPPORTED_LANGUAGES
            if not form[f"option{index}.{lang}"]
        ]
        if missing:
            self.show_error("admin.error.required", fields=", ".join(missing))
            return

        if draft is not None:
            key, sort_order, active = draft.key, draft.sort_order, draft.active
        else:
            key = new_key(form["es.text"][:KEY_LENGTH], "pregunta", ctx.quiz.exists)
            sort_order, active = ctx.quiz.next_sort_order(), True
        try:
            data = QuizQuestionIn.model_validate(
                {
                    "key": key,
                    "active": active,
                    "sort_order": sort_order,
                    "texts": {
                        lang: {field: form[f"{lang}.{field}"] for field, _ in QUESTION_FIELDS}
                        for lang in SUPPORTED_LANGUAGES
                    },
                    "options": [
                        {
                            "correct": index == self.correct,
                            "texts": {
                                lang: form[f"option{index}.{lang}"] for lang in SUPPORTED_LANGUAGES
                            },
                        }
                        for index in range(self.options)
                    ],
                }
            )
        except ValidationError as error:
            log.warning("Invalid quiz form: %s", error)
            self.show_error("admin.error.invalid")
            return
        ctx.quiz.upsert(data)
        ctx.audit("quiz.save", key)
        self.navigate.emit(QUIZ_LIST, "")

    def _deactivate(self) -> None:
        self._set_active(False, "quiz.deactivate")

    def _reactivate(self) -> None:
        self._set_active(True, "quiz.reactivate")

    def _set_active(self, active: bool, action: str) -> None:
        if self.draft is None:
            return
        self.ctx.quiz.set_active(self.draft.key, active)
        self.ctx.audit(action, self.draft.key)
        self.navigate.emit(QUIZ_LIST, "")
