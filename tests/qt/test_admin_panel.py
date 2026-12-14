"""Admin panel (Phase 7): access, editing with hot reload, contingency video, keyboard."""

import shutil
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from argon2 import PasswordHasher
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QWidget,
)
from pytestqt.qtbot import QtBot

from fakes import FakeAudio
from observatorio.config import AdminSettings
from observatorio.core.admin_session import AdminSession
from observatorio.core.now_on_screen import NowOnScreen
from observatorio.core.state import AppState
from observatorio.data.db import Database
from observatorio.data.repositories import (
    AdminUserRepository,
    AuditRepository,
    QuizRepository,
    SettingsRepository,
    SpeciesRepository,
)
from observatorio.data.seed import load_seed, seed_if_empty
from observatorio.services.auth import AuthService
from observatorio.services.contingency import ContingencyVideo
from observatorio.services.i18n import I18n
from observatorio.services.media_store import MediaStore
from observatorio.services.screen_layout import ScreenLayout
from observatorio.ui.admin.context import AdminContext
from observatorio.ui.admin.page import (
    ACCOUNTS,
    CONTINGENCY,
    HOME,
    LOGIN,
    QUIZ_EDIT,
    QUIZ_LIST,
    SETTINGS,
    SETUP,
    SPECIES_EDIT,
    SPECIES_LIST,
)
from observatorio.ui.console.console_panel import CATALOG, ConsolePanel
from observatorio.ui.console.console_panel import HOME as CONSOLE_HOME
from observatorio.ui.console.views import ConsoleContext
from observatorio.ui.theme import tokens
from observatorio.ui.theme.fonts import load_brand_fonts
from observatorio.ui.theme.stylesheet import build_stylesheet
from observatorio.ui.widgets.touch_button import TouchButton
from observatorio.ui.widgets.virtual_keyboard import BACKSPACE, ENTER, SHIFT, VirtualKeyboard

PASSWORD = "garza-blanca-1"


class Picker:
    """Stands in for the file dialog: returns whatever the test put in ``next``."""

    def __init__(self) -> None:
        self.next: Path | None = None

    def __call__(self, _parent: QWidget, _title: str, _filter: str) -> Path | None:
        return self.next


@pytest.fixture
def picker() -> Picker:
    return Picker()


@pytest.fixture
def default_video(tmp_path: Path, tiny_video: Path) -> Path:
    path = tmp_path / "default.mp4"
    shutil.copy(tiny_video, path)
    return path


@pytest.fixture
def admin_ctx(db: Database, tmp_path: Path, picker: Picker, default_video: Path) -> AdminContext:
    species, quiz = SpeciesRepository(db), QuizRepository(db)
    seed_if_empty(load_seed(), species, quiz)
    media = MediaStore(tmp_path / "media")
    fast = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    return AdminContext(
        state=AppState(I18n("es"), "es"),
        session=AdminSession(),
        auth=AuthService(AdminUserRepository(db), AdminSettings(), hasher=fast),
        species=species,
        quiz=quiz,
        media=media,
        audio=FakeAudio(),  # type: ignore[arg-type]
        audit_log=AuditRepository(db),
        contingency=ContingencyVideo(SettingsRepository(db), media, default_video),
        pick_file=picker,
        now=lambda: datetime(2026, 10, 13, 12, 0),
    )


@pytest.fixture
def panel(qtbot: QtBot, admin_ctx: AdminContext) -> Iterator[ConsolePanel]:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    load_brand_fonts()
    app.setStyleSheet(build_stylesheet())
    ctx = ConsoleContext(
        state=admin_ctx.state,
        species=admin_ctx.species,
        media=admin_ctx.media,
        audio=admin_ctx.audio,
        now_on_screen=NowOnScreen(hold_s=60),
        sightings_today=list,
        quiz=admin_ctx.quiz,
        questions_per_game=3,
    )
    console = ConsolePanel(ctx, admin_ctx)
    qtbot.addWidget(console)
    # Inside the 800x600 virtual screen of the offscreen platform: the kinetic scroller
    # finds the tapped widget by screen position, and nothing exists beyond that screen.
    console.resize(780, 560)
    console.show()
    yield console
    console.admin.close_panel() if console.admin else None
    app.setStyleSheet("")


# --- Helpers -------------------------------------------------------------------------


def settle() -> None:
    """Let Qt finish laying out a rebuilt page: nested layouts inside a scroll area need
    a few event-loop passes before widgets reach their final positions."""
    for _ in range(3):
        QApplication.processEvents()


def visible(panel: QWidget, kind: Any, name: str) -> Any:
    settle()
    matches = [w for w in panel.findChildren(kind, name) if w.isVisible()]
    assert len(matches) == 1, (name, len(matches))
    return matches[0]


def click(qtbot: QtBot, panel: QWidget, name: str) -> None:
    """Tap a button, scrolling it into view first as a person would (a simulated tap
    lands on whatever is drawn at that point of the window)."""
    button = visible(panel, QPushButton, name)
    parent = button.parentWidget()
    while parent is not None and not isinstance(parent, QScrollArea):
        parent = parent.parentWidget()
    if parent is not None:
        parent.ensureWidgetVisible(button)
        settle()
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)


def fill(panel: QWidget, field: str, text: str) -> None:
    widget = visible(panel, QWidget, f"field:{field}")
    if isinstance(widget, QLineEdit):
        widget.setText(text)
    else:
        widget.setPlainText(text)


def texts(panel: QWidget) -> list[str]:
    settle()
    return [
        w.text()
        for w in [*panel.findChildren(QLabel), *panel.findChildren(QPushButton)]
        if w.isVisible()
    ]


def page(panel: ConsolePanel) -> str:
    assert panel.admin is not None
    return panel.admin.current


def log_in(qtbot: QtBot, panel: ConsolePanel, ctx: AdminContext) -> None:
    ctx.auth.create_admin("ana", PASSWORD, PASSWORD)
    click(qtbot, panel, "adminLock")
    fill(panel, "username", "ana")
    fill(panel, "password", PASSWORD)
    click(qtbot, panel, "submit")
    assert page(panel) == HOME


# --- Access --------------------------------------------------------------------------


def test_first_use_creates_the_first_admin_and_logs_in(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    click(qtbot, panel, "adminLock")
    assert panel.in_admin and page(panel) == SETUP

    fill(panel, "username", "Ana")
    fill(panel, "password", PASSWORD)
    fill(panel, "confirm", PASSWORD)
    click(qtbot, panel, "submit")

    assert admin_ctx.session.user == "ana"
    assert page(panel) == HOME
    assert [r.action for r in admin_ctx.audit_log.recent(5)] == ["admin.create"]


def test_setup_rejects_mismatched_passwords(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    click(qtbot, panel, "adminLock")
    fill(panel, "username", "ana")
    fill(panel, "password", PASSWORD)
    fill(panel, "confirm", "otra-cosa-123")
    click(qtbot, panel, "submit")

    assert "Las contraseñas no coinciden." in texts(panel)
    assert admin_ctx.auth.needs_setup()


def test_wrong_password_shows_an_error_and_five_lock_the_login(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    admin_ctx.auth.create_admin("ana", PASSWORD, PASSWORD)
    click(qtbot, panel, "adminLock")
    assert page(panel) == LOGIN

    fill(panel, "username", "ana")
    fill(panel, "password", "mala")
    click(qtbot, panel, "submit")
    assert "Usuario o contraseña incorrectos." in texts(panel)
    assert visible(panel, QLineEdit, "field:password").text() == ""  # never left on screen

    for _ in range(4):
        fill(panel, "password", "mala")
        click(qtbot, panel, "submit")
    assert any(text.startswith("Demasiados intentos") for text in texts(panel))
    assert not admin_ctx.session.active


def test_logout_and_inactivity_close_the_session(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, "logout")
    assert not panel.in_admin and not admin_ctx.session.active

    click(qtbot, panel, "adminLock")
    fill(panel, "username", "ana")
    fill(panel, "password", PASSWORD)
    click(qtbot, panel, "submit")
    panel.reset()  # inactivity timeout

    assert not panel.in_admin
    assert not admin_ctx.session.active
    assert panel.current == CONSOLE_HOME


def test_protected_pages_require_a_session(panel: ConsolePanel) -> None:
    assert panel.admin is not None
    panel.enter_admin()
    panel.admin.show_page(SPECIES_EDIT, "tagua")

    assert page(panel) == SETUP  # no admin yet: first-use screen, not the editor


def test_admin_mode_is_announced_for_the_screen_layout(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    modes: list[bool] = []
    panel.admin_mode_changed.connect(modes.append)
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, "logout")

    assert modes == [True, False]


# --- Species ---------------------------------------------------------------------------


def test_editing_a_card_shows_at_once_in_the_guide(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SPECIES_LIST}")
    click(qtbot, panel, "edit:tagua")
    assert page(panel) == SPECIES_EDIT

    fill(panel, "es.common_name", "Tagua común")
    click(qtbot, panel, "save")

    assert page(panel) == SPECIES_LIST
    card = admin_ctx.species.get_card("tagua", "es")
    assert card is not None and card.common_name == "Tagua común"
    assert admin_ctx.audit_log.recent(1)[0].action == "species.save"
    click(qtbot, panel, "back")
    click(qtbot, panel, "logout")
    panel.navigate(CATALOG)
    assert "Tagua común" in texts(panel)


def test_new_card_lists_missing_fields(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SPECIES_LIST}")
    click(qtbot, panel, "new")
    fill(panel, "es.common_name", "Cisne")
    click(qtbot, panel, "save")

    error = next(t for t in texts(panel) if t.startswith("Falta completar"))
    assert "Nombre común (English)" in error and "Nombre científico" in error
    assert page(panel) == SPECIES_EDIT


def test_new_card_with_photo_is_saved_with_a_generated_key(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext, picker: Picker, tmp_path: Path
) -> None:
    photo = tmp_path / "cisne.png"
    image = QPixmap(40, 30)
    image.fill(QColor("white"))
    assert image.save(str(photo))
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SPECIES_LIST}")
    click(qtbot, panel, "new")
    for lang, name in (("es", "Cisne de cuello negro"), ("en", "Black-necked swan")):
        click(qtbot, panel, f"tab:{lang}")
        fill(panel, f"{lang}.common_name", name)
        for field in ("description", "habitat", "diet"):
            fill(panel, f"{lang}.{field}", f"{field} {lang}")
    click(qtbot, panel, "tab:data")
    fill(panel, "scientific_name", "Cygnus melancoryphus")
    fill(panel, "size_min", "102")
    fill(panel, "size_max", "124,5")

    picker.next = photo
    click(qtbot, panel, "pickPhoto")  # rebuilds the page...
    click(qtbot, panel, "tab:es")
    assert visible(panel, QLineEdit, "field:es.common_name").text() == "Cisne de cuello negro"
    click(qtbot, panel, "save")

    card = admin_ctx.species.get_card("cisne_de_cuello_negro", "en")
    assert card is not None
    assert card.common_name == "Black-necked swan"
    assert (card.size_cm_min, card.size_cm_max) == (102, 124.5)
    assert card.photo_path is not None and card.photo_path.startswith("photos/")
    assert admin_ctx.media.resolve(card.photo_path) is not None


def test_photo_credit_is_edited_and_cleared_with_a_new_photo(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext, picker: Picker, tmp_path: Path
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SPECIES_LIST}")
    click(qtbot, panel, "edit:tagua")
    assert visible(panel, QLineEdit, "field:photo_credit").cursorPosition() == 0
    fill(panel, "photo_credit", "Ana Pérez · CC BY 4.0")
    click(qtbot, panel, "save")

    card = admin_ctx.species.get_card("tagua", "es")
    assert card is not None and card.photo_credit == "Ana Pérez · CC BY 4.0"

    photo = tmp_path / "nueva.png"
    QPixmap(8, 8).save(str(photo))
    picker.next = photo
    click(qtbot, panel, "edit:tagua")
    click(qtbot, panel, "pickPhoto")
    assert visible(panel, QLineEdit, "field:photo_credit").text() == ""


def test_deactivated_cards_are_folded_away_in_the_list(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SPECIES_LIST}")
    settle()

    def listed() -> set[str]:
        settle()
        return {
            w.objectName().removeprefix("edit:")
            for w in panel.findChildren(QPushButton)
            if w.objectName().startswith("edit:") and w.isVisible()
        }

    assert "garza_grande" not in listed() and "yeco" in listed()
    assert "Ver dadas de baja (5)" in texts(panel)

    click(qtbot, panel, "toggleInactive")
    assert {"garza_grande", "pato_maicero", "queltehue", "gaviota_dominicana"} <= listed()
    assert "Ocultar dadas de baja" in texts(panel)


def test_deactivating_a_card_needs_two_taps(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SPECIES_LIST}")
    click(qtbot, panel, "edit:tagua")

    click(qtbot, panel, "deactivate")
    assert admin_ctx.species.get_card("tagua", "es") is not None
    assert "¿Seguro? Toca otra vez" in texts(panel)
    click(qtbot, panel, "deactivate")

    assert admin_ctx.species.get_card("tagua", "es") is None
    click(qtbot, panel, "toggleInactive")  # deactivated cards are folded away
    click(qtbot, panel, "edit:tagua")
    click(qtbot, panel, "reactivate")
    assert admin_ctx.species.get_card("tagua", "es") is not None


def test_close_program_needs_two_taps_and_is_recorded(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    calls: list[str] = []
    object.__setattr__(admin_ctx, "quit_app", lambda: calls.append("quit"))
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SETTINGS}")

    click(qtbot, panel, "quit")
    assert calls == []
    click(qtbot, panel, "quit")

    assert calls == ["quit"]
    assert admin_ctx.session.user is None
    assert [r.action for r in admin_ctx.audit_log.recent(1)] == ["app.quit"]


def test_close_program_is_hidden_without_a_way_to_quit(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SETTINGS}")
    settle()
    assert not [w for w in panel.findChildren(QPushButton, "quit") if w.isVisible()]


def test_swap_screens_is_remembered_and_recorded(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext, db: Database
) -> None:
    layout = ScreenLayout(SettingsRepository(db), screen_count=lambda: 2)
    object.__setattr__(admin_ctx, "screens", layout)
    changes: list[bool] = []
    layout.changed.connect(lambda: changes.append(layout.swapped))
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SETTINGS}")

    click(qtbot, panel, "swapScreens")
    assert changes == [True]
    assert ScreenLayout(SettingsRepository(db)).swapped  # kept in the DB
    assert [r.action for r in admin_ctx.audit_log.recent(1)] == ["screens.swap"]

    click(qtbot, panel, "swapScreens")  # and back
    assert changes == [True, False]


def test_swap_screens_is_disabled_with_one_screen(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext, db: Database
) -> None:
    layout = ScreenLayout(SettingsRepository(db), screen_count=lambda: 1)
    object.__setattr__(admin_ctx, "screens", layout)
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SETTINGS}")
    settle()

    button = panel.findChild(QPushButton, "swapScreens")
    assert button is not None
    assert not button.isEnabled()
    assert "Para intercambiarlos hay que conectar 2 pantallas." in " ".join(texts(panel))


def test_language_switch_keeps_what_was_typed(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SPECIES_LIST}")
    click(qtbot, panel, "edit:tagua")
    fill(panel, "es.diet", "Plantas acuáticas")

    click(qtbot, panel, "lang:en")

    assert "Save" in texts(panel)
    assert visible(panel, QPlainTextEdit, "field:es.diet").toPlainText() == "Plantas acuáticas"


def test_saving_shows_the_tab_with_the_missing_fields(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SPECIES_LIST}")
    click(qtbot, panel, "edit:tagua")
    click(qtbot, panel, "tab:en")
    fill(panel, "en.diet", "")
    click(qtbot, panel, "tab:es")

    click(qtbot, panel, "save")

    assert page(panel) == SPECIES_EDIT
    assert visible(panel, QPlainTextEdit, "field:en.diet").toPlainText() == ""


def test_enter_in_the_last_field_of_a_tab_goes_on_in_the_next_one(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SPECIES_LIST}")
    click(qtbot, panel, "edit:tagua")
    assert panel.admin is not None

    panel.admin.page.reveal_field("scientific_name")

    assert visible(panel, QLineEdit, "field:scientific_name").text() == "Fulica armillata"


# --- Side menu -------------------------------------------------------------------------


def test_a_wide_panel_moves_through_the_side_menu(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    assert panel.admin is not None
    assert not panel.admin.menu.isVisible()  # no room for it
    visible(panel, QPushButton, f"go:{SETTINGS}")

    panel.resize(1280, 720)
    settle()

    menu = panel.admin.menu
    assert menu.isVisible()
    assert visible_count(panel, f"go:{SETTINGS}") == 0  # the menu has it
    for target in (SPECIES_LIST, QUIZ_LIST, CONTINGENCY, ACCOUNTS, SETTINGS, HOME):
        menu.buttons[target].click()
        assert page(panel) == target
        assert menu.buttons[target].isChecked()
        assert visible_count(panel, "back") == 0

    visible(panel, QPushButton, "menu:logout").click()
    assert not panel.in_admin and not admin_ctx.session.active


def test_the_console_can_be_narrow_again_after_the_admin_panel(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    """In the split window the console shares the screen with the video: the hidden side
    menu must not keep it wide."""
    panel.set_side_panel_allowed(False)  # split mode
    before = panel.minimumSizeHint().width()
    panel.resize(1280, 720)
    log_in(qtbot, panel, admin_ctx)
    assert panel.admin is not None and panel.admin.menu.isVisible()

    visible(panel, QPushButton, "menu:logout").click()
    settle()

    assert panel.minimumSizeHint().width() == before


@pytest.mark.parametrize("language", ["es", "en"])
def test_side_menu_text_is_never_clipped(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext, language: str
) -> None:
    panel.resize(1280, 720)
    log_in(qtbot, panel, admin_ctx)
    admin_ctx.state.set_language(language)
    settle()
    assert panel.admin is not None

    for button in panel.admin.menu.findChildren(TouchButton):
        font = button.font()
        font.setPixelSize(tokens.FONT_BODY_PX)
        font.setWeight(QFont.Weight(tokens.WEIGHT_BUTTON))  # bold when selected
        needed = QFontMetrics(font).horizontalAdvance(button.text())
        room = button.width() - tokens.PADDING_PX - tokens.ADMIN_ICON_PX - 4  # 4: Qt's gap
        assert needed <= room, (button.text(), needed, room)


def test_what_was_typed_survives_the_side_menu_appearing(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{SPECIES_LIST}")
    click(qtbot, panel, "edit:tagua")
    fill(panel, "es.diet", "Algas")

    panel.resize(1280, 720)
    settle()

    assert visible(panel, QPlainTextEdit, "field:es.diet").toPlainText() == "Algas"


def test_home_follows_the_state_of_the_camera(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    state = ["live"]
    object.__setattr__(admin_ctx, "camera_status", lambda: state[0])
    log_in(qtbot, panel, admin_ctx)
    assert "Cámara conectada" in texts(panel)

    state[0] = "contingency"

    expected = "Sin señal de la cámara: se muestra el video de contingencia"
    qtbot.waitUntil(lambda: expected in texts(panel), timeout=5000)


# --- Quiz ------------------------------------------------------------------------------


def test_quiz_editor_changes_the_answer_and_adds_a_choice(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    key = admin_ctx.quiz.active_keys()[0]
    before = admin_ctx.quiz.editable(key)
    assert before is not None and len(before.options) < 4
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{QUIZ_LIST}")
    click(qtbot, panel, f"edit:{key}")
    assert page(panel) == QUIZ_EDIT

    click(qtbot, panel, "addOption")
    new = len(before.options)
    fill(panel, f"option{new}.es", "Ninguna")
    fill(panel, f"option{new}.en", "None")
    click(qtbot, panel, f"correct:{new}")
    click(qtbot, panel, "save")

    after = admin_ctx.quiz.editable(key)
    assert after is not None
    assert [o.correct for o in after.options] == [False] * new + [True]
    assert after.options[-1].texts == {"es": "Ninguna", "en": "None"}
    assert after.texts == before.texts


def test_new_question_gets_a_key_and_joins_the_game(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{QUIZ_LIST}")
    click(qtbot, panel, "new")
    for lang in ("es", "en"):
        fill(panel, f"{lang}.text", f"¿Pregunta nueva {lang}?")
        fill(panel, f"{lang}.explanation", "Porque sí")
        for i in range(3):
            fill(panel, f"option{i}.{lang}", f"op {i}")
    click(qtbot, panel, "save")

    assert "pregunta_nueva_es" in admin_ctx.quiz.active_keys()


# --- Contingency video -----------------------------------------------------------------


def test_new_contingency_video_applies_without_restart(
    qtbot: QtBot,
    panel: ConsolePanel,
    admin_ctx: AdminContext,
    picker: Picker,
    tiny_video: Path,
) -> None:
    applied: list[Path] = []
    admin_ctx.contingency.changed.connect(applied.append)
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{CONTINGENCY}")

    picker.next = tiny_video
    click(qtbot, panel, "pickVideo")
    qtbot.waitUntil(lambda: admin_ctx.contingency.custom is not None, timeout=5000)
    qtbot.waitUntil(lambda: visible_count(panel, "resetVideo") == 1, timeout=5000)

    assert applied == [admin_ctx.contingency.path()]
    assert admin_ctx.contingency.path() != admin_ctx.contingency.default_path
    click(qtbot, panel, "resetVideo")
    assert applied[-1] == admin_ctx.contingency.default_path


def test_a_file_that_is_not_a_video_is_rejected(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext, picker: Picker, tmp_path: Path
) -> None:
    fake = tmp_path / "no_es_video.mp4"
    fake.write_bytes(b"not a video")
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{CONTINGENCY}")

    picker.next = fake
    click(qtbot, panel, "pickVideo")
    qtbot.waitUntil(lambda: visible_count(panel, "pickVideo") == 1, timeout=5000)

    assert "El archivo no es un video que se pueda reproducir." in texts(panel)
    assert admin_ctx.contingency.custom is None


def visible_count(panel: QWidget, name: str) -> int:
    settle()
    return sum(1 for b in panel.findChildren(QPushButton, name) if b.isVisible())


# --- Accounts --------------------------------------------------------------------------


def test_admins_can_add_accounts_and_deactivate_others(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    log_in(qtbot, panel, admin_ctx)
    click(qtbot, panel, f"go:{ACCOUNTS}")
    fill(panel, "username", "beto")
    fill(panel, "password", PASSWORD)
    fill(panel, "confirm", PASSWORD)
    click(qtbot, panel, "create")
    assert "Cuenta creada: beto" in texts(panel)
    assert visible(panel, QLineEdit, "field:password").text() == ""

    click(qtbot, panel, "deactivate:beto")
    click(qtbot, panel, "deactivate:beto")

    assert [(a.username, a.active) for a in admin_ctx.auth.accounts()] == [
        ("ana", True),
        ("beto", False),
    ]
    assert visible_count(panel, "deactivate:ana") == 0  # never one's own account


# --- Keyboard and layout ---------------------------------------------------------------


def test_keyboard_types_accents_capitals_and_deletes(qtbot: QtBot) -> None:
    keyboard = VirtualKeyboard(lambda key: key)
    qtbot.addWidget(keyboard)
    field = QLineEdit()
    keyboard.attach(field)

    for key in (SHIFT, "ñ", "a", "n", "d", "ú", "x", BACKSPACE):
        keyboard.press(key)

    assert field.text() == "Ñandú"  # shift applies to one letter only
    area = QPlainTextEdit()
    keyboard.attach(area)
    for key in ("a", ENTER, "b"):
        keyboard.press(key)
    assert area.toPlainText() == "a\nb"


def test_keyboard_appears_when_a_field_is_focused(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext
) -> None:
    admin_ctx.auth.create_admin("ana", PASSWORD, PASSWORD)
    click(qtbot, panel, "adminLock")
    assert panel.admin is not None
    keyboard = panel.admin.keyboard
    field = visible(panel, QLineEdit, "field:username")

    panel.admin._on_focus_changed(None, field)
    click(qtbot, panel, "key:a")
    QApplication.processEvents()

    assert keyboard.isVisible() and field.text() == "a"
    keys = [b for b in keyboard.findChildren(QPushButton) if b.isVisible()]
    assert all(b.width() >= tokens.TOUCH_MIN_PX and b.height() >= tokens.TOUCH_MIN_PX for b in keys)
    click(qtbot, panel, "key:HIDE")
    assert not keyboard.isVisible()


@pytest.mark.parametrize("width", [780, 1280, 1440])
@pytest.mark.parametrize(
    "target", [HOME, SPECIES_LIST, SPECIES_EDIT, QUIZ_EDIT, ACCOUNTS, SETTINGS]
)
def test_admin_pages_use_valid_touch_targets(
    qtbot: QtBot, panel: ConsolePanel, admin_ctx: AdminContext, target: str, width: int
) -> None:
    panel.resize(width, 560)
    log_in(qtbot, panel, admin_ctx)
    assert panel.admin is not None
    panel.admin.show_page(target, "tagua" if target == SPECIES_EDIT else "")
    settle()

    buttons = [b for b in panel.findChildren(QPushButton) if b.isVisible()]
    for button in buttons:
        assert button.width() >= tokens.TOUCH_MIN_PX, button.objectName()
        assert button.height() >= tokens.TOUCH_MIN_PX, button.objectName()
    for button in panel.findChildren(TouchButton):
        if button.isVisible() and button.property("variant") != "menu":  # has its own test
            assert button.width() >= button.sizeHint().width(), button.text()
    scroll = panel.admin.page.scroll_area
    content = scroll.widget()
    assert content is not None  # nothing sticks out on the right: pages only scroll down
    assert content.minimumSizeHint().width() <= scroll.viewport().width()


@pytest.mark.parametrize(("width", "height"), [(1280, 720), (1366, 768)])
def test_console_with_the_lock_still_fits_small_screens(
    panel: ConsolePanel, width: int, height: int
) -> None:
    host = QWidget()
    layout = QHBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(QWidget(), 7)  # video placeholder (70/30 split)
    layout.addWidget(panel, 3)
    host.resize(width, height)
    host.show()

    minimum = host.minimumSizeHint()
    assert minimum.width() <= width and minimum.height() <= height
    lock = visible(panel, QPushButton, "adminLock")
    assert lock.width() >= tokens.TOUCH_MIN_PX
    panel.setParent(None)
