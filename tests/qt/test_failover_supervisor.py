from pytestqt.qtbot import QtBot

from fakes import make_frame
from observatorio.video.failover import FailoverSupervisor, SourceKind
from observatorio.video.frame_slot import LatestFrameSlot


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_switches_slots_and_emits_signal(qtbot: QtBot) -> None:
    live, contingency = LatestFrameSlot(), LatestFrameSlot()
    live.put(make_frame(1))
    contingency.put(make_frame(500))
    clock = FakeClock()
    supervisor = FailoverSupervisor(live, contingency, timeout_s=3.0, recovery_s=0.0, clock=clock)

    supervisor.check()
    active = supervisor.active_frame()
    assert active is not None
    assert active.index == 1

    clock.now = 3.5
    with qtbot.waitSignal(supervisor.source_changed) as blocker:
        supervisor.check()
    assert blocker.args == [SourceKind.CONTINGENCY]
    active = supervisor.active_frame()
    assert active is not None
    assert active.index == 500

    live.put(make_frame(2))
    clock.now = 4.0
    with qtbot.waitSignal(supervisor.source_changed) as blocker:
        supervisor.check()
    assert blocker.args == [SourceKind.LIVE]


def test_first_live_frame_announces_the_end_of_connecting(qtbot: QtBot) -> None:
    live, contingency = LatestFrameSlot(), LatestFrameSlot()
    clock = FakeClock()
    supervisor = FailoverSupervisor(
        live, contingency, timeout_s=3.0, recovery_s=0.0, clock=clock, startup_grace_s=10.0
    )
    clock.now = 5.0
    supervisor.check()
    assert supervisor.connecting
    assert supervisor.active is SourceKind.LIVE

    live.put(make_frame(1))
    with qtbot.waitSignal(supervisor.source_changed) as blocker:
        supervisor.check()
    assert blocker.args == [SourceKind.LIVE]
    assert not supervisor.connecting
