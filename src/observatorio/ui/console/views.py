"""Console views: Home, Bird guide, Species card and Today's sightings.

Each view rebuilds its content in ``refresh()`` (called when shown, on language change
and on content changes). Rebuilding a handful of widgets takes a few milliseconds,
well within the 300 ms touch-response budget (RNF-02).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from observatorio.core.now_on_screen import NowOnScreen
from observatorio.core.state import AppState
from observatorio.data.repositories import QuizRepository, SpeciesRepository
from observatorio.data.schemas import SpeciesCard
from observatorio.services.audio import AudioService
from observatorio.services.media_store import MediaStore
from observatorio.services.speech import SpeechService
from observatorio.ui.console.common import (
    BirdPhoto,
    catalog_numbers,
    clear_layout,
    format_size,
    make_label,
    make_scroll,
    quibar_label,
    species_button,
)
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.content_button import ContentButton
from observatorio.ui.widgets.touch_button import TouchButton, Variant
from observatorio.vision.sightings import Sighting


@dataclass(frozen=True)
class ConsoleContext:
    state: AppState
    species: SpeciesRepository
    media: MediaStore
    audio: AudioService
    now_on_screen: NowOnScreen
    sightings_today: Callable[[], list[Sighting]]
    quiz: QuizRepository
    questions_per_game: int
    speech: SpeechService | None = None  # read aloud; None = no voice on this computer

    def t(self, key: str, /, **params: object) -> str:
        return self.state.i18n.t(key, **params)

    @property
    def can_speak(self) -> bool:
        return self.speech is not None and self.speech.available(self.state.language)

    def say(self, text: str) -> None:
        if self.speech is not None:
            self.speech.say(text, self.state.language)

    def stop_speaking(self) -> None:
        if self.speech is not None:
            self.speech.stop()


def _page() -> tuple[QWidget, QVBoxLayout]:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(tokens.PADDING_PX, tokens.PADDING_PX, tokens.PADDING_PX, 0)
    layout.setSpacing(tokens.SPACING_PX)
    return page, layout


class ScrollView(QWidget):
    """A view whose content scrolls; subclasses fill ``self.body`` in ``refresh()``."""

    def __init__(self, ctx: ConsoleContext) -> None:
        super().__init__()
        self.ctx = ctx
        content, self.body = _page()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll_area = make_scroll(content)
        outer.addWidget(self.scroll_area)

    def refresh(self) -> None:
        raise NotImplementedError

    def scroll_to_top(self) -> None:
        self.scroll_area.verticalScrollBar().setValue(0)

    def announce(self) -> None:
        """Read-aloud mode, right after the view is shown: views that speak by themselves
        (the quiz) override this."""


class HomeView(ScrollView):
    species_requested = Signal(str)
    navigate = Signal(str)

    def __init__(self, ctx: ConsoleContext) -> None:
        super().__init__(ctx)
        ctx.now_on_screen.changed.connect(self._refresh_if_visible)

    def _refresh_if_visible(self) -> None:
        if self.isVisible():
            self.refresh()

    sidebar_visible = False  # set by ConsolePanel: the side panel already shows the birds

    def refresh(self) -> None:
        ctx, body = self.ctx, self.body
        clear_layout(body)
        body.addWidget(make_label(ctx.t("console.title"), "muted"))
        body.addWidget(make_label(ctx.t("home.title"), "title"))
        body.addWidget(make_label(ctx.t("home.subtitle"), "muted"))
        # Quíbar welcomes visitors: large when the side panel leaves Home roomy.
        height = tokens.QUIBAR_HEIGHT_PX if self.sidebar_visible else tokens.QUIBAR_SMALL_HEIGHT_PX
        body.addWidget(quibar_label(height, self.devicePixelRatioF()))
        body.addSpacing(tokens.SPACING_PX // 2)

        if not self.sidebar_visible:
            add_now_on_screen(ctx, body, self.species_requested.emit)
            body.addSpacing(tokens.SPACING_PX)

        actions: list[tuple[str, str, Variant]] = [
            ("home.go.catalog", "catalog", "primary"),
            ("home.go.quiz", "quiz", "secondary"),
        ]
        if not self.sidebar_visible:
            actions.append(("home.go.sightings", "sightings", "secondary"))
        for text_key, target, variant in actions:
            button = TouchButton(ctx.t(text_key), variant)
            button.setObjectName(f"go:{target}")
            button.clicked.connect(lambda _=False, view=target: self.navigate.emit(view))
            body.addWidget(button)
        body.addStretch()


def add_now_on_screen(
    ctx: ConsoleContext, body: QVBoxLayout, open_species: Callable[[str], None]
) -> None:
    """ "On screen now": tappable cards of the species the camera sees right now."""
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
        button.clicked.connect(lambda _=False, key=card.key: open_species(key))
        body.addWidget(button)


def add_todays_sightings(
    ctx: ConsoleContext, body: QVBoxLayout, open_species: Callable[[str], None]
) -> None:
    """Today's sightings, newest first, each opening its species card. Birds the model
    could not identify (generic "Wetland bird" card) add up in one closing line instead:
    their card says little, and a list full of them would hide the species."""
    sightings = ctx.sightings_today()
    if not sightings:
        body.addWidget(make_label(ctx.t("sightings.empty"), "body"))
    listed, unidentified = 0, 0
    for sighting in sightings:
        card = ctx.species.card_for_class(sighting.class_name, ctx.state.language)
        if card is None:
            continue
        if not card.in_catalog:
            unidentified += sighting.max_count
            continue
        listed += 1
        subtitle = ctx.t(
            "sightings.item", time=sighting.first_seen.strftime("%H:%M"), count=sighting.max_count
        )
        button = species_button(card, ctx.media, subtitle)
        button.clicked.connect(lambda _=False, key=card.key: open_species(key))
        body.addWidget(button)
    if unidentified:
        kind = "more" if listed else "only"
        number = "one" if unidentified == 1 else "other"
        line = make_label(
            ctx.t(f"sightings.unidentified.{kind}.{number}", count=unidentified), "muted"
        )
        line.setObjectName("unidentifiedSightings")
        body.addWidget(line)


class SidePanel(ScrollView):
    """Always-visible column on wide touch screens: what the camera sees now and today's
    sightings, so visitors stay connected to the live wetland while using the guide or
    the quiz."""

    species_requested = Signal(str)

    def __init__(self, ctx: ConsoleContext) -> None:
        super().__init__(ctx)
        self.setObjectName("sidePanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(tokens.SIDEBAR_WIDTH_PX)
        ctx.now_on_screen.changed.connect(self.refresh_if_visible)
        ctx.state.language_changed.connect(self.refresh_if_visible)
        ctx.species.content_changed.connect(self.refresh_if_visible)

    def refresh_if_visible(self, *_args: object) -> None:
        if self.isVisible():
            self.refresh()

    def refresh(self) -> None:
        ctx, body = self.ctx, self.body
        clear_layout(body)
        add_now_on_screen(ctx, body, self.species_requested.emit)
        body.addSpacing(tokens.SPACING_PX)
        body.addWidget(make_label(ctx.t("sightings.title"), "heading"))
        add_todays_sightings(ctx, body, self.species_requested.emit)
        body.addStretch()


class CatalogView(ScrollView):
    """Bird guide in the style of a field encyclopedia ("Pokédex" look suggested by the
    teacher): numbered entry cards in a grid. Every species is always fully visible."""

    species_requested = Signal(str)
    _columns = 0

    @staticmethod
    def _columns_for(width: int) -> int:
        return (
            tokens.GUIDE_COLUMNS_WIDE if width >= tokens.GUIDE_WIDE_MIN_PX else tokens.GUIDE_COLUMNS
        )

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        if self.isVisible() and self._columns_for(event.size().width()) != self._columns:
            self.refresh()  # e.g. the side panel appeared: re-flow the grid

    def refresh(self) -> None:
        ctx, body = self.ctx, self.body
        clear_layout(body)
        cards = ctx.species.list_cards(ctx.state.language)
        body.addWidget(make_label(ctx.t("guide.title"), "title"))
        body.addWidget(make_label(ctx.t("guide.count", n=len(cards)), "muted"))

        columns = self._columns = self._columns_for(self.width())
        grid = QGridLayout()
        grid.setSpacing(tokens.SPACING_PX)
        for number, card in enumerate(cards, start=1):
            entry = ContentButton("entry")
            entry.setObjectName(f"species:{card.key}")
            entry.add_label(ctx.t("guide.number", n=number), "entryNumber")
            entry.add_widget(
                BirdPhoto(
                    ctx.media, card.photo_path, card.common_name, tokens.ENTRY_PHOTO_MAX_HEIGHT_PX
                )
            )
            entry.add_label(card.common_name, "entryName")
            entry.add_label(card.scientific_name, "entryScientific")
            entry.clicked.connect(lambda _=False, key=card.key: self.species_requested.emit(key))
            row, column = divmod(number - 1, columns)
            grid.addWidget(entry, row, column)
        for column in range(columns):
            grid.setColumnStretch(column, 1)  # equal columns even with an odd last row
        body.addLayout(grid)
        body.addStretch()


class SpeciesView(ScrollView):
    back_requested = Signal()

    def __init__(self, ctx: ConsoleContext) -> None:
        super().__init__(ctx)
        self.key: str | None = None
        self._play: TouchButton | None = None
        self._listen: TouchButton | None = None
        ctx.audio.playing_changed.connect(self._update_play_button)
        if ctx.speech is not None:
            ctx.speech.speaking_changed.connect(self._update_listen_button)

    def show_species(self, key: str) -> None:
        self.key = key
        self.refresh()

    def refresh(self) -> None:
        ctx, body = self.ctx, self.body
        clear_layout(body)
        self._play = self._listen = None
        card = ctx.species.get_card(self.key, ctx.state.language) if self.key else None

        back = TouchButton(ctx.t("species.back"), "secondary")
        back.setObjectName("back")
        back.clicked.connect(self.back_requested)
        body.addWidget(back)
        if card is None:  # deleted by an admin while being viewed
            body.addStretch()
            return

        photo = BirdPhoto(ctx.media, card.photo_path, card.common_name, tokens.PHOTO_MAX_HEIGHT_PX)
        photo.setObjectName("speciesPhoto")
        body.addWidget(photo)
        if card.photo_credit and card.photo_path:
            body.addWidget(
                make_label(ctx.t("species.photo_credit", credit=card.photo_credit), "muted")
            )
        number = catalog_numbers(ctx.species.list_cards(ctx.state.language)).get(card.key)
        if number is not None:  # the generic "wetland bird" card has no guide number
            body.addWidget(make_label(ctx.t("guide.number", n=number), "entryNumber"))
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
        if card.audio_credit and audio_path is not None:
            body.addWidget(
                make_label(ctx.t("species.audio_credit", credit=card.audio_credit), "muted")
            )
        if ctx.can_speak:
            self._listen = TouchButton("", "secondary")
            self._listen.setObjectName("listenCard")
            self._listen.clicked.connect(lambda: self._toggle_reading(card))
            body.addWidget(self._listen)
            self._update_listen_button()

        for heading, text in (
            ("species.about", card.description),
            ("species.habitat", card.habitat),
            ("species.diet", card.diet),
        ):
            body.addWidget(make_label(ctx.t(heading), "heading"))
            body.addWidget(make_label(text, "body"))
        body.addStretch()

    def _toggle_song(self, path: Path) -> None:
        audio = self.ctx.audio
        if audio.is_playing:
            audio.stop()
        else:
            audio.play(path)

    def card_speech(self, card: SpeciesCard) -> str:
        """The card read aloud: name, status, size and the three texts with their titles."""
        t = self.ctx.t
        parts = [
            f"{card.common_name}.",
            t("speech.status", status=t(f"conservation.{card.conservation_status}")),
        ]
        if (size := format_size(card)) is not None:
            parts.append(t("speech.size", min=size[0], max=size[1]))
        for heading, text in (
            ("species.about", card.description),
            ("species.habitat", card.habitat),
            ("species.diet", card.diet),
        ):
            if text:
                parts.append(f"{t(heading)}.\n{text}")
        return "\n".join(parts)

    def _toggle_reading(self, card: SpeciesCard) -> None:
        speech = self.ctx.speech
        if speech is not None and speech.speaking:
            speech.stop()
        else:
            self.ctx.say(self.card_speech(card))

    def _update_listen_button(self, _speaking: bool = False) -> None:
        if self._listen is None or self.ctx.speech is None:
            return
        key = "speech.stop" if self.ctx.speech.speaking else "species.listen"
        self._listen.setText(self.ctx.t(key))

    def _update_play_button(self, _playing: bool = False) -> None:
        if self._play is None:
            return
        if not self._play.isEnabled():
            self._play.setText(self.ctx.t("species.no_audio"))
        elif self.ctx.audio.is_playing:
            self._play.setText(self.ctx.t("species.stop"))
        else:
            self._play.setText(self.ctx.t("species.play"))


class SightingsView(ScrollView):
    species_requested = Signal(str)

    def refresh(self) -> None:
        ctx, body = self.ctx, self.body
        clear_layout(body)
        body.addWidget(make_label(ctx.t("sightings.title"), "title"))
        add_todays_sightings(ctx, body, self.species_requested.emit)
        body.addStretch()
