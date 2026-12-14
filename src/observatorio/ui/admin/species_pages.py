"""Species cards in the admin panel: list (inactive ones included) and editor."""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from typing import get_args

from pydantic import ValidationError
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from observatorio.config import SUPPORTED_LANGUAGES
from observatorio.data.models import CREDIT_LENGTH
from observatorio.data.repositories import DuplicateModelClassError
from observatorio.data.schemas import ConservationStatus, ContentSummary, SpeciesIn
from observatorio.services.media_store import ALLOWED_EXTENSIONS, MediaError, MediaKind
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import HOME, SPECIES_EDIT, SPECIES_LIST, AdminPage, new_key
from observatorio.ui.console.common import BirdPhoto, make_label
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.content_button import ContentButton
from observatorio.ui.widgets.touch_button import TouchButton

log = logging.getLogger(__name__)

TEXT_FIELDS = (  # (field, label key, multi-line)
    ("common_name", "admin.species.common_name", False),
    ("description", "species.about", True),
    ("habitat", "species.habitat", True),
    ("diet", "species.diet", True),
)
DEFAULT_STATUS = "LC"
DATA_TAB = "data"  # beside one tab per language
TABS = (*SUPPORTED_LANGUAGES, DATA_TAB)


def file_filter(ctx: AdminContext, kind: MediaKind) -> str:
    patterns = " ".join(f"*{extension}" for extension in sorted(ALLOWED_EXTENSIONS[kind]))
    return ctx.t(f"admin.filter.{kind.value}", patterns=patterns)


class SpeciesListPage(AdminPage):
    section = SPECIES_LIST

    def refresh(self) -> None:
        ctx, t = self.ctx, self.ctx.t
        self.clear()
        self.add_header(
            t("admin.species.title"),
            t("admin.species.intro"),
            back=HOME,
            action=("admin.species.new", lambda: self.navigate.emit(SPECIES_EDIT, ""), "new"),
        )
        self.add_entries(ctx.species.summaries(ctx.state.language), self._entry, self.columns)
        self.finish()

    def _entry(self, summary: ContentSummary) -> QWidget:
        photo = BirdPhoto(
            self.ctx.media, summary.photo_path, summary.title, tokens.ENTRY_PHOTO_MAX_HEIGHT_PX
        )
        entry = ContentButton("entry")
        entry.setObjectName(f"edit:{summary.key}")
        entry.add_widget(photo)
        entry.add_label(summary.title, "entryName")
        entry.add_label(summary.subtitle, "entryScientific")
        if not summary.active:
            entry.add_label(self.ctx.t("admin.inactive"), "muted")
        entry.body.addStretch()  # the text stays under the photo in a taller row
        entry.clicked.connect(
            lambda _=False, key=summary.key: self.navigate.emit(SPECIES_EDIT, key)
        )
        return entry


class SpeciesEditPage(AdminPage):
    """Photo and song on one side; on the other, a tab per language and one for the data."""

    section = SPECIES_LIST

    def __init__(self, ctx: AdminContext) -> None:
        super().__init__(ctx)
        self.draft: SpeciesIn | None = None  # None: a new species
        self.photo: str | None = None
        self.audio: str | None = None
        self.status: str = DEFAULT_STATUS
        self.in_catalog = True
        self.tab: str = TABS[0]
        self._tabs: dict[str, tuple[TouchButton, QWidget]] = {}

    def open(self, argument: str = "") -> None:
        draft = self.ctx.species.editable(argument) if argument else None
        self.draft = draft
        self.photo = draft.photo_path if draft else None
        self.audio = draft.audio_path if draft else None
        self.status = draft.conservation_status if draft else DEFAULT_STATUS
        self.in_catalog = draft.in_catalog if draft else True
        self.tab = TABS[0]
        super().open(argument)

    def leave(self) -> None:
        self.ctx.audio.stop()

    def refresh(self) -> None:
        t, draft = self.ctx.t, self.draft
        self.clear()
        names: dict[str, str] = {}
        if draft is not None:
            names = {lang: text.common_name for lang, text in draft.texts.items()}
        self.add_header(
            names.get(self.ctx.state.language) or t("admin.species.new_title"),
            t("admin.inactive") if draft is not None and not draft.active else "",
            back=SPECIES_LIST,
            action=("admin.save", self.submit, "save"),
        )
        media, main = self.add_columns((0, 1))
        width = tokens.ADMIN_MEDIA_COLUMN_PX if self.wide else 0
        self._add_media(self.add_card(t("admin.species.media"), media, width))
        self._add_texts(self.add_card(to=main))
        self.finish()

    def _add_media(self, card: QVBoxLayout) -> None:
        ctx, t, draft = self.ctx, self.ctx.t, self.draft
        max_height = tokens.ENTRY_PHOTO_MAX_HEIGHT_PX
        card.addWidget(BirdPhoto(ctx.media, self.photo, t("species.no_photo"), max_height))
        self._media_button(card, "admin.species.photo.pick", self._pick_photo, "pickPhoto")
        if self.photo:
            self._media_button(
                card, "admin.species.photo.remove", self._remove_photo, "removePhoto"
            )
            self._credit_field(card, "photo_credit", draft.photo_credit if draft else None)

        card.addSpacing(card.spacing())
        card.addWidget(make_label(t("admin.species.song"), "heading"))
        song = ctx.media.resolve(self.audio)
        if song is None:
            self.add_text(t("admin.species.song.none"), "muted", card)
        else:
            self._media_button(card, "species.play", lambda: ctx.audio.play(song), "playSong")
        self._media_button(card, "admin.species.song.pick", self._pick_song, "pickSong")
        if song is not None:
            self._media_button(card, "admin.species.song.remove", self._remove_song, "removeSong")
            self._credit_field(card, "audio_credit", draft.audio_credit if draft else None)

    def _media_button(
        self, card: QVBoxLayout, key: str, on_click: Callable[[], None], name: str
    ) -> None:
        self.add_button(key, "secondary", on_click, name, card, full_width=True)

    def _add_texts(self, card: QVBoxLayout) -> None:
        t, draft = self.ctx.t, self.draft
        bar = QHBoxLayout()
        bar.setSpacing(tokens.SPACING_PX // 2)
        group = QButtonGroup(card.parentWidget())
        self._tabs.clear()
        bodies: dict[str, QVBoxLayout] = {}
        for tab in TABS:
            key = "admin.species.data" if tab == DATA_TAB else f"console.lang.{tab}"
            button = self.add_button(
                key, "secondary", partial(self.show_tab, tab), f"tab:{tab}", bar
            )
            button.setCheckable(True)
            group.addButton(button)
            section = QWidget()
            body = bodies[tab] = QVBoxLayout(section)
            body.setContentsMargins(0, card.spacing(), 0, 0)
            body.setSpacing(card.spacing())
            self._tabs[tab] = (button, section)
        bar.addStretch(1)
        card.addLayout(bar)

        for lang in SUPPORTED_LANGUAGES:
            texts = draft.texts[lang] if draft else None
            for field, label, multi_line in TEXT_FIELDS:
                value = getattr(texts, field) if texts else ""
                if multi_line:
                    self.form.area(bodies[lang], f"{lang}.{field}", t(label), value)
                else:
                    self.form.line(bodies[lang], f"{lang}.{field}", t(label), value)
        self._add_data(bodies[DATA_TAB])
        for _button, section in self._tabs.values():
            card.addWidget(section)
        self.show_tab(self.tab)

        card.addSpacing(card.spacing())
        actions = QHBoxLayout()
        actions.setSpacing(tokens.SPACING_PX)
        self.add_button("admin.save", "primary", self.submit, "saveBottom", actions)
        actions.addStretch(1)
        if draft is not None and draft.active:
            self.add_confirm_button(
                "admin.species.deactivate",
                "admin.confirm",
                self._deactivate,
                "deactivate",
                actions,
            )
        elif draft is not None:
            self.add_button(
                "admin.species.reactivate", "secondary", self._reactivate, "reactivate", actions
            )
        card.addLayout(actions)

    def _add_data(self, body: QVBoxLayout) -> None:
        ctx, t, draft = self.ctx, self.ctx.t, self.draft
        self.form.line(
            body,
            "scientific_name",
            t("admin.species.scientific_name"),
            draft.scientific_name if draft else "",
        )
        sizes = self.add_columns(to=body)
        for column, field, value in (
            (sizes[0], "size_min", draft.size_cm_min if draft else None),
            (sizes[1], "size_max", draft.size_cm_max if draft else None),
        ):
            self.form.line(
                column, field, t(f"admin.species.{field}"), "" if value is None else f"{value:g}"
            )
        self._add_status_box(body)
        catalog = QCheckBox(t("admin.species.in_catalog"))
        catalog.setObjectName("field:in_catalog")
        catalog.setChecked(self.in_catalog)
        catalog.toggled.connect(lambda checked: setattr(self, "in_catalog", checked))
        body.addWidget(catalog)
        self.form.line(
            body,
            "sort_order",
            t("admin.species.sort_order"),
            str(draft.sort_order if draft else ctx.species.next_sort_order()),
            hint=t("admin.species.sort_order_hint"),
        )
        self.form.line(
            body,
            "model_class_name",
            t("admin.species.model_class"),
            (draft.model_class_name or "") if draft else "",
            hint=t("admin.species.model_class_hint"),
        )

    def show_tab(self, tab: str) -> None:
        self.tab = tab
        for name, (button, section) in self._tabs.items():
            button.setChecked(name == tab)
            section.setVisible(name == tab)

    def reveal_field(self, name: str) -> None:
        field = self.form.fields[name]
        for tab, (_button, section) in self._tabs.items():
            if section.isAncestorOf(field):  # photo and song credits are outside the tabs
                self.show_tab(tab)

    def _credit_field(self, card: QVBoxLayout, name: str, value: str | None) -> None:
        """Author and licence of the photo or song, shown on the card."""
        self.form.line(
            card,
            name,
            self.ctx.t(f"admin.species.{name}"),
            value or "",
            hint=self.ctx.t("admin.species.credit_hint"),
            max_length=CREDIT_LENGTH,
        )

    def _credit(self, name: str) -> str | None:
        if name in self.form.fields:
            return self.form[name] or None
        # No field (e.g. the song file is missing on this computer): keep the saved credit.
        return getattr(self.draft, name, None)

    def _add_status_box(self, body: QVBoxLayout) -> None:
        t = self.ctx.t
        body.addWidget(make_label(t("admin.species.status"), "fieldLabel"))
        box = QComboBox()
        box.setObjectName("field:status")
        for code in get_args(ConservationStatus):
            box.addItem(f"{code} · {t(f'conservation.{code}')}", code)
        box.setCurrentIndex(max(0, box.findData(self.status)))
        box.currentIndexChanged.connect(lambda i: setattr(self, "status", box.itemData(i)))
        body.addWidget(box)

    # --- Media -----------------------------------------------------------------------

    def _import(self, kind: MediaKind, title_key: str) -> str | None:
        ctx = self.ctx
        path = ctx.pick_file(self, ctx.t(title_key), file_filter(ctx, kind))
        if path is None or not ctx.session.active:  # session may have timed out meanwhile
            return None
        try:
            return ctx.media.import_file(path, kind)
        except MediaError as error:
            log.warning("Media import failed: %s", error)
            self.show_error("admin.error.media")
            return None

    def _pick_photo(self) -> None:
        if (stored := self._import(MediaKind.PHOTO, "admin.species.photo.pick")) is not None:
            self.photo = stored
            self.rebuild()
            self.form.restore({"photo_credit": ""})  # the old author no longer applies

    def _remove_photo(self) -> None:
        self.photo = None
        self.rebuild()

    def _pick_song(self) -> None:
        if (stored := self._import(MediaKind.AUDIO, "admin.species.song.pick")) is not None:
            self.ctx.audio.stop()
            self.audio = stored
            self.rebuild()
            self.form.restore({"audio_credit": ""})

    def _remove_song(self) -> None:
        self.ctx.audio.stop()
        self.audio = None
        self.rebuild()

    # --- Save / deactivate -----------------------------------------------------------

    def submit(self) -> None:
        ctx, t, form, draft = self.ctx, self.ctx.t, self.form, self.draft
        missing: list[str] = []
        tabs: list[str] = []  # where the missing fields are
        for lang in SUPPORTED_LANGUAGES:
            for field, label, _ in TEXT_FIELDS:
                if not form[f"{lang}.{field}"]:
                    missing.append(f"{t(label)} ({t(f'console.lang.{lang}')})")
                    tabs.append(lang)
        if not form["scientific_name"]:
            missing.append(t("admin.species.scientific_name"))
            tabs.append(DATA_TAB)
        if missing:
            if self.tab not in tabs:
                self.show_tab(tabs[0])
            self.show_error("admin.error.required", fields=", ".join(missing))
            return
        try:
            size_min = _optional_number(form["size_min"])
            size_max = _optional_number(form["size_max"])
            sort_order = int(form["sort_order"] or 0)
        except ValueError:
            self.show_error("admin.error.number")
            return
        if size_min is not None and size_max is not None and size_min > size_max:
            self.show_error("admin.error.size_order")
            return

        key = draft.key if draft else new_key(form["es.common_name"], "ave", ctx.species.exists)
        try:
            data = SpeciesIn.model_validate(
                {
                    "key": key,
                    "scientific_name": form["scientific_name"],
                    "model_class_name": form["model_class_name"] or None,
                    "size_cm_min": size_min,
                    "size_cm_max": size_max,
                    "conservation_status": self.status,
                    "photo_path": self.photo,
                    "audio_path": self.audio,
                    "photo_credit": self._credit("photo_credit") if self.photo else None,
                    "audio_credit": self._credit("audio_credit") if self.audio else None,
                    "in_catalog": self.in_catalog,
                    "active": draft.active if draft else True,
                    "sort_order": sort_order,
                    "texts": {
                        lang: {field: form[f"{lang}.{field}"] for field, _, _ in TEXT_FIELDS}
                        for lang in SUPPORTED_LANGUAGES
                    },
                }
            )
            ctx.species.upsert(data)
        except ValidationError as error:
            log.warning("Invalid species form: %s", error)
            self.show_error("admin.error.invalid")
            return
        except DuplicateModelClassError as error:
            self.show_error("admin.error.class_taken", species=str(error))
            return
        ctx.audit("species.save", key)
        self.navigate.emit(SPECIES_LIST, "")

    def _deactivate(self) -> None:
        self._set_active(False, "species.deactivate")

    def _reactivate(self) -> None:
        self._set_active(True, "species.reactivate")

    def _set_active(self, active: bool, action: str) -> None:
        if self.draft is None:
            return
        self.ctx.species.set_active(self.draft.key, active)
        self.ctx.audit(action, self.draft.key)
        self.navigate.emit(SPECIES_LIST, "")


def _optional_number(text: str) -> float | None:
    if not text:
        return None
    value = float(text.replace(",", "."))  # "12,5" is how it is written in Chile
    if value <= 0:
        raise ValueError(text)
    return value
