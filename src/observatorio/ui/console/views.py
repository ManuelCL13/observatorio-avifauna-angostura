"""Console views: Home, Catalog, Species card and Today's sightings.

Each view rebuilds its content in ``refresh()`` (called when shown, on language change
and on content changes). Rebuilding a handful of widgets takes a few milliseconds,
well within the 300 ms touch-response budget (RNF-02).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from observatorio.core.now_on_screen import NowOnScreen
from observatorio.core.state import AppState
from observatorio.data.repositories import SpeciesRepository
from observatorio.services.audio import AudioService
from observatorio.services.media_store import MediaStore
from observatorio.ui.console.common import (
    clear_layout,
    format_size,
    make_label,
    make_scroll,
    species_button,
)
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.touch_button import TouchButton
from observatorio.vision.sightings import Sighting


@dataclass(frozen=True)
class ConsoleContext:
    state: AppState
    species: SpeciesRepository
    media: MediaStore
    audio: AudioService
    now_on_screen: NowOnScreen
    sightings_today: Callable[[], list[Sighting]]

    def t(self, key: str, /, **params: object) -> str:
        return self.state.i18n.t(key, **params)


def _page() -> tuple[QWidget, QVBoxLayout]:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(tokens.PADDING_PX, tokens.PADDING_PX, tokens.PADDING_PX, 0)
    layout.setSpacing(tokens.SPACING_PX)
    return page, layout


class _ScrollView(QWidget):
    """A view whose content scrolls; subclasses fill ``self.body`` in ``refresh()``."""

    def __init__(self, ctx: ConsoleContext) -> None:
        super().__init__()
        self.ctx = ctx
        content, self.body = _page()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(make_scroll(content))

    def refresh(self) -> None:
        raise NotImplementedError


class HomeView(_ScrollView):
    species_requested = Signal(str)
    navigate = Signal(str)

    def __init__(self, ctx: ConsoleContext) -> None:
        super().__init__(ctx)
        ctx.now_on_screen.changed.connect(self._refresh_if_visible)

    def _refresh_if_visible(self) -> None:
        if self.isVisible():
            self.refresh()

    def refresh(self) -> None:
        ctx, body = self.ctx, self.body
        clear_layout(body)
        body.addWidget(make_label(ctx.t("console.title"), "muted"))
        body.addWidget(make_label(ctx.t("home.title"), "title"))
        body.addWidget(make_label(ctx.t("home.subtitle"), "muted"))
        body.addSpacing(tokens.SPACING_PX // 2)

        body.addWidget(make_label(ctx.t("home.now.title"), "heading"))
        cards = [
            card
            for name in ctx.now_on_screen.classes()
            if (card := ctx.species.card_for_class(name, ctx.state.language)) is not None
        ]
        if not cards:
            body.addWidget(make_label(ctx.t("home.now.empty"), "body"))
        for card in cards:
            button = species_button(card, ctx.media)
            button.clicked.connect(lambda _=False, key=card.key: self.species_requested.emit(key))
            body.addWidget(button)

        body.addSpacing(tokens.SPACING_PX)
        catalog = TouchButton(ctx.t("home.go.catalog"), "primary")
        catalog.clicked.connect(lambda: self.navigate.emit("catalog"))
        sightings = TouchButton(ctx.t("home.go.sightings"), "secondary")
        sightings.clicked.connect(lambda: self.navigate.emit("sightings"))
        body.addWidget(catalog)
        body.addWidget(sightings)
        body.addStretch()


class CatalogView(_ScrollView):
    species_requested = Signal(str)

    def refresh(self) -> None:
        ctx, body = self.ctx, self.body
        clear_layout(body)
        body.addWidget(make_label(ctx.t("catalog.title"), "title"))
        for card in ctx.species.list_cards(ctx.state.language):
            button = species_button(card, ctx.media)
            button.clicked.connect(lambda _=False, key=card.key: self.species_requested.emit(key))
            body.addWidget(button)
        body.addStretch()


class SpeciesView(_ScrollView):
    back_requested = Signal()

    def __init__(self, ctx: ConsoleContext) -> None:
        super().__init__(ctx)
        self.key: str | None = None
        self._play: TouchButton | None = None
        ctx.audio.playing_changed.connect(self._update_play_button)

    def show_species(self, key: str) -> None:
        self.key = key
        self.refresh()

    def refresh(self) -> None:
        ctx, body = self.ctx, self.body
        clear_layout(body)
        self._play = None
        card = ctx.species.get_card(self.key, ctx.state.language) if self.key else None

        back = TouchButton(ctx.t("species.back"), "secondary")
        back.setObjectName("back")
        back.clicked.connect(self.back_requested)
        body.addWidget(back)
        if card is None:  # deleted by an admin while being viewed
            body.addStretch()
            return

        body.addWidget(self._photo(card.photo_path))
        body.addWidget(make_label(card.common_name, "title"))
        body.addWidget(make_label(card.scientific_name, "scientific"))

        badges = QHBoxLayout()
        status = make_label(ctx.t(f"conservation.{card.conservation_status}"), "badge", False)
        status.setProperty("status", card.conservation_status)
        badges.addWidget(status)
        badges.addStretch()
        body.addLayout(badges)
        if (size := format_size(card)) is not None:
            body.addWidget(make_label(ctx.t("species.size", min=size[0], max=size[1]), "muted"))

        audio_path = ctx.media.resolve(card.audio_path)
        self._play = TouchButton("", "primary")
        self._play.setObjectName("playSong")
        self._play.setEnabled(audio_path is not None)
        if audio_path is not None:
            self._play.clicked.connect(lambda: self._toggle_song(audio_path))
        body.addWidget(self._play)
        self._update_play_button()

        for heading, text in (
            ("species.about", card.description),
            ("species.habitat", card.habitat),
            ("species.diet", card.diet),
        ):
            body.addWidget(make_label(ctx.t(heading), "heading"))
            body.addWidget(make_label(text, "body"))
        body.addStretch()

    def _photo(self, relative: str | None) -> QLabel:
        path = self.ctx.media.resolve(relative)
        label = QLabel()
        label.setFixedHeight(tokens.PHOTO_HEIGHT_PX)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if path is None:
            label.setText(self.ctx.t("species.no_photo"))
            label.setProperty("role", "placeholder")
            return label
        pixmap = QPixmap(str(path))
        label.setPixmap(
            pixmap.scaledToHeight(
                tokens.PHOTO_HEIGHT_PX, Qt.TransformationMode.SmoothTransformation
            )
        )
        return label

    def _toggle_song(self, path: Path) -> None:
        audio = self.ctx.audio
        if audio.is_playing:
            audio.stop()
        else:
            audio.play(path)

    def _update_play_button(self, _playing: bool = False) -> None:
        if self._play is None:
            return
        if not self._play.isEnabled():
            self._play.setText(self.ctx.t("species.no_audio"))
        elif self.ctx.audio.is_playing:
            self._play.setText(self.ctx.t("species.stop"))
        else:
            self._play.setText(self.ctx.t("species.play"))


class SightingsView(_ScrollView):
    species_requested = Signal(str)

    def refresh(self) -> None:
        ctx, body = self.ctx, self.body
        clear_layout(body)
        body.addWidget(make_label(ctx.t("sightings.title"), "title"))
        sightings = ctx.sightings_today()
        if not sightings:
            body.addWidget(make_label(ctx.t("sightings.empty"), "body"))
        for sighting in sightings:
            card = ctx.species.card_for_class(sighting.class_name, ctx.state.language)
            if card is None:
                continue
            subtitle = ctx.t(
                "sightings.item",
                time=sighting.first_seen.strftime("%H:%M"),
                count=sighting.max_count,
            )
            button = species_button(card, ctx.media, subtitle)
            button.clicked.connect(lambda _=False, key=card.key: self.species_requested.emit(key))
            body.addWidget(button)
        body.addStretch()
