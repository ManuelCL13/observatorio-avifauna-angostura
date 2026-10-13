"""Health line in the log every ``logging.health_interval_s``: memory, threads and frame
rates. A memory leak or a stalled video shows up in the log of a long run, and
``scripts/soak_test.py`` reads these lines to judge an 8 h soak test (RNF-03)."""

from __future__ import annotations

import logging
import re
import statistics
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

import psutil
from PySide6.QtCore import QObject, QTimer

log = logging.getLogger(__name__)

HEALTH_PATTERN = re.compile(
    r"^(?P<at>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ .*Health: rss_mb=(?P<rss>[\d.]+) "
    r"threads=(?P<threads>\d+) display_fps=(?P<display>[\d.]+) "
    r"inference_fps=(?P<inference>[\d.]+) source=(?P<source>\w+)"
)
MAX_RSS_GROWTH_PCT = 5.0  # acceptance criterion of Phase 8


@dataclass(frozen=True, slots=True)
class HealthSample:
    at: datetime
    rss_mb: float
    threads: int
    display_fps: float
    inference_fps: float
    source: str


class HealthLog(QObject):
    def __init__(
        self,
        interval_s: float,
        display_fps: Callable[[], float],
        inference_fps: Callable[[], float],
        source: Callable[[], str],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._display_fps = display_fps
        self._inference_fps = inference_fps
        self._source = source
        self._process = psutil.Process()
        self._timer = QTimer(self)
        self._timer.setInterval(int(interval_s * 1000))
        self._timer.timeout.connect(self.write)

    def start(self) -> None:
        self._timer.start()

    def write(self) -> None:
        log.info(
            "Health: rss_mb=%.1f threads=%d display_fps=%.1f inference_fps=%.1f source=%s",
            self._process.memory_info().rss / 2**20,
            self._process.num_threads(),
            self._display_fps(),
            self._inference_fps(),
            self._source(),
        )


def parse_health(lines: Iterable[str], since: datetime | None = None) -> list[HealthSample]:
    samples = []
    for line in lines:
        match = HEALTH_PATTERN.match(line)
        if match is None:
            continue
        at = datetime.strptime(match["at"], "%Y-%m-%d %H:%M:%S")
        if since is not None and at < since:
            continue
        samples.append(
            HealthSample(
                at,
                float(match["rss"]),
                int(match["threads"]),
                float(match["display"]),
                float(match["inference"]),
                match["source"],
            )
        )
    return samples


@dataclass(frozen=True, slots=True)
class SoakSummary:
    samples: int
    hours: float
    rss_start_mb: float
    rss_end_mb: float
    rss_growth_pct: float
    threads_min: int
    threads_max: int
    display_fps_median: float
    inference_fps_median: float
    inference_fps_min: float

    @property
    def passed(self) -> bool:
        return self.rss_growth_pct < MAX_RSS_GROWTH_PCT


def summarize(samples: Sequence[HealthSample], warmup_min: float = 10.0) -> SoakSummary | None:
    """Memory growth = median RSS of the last tenth of the run vs. the first tenth after the
    warm-up (models, caches and Qt settle during the first minutes). Medians, so a single
    spike does not decide the verdict. None when there is nothing after the warm-up."""
    if not samples:
        return None
    start = samples[0].at
    steady = [s for s in samples if (s.at - start).total_seconds() >= warmup_min * 60]
    if not steady:
        return None
    window = max(1, len(steady) // 10)
    rss_start = statistics.median(s.rss_mb for s in steady[:window])
    rss_end = statistics.median(s.rss_mb for s in steady[-window:])
    threads = [s.threads for s in steady]
    inference = [s.inference_fps for s in steady]
    return SoakSummary(
        samples=len(steady),
        hours=(steady[-1].at - start).total_seconds() / 3600,
        rss_start_mb=rss_start,
        rss_end_mb=rss_end,
        rss_growth_pct=(rss_end - rss_start) / rss_start * 100,
        threads_min=min(threads),
        threads_max=max(threads),
        display_fps_median=statistics.median(s.display_fps for s in steady),
        inference_fps_median=statistics.median(inference),
        inference_fps_min=min(inference),
    )
