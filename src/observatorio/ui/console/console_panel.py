"""Interactive touch console: header with language switch, views, bottom navigation.

The navigation bar sits at the bottom so the main controls are within reach of children
and wheelchair users (RNF-04). Every navigation stops the bird song (RF-07).
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from observatorio.config import SUPPORTED_LANGUAGES
from observatorio.ui.console.common import make_label
from observatorio.ui.console.views import (
    CatalogView,
    ConsoleContext,
    HomeView,
    SightingsView,
    SpeciesView,
)
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.touch_button import TouchButton

log = logging.getLogger(__name__)

HOME, CATALOG, SPECIES, SIGHTINGS = "home", "catalog", "species", "sightings"
NAV_TABS = (HOME, CATALOG, SIGHTINGS)


class ConsolePanel(QWidget):
    def __init__(self, ctx: ConsoleContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("console")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.current = HOME
        self._back_target = HOME

        self.home = HomeView(ctx)
        self.catalog = CatalogView(ctx)
        self.species = SpeciesView(ctx)
        self.sightings = SightingsView(ctx)
        self._views: dict[str, HomeView | CatalogView | SpeciesView | SightingsView] = {
            HOME: self.home,
            CATALOG: self.catalog,
            SPECIES: self.species,
            SIGHTINGS: self.sightings,
        }
        self._stack = QStackedWidget()
        for view in self._views.values():
            self._stack.addWidget(view)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_header())
        layout.addWidget(self._stack, 1)
        layout.addWidget(self._build_nav())

        self.home.species_requested.connect(self.open_species)
        self.home.navigate.connect(self.navigate)
        self.catalog.species_requested.connect(self.open_species)
        self.sightings.species_requested.connect(self.open_species)
        self.species.back_requested.connect(self.back)
        ctx.state.language_changed.connect(self._retranslate)
        ctx.species.content_changed.connect(self._refresh_current)

        self._retranslate()
        self._nav_buttons[HOME].setChecked(True)

    # --- Layout ----------------------------------------------------------------------

    def _build_header(self) -> QWidget:
        header = QWidget()
        layout = QHBoxLayout(header)
        layout.setContentsMargins(
            tokens.PADDING_PX, tokens.PADDING_PX // 2, tokens.PADDING_PX, tokens.PADDING_PX // 2
        )
        # The title may wrap so that, on narrow screens, it gives way to the language
        # buttons instead of squeezing their text.
        self._title = make_label(role="heading", wrap=True)
        layout.addWidget(self._title, 1)
        self._language_buttons: dict[str, TouchButton] = {}
        group = QButtonGroup(self)
        for language in SUPPORTED_LANGUAGES:
            button = TouchButton(variant="secondary")
            button.setObjectName(f"lang:{language}")
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda _=False, lang=language: self.ctx.state.set_language(lang))
            group.addButton(button)
            layout.addWidget(button)
            self._language_buttons[language] = button
        return header

    def _build_nav(self) -> QWidget:
        nav = QWidget()
        nav.setObjectName("navBar")
        nav.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QHBoxLayout(nav)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._nav_buttons: dict[str, TouchButton] = {}
        group = QButtonGroup(self)
        for name in NAV_TABS:
            button = TouchButton(variant="nav")
            button.setObjectName(f"nav:{name}")
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, target=name: self.navigate(target))
            group.addButton(button)
            layout.addWidget(button)
            self._nav_buttons[name] = button
        return nav

    # --- Navigation ------------------------------------------------------------------

    def navigate(self, name: str) -> None:
        self.ctx.audio.stop()
        if name != SPECIES:
            self._back_target = name
        self.current = name
        view = self._views[name]
        view.refresh()
        self._stack.setCurrentWidget(view)
        self._nav_buttons[self._back_target].setChecked(True)

    def open_species(self, key: str) -> None:
        self.species.key = key
        self.navigate(SPECIES)

    def back(self) -> None:
        self.navigate(self._back_target)

    def reset(self) -> None:
        """Inactivity timeout: ready for the next visitor."""
        log.info("Console reset after inactivity")
        self.ctx.audio.stop()
        self.ctx.state.reset()
        self.navigate(HOME)

    def on_sightings_changed(self) -> None:
        if self.current == SIGHTINGS:
            self.sightings.refresh()

    # --- Refresh ---------------------------------------------------------------------

    def _refresh_current(self, _entity: str = "") -> None:
        self._views[self.current].refresh()

    def _retranslate(self, _language: str = "") -> None:
        t = self.ctx.t
        self._title.setText(t("console.title"))
        for language, button in self._language_buttons.items():
            button.setText(t(f"console.lang.{language}"))
            button.setChecked(language == self.ctx.state.language)
        for name, button in self._nav_buttons.items():
            button.setText(t(f"nav.{name}"))
        self._refresh_current()
