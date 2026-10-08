from pytestqt.qtbot import QtBot

from observatorio.services.i18n import I18n
from observatorio.ui.main_window import MainWindow


def test_main_window_shows_translated_title(qtbot: QtBot) -> None:
    i18n = I18n("es")
    window = MainWindow(i18n)
    qtbot.addWidget(window)
    window.show()

    assert window.windowTitle() == i18n.t("app.title")
    assert window.status_label.text() == i18n.t("app.starting")
