"""Bootstrap window for Phase 0. Replaced by ScreenManager + Wall/Console windows in Phase 6."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QMainWindow

from observatorio.services.i18n import I18n

INITIAL_SIZE = (1280, 720)


class MainWindow(QMainWindow):
    def __init__(self, i18n: I18n) -> None:
        super().__init__()
        self.setWindowTitle(i18n.t("app.title"))
        self.resize(*INITIAL_SIZE)

        self.status_label = QLabel(i18n.t("app.starting"))
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCentralWidget(self.status_label)
