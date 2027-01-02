"""Learns how long each train usually is, as the live feed only gives today's length."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .models import TrainService

_DATA_KEY = f"{DOMAIN}_train_lengths"
_MIN_DAYS = 3  # days a train must have been seen on before its usual length is trusted
_KEEP_DAYS = 8
_FORGET_AFTER = timedelta(days=60)


def _train_key(service: TrainService, now: datetime) -> str:
    """Identify the same timetabled train from one day to the next."""
    day_type = {5: "sat", 6: "sun"}.get(now.weekday(), "weekday")
    return f"{service.board_crs}|{service.std}|{service.destination_crs}|{day_type}"


class TrainLengths:
    """Coach counts seen per train, shared by every commuter."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, dict[str, int]]] = Store(hass, 1, _DATA_KEY)
        self._seen: dict[str, dict[str, int]] | None = None

    async def async_observe(self, services: Iterable[TrainService], now: datetime) -> None:
        """Record today's lengths, and set each service's usual length."""
        if self._seen is None:
            stored = await self._store.async_load() or {}
            if self._seen is None:  # another commuter may have loaded it meanwhile
                self._seen = stored

        today = now.date().isoformat()
        changed = False
        for service in services:
            if not service.coaches or not service.std:
                continue
            key = _train_key(service, now)
            days = self._seen.setdefault(key, {})
            earlier = Counter(coaches for day, coaches in days.items() if day != today)
            if sum(earlier.values()) >= _MIN_DAYS:
                # The commonest length, taking the longer one in a tie
                service.usual_coaches = max(earlier, key=lambda c: (earlier[c], c))
            if days.get(today) != service.coaches:
                days[today] = service.coaches
                for day in sorted(days)[:-_KEEP_DAYS]:
                    del days[day]
                changed = True

        if changed:
            cutoff = (now - _FORGET_AFTER).date().isoformat()
            self._seen = {key: days for key, days in self._seen.items() if max(days) >= cutoff}
            await self._store.async_save(self._seen)


    async def async_snapshot(self) -> list[dict[str, Any]]:
        """Read-only summary of what has been learnt, for the Learning tab."""
        if self._seen is None:
            self._seen = await self._store.async_load() or {}
        rows: list[dict[str, Any]] = []
        for key, days in sorted(self._seen.items()):
            board, std, destination, day_type = key.split("|")
            counts = Counter(days.values())
            usual = max(counts, key=lambda c: (counts[c], c)) if len(days) >= _MIN_DAYS else None
            rows.append(
                {
                    "train": f"{board} {std} to {destination}",
                    "day_type": day_type,
                    "days_seen": len(days),
                    "usual_coaches": usual,
                    "history": dict(sorted(days.items())),
                }
            )
        return rows


def get_train_lengths(hass: HomeAssistant) -> TrainLengths:
    if _DATA_KEY not in hass.data:
        hass.data[_DATA_KEY] = TrainLengths(hass)
    return hass.data[_DATA_KEY]
