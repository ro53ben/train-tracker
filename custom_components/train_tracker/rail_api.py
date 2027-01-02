"""Async client for UK Rail Data Marketplace Darwin REST APIs (LDBSVWS Staff & LDBWS Public)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import aiohttp

from .const import (
    DEFAULT_DEPARTURES_URL,
    DEFAULT_SERVICE_DETAILS_URL,
    USER_AGENT,
)
from .models import Association, CallingPoint, TrainService
from .routing import diff_minutes

_LOGGER = logging.getLogger(__name__)

# How far past each arrival to look for onward trains, as a later one can get there first
_ONWARD_CHOICE_MIN = 30


def _now_uk() -> datetime:
    try:
        return datetime.now(ZoneInfo("Europe/London"))
    except ZoneInfoNotFoundError:
        return datetime.now()


def target_hhmm_to_ldbsvws_time(
    target_hhmm: str | None,
    *,
    now: datetime | None = None,
    lead_minutes: int = 3,
) -> str:
    """Build an LDBSVWS 'YYYYMMDDTHHMMSS' timestamp anchored just before target_hhmm.

    Handles midnight wrap-around relative to `now` (e.g. at 23:55 looking up 00:10,
    or at 00:10 looking up 23:55).
    """
    ref = now or _now_uk()
    if not target_hhmm or ":" not in target_hhmm:
        return ref.strftime("%Y%m%dT%H%M%S")
    try:
        hour_s, min_s = target_hhmm.strip().split(":", 1)
        hour, minute = int(hour_s), int(min_s)
        candidate = ref.replace(hour=hour, minute=minute, second=0, microsecond=0)
    except (ValueError, TypeError):
        return ref.strftime("%Y%m%dT%H%M%S")

    delta_hours = (candidate - ref).total_seconds() / 3600.0
    if delta_hours < -12:
        candidate += timedelta(days=1)
    elif delta_hours > 12:
        candidate -= timedelta(days=1)

    anchored = candidate - timedelta(minutes=lead_minutes)
    return anchored.strftime("%Y%m%dT%H%M%S")


class RailApiError(Exception):
    """Base error for Rail Data Marketplace API failures."""


class RailApiAuthError(RailApiError):
    """Raised on 401/403 authentication or subscription errors."""


def _iso_to_hhmm(val: Any) -> str | None:
    """Convert ISO datetime ('2026-12-30T17:22:11') or 'HH:MM' to 'HH:MM'."""
    if not val or not isinstance(val, str):
        return None
    s = val.strip()
    if "T" in s:
        time_part = s.split("T", 1)[1]
        if len(time_part) >= 5 and time_part[2] == ":":
            return time_part[:5]
    return s


def _normalize_reason(val: Any) -> str | None:
    """Normalize Darwin delay/cancel reason (string or LDBSVWS reason object).

    The Staff LDBSVWS returns delayReason as a complex type with a numeric reason
    code (zeep exposes it as {'near': bool, 'Value': int}) rather than a plain string.
    """
    if not val:
        return None
    if isinstance(val, str):
        return val.strip() or None
    if isinstance(val, dict):
        # Human-readable text (non-staff endpoint)
        if val.get("text"):
            return str(val["text"]).strip() or None
        # zeep Staff LDBSVWS: {'near': bool, 'Value': <reason_code>}
        code = val.get("Value") or val.get("value") or val.get("_value_1")
        if code is not None:
            return f"Delay code {code}"
    return None


def _compute_lateness_sec(
    *,
    std_raw: Any = None,
    atd_raw: Any = None,
    sta_raw: Any = None,
    ata_raw: Any = None,
    lateness_raw: Any = None,
    st_hhmm: str | None = None,
    at_hhmm: str | None = None,
) -> int | None:
    """Compute signed lateness in seconds vs schedule (actual - scheduled)."""
    for sched_s, actual_s in ((std_raw, atd_raw), (sta_raw, ata_raw)):
        if (
            isinstance(sched_s, str)
            and isinstance(actual_s, str)
            and "T" in sched_s
            and "T" in actual_s
        ):
            try:
                dt_s = datetime.fromisoformat(sched_s)
                dt_a = datetime.fromisoformat(actual_s)
                return int(round((dt_a - dt_s).total_seconds()))
            except ValueError:
                pass

    if lateness_raw is not None:
        try:
            return int(lateness_raw)
        except (ValueError, TypeError):
            pass

    if at_hhmm == "On time":
        return 0
    if st_hhmm and at_hhmm and ":" in st_hhmm and ":" in at_hhmm:
        d_min = diff_minutes(st_hhmm, at_hhmm)
        if d_min is not None:
            return d_min * 60

    return None


def _extract_coaches(item: dict[str, Any] | None) -> int | None:
    if not item or not isinstance(item, dict):
        return None
    raw_len = item.get("length")
    if isinstance(raw_len, (int, str)):
        try:
            n = int(raw_len)
            if n > 0:
                return n
        except ValueError:
            pass
    formation = item.get("formation")
    if isinstance(formation, dict):
        coaches = formation.get("coaches")
        if isinstance(coaches, list) and len(coaches) > 0:
            return len(coaches)
        if isinstance(coaches, dict):
            c_list = coaches.get("coach")
            if isinstance(c_list, list) and len(c_list) > 0:
                return len(c_list)
    return None


class RailDataClient:
    """Async REST client supporting both LDBSVWS (Staff) and LDBWS (Public) boards."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        departures_api_key: str,
        service_details_api_key: str = "",
        departures_url: str = DEFAULT_DEPARTURES_URL,
        service_details_url: str = DEFAULT_SERVICE_DETAILS_URL,
        timeout_sec: int = 12,
    ) -> None:
        self._session = session
        self._departures_key = departures_api_key.strip()
        self._service_details_key = service_details_api_key.strip()
        self._departures_url = departures_url.rstrip("/")
        self._service_details_url = service_details_url.rstrip("/")
        self._timeout = aiohttp.ClientTimeout(total=timeout_sec)

    @property
    def is_staff_version(self) -> bool:
        """True when configured against an LDBSVWS (Staff Version) endpoint."""
        return "LDBSVWS" in self._departures_url.upper()

    @property
    def has_service_details_key(self) -> bool:
        """Return True if a Service Details API key is configured."""
        return bool(self._service_details_key)

    async def _get_json(
        self,
        url: str,
        api_key: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        headers = {
            "x-apikey": api_key,
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        try:
            async with self._session.get(
                url,
                headers=headers,
                params=params,
                timeout=self._timeout,
            ) as resp:
                if resp.status in (401, 403):
                    body = await resp.text()
                    raise RailApiAuthError(
                        f"Rail Data API auth failed ({resp.status}): {body[:200]}"
                    )
                if resp.status >= 400:
                    body = await resp.text()
                    raise RailApiError(
                        f"Rail Data API HTTP {resp.status} for {url}: {body[:200]}"
                    )
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise RailApiError(f"Rail Data API request failed: {err}") from err

    async def async_validate_connection(self, crs: str = "WAT") -> bool:
        """Verify the departures API key works by requesting 1 row for a station."""
        await self.async_get_departures(crs=crs, num_rows=1, time_window=60)
        return True

    async def async_get_departures(
        self,
        crs: str,
        filter_crs: str | None = None,
        filter_type: str = "to",
        num_rows: int = 20,
        time_offset: int = 0,
        time_window: int = 120,
    ) -> list[TrainService]:
        """Fetch live departures with calling points from a station."""
        station = crs.upper()

        if self.is_staff_version:
            board_time = _now_uk() + timedelta(minutes=time_offset)
            endpoint = (
                "GetArrDepBoardWithDetails"
                if "arr" in self._departures_url.lower()
                else "GetDepBoardWithDetails"
            )
            url = f"{self._departures_url}/{endpoint}/{station}/{board_time:%Y%m%dT%H%M%S}"
            # LDBSVWS GetArrDepBoardWithDetails supports up to 10 rows per call
            params: dict[str, Any] = {
                "numRows": min(num_rows, 10),
                "timeWindow": min(time_window, 120),
                "services": "P",
                "getNonPassengerServices": "false",
            }
            if filter_crs:
                params["filterCRS"] = filter_crs.upper()
                params["filterType"] = filter_type
            payload = await self._get_json(url, self._departures_key, params=params)
            return parse_staff_board(payload, board_crs=station)

        url = f"{self._departures_url}/GetDepBoardWithDetails/{station}"
        params = {
            "numRows": num_rows,
            "timeOffset": min(time_offset, 119),  # the most this API allows
            "timeWindow": time_window,
        }
        if filter_crs:
            params["filterCrs"] = filter_crs.upper()
            params["filterType"] = filter_type

        payload = await self._get_json(url, self._departures_key, params=params)
        return parse_departure_board(payload, board_crs=station)

    async def async_get_next_departures(
        self, crs: str, to_crs: str | None = None
    ) -> list[TrainService]:
        """Return the next trains from any station, for the Live Trains tab."""
        services = await self.async_get_departures(crs, filter_crs=to_crs, num_rows=10)
        # Each call returns at most 10 rows and arrivals count towards them, so a terminus like
        # Waterloo gives only about five departures. If they're all soon, get the next page too.
        if services and len(services) < 10:
            offset = diff_minutes(f"{_now_uk():%H:%M}", services[-1].std)
            if offset is not None and 0 < offset < 30:
                later = await self.async_get_departures(
                    crs, filter_crs=to_crs, num_rows=10, time_offset=offset
                )
                seen = {svc.service_id for svc in services}
                services += [svc for svc in later if svc.service_id not in seen]
        return services

    async def async_get_legs(
        self, origin: str, via: str, destination: str
    ) -> tuple[list[TrainService], list[TrainService]]:
        """Return the trains from origin to an interchange, and from there to the destination.

        Each call returns at most 10 rows, which from Woking to Waterloo is about 40 minutes'
        worth, so onward trains are looked up from when the trains from origin get there.
        """
        to_via = await self.async_get_departures(origin, filter_crs=via, num_rows=10)
        now = f"{_now_uk():%H:%M}"
        stops = [svc.calling_point_after_board(via) for svc in to_via]
        offsets = [diff_minutes(now, stop.effective_time_str) for stop in stops if stop]

        onward: dict[str, TrainService] = {}
        seen_until = -1
        for arrival in sorted(max(0, offset) for offset in offsets if offset is not None):
            if seen_until >= arrival + _ONWARD_CHOICE_MIN:
                continue
            try:
                board = await self.async_get_departures(
                    via, filter_crs=destination, num_rows=10, time_offset=arrival
                )
            except RailApiError:
                if not onward:
                    raise
                break  # the trains found so far are still worth showing
            new = {svc.service_id: svc for svc in board if svc.service_id not in onward}
            if not new:
                break  # no more trains tonight
            onward.update(new)
            seen_until = diff_minutes(now, board[-1].std) or 0
        return to_via, list(onward.values())

    async def async_find_service_on_board(
        self,
        crs: str,
        service_id: str,
        *,
        target_time_hhmm: str | None = None,
        filter_crs: str | None = None,
        time_window: int = 120,
    ) -> TrainService | None:
        """Look up a specific in-flight service (by RID / serviceID) on a downstream board.

        Anchors the LDBSVWS query time just before the train's scheduled time at `crs`
        so busy mainline stations (e.g. WYB) never push the train past the 10-row limit,
        and recent passed trains remain queryable to confirm arrival.
        """
        if not crs or not service_id:
            return None
        station = crs.upper()
        if self.is_staff_version:
            board_time = target_hhmm_to_ldbsvws_time(target_time_hhmm)
            endpoint = (
                "GetArrDepBoardWithDetails"
                if "arr" in self._departures_url.lower()
                else "GetDepBoardWithDetails"
            )
            url = f"{self._departures_url}/{endpoint}/{station}/{board_time}"
            params: dict[str, Any] = {
                "numRows": 10,
                "timeWindow": min(time_window, 120),
                "services": "P",
                "getNonPassengerServices": "false",
            }
            if filter_crs and filter_crs.upper() != station:
                params["filterCRS"] = filter_crs.upper()
                params["filterType"] = "to"
            try:
                payload = await self._get_json(url, self._departures_key, params=params)
            except RailApiError as err:
                _LOGGER.debug(
                    "Staff board lookup at %s failed for %s: %s", station, service_id, err
                )
                return None
            found = find_staff_service_by_rid(payload, board_crs=station, rid=service_id)
            if found is not None or not filter_crs:
                return found

            # Retry once without filterCRS in case the train's destination was truncated/altered
            params.pop("filterCRS", None)
            params.pop("filterType", None)
            try:
                payload = await self._get_json(url, self._departures_key, params=params)
            except RailApiError:
                return None
            return find_staff_service_by_rid(payload, board_crs=station, rid=service_id)

        # Public LDBWS fallback
        try:
            services = await self.async_get_departures(
                station, num_rows=20, time_window=time_window
            )
        except RailApiError:
            return None
        for svc in services:
            if svc.service_id == service_id:
                return svc
        return None

    async def async_get_service_details(
        self,
        service_id: str,
        *,
        board_crs: str = "",
    ) -> TrainService | None:
        """Fetch full live details for a single service ID / RID."""
        if not self._service_details_key or not service_id:
            return None
        encoded_id = quote(service_id, safe="_-")
        if "LDBSVWS" in self._service_details_url.upper():
            url = f"{self._service_details_url}/GetServiceDetailsByRID/{encoded_id}"
        else:
            url = f"{self._service_details_url}/GetServiceDetails/{encoded_id}"
        try:
            payload = await self._get_json(url, self._service_details_key)
        except RailApiError as err:
            _LOGGER.debug("GetServiceDetails failed for %s: %s", service_id, err)
            return None
        return parse_service_details(payload, service_id=service_id, board_crs=board_crs)


_LINK_CATEGORIES = frozenset({"Join", "Divide", "Linked-From", "Linked-To"})


def _extract_associations(raw_locations: list[Any]) -> list[Association]:
    """Darwin links to other services, at each location the service calls at."""
    links: list[Association] = []
    for loc in raw_locations:
        if not isinstance(loc, dict):
            continue
        at_crs = str(loc.get("crs") or "").upper()
        for item in loc.get("associations") or []:
            if not isinstance(item, dict):
                continue
            category = str(item.get("category") or "")
            rid = str(item.get("rid") or "")
            if category not in _LINK_CATEGORIES or not rid:
                continue
            links.append(
                Association(
                    category=category,
                    rid=rid,
                    headcode=str(item.get("trainid") or ""),
                    at_crs=at_crs,
                    is_cancelled=str(item.get("isCancelled", "")).lower() == "true",
                )
            )
    return links


def _extract_calling_points(
    raw_groups: Any,
    *,
    is_previous: bool,
) -> list[CallingPoint]:
    """Parse LDBWS previousCallingPoints or subsequentCallingPoints lists."""
    points: list[CallingPoint] = []
    if not raw_groups or not isinstance(raw_groups, list):
        return points

    first_group = raw_groups[0]
    if not isinstance(first_group, dict):
        return points
    raw_list = first_group.get("callingPoint") or []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        crs = str(item.get("crs") or "").upper()
        if not crs:
            continue
        is_cancelled = bool(item.get("isCancelled", False)) or (
            item.get("et") == "Cancelled" or item.get("at") == "Cancelled"
        )
        st = _iso_to_hhmm(item.get("st"))
        et = _iso_to_hhmm(item.get("et"))
        at = _iso_to_hhmm(item.get("at"))
        lateness_sec = (
            _compute_lateness_sec(st_hhmm=st, at_hhmm=str(item.get("at") or ""))
            if (is_previous or item.get("at"))
            else None
        )
        points.append(
            CallingPoint(
                crs=crs,
                location_name=str(item.get("locationName") or crs),
                st=st,
                et=et,
                at=at,
                lateness_sec=lateness_sec,
                is_cancelled=is_cancelled,
                is_previous=is_previous,
            )
        )
    return points


def _extract_staff_locations(
    raw_locations: Any,
    *,
    is_previous: bool,
) -> list[CallingPoint]:
    """Parse LDBSVWS previousLocations or subsequentLocations flat lists."""
    points: list[CallingPoint] = []
    if not raw_locations or not isinstance(raw_locations, list):
        return points

    for item in raw_locations:
        if not isinstance(item, dict):
            continue
        # Skip non-stopping passing points and operational-only locations without CRS
        if item.get("isPass") or item.get("isOperational"):
            continue
        crs = str(item.get("crs") or "").upper()
        if not crs:
            continue
        has_std = bool(item.get("std"))
        has_atd = bool(item.get("atd"))
        has_ata = bool(item.get("ata"))
        # If an intermediate stop (has std) has recorded arrival (ata) but not yet departure (atd),
        # the train is currently dwelling at the platform rather than having passed it.
        dwelling = has_std and has_ata and not has_atd
        passed = has_atd or (has_ata and not has_std)

        raw_st = item.get("std") if has_std else item.get("sta")
        st = _iso_to_hhmm(raw_st)
        et = _iso_to_hhmm(item.get("etd") if has_std else item.get("eta"))
        raw_at = item.get("atd") if has_atd else (item.get("ata") if not has_std else None)
        at = _iso_to_hhmm(raw_at)
        lateness_sec = (
            _compute_lateness_sec(
                std_raw=item.get("std"),
                atd_raw=item.get("atd"),
                sta_raw=item.get("sta") if not has_std else None,
                ata_raw=item.get("ata") if not has_std else None,
                lateness_raw=item.get("lateness") if passed else None,
                st_hhmm=st,
                at_hhmm=at,
            )
            if passed
            else None
        )
        is_cancelled = bool(item.get("isCancelled", False))
        points.append(
            CallingPoint(
                crs=crs,
                location_name=str(item.get("locationName") or crs),
                st=st,
                et=et,
                at=at,
                lateness_sec=lateness_sec,
                is_cancelled=is_cancelled,
                is_previous=passed,
                is_at_station=dwelling,
            )
        )
    return points


def _parse_staff_service_item(
    svc: dict[str, Any],
    *,
    board_crs: str,
    board_name: str,
    require_departure: bool = True,
) -> TrainService | None:
    """Parse a single LDBSVWS trainServices item into a TrainService."""
    std = _iso_to_hhmm(svc.get("std"))
    sta = _iso_to_hhmm(svc.get("sta"))
    if require_departure and not std:
        return None

    service_id = str(svc.get("rid") or svc.get("serviceID") or "")
    if not service_id:
        return None

    origin_list = svc.get("origin") or [{}]
    dest_list = svc.get("destination") or [{}]
    origin = origin_list[0] if origin_list else {}
    dest = dest_list[0] if dest_list else {}

    etd_raw = _iso_to_hhmm(svc.get("etd"))
    atd_raw = _iso_to_hhmm(svc.get("atd"))
    eta_raw = _iso_to_hhmm(svc.get("eta"))
    ata_raw = _iso_to_hhmm(svc.get("ata"))
    is_cancelled = bool(svc.get("isCancelled", False))
    dep_type = str(svc.get("departureType") or "")

    if is_cancelled:
        etd = "Cancelled"
    elif atd_raw:
        etd = atd_raw
    elif etd_raw and etd_raw != std:
        etd = etd_raw
    elif dep_type == "Delayed":
        etd = "Delayed"
    else:
        etd = "On time"

    has_board_std = bool(std)
    board_dwelling = has_board_std and bool(ata_raw) and not bool(atd_raw)
    board_passed = bool(atd_raw) or (bool(ata_raw) and not has_board_std)
    board_at = atd_raw if atd_raw else (ata_raw if not has_board_std else None)

    board_cp = CallingPoint(
        crs=board_crs.upper(),
        location_name=board_name,
        st=std or sta,
        et=etd_raw or eta_raw or std or sta,
        at=board_at,
        lateness_sec=(
            _compute_lateness_sec(
                std_raw=svc.get("std"),
                atd_raw=svc.get("atd"),
                sta_raw=svc.get("sta") if not has_board_std else None,
                ata_raw=svc.get("ata") if not has_board_std else None,
                lateness_raw=svc.get("lateness") if board_passed else None,
                st_hhmm=std or sta,
                at_hhmm=board_at,
            )
            if board_passed
            else None
        ),
        is_cancelled=is_cancelled,
        is_previous=board_passed,
        is_at_station=board_dwelling,
    )
    previous = _extract_staff_locations(svc.get("previousLocations"), is_previous=True)
    subsequent = _extract_staff_locations(svc.get("subsequentLocations"), is_previous=False)

    platform = svc.get("platform")
    if platform == "TBC" or svc.get("platformIsHidden"):
        platform = None

    return TrainService(
        service_id=service_id,
        origin_crs=str(origin.get("crs") or board_crs).upper(),
        origin_name=str(origin.get("locationName") or board_name),
        destination_crs=str(dest.get("crs") or "").upper(),
        destination_name=str(dest.get("locationName") or ""),
        std=std,
        etd=etd,
        sta=sta,
        eta=ata_raw or eta_raw,
        platform=str(platform) if platform is not None else None,
        coaches=_extract_coaches(svc),
        operator=str(svc.get("operator") or ""),
        rsid=svc.get("rsid") or svc.get("trainid"),
        is_cancelled=is_cancelled,
        delay_reason=_normalize_reason(svc.get("delayReason")),
        cancel_reason=_normalize_reason(svc.get("cancelReason")),
        calling_points=[*previous, board_cp, *subsequent],
        board_crs=board_crs.upper(),
    )


def find_staff_service_by_rid(
    payload: dict[str, Any],
    *,
    board_crs: str,
    rid: str,
) -> TrainService | None:
    """Find a specific train by RID on an LDBSVWS board (including terminating arrivals)."""
    raw_services = payload.get("trainServices") or []
    board_name = str(payload.get("locationName") or board_crs)
    for svc in raw_services:
        if not isinstance(svc, dict):
            continue
        if str(svc.get("rid") or svc.get("serviceID") or "") != rid:
            continue
        return _parse_staff_service_item(
            svc,
            board_crs=board_crs,
            board_name=board_name,
            require_departure=False,
        )
    return None


def parse_staff_board(
    payload: dict[str, Any],
    *,
    board_crs: str,
) -> list[TrainService]:
    """Parse an LDBSVWS GetArrDepBoardWithDetails / GetDepBoardWithDetails JSON response."""
    raw_services = payload.get("trainServices") or []
    board_name = str(payload.get("locationName") or board_crs)
    services: list[TrainService] = []

    for svc in raw_services:
        if not isinstance(svc, dict):
            continue
        parsed = _parse_staff_service_item(
            svc,
            board_crs=board_crs,
            board_name=board_name,
            require_departure=True,
        )
        if parsed is not None:
            services.append(parsed)

    return services


def parse_departure_board(
    payload: dict[str, Any],
    *,
    board_crs: str,
) -> list[TrainService]:
    """Parse a public LDBWS GetDepBoardWithDetails JSON response into TrainService models."""
    raw_services = payload.get("trainServices") or []
    board_name = str(payload.get("locationName") or board_crs)
    services: list[TrainService] = []

    for svc in raw_services:
        if not isinstance(svc, dict):
            continue
        service_id = str(svc.get("serviceID") or svc.get("serviceIdUrlSafe") or "")
        if not service_id:
            continue

        origin_list = svc.get("origin") or [{}]
        dest_list = svc.get("destination") or [{}]
        origin = origin_list[0] if origin_list else {}
        dest = dest_list[0] if dest_list else {}

        std = _iso_to_hhmm(svc.get("std"))
        etd = _iso_to_hhmm(svc.get("etd"))
        is_cancelled = bool(svc.get("isCancelled", False)) or etd == "Cancelled"

        board_cp = CallingPoint(
            crs=board_crs.upper(),
            location_name=board_name,
            st=std,
            et=etd if etd not in ("On time", None) else std,
            at=None,
            is_cancelled=is_cancelled,
            is_previous=False,
        )
        subsequent = _extract_calling_points(
            svc.get("subsequentCallingPoints"),
            is_previous=False,
        )
        previous = _extract_calling_points(
            svc.get("previousCallingPoints"),
            is_previous=True,
        )

        services.append(
            TrainService(
                service_id=service_id,
                origin_crs=str(origin.get("crs") or board_crs).upper(),
                origin_name=str(origin.get("locationName") or board_name),
                destination_crs=str(dest.get("crs") or "").upper(),
                destination_name=str(dest.get("locationName") or ""),
                std=std,
                etd=etd,
                sta=_iso_to_hhmm(svc.get("sta")),
                eta=_iso_to_hhmm(svc.get("eta")),
                platform=str(svc["platform"]) if svc.get("platform") is not None else None,
                coaches=_extract_coaches(svc),
                operator=str(svc.get("operator") or ""),
                rsid=svc.get("rsid"),
                is_cancelled=is_cancelled,
                delay_reason=_normalize_reason(svc.get("delayReason")),
                cancel_reason=_normalize_reason(svc.get("cancelReason")),
                calling_points=[*previous, board_cp, *subsequent],
                board_crs=board_crs.upper(),
            )
        )

    return services


def parse_service_details(
    payload: dict[str, Any],
    *,
    service_id: str,
    board_crs: str = "",
) -> TrainService | None:
    """Parse a GetServiceDetails (LDBWS) or GetServiceDetailsByRID (LDBSVWS) response."""
    if not payload or not isinstance(payload, dict):
        return None

    # Staff Version GetServiceDetailsByRID returns a flat 'locations' list
    if "locations" in payload and isinstance(payload["locations"], list):
        raw_locs = payload["locations"]
        all_points = _extract_staff_locations(raw_locs, is_previous=False)
        origin_cp = all_points[0] if all_points else CallingPoint("", "")
        dest_cp = all_points[-1] if all_points else CallingPoint("", "")

        target_board = board_crs.upper() if board_crs else origin_cp.crs
        board_raw: dict[str, Any] | None = None
        for item in raw_locs:
            if isinstance(item, dict) and str(item.get("crs") or "").upper() == target_board:
                board_raw = item
                break

        std = _iso_to_hhmm(board_raw.get("std")) if board_raw else origin_cp.st
        etd_raw = _iso_to_hhmm(board_raw.get("etd")) if board_raw else origin_cp.et
        atd_raw = _iso_to_hhmm(board_raw.get("atd")) if board_raw else origin_cp.at
        plat = board_raw.get("platform") if board_raw else None
        if plat == "TBC" or (board_raw and board_raw.get("platformIsHidden")):
            plat = None
        is_cancelled = bool(payload.get("isCancelled", False)) or bool(
            board_raw and board_raw.get("isCancelled", False)
        )
        if is_cancelled:
            etd = "Cancelled"
        elif atd_raw:
            etd = atd_raw
        elif etd_raw and std and etd_raw != std:
            etd = etd_raw
        else:
            etd = "On time"

        coaches = _extract_coaches(board_raw) or _extract_coaches(payload)
        if coaches is None:
            for loc in raw_locs:
                coaches = _extract_coaches(loc) if isinstance(loc, dict) else None
                if coaches is not None:
                    break

        service = TrainService(
            service_id=str(payload.get("rid") or service_id),
            origin_crs=origin_cp.crs,
            origin_name=origin_cp.location_name,
            destination_crs=dest_cp.crs,
            destination_name=dest_cp.location_name,
            std=std or origin_cp.st,
            etd=etd,
            sta=dest_cp.st,
            eta=dest_cp.at or dest_cp.et or dest_cp.st,
            platform=str(plat) if plat is not None else None,
            coaches=coaches,
            operator=str(payload.get("operator") or ""),
            rsid=payload.get("rsid") or payload.get("trainid"),
            is_cancelled=is_cancelled,
            delay_reason=_normalize_reason(payload.get("delayReason")),
            cancel_reason=_normalize_reason(payload.get("cancelReason")),
            calling_points=all_points,
            board_crs=target_board,
        )
        service.associations = _extract_associations(raw_locs)
        return service

    crs = str(payload.get("crs") or "").upper()
    loc_name = str(payload.get("locationName") or crs)
    std = _iso_to_hhmm(payload.get("std"))
    etd = _iso_to_hhmm(payload.get("etd"))
    atd = _iso_to_hhmm(payload.get("atd"))
    sta = _iso_to_hhmm(payload.get("sta"))
    eta = _iso_to_hhmm(payload.get("eta"))
    ata = _iso_to_hhmm(payload.get("ata"))
    is_cancelled = bool(payload.get("isCancelled", False)) or etd == "Cancelled"

    previous = _extract_calling_points(payload.get("previousCallingPoints"), is_previous=True)
    subsequent = _extract_calling_points(payload.get("subsequentCallingPoints"), is_previous=False)

    current_cp = CallingPoint(
        crs=crs,
        location_name=loc_name,
        st=std or sta,
        et=(etd if etd not in ("On time", None) else std)
        or (eta if eta not in ("On time", None) else sta),
        at=atd or ata,
        lateness_sec=(
            _compute_lateness_sec(
                std_raw=payload.get("std"),
                atd_raw=payload.get("atd"),
                sta_raw=payload.get("sta"),
                ata_raw=payload.get("ata"),
                st_hhmm=std or sta,
                at_hhmm=str(payload.get("atd") or payload.get("ata") or ""),
            )
            if (atd or ata)
            else None
        ),
        is_cancelled=is_cancelled,
        is_previous=bool(atd or ata),
    )

    all_points = [*previous, current_cp, *subsequent]
    origin_cp = all_points[0] if all_points else current_cp
    dest_cp = all_points[-1] if all_points else current_cp

    return TrainService(
        service_id=service_id,
        origin_crs=origin_cp.crs,
        origin_name=origin_cp.location_name,
        destination_crs=dest_cp.crs,
        destination_name=dest_cp.location_name,
        std=std,
        etd=atd or etd,
        sta=sta,
        eta=ata or eta,
        platform=str(payload["platform"]) if payload.get("platform") is not None else None,
        coaches=_extract_coaches(payload),
        operator=str(payload.get("operator") or ""),
        rsid=payload.get("rsid"),
        is_cancelled=is_cancelled,
        delay_reason=_normalize_reason(payload.get("delayReason")),
        cancel_reason=_normalize_reason(payload.get("cancelReason")),
        calling_points=all_points,
        board_crs=crs,
    )
