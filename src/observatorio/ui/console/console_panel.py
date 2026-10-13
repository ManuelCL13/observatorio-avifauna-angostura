"""Interactive touch console: header with language switch, views, bottom navigation.

The navigation bar sits at the bottom so the main controls are within reach of children
and wheelchair users (RNF-04). Every navigation stops the bird song (RF-07).
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from observatorio.config import SUPPORTED_LANGUAGES
from observatorio.ui.console.quiz_view import QuizView
from observatorio.ui.console.views import (
    CatalogView,
    ConsoleContext,
    HomeView,
    ScrollView,
    SidePanel,
    SightingsView,
    SpeciesView,
)
from observatorio.ui.theme import tokens
from observatorio.ui.widgets.touch_button import TouchButton

log = logging.getLogger(__name__)

HOME, CATALOG, SPECIES, SIGHTINGS, QUIZ = "home", "catalog", "species", "sightings", "quiz"
NAV_TABS = (HOME, CATALOG, SIGHTINGS, QUIZ)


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
        self.quiz = QuizView(ctx)
        self._views: dict[str, ScrollView] = {
            HOME: self.home,
            CATALOG: self.catalog,
            SPECIES: self.species,
            SIGHTINGS: self.sightings,
            QUIZ: self.quiz,
        }
        self._stack = QStackedWidget()
        for view in self._views.values():
            self._stack.addWidget(view)
        self.side = SidePanel(ctx)
        self.side.hide()  # shown by _update_layout() on wide screens

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_header())
        stripe = QFrame()
        stripe.setObjectName("brandStripe")  # Colbún "franja decorativa"
        stripe.setFixedHeight(tokens.BRAND_STRIPE_PX)
        layout.addWidget(stripe)
        # Main column (views + bottom navigation) beside the optional side panel.
        main = QWidget()
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(self._stack, 1)
        main_layout.addWidget(self._build_nav())
        row = QHBoxLayout()
        row.setSpacing(0)
        row.addWidget(main, 1)
        row.addWidget(self.side)
        layout.addLayout(row, 1)

        self.side.species_requested.connect(self.open_species)
        self.home.species_requested.connect(self.open_species)
        self.home.navigate.connect(self.navigate)
        self.catalog.species_requested.connect(self.open_species)
        self.sightings.species_requested.connect(self.open_species)
        self.species.back_requested.connect(self.back)
        self.quiz.navigate.connect(self.navigate)
        ctx.state.language_changed.connect(self._retranslate)
        ctx.species.content_changed.connect(self._refresh_current)
        ctx.quiz.content_changed.connect(self._refresh_current)

        self._retranslate()
        self._nav_buttons[HOME].setChecked(True)

    # --- Layout ----------------------------------------------------------------------

    def _build_header(self) -> QWidget:
        header = QWidget()
        layout = QHBoxLayout(header)
        # Brand clear space around the logo: the height of its "o". Horizontally it is the
        # margin/spacing; vertically the taller language buttons leave even more room.
        clear_space = round(tokens.LOGO_HEIGHT_PX * tokens.LOGO_CLEAR_SPACE_RATIO)
        layout.setContentsMargins(
            clear_space, clear_space // 2, tokens.PADDING_PX, clear_space // 2
        )
        layout.setSpacing(clear_space)
        self._logo = self._build_logo()
        layout.addWidget(self._logo)
        layout.addStretch(1)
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

    def _build_logo(self) -> QLabel:
        """Colbún logo (small articulation, no slogan); falls back to the console title
        text if the asset is missing."""
        logo = QLabel()
        logo.setObjectName("brandLogo")
        pixmap = QPixmap(str(tokens.BRAND_LOGO))
        if pixmap.isNull():
            log.warning("Brand logo not found: %s", tokens.BRAND_LOGO)
            logo.setProperty("role", "heading")
            return logo
        ratio = self.devicePixelRatioF()
        scaled = pixmap.scaledToHeight(
            round(tokens.LOGO_HEIGHT_PX * ratio), Qt.TransformationMode.SmoothTransformation
        )
        scaled.setDevicePixelRatio(ratio)  # crisp on high-DPI screens
        logo.setPixmap(scaled)
        return logo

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
        if name == QUIZ and self.quiz.game is not None and self.quiz.game.finished:
            self.quiz.reset()  # a finished game shows the intro again; one in progress is kept
        self.current = name
        view = self._views[name]
        self._stack.setCurrentWidget(view)  # first, so the view knows its real width
        view.refresh()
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
        self.quiz.reset()
        self.ctx.state.reset()
        self.navigate(HOME)

    def on_sightings_changed(self) -> None:
        if self.current == SIGHTINGS:
            self.sightings.refresh()
        self.side.refresh_if_visible()

    # --- Wide screens: side panel ------------------------------------------------------

    @property
    def side_panel_visible(self) -> bool:
        return not self.side.isHidden()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        self._update_layout(event.size().width())

    def _update_layout(self, width: int) -> None:
        """On wide consoles the side panel shows "On screen now" + today's sightings, so
        the "Today" tab and the matching parts of Home become redundant and are hidden."""
        wide = width >= tokens.SIDEBAR_BREAKPOINT_PX
        if wide == self.side_panel_visible:
            return
        self.side.setVisible(wide)
        self._nav_buttons[SIGHTINGS].setVisible(not wide)
        self.home.sidebar_visible = wide
        if wide:
            self.side.refresh()
            if self._back_target == SIGHTINGS:
                self.navigate(HOME)
                return
        self._refresh_current()

    # --- Refresh ---------------------------------------------------------------------

    def _refresh_current(self, _entity: str = "") -> None:
        self._views[self.current].refresh()

    def _retranslate(self, _language: str = "") -> None:
        t = self.ctx.t
        if self._logo.pixmap().isNull():
            self._logo.setText(t("console.title"))
        for language, button in self._language_buttons.items():
            button.setText(t(f"console.lang.{language}"))
            button.setChecked(language == self.ctx.state.language)
        for name, button in self._nav_buttons.items():
            button.setText(t(f"nav.{name}"))
        self._refresh_current()
