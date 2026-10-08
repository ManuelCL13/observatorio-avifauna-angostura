from datetime import datetime, timedelta

from observatorio.vision.detector import Detection
from observatorio.vision.sightings import SightingRegistry

COOLDOWN_MIN = 10.0
START = datetime(2026, 10, 8, 10, 0, 0)


class FakeClock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


def bird(track_id: int | None, conf: float = 0.9, class_name: str = "bird") -> Detection:
    return Detection(0, 0, 10, 10, conf, class_name, track_id)


def make_registry() -> tuple[SightingRegistry, FakeClock]:
    clock = FakeClock()
    return SightingRegistry(COOLDOWN_MIN, clock=clock), clock


def test_first_tracked_detection_creates_a_sighting() -> None:
    registry, _ = make_registry()

    changed = registry.update([bird(1)])

    assert len(changed) == 1
    assert [s.class_name for s in registry.today()] == ["bird"]


def test_untracked_detection_does_not_create_a_sighting() -> None:
    registry, _ = make_registry()

    assert registry.update([bird(None)]) == []
    assert registry.today() == []


def test_stationary_bird_for_an_hour_is_one_sighting() -> None:
    registry, clock = make_registry()
    for _ in range(3600):
        registry.update([bird(1)])
        clock.advance(seconds=1)

    assert len(registry.today()) == 1


def test_tracker_reassigning_ids_does_not_duplicate() -> None:
    registry, clock = make_registry()
    registry.update([bird(1)])
    clock.advance(seconds=5)  # PTZ move: same bird gets a new track id

    assert registry.update([bird(2)]) == []
    assert len(registry.today()) == 1


def test_species_returning_after_cooldown_is_a_new_sighting() -> None:
    registry, clock = make_registry()
    registry.update([bird(1)])
    clock.advance(minutes=COOLDOWN_MIN + 1)

    assert len(registry.update([bird(7)])) == 1
    assert len(registry.today()) == 2


def test_short_absence_continues_the_same_sighting() -> None:
    registry, clock = make_registry()
    registry.update([bird(1)])
    clock.advance(minutes=COOLDOWN_MIN - 1)
    registry.update([bird(3)])
    clock.advance(minutes=COOLDOWN_MIN - 1)  # measured from last seen, not first seen

    assert registry.update([bird(4)]) == []
    assert len(registry.today()) == 1


def test_group_size_is_tracked_as_max_count() -> None:
    registry, clock = make_registry()
    registry.update([bird(1)])
    clock.advance(seconds=1)

    changed = registry.update([bird(1), bird(2), bird(3)])
    registry.update([bird(1)])

    assert len(changed) == 1
    (sighting,) = registry.today()
    assert sighting.max_count == 3


def test_each_species_is_tracked_independently() -> None:
    registry, _ = make_registry()

    registry.update([bird(1, class_name="tagua"), bird(2, class_name="garza")])

    assert {s.class_name for s in registry.today()} == {"tagua", "garza"}


def test_today_drops_previous_days() -> None:
    registry, clock = make_registry()
    registry.update([bird(1)])
    clock.advance(days=1)

    assert registry.today() == []


def test_restored_open_episode_is_not_counted_again_after_restart() -> None:
    clock = FakeClock()
    before_restart = SightingRegistry(COOLDOWN_MIN, clock=clock)
    before_restart.update([bird(1)])
    persisted = before_restart.today()

    clock.advance(minutes=2)  # app restarts, the bird is still there
    registry = SightingRegistry(COOLDOWN_MIN, clock=clock)
    registry.restore(persisted)

    assert registry.update([bird(50)]) == []
    assert len(registry.today()) == 1


def test_restored_episode_past_cooldown_allows_a_new_sighting() -> None:
    clock = FakeClock()
    old = SightingRegistry(COOLDOWN_MIN, clock=clock)
    old.update([bird(1)])

    clock.advance(minutes=COOLDOWN_MIN + 5)
    registry = SightingRegistry(COOLDOWN_MIN, clock=clock)
    registry.restore(old.today())

    assert len(registry.update([bird(2)])) == 1
    assert len(registry.today()) == 2
