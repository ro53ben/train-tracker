"""Finds the earlier working that feeds an evening train, from Darwin associations."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .models import InboundLink, TrainService

_LOG_KEY = f"{DOMAIN}_inbound_log"
_KEEP_DAYS = 8
WATCHED_MINUTES = ("20", "50")  # xx20 and xx50 departures
WATCHED_FROM_HOUR = 17  # evening only
# Darwin links where another working arrives to form this train. The meaning of
# Linked-From is unconfirmed against live data, so each link keeps its category.
INBOUND_CATEGORIES = frozenset({"Join", "Linked-From"})


class _DetailsSource(Protocol):
    async def async_get_service_details(
        self, service_id: str, *, board_crs: str = ""
    ) -> TrainService | None: ...


def _is_watched(service: TrainService, origin_crs: str, via_crs: str) -> bool:
    """Evening xx20/xx50 departures from the origin to the interchange."""
    if not service.std or service.board_crs != origin_crs or service.destination_crs != via_crs:
        return False
    hour, minute = service.std.split(":")
    return int(hour) >= WATCHED_FROM_HOUR and minute in WATCHED_MINUTES


class InboundFinder:
    """Attaches the inbound working to watched departures, looking each one up once a day."""

    def __init__(self, client: _DetailsSource, log: InboundLog | None = None) -> None:
        self._client = client
        self._log = log
        self._day: str | None = None
        self._cache: dict[str, InboundLink | None] = {}

    async def async_attach(
        self,
        services: list[TrainService],
        *,
        origin_crs: str,
        via_crs: str,
        now: datetime,
    ) -> None:
        day = now.date().isoformat()
        if day != self._day:
            self._day = day
            self._cache.clear()

        for service in services:
            if not _is_watched(service, origin_crs, via_crs):
                continue
            if service.service_id not in self._cache:
                self._cache[service.service_id] = await self._async_resolve(service, origin_crs)
            service.inbound = self._cache[service.service_id]
            if self._log is not None:
                await self._log.async_record(now, service, service.inbound)

    async def _async_resolve(self, service: TrainService, origin_crs: str) -> InboundLink | None:
        details = await self._client.async_get_service_details(
            service.service_id, board_crs=origin_crs
        )
        if details is None:
            return None
        link = next(
            (
                a
                for a in details.associations
                if a.at_crs == origin_crs
                and a.category in INBOUND_CATEGORIES
                and not a.is_cancelled
            ),
            None,
        )
        if link is None:
            return None

        inbound: Any = await self._client.async_get_service_details(link.rid, board_crs=origin_crs)
        point = next(
            (cp for cp in (inbound.calling_points if inbound else []) if cp.crs == link.at_crs),
            None,
        )
        return InboundLink(
            category=link.category,
            headcode=link.headcode or (inbound.rsid or "" if inbound else ""),
            origin_name=inbound.origin_name if inbound else "",
            at_crs=link.at_crs,
            scheduled=point.st if point else None,
            expected=(point.at or point.et) if point else None,
            lateness_sec=point.lateness_sec if point else None,
            is_cancelled=bool(inbound and inbound.is_cancelled),
        )


class InboundLog:
    """Each day's inbound result for every watched train, shared by every commuter."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, dict[str, dict[str, Any]]]] = Store(hass, 1, _LOG_KEY)
        self._data: dict[str, dict[str, dict[str, Any]]] | None = None

    async def _async_data(self) -> dict[str, dict[str, dict[str, Any]]]:
        if self._data is None:
            self._data = await self._store.async_load() or {}
        return self._data

    async def async_record(
        self, now: datetime, service: TrainService, link: InboundLink | None
    ) -> None:
        """Keep each watched train's first result of the day, so restarts don't overwrite it."""
        data = await self._async_data()
        day = now.date().isoformat()
        trains = data.setdefault(day, {})
        key = f"{service.origin_crs}|{service.std}|{service.destination_crs}"
        if key in trains:
            return
        trains[key] = {
            "train": f"{service.origin_crs} {service.std} to {service.destination_crs}",
            "inbound": link.to_dict() if link else None,
            "checked_at": now.strftime("%H:%M"),
        }
        for old in sorted(data)[:-_KEEP_DAYS]:
            del data[old]
        await self._store.async_save(data)

    async def async_snapshot(self) -> list[dict[str, Any]]:
        """Newest day first, for the Learning tab."""
        data = await self._async_data()
        return [
            {
                "date": day,
                "trains": sorted(data[day].values(), key=lambda t: t["checked_at"]),
            }
            for day in sorted(data, reverse=True)
        ]


def get_inbound_log(hass: HomeAssistant) -> InboundLog:
    if _LOG_KEY not in hass.data:
        hass.data[_LOG_KEY] = InboundLog(hass)
    return hass.data[_LOG_KEY]
