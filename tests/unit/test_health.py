from datetime import datetime, timedelta

from observatorio.core.health import HealthSample, parse_health, summarize

LINES = [
    "2026-10-13 18:00:00,120 INFO    [MainThread] observatorio.core.health: Health: "
    "rss_mb=412.5 threads=23 display_fps=24.9 inference_fps=21.3 source=live",
    "2026-10-13 18:00:30,000 DEBUG   [MainThread] observatorio.video: unrelated line",
    "2026-10-13 18:01:00,050 INFO    [MainThread] observatorio.core.health: Health: "
    "rss_mb=413.0 threads=23 display_fps=25.0 inference_fps=0.0 source=contingency",
]


def test_health_lines_are_parsed_and_others_ignored() -> None:
    samples = parse_health(LINES)

    assert samples == [
        HealthSample(datetime(2026, 10, 13, 18, 0), 412.5, 23, 24.9, 21.3, "live"),
        HealthSample(datetime(2026, 10, 13, 18, 1), 413.0, 23, 25.0, 0.0, "contingency"),
    ]
    assert parse_health(LINES, since=datetime(2026, 10, 13, 18, 0, 30)) == samples[1:]


def run(rss: list[float], minutes_apart: float = 6.0) -> list[HealthSample]:
    start = datetime(2026, 10, 13, 9, 0)
    return [
        HealthSample(start + timedelta(minutes=i * minutes_apart), value, 20, 25.0, 20.0, "live")
        for i, value in enumerate(rss)
    ]


def test_stable_memory_passes_and_ignores_the_warmup() -> None:
    # Warm-up (first 10 min) grows a lot while the model loads: not judged.
    rss = [100.0, 300.0] + [400.0, 401.0, 399.0, 402.0] * 20
    summary = summarize(run(rss), warmup_min=10)

    assert summary is not None
    assert abs(summary.rss_growth_pct) < 1
    assert summary.passed


def test_steady_growth_fails() -> None:
    rss = [400.0 + i for i in range(80)]  # +1 MB every 6 min: a leak
    summary = summarize(run(rss), warmup_min=10)

    assert summary is not None
    assert summary.rss_growth_pct > 5
    assert not summary.passed


def test_a_single_spike_does_not_decide_the_verdict() -> None:
    rss = [400.0] * 79 + [900.0]
    summary = summarize(run(rss), warmup_min=10)

    assert summary is not None and summary.passed


def test_too_short_runs_cannot_be_judged() -> None:
    assert summarize(run([400.0, 401.0], minutes_apart=1), warmup_min=10) is None
    assert summarize([], warmup_min=10) is None
