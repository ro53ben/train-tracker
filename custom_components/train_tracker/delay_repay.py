"""Persistent delay repay logbook for Train Tracker."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

_STORAGE_KEY = "train_tracker.delay_repay"
_STORAGE_VERSION = 1
DELAY_REPAY_THRESHOLD_MIN = 15
_MAX_ENTRIES = 365


def _store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    return Store(hass, _STORAGE_VERSION, _STORAGE_KEY)


async def async_load_delay_repay_log(hass: HomeAssistant) -> list[dict[str, Any]]:
    data = await _store(hass).async_load()
    if not data or not isinstance(data, dict):
        return []
    return list(data.get("entries", []))


async def async_add_delay_repay_entry(
    hass: HomeAssistant,
    *,
    commuter_name: str,
    entry_id: str,
    direction: str,
    origin_crs: str,
    destination_crs: str,
    origin_name: str = "",
    destination_name: str = "",
    route_label: str,
    planned_departure: str | None,
    planned_arrival: str | None,
    actual_arrival_dt: datetime,
    delay_minutes: int,
) -> None:
    """Append a claimable delay repay entry if the journey was 15+ minutes late."""
    if delay_minutes < DELAY_REPAY_THRESHOLD_MIN:
        return
    store = _store(hass)
    data = await store.async_load()
    if not data or not isinstance(data, dict):
        data = {"entries": []}

    new_entry: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "commuter_name": commuter_name,
        "entry_id": entry_id,
        "direction": direction,
        "origin_crs": origin_crs,
        "destination_crs": destination_crs,
        "origin_name": origin_name or origin_crs,
        "destination_name": destination_name or destination_crs,
        "route_label": route_label,
        "planned_departure": planned_departure,
        "planned_arrival": planned_arrival,
        "actual_arrival": actual_arrival_dt.strftime("%H:%M"),
        "date": actual_arrival_dt.strftime("%Y-%m-%d"),
        "delay_minutes": delay_minutes,
        "claimed": False,
    }

    entries: list[dict[str, Any]] = list(data.get("entries", []))
    entries.append(new_entry)
    if len(entries) > _MAX_ENTRIES:
        entries = entries[-_MAX_ENTRIES:]

    await store.async_save({"entries": entries})


async def async_mark_delay_repay_claimed(
    hass: HomeAssistant,
    *,
    delay_id: str,
    claimed: bool,
) -> list[dict[str, Any]]:
    """Toggle the claimed status of an entry. Returns the updated full entry list."""
    store = _store(hass)
    data = await store.async_load()
    if not data or not isinstance(data, dict):
        return []
    entries: list[dict[str, Any]] = list(data.get("entries", []))
    for entry in entries:
        if entry.get("id") == delay_id:
            entry["claimed"] = claimed
            break
    await store.async_save({"entries": entries})
    return entries
