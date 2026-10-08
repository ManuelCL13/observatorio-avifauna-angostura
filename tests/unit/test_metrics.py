import pytest

from observatorio.core.metrics import RateMeter


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_rate_is_zero_without_enough_ticks() -> None:
    meter = RateMeter(clock=FakeClock())
    assert meter.rate() == 0.0
    meter.tick()
    assert meter.rate() == 0.0


def test_measures_events_per_second() -> None:
    clock = FakeClock()
    meter = RateMeter(window_s=2.0, clock=clock)
    for _ in range(21):
        meter.tick()
        clock.now += 0.05

    assert meter.rate() == pytest.approx(20.0)


def test_old_ticks_leave_the_window() -> None:
    clock = FakeClock()
    meter = RateMeter(window_s=1.0, clock=clock)
    meter.tick()
    meter.tick()
    clock.now = 5.0

    assert meter.rate() == 0.0
