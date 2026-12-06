"""ScreenManager on the headless test platform (one virtual screen). Dual mode is
exercised by handing it that same screen twice; plan selection itself is covered by
tests/unit/test_screen_plan.py."""

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import QApplication, QLabel, QWidget
from pytestqt.qtbot import QtBot

from observatorio.ui.screen_manager import (
    DisplayMode,
    ScreenManager,
    ScreenPlan,
    _CentredColumn,
)


@pytest.fixture
def screen() -> QScreen:
    primary = QGuiApplication.primaryScreen()
    assert primary is not None
    return primary


@pytest.fixture
def panels() -> tuple[QLabel, QLabel]:
    return QLabel("video"), QLabel("console")


@pytest.fixture
def manager(qtbot: QtBot, panels: tuple[QLabel, QLabel]) -> Iterator[ScreenManager]:
    video, console = panels
    screens = ScreenManager(video, console, "Observatorio")
    qtbot.addWidget(screens.console_window)
    qtbot.addWidget(screens.wall_window)
    yield screens


def contains(window: QWidget, panel: QWidget) -> bool:
    return panel is window.centralWidget() or window.isAncestorOf(panel)


def test_single_screen_shows_video_and_console_side_by_side(
    manager: ScreenManager, panels: tuple[QLabel, QLabel]
) -> None:
    video, console = panels
    manager.apply_current()

    assert manager.mode is DisplayMode.SPLIT
    assert contains(manager.console_window, video)
    assert contains(manager.console_window, console)
    assert not manager.wall_window.isVisible()
    assert video.isVisible() and console.isVisible()


def test_dual_mode_moves_the_video_to_the_wall_window(
    manager: ScreenManager, panels: tuple[QLabel, QLabel], screen: QScreen
) -> None:
    video, console = panels
    manager.apply(ScreenPlan(DisplayMode.DUAL, console=0, wall=1), [screen, screen])

    assert manager.wall_window.centralWidget() is video
    assert manager.wall_window.isFullScreen()
    assert contains(manager.console_window, console)
    assert not contains(manager.console_window, video)
    assert video.isVisible() and console.isVisible()


def test_switching_modes_back_and_forth_keeps_the_same_panels(
    manager: ScreenManager, panels: tuple[QLabel, QLabel], screen: QScreen
) -> None:
    video, console = panels
    for plan in (
        ScreenPlan(DisplayMode.SPLIT, 0),
        ScreenPlan(DisplayMode.DUAL, 0, 1),
        ScreenPlan(DisplayMode.SPLIT, 0),
        ScreenPlan(DisplayMode.DUAL, 0, 1),
    ):
        manager.apply(plan, [screen, screen])
        QApplication.processEvents()  # run deferred deletions of old containers

    # Same objects, still alive (a deleted panel would raise RuntimeError here).
    assert video.text() == "video" and console.text() == "console"
    assert manager.wall_window.centralWidget() is video


def test_each_new_layout_announces_its_mode(manager: ScreenManager, screen: QScreen) -> None:
    modes: list[str] = []
    manager.mode_changed.connect(modes.append)

    manager.apply(ScreenPlan(DisplayMode.SPLIT, 0), [screen])
    manager.apply(ScreenPlan(DisplayMode.DUAL, 0, 1), [screen, screen])

    assert modes == [DisplayMode.SPLIT, DisplayMode.DUAL]


def test_unchanged_topology_does_not_rebuild(manager: ScreenManager) -> None:
    manager.apply_current()
    central = manager.console_window.centralWidget()

    manager.apply_current()

    assert manager.console_window.centralWidget() is central


@pytest.mark.parametrize(("width", "expected"), [(2560, 960), (800, 800)])
def test_wide_screens_show_the_console_as_a_centred_column(
    qtbot: QtBot, width: int, expected: int
) -> None:
    content = QWidget()
    column = _CentredColumn(content, max_width=960)
    qtbot.addWidget(column)
    column.resize(width, 600)
    column.show()
    QApplication.processEvents()

    assert content.width() == expected
    assert abs(content.x() - (width - expected) // 2) <= 1


def test_f10_toggles_between_single_and_dual_screen_layouts(
    qtbot: QtBot, panels: tuple[QLabel, QLabel], screen: QScreen
) -> None:
    video, console = panels
    screens = ScreenManager(video, console, "Observatorio", screens=lambda: [screen, screen])
    qtbot.addWidget(screens.console_window)
    qtbot.addWidget(screens.wall_window)
    screens.apply_current()
    assert screens.mode is DisplayMode.DUAL

    screens.toggle_single_screen()
    assert screens.mode is DisplayMode.SPLIT
    assert contains(screens.console_window, video)

    screens.toggle_single_screen()
    assert screens.mode is DisplayMode.DUAL
    assert screens.wall_window.centralWidget() is video


def test_f11_toggles_full_screen_and_the_setting_starts_in_it(
    qtbot: QtBot, panels: tuple[QLabel, QLabel]
) -> None:
    video, console = panels
    screens = ScreenManager(video, console, "Observatorio", full_screen=True)
    qtbot.addWidget(screens.console_window)
    qtbot.addWidget(screens.wall_window)
    screens.apply_current()
    window = screens.console_window
    assert window.isFullScreen()
    window.activateWindow()  # shortcuts reach only the active application
    qtbot.waitUntil(window.isActiveWindow)

    qtbot.keyClick(window, Qt.Key.Key_F11)
    assert not window.isFullScreen()

    qtbot.keyClick(window, Qt.Key.Key_F11)
    assert window.isFullScreen()


def test_f11_cannot_leave_full_screen_in_kiosk_mode(
    qtbot: QtBot, panels: tuple[QLabel, QLabel]
) -> None:
    video, console = panels
    screens = ScreenManager(video, console, "Observatorio", kiosk=True)
    qtbot.addWidget(screens.console_window)
    qtbot.addWidget(screens.wall_window)
    screens.apply_current()

    screens.toggle_full_screen()
    assert screens.console_window.isFullScreen()


def test_kiosk_windows_fill_the_screen_and_cannot_be_closed(
    qtbot: QtBot, panels: tuple[QLabel, QLabel]
) -> None:
    video, console = panels
    screens = ScreenManager(video, console, "Observatorio", kiosk=True)
    qtbot.addWidget(screens.console_window)
    qtbot.addWidget(screens.wall_window)
    screens.apply_current()
    window = screens.console_window
    assert window.isFullScreen()

    window.close()  # Alt+F4 or the window's X
    assert window.isVisible()

    screens.unlock()  # Windows signing out
    window.close()
    assert not window.isVisible()
