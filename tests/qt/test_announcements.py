"""Spoken announcement of detected birds: admin switch (off by default), only with read
aloud on, never interrupting, never the same species twice within the cooldown."""

from pathlib import Path

import pytest

from fakes import FakeAudio, make_species
from observatorio.core.now_on_screen import NowOnScreen
from observatorio.core.state import AppState
from observatorio.data.db import Database
from observatorio.data.repositories import SettingsRepository, SpeciesRepository
from observatorio.services.announcements import DetectionAnnouncements
from observatorio.services.i18n import I18n
from observatorio.vision.detector import Detection, DetectionResult

COOLDOWN_S = 120.0


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class RecordingSpeech:
    """The bits of SpeechService the announcer uses."""

    def __init__(self) -> None:
        self.speaking = False
        self.said: list[str] = []

    def say(self, text: str, language: str) -> None:
        self.said.append(text)


class Setup:
    def __init__(self, db: Database) -> None:
        species = SpeciesRepository(db)
        species.upsert(make_species("tagua", "Tagua común", "Red-gartered Coot", "tagua"))
        species.upsert(make_species("huala", "Huala", "Great Grebe", "huala"))
        generic = make_species(
            "ave", "Ave del humedal", "Wetland bird", model_class_name="bird", in_catalog=False
        )
        species.upsert(generic)
        self.clock = Clock()
        self.state = AppState(I18n("es"), "es")
        self.state.set_reading_mode(True)
        self.speech = RecordingSpeech()
        self.audio = FakeAudio()
        self.now_on_screen = NowOnScreen(hold_s=1.0, clock=self.clock)
        self.settings = SettingsRepository(db)
        self.species = species
        self.announcer = self.make()

    def make(self) -> DetectionAnnouncements:
        return DetectionAnnouncements(
            self.settings,
            self.state,
            self.speech,  # type: ignore[arg-type]
            self.audio,  # type: ignore[arg-type]
            self.species,
            self.now_on_screen,
            COOLDOWN_S,
            clock=self.clock,
        )

    def see(self, *classes: str) -> None:
        detections = [Detection(0, 0, 1, 1, 0.9, name, i) for i, name in enumerate(classes)]
        self.now_on_screen.update(DetectionResult(1, self.clock.now, detections))

    def leave(self) -> None:
        """Everything leaves the screen (after the hold time)."""
        self.clock.now += 2.0
        self.now_on_screen.expire()


@pytest.fixture
def setup(db: Database) -> Setup:
    return Setup(db)


def test_off_by_default(setup: Setup) -> None:
    setup.see("tagua")
    assert not setup.announcer.enabled
    assert setup.speech.said == []


def test_a_species_that_appears_is_announced_by_its_name(setup: Setup) -> None:
    setup.announcer.set_enabled(True)

    setup.see("tagua")

    assert setup.speech.said == ["En pantalla ahora: Tagua común."]


def test_two_species_at_once_in_one_sentence(setup: Setup) -> None:
    setup.announcer.set_enabled(True)
    setup.state.set_language("en")

    setup.see("tagua", "huala")

    assert setup.speech.said == ["On screen now: Red-gartered Coot and Great Grebe."]


def test_only_with_read_aloud_on(setup: Setup) -> None:
    setup.announcer.set_enabled(True)
    setup.state.set_reading_mode(False)

    setup.see("tagua")

    assert setup.speech.said == []


def test_unidentified_birds_are_not_announced(setup: Setup) -> None:
    setup.announcer.set_enabled(True)

    setup.see("bird")

    assert setup.speech.said == []


def test_the_same_species_waits_for_the_cooldown(setup: Setup) -> None:
    setup.announcer.set_enabled(True)
    setup.see("tagua")
    setup.leave()

    setup.see("tagua")  # back a moment later
    assert len(setup.speech.said) == 1

    setup.leave()
    setup.clock.now += COOLDOWN_S
    setup.see("tagua")
    assert len(setup.speech.said) == 2


@pytest.mark.parametrize("reason", ["speaking", "song", "admin"])
def test_it_never_interrupts(setup: Setup, reason: str) -> None:
    setup.announcer.set_enabled(True)
    if reason == "speaking":
        setup.speech.speaking = True
    elif reason == "song":
        setup.audio.play(Path("canto.mp3"))
    else:
        setup.announcer.busy = lambda: True

    setup.see("tagua")

    assert setup.speech.said == []


def test_the_switch_is_remembered(setup: Setup) -> None:
    setup.announcer.set_enabled(True)

    assert setup.make().enabled
