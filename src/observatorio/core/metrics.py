"""Lightweight runtime metrics (frame rates for the debug HUD and the logs)."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable


class RateMeter:
    """Events per second over a sliding time window."""

    def __init__(self, window_s: float = 2.0, clock: Callable[[], float] = time.monotonic) -> None:
        self._window_s = window_s
        self._clock = clock
        self._ticks: deque[float] = deque()

    def tick(self) -> None:
        self._ticks.append(self._clock())
        self._trim()

    def rate(self) -> float:
        self._trim()
        if len(self._ticks) < 2:
            return 0.0
        span = self._ticks[-1] - self._ticks[0]
        return (len(self._ticks) - 1) / span if span > 0 else 0.0

    def _trim(self) -> None:
        limit = self._clock() - self._window_s
        while self._ticks and self._ticks[0] < limit:
            self._ticks.popleft()
