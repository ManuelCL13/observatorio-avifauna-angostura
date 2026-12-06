from fakes import make_frame
from observatorio.video.failover import FailoverPolicy, SourceKind

TIMEOUT_S = 3.0
RECOVERY_S = 2.0
STEP_S = 0.1


def run(policy: FailoverPolicy, start: float, end: float, first_index: int | None) -> int | None:
    """Feed the policy every STEP_S; a new frame each step if ``first_index`` is given,
    otherwise the camera is silent. Returns the next frame index."""
    now, index = start, first_index
    while now < end - 1e-9:
        frame = make_frame(index) if index is not None else None
        policy.update(frame, now)
        if index is not None:
            index += 1
        now += STEP_S
    return index


def test_starts_live() -> None:
    assert FailoverPolicy(TIMEOUT_S, RECOVERY_S, now=0.0).active is SourceKind.LIVE


def test_stays_live_while_frames_flow() -> None:
    policy = FailoverPolicy(TIMEOUT_S, RECOVERY_S, now=0.0)
    run(policy, 0.0, 10.0, first_index=1)

    assert policy.active is SourceKind.LIVE


def test_switches_to_contingency_only_after_timeout() -> None:
    policy = FailoverPolicy(TIMEOUT_S, RECOVERY_S, now=0.0)
    policy.update(make_frame(1), 0.0)

    assert policy.update(None, 2.9) is SourceKind.LIVE
    assert policy.update(None, 3.1) is SourceKind.CONTINGENCY


def test_repeated_stale_frame_counts_as_no_signal() -> None:
    policy = FailoverPolicy(TIMEOUT_S, RECOVERY_S, now=0.0)
    stale = make_frame(7)
    policy.update(stale, 0.0)

    assert policy.update(stale, 3.5) is SourceKind.CONTINGENCY


def test_no_signal_at_startup_triggers_contingency() -> None:
    policy = FailoverPolicy(TIMEOUT_S, RECOVERY_S, now=0.0)

    assert policy.update(None, 3.1) is SourceKind.CONTINGENCY


def test_startup_grace_waits_for_the_camera_without_contingency() -> None:
    policy = FailoverPolicy(TIMEOUT_S, RECOVERY_S, now=0.0, startup_grace_s=10.0)

    assert policy.update(None, 5.0) is SourceKind.LIVE
    assert policy.connecting  # "Connecting to the camera..."
    assert policy.update(make_frame(1), 6.0) is SourceKind.LIVE
    assert not policy.connecting


def test_startup_grace_ends_in_contingency_if_the_camera_never_answers() -> None:
    policy = FailoverPolicy(TIMEOUT_S, RECOVERY_S, now=0.0, startup_grace_s=10.0)

    assert policy.update(None, 9.9) is SourceKind.LIVE
    assert policy.update(None, 10.1) is SourceKind.CONTINGENCY
    assert not policy.connecting


def test_after_the_first_frame_an_outage_uses_the_normal_timeout() -> None:
    # RNF-03 (switch in <= 3 s) still holds once the camera has connected.
    policy = FailoverPolicy(TIMEOUT_S, RECOVERY_S, now=0.0, startup_grace_s=10.0)
    policy.update(make_frame(1), 1.0)

    assert policy.update(None, 3.9) is SourceKind.LIVE
    assert policy.update(None, 4.1) is SourceKind.CONTINGENCY


def test_returns_live_after_stable_recovery_period() -> None:
    policy = FailoverPolicy(TIMEOUT_S, RECOVERY_S, now=0.0)
    policy.update(None, 3.1)
    assert policy.active is SourceKind.CONTINGENCY

    next_index = run(policy, 10.0, 11.5, first_index=100)
    assert policy.active is SourceKind.CONTINGENCY  # 1.5 s < recovery period

    run(policy, 11.5, 12.2, first_index=next_index)
    assert policy.active is SourceKind.LIVE


def test_gap_during_recovery_restarts_the_recovery_period() -> None:
    policy = FailoverPolicy(TIMEOUT_S, RECOVERY_S, now=0.0)
    policy.update(None, 3.1)

    next_index = run(policy, 10.0, 11.5, first_index=100)
    # 1 s gap (flapping link), then frames again
    run(policy, 12.5, 14.0, first_index=next_index)

    assert policy.active is SourceKind.CONTINGENCY
