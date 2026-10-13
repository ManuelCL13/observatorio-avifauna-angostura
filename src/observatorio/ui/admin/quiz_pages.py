"""Quiz questions in the admin panel: list (inactive ones included) and editor."""

from __future__ import annotations

import logging

from pydantic import ValidationError

from observatorio.config import SUPPORTED_LANGUAGES
from observatorio.data.schemas import MAX_OPTIONS, MIN_OPTIONS, ContentSummary, QuizQuestionIn
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import HOME, QUIZ_EDIT, QUIZ_LIST, AdminPage, new_key
from observatorio.ui.console.common import make_label
from observatorio.ui.widgets.content_button import ContentButton
from observatorio.ui.widgets.touch_button import TouchButton

log = logging.getLogger(__name__)

QUESTION_FIELDS = (("text", "admin.quiz.question"), ("explanation", "admin.quiz.explanation"))
DEFAULT_OPTIONS = 3
KEY_LENGTH = 40


class QuizListPage(AdminPage):
    def refresh(self) -> None:
        ctx = self.ctx
        self.clear()
        self.add_back(HOME)
        self.add_title("admin.quiz.title")
        self.add_button(
            "admin.quiz.new", "primary", lambda: self.navigate.emit(QUIZ_EDIT, ""), "new"
        )
        self.add_entries(ctx.quiz.summaries(ctx.state.language), self._add_entry)
        self.finish()

    def _add_entry(self, summary: ContentSummary) -> None:
        t = self.ctx.t
        entry = ContentButton("entry")
        entry.setObjectName(f"edit:{summary.key}")
        entry.add_label(summary.title, "entryName")
        entry.add_label(t("admin.quiz.answer", answer=summary.subtitle), "muted")
        if not summary.active:
            entry.add_label(t("admin.inactive"), "muted")
        entry.clicked.connect(lambda _=False, key=summary.key: self.navigate.emit(QUIZ_EDIT, key))
        self.body.addWidget(entry)


class QuizEditPage(AdminPage):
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
        t, body, draft = self.ctx.t, self.body, self.draft
        self.clear()
        self.add_back(QUIZ_LIST)
        self.add_title("admin.quiz.edit" if draft else "admin.quiz.new")
        if draft is not None and not draft.active:
            self.add_text(t("admin.inactive"), "muted")

        for lang in SUPPORTED_LANGUAGES:
            body.addWidget(make_label(t(f"console.lang.{lang}"), "heading"))
            texts = draft.texts[lang] if draft else None
            for field, label in QUESTION_FIELDS:
                value = getattr(texts, field) if texts else ""
                self.form.area(body, f"{lang}.{field}", t(label), value)

        for index in range(self.options):
            body.addSpacing(body.spacing())
            body.addWidget(make_label(t("admin.quiz.option", n=index + 1), "heading"))
            correct = TouchButton(
                t("admin.quiz.is_correct" if index == self.correct else "admin.quiz.mark_correct"),
                "secondary",
            )
            correct.setObjectName(f"correct:{index}")
            correct.setCheckable(True)
            correct.setChecked(index == self.correct)
            correct.clicked.connect(lambda _=False, i=index: self._mark_correct(i))
            body.addWidget(correct)
            option = draft.options[index] if draft and index < len(draft.options) else None
            for lang in SUPPORTED_LANGUAGES:
                self.form.line(
                    body,
                    f"option{index}.{lang}",
                    t(f"console.lang.{lang}"),
                    option.texts[lang] if option else "",
                )

        body.addSpacing(body.spacing())
        if self.options < MAX_OPTIONS:
            self.add_button("admin.quiz.add_option", "secondary", self._add_option, "addOption")
        if self.options > MIN_OPTIONS:
            self.add_button(
                "admin.quiz.remove_option", "secondary", self._remove_option, "removeOption"
            )
        self.add_error_label()
        self.add_button("admin.save", "primary", self.submit, "save")
        if draft is not None:
            if draft.active:
                self.add_confirm_button(
                    "admin.quiz.deactivate", "admin.confirm", self._deactivate, "deactivate"
                )
            else:
                self.add_button(
                    "admin.quiz.reactivate", "secondary", self._reactivate, "reactivate"
                )
        self.finish()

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
