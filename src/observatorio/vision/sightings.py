"""Daily sightings list without duplicates (RF-05 temporal persistence).

A sighting is a *presence episode* of one species:
- It starts when a tracked detection of the species appears after the species has been
  absent for at least ``cooldown_min`` (requiring a track id filters one-frame false
  positives, since the tracker only confirms objects seen over several frames).
- While the species keeps being seen, the same sighting is updated (``last_seen``,
  ``max_count``). A bird perched for an hour, or re-identified by the tracker after a
  PTZ move, therefore never creates duplicates.

Pure logic with an injectable clock; persisted to SQLite in Phase 3.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from observatorio.vision.detector import Detection


@dataclass(slots=True)
class Sighting:
    class_name: str
    first_seen: datetime
    last_seen: datetime
    max_count: int
    best_conf: float
    id: int | None = None  # set once persisted


class SightingStore(Protocol):
    """Persistence port (implemented by ``data.repositories.SightingRepository``)."""

    def save(self, sighting: Sighting) -> None: ...

    def for_day(self, day: date) -> list[Sighting]: ...


class SightingRegistry:
    def __init__(self, cooldown_min: float, clock: Callable[[], datetime] = datetime.now) -> None:
        self._cooldown = timedelta(minutes=cooldown_min)
        self._clock = clock
        self._open: dict[str, Sighting] = {}
        self._sightings: list[Sighting] = []

    def restore(self, sightings: Iterable[Sighting]) -> None:
        """Reload persisted sightings (app restart): the latest episode of each species is
        reopened, so a bird still on screen after the restart is not counted twice."""
        for sighting in sorted(sightings, key=lambda s: s.first_seen):
            self._sightings.append(sighting)
            self._open[sighting.class_name] = sighting

    def update(self, detections: Iterable[Detection]) -> list[Sighting]:
        """Feed one frame of detections; returns the sightings created or changed."""
        now = self._clock()
        by_class: dict[str, list[Detection]] = {}
        for detection in detections:
            by_class.setdefault(detection.class_name, []).append(detection)

        changed: list[Sighting] = []
        for class_name, found in by_class.items():
            count = len(found)
            best_conf = max(d.conf for d in found)
            current = self._open.get(class_name)
            if current is not None and now - current.last_seen < self._cooldown:
                grew = count > current.max_count
                current.last_seen = now
                current.max_count = max(current.max_count, count)
                current.best_conf = max(current.best_conf, best_conf)
                if grew:
                    changed.append(current)
            elif any(d.track_id is not None for d in found):
                sighting = Sighting(class_name, now, now, count, best_conf)
                self._open[class_name] = sighting
                self._sightings.append(sighting)
                changed.append(sighting)
        return changed

    def today(self) -> list[Sighting]:
        """Today's sightings, newest first. Older days are dropped to bound memory."""
        today = self._clock().date()
        self._sightings = [s for s in self._sightings if s.first_seen.date() == today]
        return sorted(self._sightings, key=lambda s: s.first_seen, reverse=True)
