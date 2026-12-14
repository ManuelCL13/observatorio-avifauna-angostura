"""Interactive touch console: header with language switch, views, bottom navigation.

The navigation bar sits at the bottom so the main controls are within reach of children
and wheelchair users (RNF-04). Every navigation stops the bird song (RF-07). A discreet
lock in the header opens the admin panel (RF-12), which replaces the visitor views until
the admin leaves or the inactivity timeout closes the session.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from observatorio.config import SUPPORTED_LANGUAGES
from observatorio.ui.admin.admin_area import AdminArea
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.console.common import lock_icon, make_label, speaker_icon
from observatorio.ui.console.quiz_view import QuizView
from observatorio.ui.console.tap_reader import TapReader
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
    admin_mode_changed = Signal(bool)

    def __init__(
        self,
        ctx: ConsoleContext,
        admin: AdminContext | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._admin_ctx = admin
        self.setObjectName("console")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.current = HOME
        self._back_target = HOME
        self._side_allowed = True  # until the screen layout says otherwise (split mode)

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
        visitor = QWidget()
        row = QHBoxLayout(visitor)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(main, 1)
        row.addWidget(self.side)
        # Visitor console, or the admin panel in its place.
        self._modes = QStackedWidget()
        self._modes.addWidget(visitor)
        self.admin: AdminArea | None = None
        if admin is not None:
            self.admin = AdminArea(admin)
            self.admin.exit_requested.connect(self.leave_admin)
            self._modes.addWidget(self.admin)
        layout.addWidget(self._modes, 1)

        self.side.species_requested.connect(self.open_species)
        self.home.species_requested.connect(self.open_species)
        self.home.navigate.connect(self.navigate)
        self.catalog.species_requested.connect(self.open_species)
        self.sightings.species_requested.connect(self.open_species)
        self.species.back_requested.connect(self.back)
        self.quiz.navigate.connect(self.navigate)
        ctx.state.language_changed.connect(self._retranslate)
        ctx.state.reading_mode_changed.connect(self._update_reading_button)
        if ctx.speech is not None:
            self._tap_reader = TapReader(ctx.state, ctx.speech, ctx.audio, self.reads_taps, self)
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
        self._admin_title = make_label("", "heading", wrap=False)
        self._admin_title.setMinimumWidth(1)  # the text never widens the window
        self._admin_title.hide()  # only while the admin panel is open
        layout.addWidget(self._admin_title)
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
        self._reading: QPushButton | None = None
        if self.ctx.speech is not None and self.ctx.speech.any_language:
            self._reading = self._build_reading_button()
            layout.addWidget(self._reading)
        self._lock: QPushButton | None = None
        if self._admin_ctx is not None:
            self._lock = self._build_lock()
            layout.addWidget(self._lock)
        return header

    def _build_reading_button(self) -> QPushButton:
        """Read aloud on/off, beside the languages: easy to find for whoever needs it. A
        square icon button (a text button would widen the console in the split window)."""
        button = QPushButton()
        button.setObjectName("readingMode")
        button.setProperty("variant", "secondary")
        button.setCheckable(True)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedSize(tokens.TOUCH_MIN_PX, tokens.TOUCH_MIN_PX)
        button.setIconSize(QSize(tokens.LOCK_ICON_PX, tokens.LOCK_ICON_PX))
        button.clicked.connect(self.toggle_reading_mode)
        return button

    def toggle_reading_mode(self) -> None:
        state = self.ctx.state
        on = not state.reading_mode
        state.set_reading_mode(on)
        self.ctx.stop_speaking()
        self.ctx.say(self.ctx.t("speech.on" if on else "speech.off"))

    def _update_reading_button(self, _on: bool = False) -> None:
        button = self._reading
        if button is None:
            return
        on = self.ctx.state.reading_mode
        button.setChecked(on)
        color = tokens.ON_PRIMARY if on else tokens.PRIMARY  # the variant's text colour
        icon = speaker_icon(tokens.LOCK_ICON_PX, color, self.devicePixelRatioF())
        button.setIcon(QIcon(icon))
        # No voice in this language: no switch. Nor in the admin panel, never read aloud.
        button.setVisible(self.ctx.can_speak and not self.in_admin)
        if not self.ctx.can_speak and on:
            self.ctx.state.set_reading_mode(False)

    def reads_taps(self, widget: QWidget) -> bool:
        """Read aloud what is touched: the visitor console only, never the admin panel."""
        return not self.in_admin and self.isAncestorOf(widget)

    def _build_lock(self) -> QPushButton:
        """Discreet admin access: a small muted padlock, still a 48 px touch target."""
        lock = QPushButton()
        lock.setObjectName("adminLock")
        lock.setProperty("variant", "lock")
        lock.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lock.setCursor(Qt.CursorShape.PointingHandCursor)
        lock.setFixedSize(tokens.LOCK_BUTTON_PX, tokens.LOCK_BUTTON_PX)
        lock.setIcon(
            QIcon(lock_icon(tokens.LOCK_ICON_PX, tokens.TEXT_MUTED, self.devicePixelRatioF()))
        )
        lock.setIconSize(QSize(tokens.LOCK_ICON_PX, tokens.LOCK_ICON_PX))
        lock.clicked.connect(self.enter_admin)
        return lock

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
        self.ctx.stop_speaking()
        if name != SPECIES:
            self._back_target = name
        if name == QUIZ and self.quiz.game is not None and self.quiz.game.finished:
            self.quiz.reset()  # a finished game shows the intro again; one in progress is kept
        self.current = name
        view = self._views[name]
        self._stack.setCurrentWidget(view)  # first, so the view knows its real width
        view.refresh()
        self._nav_buttons[self._back_target].setChecked(True)
        if self.ctx.state.reading_mode:
            view.announce()

    def open_species(self, key: str) -> None:
        self.species.key = key
        self.navigate(SPECIES)
        if self.ctx.state.reading_mode:  # also when a bird is tapped on the video
            card = self.ctx.species.get_card(key, self.ctx.state.language)
            if card is not None:
                self.ctx.say(card.common_name)

    def back(self) -> None:
        self.navigate(self._back_target)

    # --- Admin panel -------------------------------------------------------------------

    @property
    def in_admin(self) -> bool:
        return self.admin is not None and self._modes.currentWidget() is self.admin

    def enter_admin(self) -> None:
        if self.admin is None:
            return
        self.ctx.audio.stop()
        self.ctx.stop_speaking()
        if not self.in_admin:
            self._modes.setCurrentWidget(self.admin)
            self._update_header()
            self.admin_mode_changed.emit(True)
        self.admin.open()

    def _update_header(self) -> None:
        """The visitor's buttons (read aloud, padlock) make room for the panel's title."""
        self._admin_title.setVisible(self.in_admin)
        if self._lock is not None:
            self._lock.setVisible(not self.in_admin)
        self._update_reading_button()

    def leave_admin(self) -> None:
        if self.admin is None or not self.in_admin:
            return
        self.admin.close_panel()
        self._modes.setCurrentIndex(0)
        self._update_header()
        self.admin_mode_changed.emit(False)
        self.navigate(HOME)

    def reset(self) -> None:
        """Inactivity timeout: ready for the next visitor (and admin session closed)."""
        log.info("Console reset after inactivity")
        if self._admin_ctx is not None:
            self._admin_ctx.session.logout()
            self.leave_admin()
        self.ctx.audio.stop()
        self.ctx.stop_speaking()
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

    def set_side_panel_allowed(self, allowed: bool) -> None:
        """The screen layout decides: only a console on its own screen (dual mode) may show
        the side panel. In the split window the console is wide only while the admin panel
        hides the video, and a side panel shown then would keep it at ~half the screen."""
        self._side_allowed = allowed
        self._update_layout(self.width())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        self._update_layout(event.size().width())

    def _update_layout(self, width: int) -> None:
        """On wide consoles the side panel shows "On screen now" + today's sightings, so
        the "Today" tab and the matching parts of Home become redundant and are hidden."""
        wide = self._side_allowed and width >= tokens.SIDEBAR_BREAKPOINT_PX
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
        if self._reading is not None:
            self._reading.setAccessibleName(t("speech.toggle"))
            self._reading.setToolTip(t("speech.toggle"))
            self._update_reading_button()
        self._admin_title.setText(t("admin.panel.title"))
        if self._lock is not None:
            self._lock.setAccessibleName(t("admin.lock"))
            self._lock.setToolTip(t("admin.lock"))
        self._refresh_current()
