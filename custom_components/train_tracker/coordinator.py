"""Adaptive DataUpdateCoordinator for Train Tracker."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api_store import get_cached_api_keys
from .const import (
    ACTION_CONNECTION_MADE,
    ACTION_CONNECTION_MISSED,
    ACTION_END_JOURNEY,
    ACTION_NOT_TRAVELLING,
    ACTION_SELECT_PREFIX,
    ACTION_STOP_AT_INTERCHANGE,
    CONF_APPROACH_RADIUS_M,
    CONF_COMMUTER_NAME,
    CONF_COMMUTER_NOTIFY_SERVICE,
    CONF_DELAY_ALERT_MIN,
    CONF_DEPARTURES_API_KEY,
    CONF_DEPARTURES_URL,
    CONF_DOOR_CLOSE_SEC,
    CONF_EVENING_END_HOUR,
    CONF_EVENING_START_HOUR,
    CONF_FALLBACK_VIA,
    CONF_HOME_STATION,
    CONF_MIN_CHANGE_SEC,
    CONF_MORNING_END_HOUR,
    CONF_MORNING_START_HOUR,
    CONF_PARTNER_NOTIFY_SERVICE,
    CONF_PRIMARY_VIA,
    CONF_RESPONSE_TIMEOUT_MIN,
    CONF_SERVICE_DETAILS_API_KEY,
    CONF_SERVICE_DETAILS_URL,
    CONF_SHORT_FORM_COACHES,
    CONF_TRACKER_ENTITY,
    CONF_WORK_STATION,
    DEFAULT_APPROACH_RADIUS_M,
    DEFAULT_COMMUTER_NAME,
    DEFAULT_DELAY_ALERT_MIN,
    DEFAULT_DEPARTURES_URL,
    DEFAULT_DOOR_CLOSE_SEC,
    DEFAULT_EVENING_END_HOUR,
    DEFAULT_EVENING_START_HOUR,
    DEFAULT_HOME_STATION,
    DEFAULT_MIN_CHANGE_SEC,
    DEFAULT_MORNING_END_HOUR,
    DEFAULT_MORNING_START_HOUR,
    DEFAULT_RESPONSE_TIMEOUT_MIN,
    DEFAULT_SERVICE_DETAILS_URL,
    DEFAULT_SHORT_FORM_COACHES,
    DEFAULT_WORK_STATION,
    DIRECTION_HOMEBOUND,
    DIRECTION_OUTBOUND,
    DOMAIN,
    LOCK_CONFIRMED,
    POLL_ACTIVE_SEC,
    POLL_AWAITING_PLATFORM_SEC,
    POLL_COMMUTE_WINDOW_SEC,
    POLL_IDLE_SEC,
    STATE_ARRIVED,
    STATE_AWAITING_CONFIRMATION,
    STATE_IDLE,
    STATE_TRACKING,
    parse_action_id,
    station_name,
)
from .delay_repay import async_add_delay_repay_entry
from .journey import JourneyEngine, NotificationEvent
from .models import GpsFix, JourneyOption, JourneyState, RouteRecommendation, TrainService
from .notifications import NotificationDispatcher
from .rail_api import RailApiError, RailDataClient
from .routing import build_route_recommendation

_LOGGER = logging.getLogger(__name__)


def resolve_shared_api_keys(
    hass: HomeAssistant,
    entry: ConfigEntry | None = None,
) -> tuple[str, str, str, str]:
    """Return (dep_key, svc_key, dep_url, svc_url) from global API store (or legacy entries)."""
    cached = get_cached_api_keys(hass)
    dep_key = str(cached.get(CONF_DEPARTURES_API_KEY) or "").strip()
    svc_key = str(cached.get(CONF_SERVICE_DETAILS_API_KEY) or "").strip()
    dep_url = str(cached.get(CONF_DEPARTURES_URL) or DEFAULT_DEPARTURES_URL).strip()
    svc_url = str(cached.get(CONF_SERVICE_DETAILS_URL) or DEFAULT_SERVICE_DETAILS_URL).strip()

    if entry is not None:
        cfg = {**entry.data, **entry.options}
        dep_key = dep_key or str(cfg.get(CONF_DEPARTURES_API_KEY) or "").strip()
        svc_key = svc_key or str(cfg.get(CONF_SERVICE_DETAILS_API_KEY) or "").strip()

    for other in hass.config_entries.async_entries(DOMAIN):
        if dep_key and svc_key:
            break
        other_cfg = {**other.data, **other.options}
        if not dep_key:
            dep_key = str(other_cfg.get(CONF_DEPARTURES_API_KEY) or "").strip()
        if not svc_key:
            svc_key = str(other_cfg.get(CONF_SERVICE_DETAILS_API_KEY) or "").strip()

    return dep_key, svc_key, dep_url, svc_url


class TrainTrackerCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinates live rail data, GPS approach detection, journey tracking, and alerts."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        cfg = {**entry.data, **entry.options}

        self.commuter_name: str = str(
            cfg.get(CONF_COMMUTER_NAME) or DEFAULT_COMMUTER_NAME
        ).strip()
        self.home_station: str = (
            str(cfg.get(CONF_HOME_STATION, DEFAULT_HOME_STATION)).strip().upper()
        )
        self.work_station: str = (
            str(cfg.get(CONF_WORK_STATION, DEFAULT_WORK_STATION)).strip().upper()
        )
        self.primary_via: str = str(cfg.get(CONF_PRIMARY_VIA) or "").strip().upper()
        self.fallback_via: str = str(cfg.get(CONF_FALLBACK_VIA) or "").strip().upper()
        self.tracker_entity: str = cfg.get(CONF_TRACKER_ENTITY, "")
        self.min_change_sec: int = int(cfg.get(CONF_MIN_CHANGE_SEC, DEFAULT_MIN_CHANGE_SEC))
        self.door_close_sec: int = int(cfg.get(CONF_DOOR_CLOSE_SEC, DEFAULT_DOOR_CLOSE_SEC))
        self.short_form_coaches: int = int(
            cfg.get(CONF_SHORT_FORM_COACHES, DEFAULT_SHORT_FORM_COACHES)
        )
        self.morning_start_hour: int = int(
            cfg.get(CONF_MORNING_START_HOUR, DEFAULT_MORNING_START_HOUR)
        )
        self.morning_end_hour: int = int(cfg.get(CONF_MORNING_END_HOUR, DEFAULT_MORNING_END_HOUR))
        self.evening_start_hour: int = int(
            cfg.get(CONF_EVENING_START_HOUR, DEFAULT_EVENING_START_HOUR)
        )
        self.evening_end_hour: int = int(cfg.get(CONF_EVENING_END_HOUR, DEFAULT_EVENING_END_HOUR))

        dep_key, svc_key, dep_url, svc_url = resolve_shared_api_keys(hass, entry)
        session = async_get_clientsession(hass)
        self.client = RailDataClient(
            session=session,
            departures_api_key=dep_key,
            service_details_api_key=svc_key,
            departures_url=dep_url,
            service_details_url=svc_url,
        )

        self.engine = JourneyEngine(
            commuter_name=self.commuter_name,
            home_station=self.home_station,
            work_station=self.work_station,
            primary_via=self.primary_via,
            fallback_via=self.fallback_via,
            approach_radius_m=int(cfg.get(CONF_APPROACH_RADIUS_M, DEFAULT_APPROACH_RADIUS_M)),
            response_timeout_min=int(
                cfg.get(CONF_RESPONSE_TIMEOUT_MIN, DEFAULT_RESPONSE_TIMEOUT_MIN)
            ),
            min_change_sec=self.min_change_sec,
            door_close_sec=self.door_close_sec,
            delay_alert_min=int(cfg.get(CONF_DELAY_ALERT_MIN, DEFAULT_DELAY_ALERT_MIN)),
            short_form_coaches=self.short_form_coaches,
        )

        self.notifier = NotificationDispatcher(
            hass=hass,
            commuter_service=cfg.get(CONF_COMMUTER_NOTIFY_SERVICE, ""),
            partner_service=cfg.get(CONF_PARTNER_NOTIFY_SERVICE, ""),
            entry_id=entry.entry_id,
        )

        self.homebound_rec: RouteRecommendation | None = None
        self.outbound_rec: RouteRecommendation | None = None
        self._last_board_fetch: datetime | None = None
        self._store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.{entry.entry_id}.journey"
        )
        self._unsub_listeners: list[CALLBACK_TYPE] = []
        self._delay_repay_logged = False
        self._original_planned_departure: str | None = None
        self._original_planned_arrival: str | None = None
        self._original_origin_crs: str | None = None
        self._original_route_label: str | None = None

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=POLL_COMMUTE_WINDOW_SEC),
        )

    def update_api_keys(self, keys: dict[str, str]) -> None:
        """Hot-update shared Rail Data API credentials without restarting."""
        session = async_get_clientsession(self.hass)
        self.client = RailDataClient(
            session=session,
            departures_api_key=str(keys.get(CONF_DEPARTURES_API_KEY) or ""),
            service_details_api_key=str(keys.get(CONF_SERVICE_DETAILS_API_KEY) or ""),
            departures_url=str(keys.get(CONF_DEPARTURES_URL) or DEFAULT_DEPARTURES_URL),
            service_details_url=str(
                keys.get(CONF_SERVICE_DETAILS_URL) or DEFAULT_SERVICE_DETAILS_URL
            ),
        )

    async def async_restore_state(self) -> None:
        """Restore active journey state across Home Assistant restarts or entry reloads."""
        try:
            stored = await self._store.async_load()
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Failed to load persisted Train Tracker state: %s", err)
            return
        now = dt_util.now()
        restored = JourneyState.from_storage_dict(stored, now=now)
        if restored is not None:
            restored.destination_crs = restored.destination_crs or self.home_station
            self.engine.state = restored
            self._adjust_poll_interval(now)
            if restored.status != STATE_IDLE:
                _LOGGER.info(
                    "Restored active Train Tracker journey (%s) for %s",
                    restored.status,
                    self.commuter_name,
                )

    async def _async_persist_state(self) -> None:
        """Save active journey state to Home Assistant storage."""
        try:
            await self._store.async_save(self.engine.state.to_storage_dict(dt_util.now()))
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Failed to persist Train Tracker state: %s", err)

    def async_setup_listeners(self) -> None:
        """Subscribe to commuter GPS state changes and Companion App notification actions."""
        if self.tracker_entity:
            self._unsub_listeners.append(
                async_track_state_change_event(
                    self.hass,
                    [self.tracker_entity],
                    self._handle_tracker_update,
                )
            )
            # Seed initial GPS fix if entity already has coordinates
            initial_state = self.hass.states.get(self.tracker_entity)
            if initial_state:
                self._ingest_ha_state(initial_state)

        self._unsub_listeners.append(
            self.hass.bus.async_listen(
                "mobile_app_notification_action",
                self._handle_notification_action,
            )
        )

    def async_unload_listeners(self) -> None:
        """Clean up event listeners on entry unload."""
        for unsub in self._unsub_listeners:
            unsub()
        self._unsub_listeners.clear()

    def _in_morning_window(self, now: datetime) -> bool:
        return self.morning_start_hour <= now.hour < self.morning_end_hour

    def _in_evening_window(self, now: datetime) -> bool:
        return self.evening_start_hour <= now.hour < self.evening_end_hour

    def _ingest_ha_state(self, state: Any) -> bool:
        """Extract lat/lon from a device_tracker or person state and record it."""
        lat = state.attributes.get("latitude")
        lon = state.attributes.get("longitude")
        if lat is None or lon is None:
            return False
        try:
            fix = GpsFix(
                latitude=float(lat),
                longitude=float(lon),
                timestamp=dt_util.now(),
                accuracy_m=(
                    float(state.attributes["gps_accuracy"])
                    if state.attributes.get("gps_accuracy") is not None
                    else None
                ),
            )
        except (ValueError, TypeError):
            return False
        self.engine.record_gps_fix(fix)
        return True

    @callback
    def _handle_tracker_update(self, event: Event) -> None:
        new_state = event.data.get("new_state")
        if new_state is None:
            return
        if self._ingest_ha_state(new_state):
            now = dt_util.now()
            if self._in_evening_window(now) or self.engine.state.status in (
                STATE_AWAITING_CONFIRMATION,
                STATE_TRACKING,
            ):
                self.hass.async_create_task(self._async_evaluate_gps_trigger())

    async def _async_evaluate_gps_trigger(self) -> None:
        """Run approach/timeout evaluation promptly on a fresh GPS update."""
        now = dt_util.now()
        if self.homebound_rec is None and self._in_evening_window(now):
            try:
                self.homebound_rec = await self._async_fetch_corridor(DIRECTION_HOMEBOUND, now)
            except RailApiError as err:
                _LOGGER.debug("Background homebound refresh failed: %s", err)
                return

        options = self.homebound_rec.options if self.homebound_rec else []
        events = self.engine.evaluate_approach_and_timeout(
            now=now,
            in_evening_window=self._in_evening_window(now),
            homebound_options=options,
        )
        if events:
            await self.notifier.async_dispatch_all(events)
            self._adjust_poll_interval(now)
            await self._async_persist_state()
            self.async_set_updated_data(self._build_snapshot())

    @callback
    def _handle_notification_action(self, event: Event) -> None:
        action = str(event.data.get("action") or "")
        suffix = parse_action_id(action, self.entry.entry_id)
        if suffix is None:
            return
        self.hass.async_create_task(self._async_process_notification_action(suffix))

    async def _async_process_notification_action(self, suffix: str) -> None:
        if suffix == ACTION_NOT_TRAVELLING:
            await self.async_dismiss_prompt()
        elif suffix == ACTION_END_JOURNEY:
            await self.async_cancel_journey()
        elif suffix == ACTION_STOP_AT_INTERCHANGE:
            await self.async_stop_at_interchange()
        elif suffix == ACTION_CONNECTION_MADE:
            pass  # already tracking leg2 — dismiss is enough
        elif suffix == ACTION_CONNECTION_MISSED:
            await self.async_handle_missed_connection()
        elif suffix.startswith(ACTION_SELECT_PREFIX):
            idx_str = suffix.removeprefix(ACTION_SELECT_PREFIX)
            try:
                idx = int(idx_str)
            except ValueError:
                return
            await self.async_select_prompted_index(idx)

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch live boards and update active journey state."""
        now = dt_util.now()
        events: list[NotificationEvent] = []

        try:
            # During 20s platform-allocation fast polling for a locked train, throttle full
            # 5-board corridor refreshes to ~55s when Service Details (RID) is available.
            skip_boards = (
                self.engine.state.status == STATE_TRACKING
                and self.client.has_service_details_key
                and self._last_board_fetch is not None
                and (now - self._last_board_fetch) < timedelta(seconds=55)
            )

            fetch_outbound = not skip_boards and (
                self.outbound_rec is None
                or self._in_morning_window(now)
                or (
                    self.engine.state.status == STATE_TRACKING
                    and self.engine.state.direction == DIRECTION_OUTBOUND
                )
            )
            fetch_homebound = not skip_boards and (
                self.homebound_rec is None
                or self._in_evening_window(now)
                or self.engine.state.status in (STATE_AWAITING_CONFIRMATION, STATE_TRACKING)
            )

            tasks: dict[str, Any] = {}
            if fetch_outbound:
                tasks[DIRECTION_OUTBOUND] = self._async_fetch_corridor(DIRECTION_OUTBOUND, now)
            if fetch_homebound:
                tasks[DIRECTION_HOMEBOUND] = self._async_fetch_corridor(DIRECTION_HOMEBOUND, now)

            if tasks:
                self._last_board_fetch = now
                results = await asyncio.gather(*tasks.values(), return_exceptions=True)
                for key, res in zip(tasks.keys(), results, strict=True):
                    if isinstance(res, Exception):
                        _LOGGER.warning("Failed fetching %s rail data: %s", key, res)
                        if self.outbound_rec is None and self.homebound_rec is None:
                            raise UpdateFailed(f"Rail Data API error: {res}") from res
                    elif key == DIRECTION_OUTBOUND:
                        self.outbound_rec = res
                    else:
                        self.homebound_rec = res

            # Auto-clear completed arrived journeys after 20 minutes
            if (
                self.engine.state.status == STATE_ARRIVED
                and self.engine.state.arrived_at is not None
                and (now - self.engine.state.arrived_at) >= timedelta(minutes=20)
            ):
                self.engine.reset()
                self._clear_original_plan()
                await self._async_persist_state()

            # Update active locked train if tracking
            if self.engine.state.status == STATE_TRACKING and self.engine.state.active_service:
                opt = self.engine.state.active_option
                target_board = (
                    opt.interchange_crs
                    if (
                        self.engine.state.active_leg_index == 1
                        and opt
                        and opt.interchange_crs
                    )
                    else self.engine.state.destination_crs
                )
                updated_active = await self._async_refresh_service(
                    self.engine.state.active_service,
                    require_same_board=False,
                    downstream_crs=target_board,
                )
                updated_conn = None
                if self.engine.state.connecting_service:
                    updated_conn = await self._async_refresh_service(
                        self.engine.state.connecting_service,
                        require_same_board=True,
                    )
                if updated_active is not None:
                    events.extend(
                        self.engine.update_active_service(
                            updated_active,
                            updated_connecting=updated_conn,
                            now=now,
                        )
                    )

            # Evaluate approach / timeout
            home_opts = self.homebound_rec.options if self.homebound_rec else []
            events.extend(
                self.engine.evaluate_approach_and_timeout(
                    now=now,
                    in_evening_window=self._in_evening_window(now),
                    homebound_options=home_opts,
                )
            )

            # Prior short-formed service warnings during active commute windows
            if self._in_morning_window(now) and self.outbound_rec:
                events.extend(
                    self.engine.evaluate_corridor_short_formations(
                        self.outbound_rec.options,
                        now=now,
                    )
                )
            if self._in_evening_window(now) and self.homebound_rec:
                events.extend(
                    self.engine.evaluate_corridor_short_formations(
                        self.homebound_rec.options,
                        now=now,
                    )
                )

            if events:
                await self.notifier.async_dispatch_all(events)

            # Log delay repay on first arrival when ≥15 mins late vs original plan
            if (
                self.engine.state.status == STATE_ARRIVED
                and not self._delay_repay_logged
                and self.engine.state.arrived_at is not None
            ):
                self._delay_repay_logged = True
                arrived_at = self.engine.state.arrived_at
                actual_hhmm = arrived_at.strftime("%H:%M")
                from .routing import diff_minutes as _diff_min
                planned_arr = self._original_planned_arrival
                delay_vs_plan = (
                    max(0, _diff_min(planned_arr, actual_hhmm) or 0)
                    if planned_arr
                    else self.engine.state.delay_minutes
                )
                origin = self._original_origin_crs or self.home_station
                dest = self.engine.state.destination_crs
                await async_add_delay_repay_entry(
                    self.hass,
                    commuter_name=self.commuter_name,
                    entry_id=self.entry.entry_id,
                    direction=self.engine.state.direction,
                    origin_crs=origin,
                    destination_crs=dest,
                    origin_name=station_name(origin),
                    destination_name=station_name(dest),
                    route_label=self._original_route_label or "Direct",
                    planned_departure=self._original_planned_departure,
                    planned_arrival=planned_arr,
                    actual_arrival_dt=arrived_at,
                    delay_minutes=delay_vs_plan,
                )

            if self.engine.state.status != STATE_IDLE or events:
                await self._async_persist_state()

        except RailApiError as err:
            raise UpdateFailed(f"Error communicating with Rail Data API: {err}") from err

        self._adjust_poll_interval(now)
        return self._build_snapshot()

    async def _async_fetch_corridor(
        self,
        direction: str,
        now: datetime,
    ) -> RouteRecommendation:
        """Query Darwin departure boards for direct + configured interchange corridors."""
        if direction == DIRECTION_HOMEBOUND:
            origin, dest = self.work_station, self.home_station
        else:
            origin, dest = self.home_station, self.work_station

        coros: dict[str, Any] = {
            "direct": self.client.async_get_departures(origin, filter_crs=dest, num_rows=10),
        }
        if self.primary_via:
            coros["o2p"] = self.client.async_get_departures(
                origin, filter_crs=self.primary_via, num_rows=10
            )
            coros["p2d"] = self.client.async_get_departures(
                self.primary_via, filter_crs=dest, num_rows=10
            )
        if self.fallback_via:
            coros["o2f"] = self.client.async_get_departures(
                origin, filter_crs=self.fallback_via, num_rows=10
            )
            coros["f2d"] = self.client.async_get_departures(
                self.fallback_via, filter_crs=dest, num_rows=10
            )

        keys = list(coros.keys())
        values = await asyncio.gather(*coros.values())
        fetched = dict(zip(keys, values, strict=True))

        return build_route_recommendation(
            direction=direction,
            origin_crs=origin,
            destination_crs=dest,
            primary_via=self.primary_via,
            fallback_via=self.fallback_via,
            origin_to_primary=fetched.get("o2p", []),
            primary_to_dest=fetched.get("p2d", []),
            origin_to_fallback=fetched.get("o2f", []),
            fallback_to_dest=fetched.get("f2d", []),
            direct_services=fetched.get("direct", []),
            min_change_sec=self.min_change_sec,
            door_close_sec=self.door_close_sec,
            now=now,
        )

    async def _async_refresh_service(
        self,
        service: TrainService,
        *,
        require_same_board: bool = True,
        downstream_crs: str | None = None,
    ) -> TrainService | None:
        """Refresh a single tracked service via Service Details or live downstream board."""
        if self.client.has_service_details_key:
            detailed = await self.client.async_get_service_details(
                service.service_id,
                board_crs=service.board_crs,
            )
            if detailed is not None:
                return detailed

        def _preserve_origin(cand: TrainService) -> TrainService:
            return TrainService(
                service_id=cand.service_id,
                origin_crs=cand.origin_crs,
                origin_name=cand.origin_name,
                destination_crs=cand.destination_crs,
                destination_name=cand.destination_name,
                std=service.std,
                etd=service.etd,
                sta=cand.sta,
                eta=cand.eta,
                platform=service.platform,
                coaches=cand.coaches or service.coaches,
                operator=cand.operator or service.operator,
                rsid=cand.rsid or service.rsid,
                is_cancelled=cand.is_cancelled,
                delay_reason=cand.delay_reason or service.delay_reason,
                cancel_reason=cand.cancel_reason or service.cancel_reason,
                calling_points=cand.calling_points,
                board_crs=service.board_crs,
            )

        all_candidates: list[TrainService] = []
        for rec in (self.homebound_rec, self.outbound_rec):
            if not rec:
                continue
            for opt in rec.options:
                all_candidates.append(opt.leg1)
                if opt.leg2:
                    all_candidates.append(opt.leg2)

        # 1. Always prefer an exact match from the SAME station board (critical for loop
        #    trains like WYB -> ASN -> WAT that share the same RID across multiple boards).
        for cand in all_candidates:
            if cand.board_crs != service.board_crs:
                continue
            if cand.service_id == service.service_id:
                return cand
            if service.rsid and cand.rsid == service.rsid and cand.std == service.std:
                return cand

        if require_same_board:
            return service

        # 2. For an in-flight active train that has departed its origin board (so it is no
        #    longer listed on WAT), query the downstream target station board (e.g. WYB or ASN)
        #    anchored just before the train's scheduled time at that station so it is always
        #    within the 10-row LDBSVWS limit (both before and shortly after it calls there).
        probe_stations: list[str] = []
        if downstream_crs:
            probe_stations.append(downstream_crs.upper())
        # Also try the train's next unpassed calling point if different
        for cp in service.calling_points:
            if not cp.has_passed and not cp.is_cancelled and cp.crs not in probe_stations:
                probe_stations.append(cp.crs)
                break

        for crs in probe_stations:
            cp = service.calling_point_after_board(crs)
            target_hhmm = (cp.st or cp.effective_time_str) if cp else None
            found = await self.client.async_find_service_on_board(
                crs,
                service.service_id,
                target_time_hhmm=target_hhmm,
                filter_crs=service.destination_crs or None,
            )
            if found is not None:
                return _preserve_origin(found)

        # 3. Last resort: match the same RID on any cached board
        for cand in all_candidates:
            if cand.service_id == service.service_id:
                return _preserve_origin(cand)

        return service

    def _is_awaiting_platform(self) -> bool:
        """Return True when waiting for a departure platform to be allocated."""
        st = self.engine.state
        if st.status == STATE_TRACKING and st.active_service:
            origin_cp = st.active_service.calling_point_after_board(st.active_service.board_crs)
            origin_passed = origin_cp.has_passed if origin_cp else False
            if not origin_passed and not st.active_service.platform:
                return True
        if st.status == STATE_AWAITING_CONFIRMATION:
            return any(not opt.leg1.platform for opt in st.prompted_options)
        return False

    def _adjust_poll_interval(self, now: datetime) -> None:
        if self._is_awaiting_platform():
            target = POLL_AWAITING_PLATFORM_SEC
        elif self.engine.state.status in (STATE_AWAITING_CONFIRMATION, STATE_TRACKING):
            target = POLL_ACTIVE_SEC
        elif self._in_morning_window(now) or self._in_evening_window(now):
            target = POLL_COMMUTE_WINDOW_SEC
        else:
            target = POLL_IDLE_SEC
        self.update_interval = timedelta(seconds=target)

    def _build_snapshot(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry.entry_id,
            "journey": self.engine.state.to_dict(),
            "homebound": self.homebound_rec.to_dict() if self.homebound_rec else None,
            "outbound": self.outbound_rec.to_dict() if self.outbound_rec else None,
            "config": {
                "entry_id": self.entry.entry_id,
                "commuter_name": self.commuter_name,
                "home_station": self.home_station,
                "home_station_name": station_name(self.home_station),
                "work_station": self.work_station,
                "work_station_name": station_name(self.work_station),
                "primary_via": self.primary_via,
                "primary_via_name": station_name(self.primary_via) if self.primary_via else "",
                "fallback_via": self.fallback_via,
                "fallback_via_name": station_name(self.fallback_via) if self.fallback_via else "",
                "short_form_coaches": self.short_form_coaches,
                "has_service_details_key": self.client.has_service_details_key,
            },
        }

    # --- Public control methods (used by WebSocket API, buttons, notification actions) ---

    async def async_select_option_by_id(
        self,
        option_id: str,
        direction: str = DIRECTION_HOMEBOUND,
    ) -> bool:
        """Lock onto a specific JourneyOption chosen from the sidebar panel."""
        rec = self.homebound_rec if direction == DIRECTION_HOMEBOUND else self.outbound_rec
        target: JourneyOption | None = None
        if rec:
            for opt in rec.options:
                if opt.option_id == option_id:
                    target = opt
                    break
        if target is None:
            return False

        self._delay_repay_logged = False
        self._capture_original_plan(target)
        events = self.engine.lock_option(
            target,
            direction=direction,
            lock_mode=LOCK_CONFIRMED,
            now=dt_util.now(),
        )
        await self.notifier.async_dispatch_all(events)
        self._adjust_poll_interval(dt_util.now())
        await self._async_persist_state()
        self.async_set_updated_data(self._build_snapshot())
        return True

    async def async_select_prompted_index(self, index: int) -> bool:
        """Lock onto one of the prompted options tapped in a notification."""
        opts = self.engine.state.prompted_options
        if not (0 <= index < len(opts)):
            return False
        self._capture_original_plan(opts[index])
        events = self.engine.lock_option(
            opts[index],
            direction=DIRECTION_HOMEBOUND,
            lock_mode=LOCK_CONFIRMED,
            now=dt_util.now(),
        )
        await self.notifier.async_dispatch_all(events)
        self._adjust_poll_interval(dt_util.now())
        await self._async_persist_state()
        self.async_set_updated_data(self._build_snapshot())
        return True

    async def async_dismiss_prompt(self) -> None:
        self.engine.dismiss_prompt(now=dt_util.now())
        self._adjust_poll_interval(dt_util.now())
        await self._async_persist_state()
        self.async_set_updated_data(self._build_snapshot())

    def _capture_original_plan(self, opt: JourneyOption) -> None:
        """Record the originally planned times on first lock only; ignore rebooks."""
        if self._original_planned_arrival is not None:
            return
        self._original_planned_departure = opt.leg1.std
        self._original_planned_arrival = opt.destination_arrival
        self._original_origin_crs = opt.leg1.board_crs or self.home_station
        self._original_route_label = opt.route_label

    def _clear_original_plan(self) -> None:
        self._original_planned_departure = None
        self._original_planned_arrival = None
        self._original_origin_crs = None
        self._original_route_label = None

    async def async_cancel_journey(self) -> None:
        self.engine.reset()
        self._delay_repay_logged = False
        self._clear_original_plan()
        self._adjust_poll_interval(dt_util.now())
        await self._async_persist_state()
        self.async_set_updated_data(self._build_snapshot())

    async def async_stop_at_interchange(self) -> None:
        events = self.engine.stop_at_interchange(now=dt_util.now())
        await self.notifier.async_dispatch_all(events)
        await self._async_persist_state()
        self.async_set_updated_data(self._build_snapshot())

    async def async_handle_missed_connection(self) -> None:
        """User confirmed they missed the interchange connection — fetch alternatives."""
        st = self.engine.state
        interchange_crs = (
            st.active_option.interchange_crs if st.active_option else None
        ) or (
            st.active_service.board_crs if st.active_service else None
        )
        destination_crs = st.destination_crs or self.home_station

        if not interchange_crs:
            await self.async_cancel_journey()
            return

        try:
            services = await self.client.async_get_departures(
                interchange_crs,
                filter_crs=destination_crs,
                num_rows=5,
            )
        except Exception:  # noqa: BLE001
            await self.async_cancel_journey()
            return

        from .routing import _service_arrival_at, diff_minutes

        alternatives: list[JourneyOption] = []
        for svc in services:
            if svc.is_cancelled or not svc.calls_at(destination_crs):
                continue
            final_arr = _service_arrival_at(svc, destination_crs)
            alternatives.append(
                JourneyOption(
                    option_id=f"missed:{svc.service_id}",
                    route_label=f"From {interchange_crs}",
                    corridor="direct",
                    leg1=svc,
                    leg2=None,
                    interchange_crs=None,
                    destination_crs=destination_crs,
                    destination_arrival=final_arr,
                    total_duration_min=diff_minutes(svc.effective_departure, final_arr),
                    connection_status="direct",
                    is_viable=True,
                    notes=f"Departs {interchange_crs} after missed connection",
                )
            )
            if len(alternatives) >= 3:
                break

        self.engine.reset()
        self._delay_repay_logged = False

        if not alternatives:
            await self._async_persist_state()
            self.async_set_updated_data(self._build_snapshot())
            return

        self.engine.state.status = STATE_AWAITING_CONFIRMATION
        self.engine.state.direction = st.direction
        self.engine.state.destination_crs = destination_crs
        self.engine.state.prompted_options = alternatives

        lines = []
        for i, opt in enumerate(alternatives):
            dep = opt.leg1.effective_departure or opt.leg1.std or "?"
            arr = opt.destination_arrival or "?"
            plat = f" P{opt.leg1.platform}" if opt.leg1.platform else ""
            lines.append(f"{i+1}. {dep}{plat} → arr {arr}")

        await self.notifier.async_dispatch(
            NotificationEvent(
                recipient="commuter",
                kind="prompt",
                title=f"Next trains from {interchange_crs}",
                message=(
                    f"Sorry you missed it. Next options to "
                    f"{station_name(destination_crs)}:\n" + "\n".join(lines)
                ),
                tag="train_tracker_missed_conn",
                options=alternatives,
            )
        )

        self._adjust_poll_interval(dt_util.now())
        await self._async_persist_state()
        self.async_set_updated_data(self._build_snapshot())

    async def async_send_manual_partner_update(self) -> None:
        """Send an on-demand progress summary to Jo."""
        st = self.engine.state
        if st.status != STATE_TRACKING or not st.active_service:
            return
        dest_name = station_name(st.destination_crs)
        next_part = (
            f" Next stop: {st.next_stop_name} ({st.next_stop_eta})."
            if st.next_stop_name
            else ""
        )
        delay_part = f" ({st.delay_minutes} mins late)" if st.delay_minutes >= 2 else ""
        msg = (
            f"{self.engine.commuter_name} is on the {st.active_service.std} train"
            f"{delay_part}, due {dest_name} at {st.eta_destination or 'TBC'}.{next_part}"
        )
        await self.notifier.async_dispatch(
            NotificationEvent(
                recipient="partner",
                kind="milestone",
                title="Train Update",
                message=msg,
                tag="train_tracker_jo",
            )
        )
        self.engine._log_event(dt_util.now(), "partner", msg)
        await self._async_persist_state()
        self.async_set_updated_data(self._build_snapshot())

    async def async_force_refresh_both(self) -> None:
        """Force an immediate refresh of both corridors and any active tracked journey."""
        now = dt_util.now()
        outbound_res, homebound_res = await asyncio.gather(
            self._async_fetch_corridor(DIRECTION_OUTBOUND, now),
            self._async_fetch_corridor(DIRECTION_HOMEBOUND, now),
            return_exceptions=True,
        )
        if not isinstance(outbound_res, Exception):
            self.outbound_rec = outbound_res
        if not isinstance(homebound_res, Exception):
            self.homebound_rec = homebound_res

        if self.engine.state.status == STATE_TRACKING and self.engine.state.active_service:
            opt = self.engine.state.active_option
            target_board = (
                opt.interchange_crs
                if (self.engine.state.active_leg_index == 1 and opt and opt.interchange_crs)
                else self.engine.state.destination_crs
            )
            updated_active = await self._async_refresh_service(
                self.engine.state.active_service,
                require_same_board=False,
                downstream_crs=target_board,
            )
            updated_conn = None
            if self.engine.state.connecting_service:
                updated_conn = await self._async_refresh_service(
                    self.engine.state.connecting_service,
                    require_same_board=True,
                )
            if updated_active is not None:
                events = self.engine.update_active_service(
                    updated_active,
                    updated_connecting=updated_conn,
                    now=now,
                )
                if events:
                    await self.notifier.async_dispatch_all(events)
            await self._async_persist_state()

        self.async_set_updated_data(self._build_snapshot())
