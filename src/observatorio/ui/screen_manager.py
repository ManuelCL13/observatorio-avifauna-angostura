"""Display topology (spec §2): dual-display or single-monitor split, chosen at runtime.

- Two or more screens -> DUAL: the touch console on the configured touch screen (or the
  primary one), the clean video full-screen on the largest of the others (wall/projector).
- One screen -> SPLIT: one window with video (70 %) and console (30 %).

Plugging or unplugging a monitor re-plans and moves the same two panels (video, console)
between windows: nothing is recreated, so video, inference and a quiz in progress keep
running. ``plan_screens`` is pure logic, testable without real monitors.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QGuiApplication,
    QKeySequence,
    QResizeEvent,
    QScreen,
    QShortcut,
)
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QWidget

from observatorio.ui.theme import tokens

log = logging.getLogger(__name__)

VIDEO_STRETCH, CONSOLE_STRETCH = 7, 3  # 70 % / 30 % split (single-monitor mode)
REPLAN_DELAY_MS = 500  # Windows reports a monitor change as several quick events
SIMULATE_SINGLE_SCREEN_KEY = "F10"  # debug only, like F9 for the camera outage
FULL_SCREEN_KEY = "F11"  # always: hides the taskbar, like in a web browser


class DisplayMode(StrEnum):
    SPLIT = "split"
    DUAL = "dual"


@dataclass(frozen=True, slots=True)
class ScreenInfo:
    name: str
    width: int
    height: int
    primary: bool


@dataclass(frozen=True, slots=True)
class ScreenPlan:
    mode: DisplayMode
    console: int  # index into the screens list
    wall: int | None = None


def plan_screens(
    screens: Sequence[ScreenInfo], touch_screen_name: str = "", swapped: bool = False
) -> ScreenPlan:
    """Pick the display mode and which screen gets which panel. ``swapped`` (chosen in the
    admin panel) exchanges the console and video screens of the dual layout."""
    if not screens:
        return ScreenPlan(DisplayMode.SPLIT, 0)
    by_name = [
        i for i, s in enumerate(screens) if touch_screen_name and s.name == touch_screen_name
    ]
    primary = next((i for i, s in enumerate(screens) if s.primary), 0)
    console = by_name[0] if by_name else primary
    if len(screens) < 2:
        return ScreenPlan(DisplayMode.SPLIT, console)
    others = [i for i in range(len(screens)) if i != console]
    wall = max(others, key=lambda i: screens[i].width * screens[i].height)
    if swapped:
        console, wall = wall, console
    return ScreenPlan(DisplayMode.DUAL, console, wall)


def describe(screen: QScreen) -> ScreenInfo:
    size = screen.geometry().size()
    return ScreenInfo(
        screen.name(), size.width(), size.height(), screen is QGuiApplication.primaryScreen()
    )


class _CentredColumn(QWidget):
    """Shows ``content`` as a centred column at most ``max_width`` wide, on the console
    background, for wide touch screens. Side margins are computed from the actual width
    (stretch spacers would instead squeeze the content to its minimum)."""

    def __init__(self, content: QWidget, max_width: int) -> None:
        super().__init__()
        self.setObjectName("consoleBackdrop")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._max_width = max_width
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.addWidget(content)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt override)
        side = max(0, (event.size().width() - self._max_width) // 2)
        self._layout.setContentsMargins(side, 0, side, 0)
        super().resizeEvent(event)


class _AppWindow(QMainWindow):
    """Closing any of the windows closes the whole application. In kiosk mode (``locked``)
    they cannot be closed at all: the admin panel exits with ``QApplication.exit``, which
    does not ask the windows."""

    def __init__(self, kiosk: bool) -> None:
        super().__init__()
        self.locked = kiosk
        if kiosk:
            # Above any other window (pop-ups, a stray app); its own dialogs stay above it.
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt override)
        if self.locked:
            event.ignore()
            return
        super().closeEvent(event)
        QApplication.quit()


class ScreenManager(QObject):
    # Emitted with the new DisplayMode after the panels were placed (the console shows its
    # side panel only in dual mode: in the split window it would take half the screen).
    mode_changed = Signal(str)

    def __init__(
        self,
        video_panel: QWidget,
        console_panel: QWidget,
        title: str,
        touch_screen_name: str = "",
        screens: Callable[[], list[QScreen]] = QGuiApplication.screens,
        debug: bool = False,
        kiosk: bool = False,
        swapped: Callable[[], bool] = lambda: False,
        full_screen: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.kiosk = kiosk
        self._video = video_panel
        self._console = console_panel
        self._touch_screen_name = touch_screen_name
        self._screens = screens
        self._swapped = swapped  # admin panel choice (ScreenLayout.swapped)
        self.plan: ScreenPlan | None = None
        self.force_single_screen = False  # debug aid: behave as if only one monitor existed
        self.console_only = False  # admin panel open: in split mode it takes the window
        # Console window full screen without kiosk (F11 or ui.start_fullscreen); in kiosk
        # mode every window is always full screen.
        self.full_screen = full_screen

        self.console_window = _AppWindow(kiosk)
        self.console_window.setWindowTitle(title)
        self.wall_window = _AppWindow(kiosk)
        self.wall_window.setWindowTitle(title)
        full = QShortcut(QKeySequence(FULL_SCREEN_KEY), self.console_window)
        full.setContext(Qt.ShortcutContext.ApplicationShortcut)  # from either window
        full.activated.connect(self.toggle_full_screen)
        if debug:
            shortcut = QShortcut(QKeySequence(SIMULATE_SINGLE_SCREEN_KEY), self.console_window)
            shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)  # from either window
            shortcut.activated.connect(self.toggle_single_screen)

        self._replan_timer = QTimer(self)
        self._replan_timer.setSingleShot(True)
        self._replan_timer.setInterval(REPLAN_DELAY_MS)
        self._replan_timer.timeout.connect(self.apply_current)
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication):
            app.screenAdded.connect(self._schedule_replan)
            app.screenRemoved.connect(self._schedule_replan)
            app.primaryScreenChanged.connect(self._schedule_replan)

    @property
    def mode(self) -> DisplayMode | None:
        return self.plan.mode if self.plan else None

    def _schedule_replan(self, _screen: QScreen | None = None) -> None:
        self._replan_timer.start()

    def toggle_single_screen(self) -> None:
        """Debug aid (F10): switch between the real layout and the single-monitor split,
        to test both without unplugging cables."""
        self.force_single_screen = not self.force_single_screen
        log.warning("Simulated single screen: %s", self.force_single_screen)
        self.apply_current()

    def toggle_full_screen(self) -> None:
        """F11: the console window (the only one in split mode) fills the whole screen,
        hiding the taskbar, or goes back to maximized. Nothing to do in kiosk mode."""
        if self.kiosk:
            return
        self.full_screen = not self.full_screen
        window = self.console_window
        if self.full_screen:
            window.showFullScreen()
        else:
            window.showNormal()
            window.showMaximized()

    def set_console_only(self, enabled: bool) -> None:
        """While the admin panel is open, the split window shows only the console: forms
        and the on-screen keyboard need more than 30 % of a notebook screen. In dual mode
        the video keeps playing on its own screen."""
        self.console_only = enabled
        self._update_video_visibility()

    def _update_video_visibility(self) -> None:
        self._video.setVisible(not (self.console_only and self.mode is DisplayMode.SPLIT))

    def apply_current(self) -> None:
        screens = self._screens()
        infos = [describe(s) for s in screens]
        for index, info in enumerate(infos):
            log.info(
                "Screen %d: %r %dx%d%s",
                index,
                info.name,
                info.width,
                info.height,
                " (primary)" if info.primary else "",
            )
        if self._touch_screen_name and all(i.name != self._touch_screen_name for i in infos):
            log.warning(
                "ui.touch_screen_name %r not connected; console goes to the primary screen",
                self._touch_screen_name,
            )
        plan = plan_screens(infos, self._touch_screen_name, self._swapped())
        if self.force_single_screen:
            plan = ScreenPlan(DisplayMode.SPLIT, plan.console)
        if plan == self.plan:
            return
        self.apply(plan, screens)

    def apply(self, plan: ScreenPlan, screens: Sequence[QScreen]) -> None:
        console_screen = screens[plan.console] if screens else None
        log.info(
            "Display mode: %s (console on %r%s)",
            plan.mode,
            console_screen.name() if console_screen else "?",
            f", video on {screens[plan.wall].name()!r}" if plan.wall is not None else "",
        )
        # Detach BOTH panels first: setCentralWidget deletes the previous central widget,
        # and the old split container still holds them.
        video, console = self._take(self._video), self._take(self._console)
        if plan.mode is DisplayMode.DUAL and plan.wall is not None:
            self.console_window.setCentralWidget(self._centred(console))
            self.wall_window.setCentralWidget(video)
            self._show_on(self.wall_window, screens[plan.wall], full_screen=True)
        else:
            split = QWidget()
            layout = QHBoxLayout(split)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            layout.addWidget(video, VIDEO_STRETCH)
            layout.addWidget(console, CONSOLE_STRETCH)
            self.console_window.setCentralWidget(split)
            self.wall_window.hide()
        video.show()  # re-parented widgets are hidden by Qt until shown again
        console.show()
        if console_screen is not None:
            full = self.kiosk or self.full_screen
            self._show_on(self.console_window, console_screen, full_screen=full)
        self.plan = plan
        self._update_video_visibility()
        self.mode_changed.emit(plan.mode.value)

    def unlock(self) -> None:
        """Let Windows close the windows (signing out / shutting down), so the kiosk never
        shows up as "this app is preventing shutdown"."""
        for window in (self.console_window, self.wall_window):
            window.locked = False

    @staticmethod
    def _centred(console: QWidget) -> QWidget:
        return _CentredColumn(console, tokens.CONSOLE_MAX_WIDTH_PX)

    def _take(self, panel: QWidget) -> QWidget:
        """Detach a panel from its window or split container without deleting it."""
        for window in (self.console_window, self.wall_window):
            if window.centralWidget() is panel:
                window.takeCentralWidget()
        panel.setParent(None)
        return panel

    @staticmethod
    def _show_on(window: QMainWindow, screen: QScreen, full_screen: bool) -> None:
        """Move ``window`` to ``screen`` and fill it (maximized, or full screen without
        borders nor taskbar for the wall display and for every window in kiosk mode)."""
        window.showNormal()
        window.setGeometry(screen.availableGeometry())
        handle = window.windowHandle()
        if handle is not None:
            handle.setScreen(screen)
        if full_screen:
            window.showFullScreen()
        else:
            window.showMaximized()
