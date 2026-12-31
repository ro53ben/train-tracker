"""WebSocket API commands powering the multi-user Train Tracker sidebar panel."""

from __future__ import annotations

from datetime import UTC
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .api_store import async_save_shared_api_keys, get_cached_api_keys
from .const import (
    CONF_APPROACH_RADIUS_M,
    CONF_COMMUTER_NAME,
    CONF_COMMUTER_NOTIFY_SERVICE,
    CONF_DELAY_ALERT_MIN,
    CONF_DEPARTURES_API_KEY,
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
    CONF_SHORT_FORM_COACHES,
    CONF_TRACKER_ENTITY,
    CONF_WORK_STATION,
    DEFAULT_APPROACH_RADIUS_M,
    DEFAULT_COMMUTER_NAME,
    DEFAULT_DELAY_ALERT_MIN,
    DEFAULT_DOOR_CLOSE_SEC,
    DEFAULT_EVENING_END_HOUR,
    DEFAULT_EVENING_START_HOUR,
    DEFAULT_HOME_STATION,
    DEFAULT_MIN_CHANGE_SEC,
    DEFAULT_MORNING_END_HOUR,
    DEFAULT_MORNING_START_HOUR,
    DEFAULT_RESPONSE_TIMEOUT_MIN,
    DEFAULT_SHORT_FORM_COACHES,
    DEFAULT_WORK_STATION,
    DIRECTION_HOMEBOUND,
    DIRECTION_OUTBOUND,
    DOMAIN,
)
from .coordinator import TrainTrackerCoordinator
from .delay_repay import (
    async_add_delay_repay_entry,
    async_load_delay_repay_log,
    async_mark_delay_repay_claimed,
)


def _get_coordinators(hass: HomeAssistant) -> dict[str, TrainTrackerCoordinator]:
    raw: dict[str, Any] = hass.data.get(DOMAIN, {})
    return {
        entry_id: coord
        for entry_id, coord in raw.items()
        if isinstance(coord, TrainTrackerCoordinator)
    }


def _resolve_coordinator(
    hass: HomeAssistant,
    entry_id: str | None = None,
) -> TrainTrackerCoordinator | None:
    coords = _get_coordinators(hass)
    if not coords:
        return None
    if entry_id and entry_id in coords:
        return coords[entry_id]
    return next(iter(coords.values()))


def _build_ws_response(
    hass: HomeAssistant,
    coord: TrainTrackerCoordinator,
) -> dict[str, Any]:
    """Attach the list of all configured commuters to a coordinator snapshot."""
    coords = _get_coordinators(hass)
    commuters = [
        {
            "entry_id": eid,
            "commuter_name": c.commuter_name,
            "home_station": c.home_station,
            "work_station": c.work_station,
            "status": c.engine.state.status,
        }
        for eid, c in coords.items()
    ]
    snapshot = dict(coord.data or coord._build_snapshot())
    snapshot["selected_entry_id"] = coord.entry.entry_id
    snapshot["commuters"] = commuters
    return snapshot


@callback
def async_register_websocket_api(hass: HomeAssistant) -> None:
    """Register all Train Tracker WebSocket commands."""
    websocket_api.async_register_command(hass, ws_get_state)
    websocket_api.async_register_command(hass, ws_refresh)
    websocket_api.async_register_command(hass, ws_select_option)
    websocket_api.async_register_command(hass, ws_cancel_journey)
    websocket_api.async_register_command(hass, ws_stop_at_interchange)
    websocket_api.async_register_command(hass, ws_send_update)
    websocket_api.async_register_command(hass, ws_get_user_settings)
    websocket_api.async_register_command(hass, ws_save_user_settings)
    websocket_api.async_register_command(hass, ws_save_shared_api_keys)
    websocket_api.async_register_command(hass, ws_delay_repay_log)
    websocket_api.async_register_command(hass, ws_delay_repay_add)
    websocket_api.async_register_command(hass, ws_delay_repay_mark_claimed)
    websocket_api.async_register_command(hass, ws_live_departures)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/state",
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_get_state(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return the latest Train Tracker snapshot for the selected commuter."""
    coord = _resolve_coordinator(hass, msg.get("entry_id"))
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    connection.send_result(msg["id"], _build_ws_response(hass, coord))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/refresh",
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_refresh(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Force an immediate refresh of live rail boards for the selected commuter."""
    coord = _resolve_coordinator(hass, msg.get("entry_id"))
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    await coord.async_force_refresh_both()
    connection.send_result(msg["id"], _build_ws_response(hass, coord))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/select_option",
        vol.Required("option_id"): str,
        vol.Optional("direction", default=DIRECTION_HOMEBOUND): vol.In(
            [DIRECTION_HOMEBOUND, DIRECTION_OUTBOUND]
        ),
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_select_option(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Lock onto a chosen train option from the sidebar panel."""
    coord = _resolve_coordinator(hass, msg.get("entry_id"))
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    ok = await coord.async_select_option_by_id(msg["option_id"], direction=msg["direction"])
    if not ok:
        connection.send_error(msg["id"], "not_found", "Selected train option not found")
        return
    connection.send_result(msg["id"], _build_ws_response(hass, coord))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/cancel_journey",
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_cancel_journey(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """End/cancel active journey tracking."""
    coord = _resolve_coordinator(hass, msg.get("entry_id"))
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    await coord.async_cancel_journey()
    connection.send_result(msg["id"], _build_ws_response(hass, coord))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/stop_at_interchange",
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_stop_at_interchange(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Finish the active journey at the interchange station (e.g. Weybridge)."""
    coord = _resolve_coordinator(hass, msg.get("entry_id"))
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    await coord.async_stop_at_interchange()
    connection.send_result(msg["id"], _build_ws_response(hass, coord))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/send_update",
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_send_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send an on-demand train update to the configured partner."""
    coord = _resolve_coordinator(hass, msg.get("entry_id"))
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    await coord.async_send_manual_partner_update()
    connection.send_result(msg["id"], _build_ws_response(hass, coord))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/get_user_settings",
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_get_user_settings(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return editable profile settings & dropdown choices for the selected commuter."""
    coord = _resolve_coordinator(hass, msg.get("entry_id"))
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return

    entry = coord.entry
    cfg = {**entry.data, **entry.options}

    # Build device_tracker / person dropdown choices
    tracker_options: list[dict[str, str]] = [{"value": "", "label": "(None)"}]
    tracker_states = sorted(
        [
            st
            for st in hass.states.async_all(["person", "device_tracker"])
        ],
        key=lambda st: (0 if st.domain == "person" else 1, st.name.lower()),
    )
    for st in tracker_states:
        tracker_options.append(
            {
                "value": st.entity_id,
                "label": f"{st.name} ({st.entity_id})",
            }
        )

    # Build notify.* service dropdown choices
    notify_services = hass.services.async_services().get("notify", {})
    notify_names = sorted(
        (f"notify.{svc}" for svc in notify_services),
        key=lambda s: (0 if s.startswith("notify.mobile_app_") else 1, s),
    )
    notify_options: list[dict[str, str]] = [
        {"value": "", "label": "(None)"},
        *({"value": n, "label": n} for n in notify_names),
    ]

    shared = get_cached_api_keys(hass)

    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "is_admin": bool(connection.user and connection.user.is_admin),
            "api_status": {
                "has_departures_key": bool(shared.get(CONF_DEPARTURES_API_KEY)),
                "has_service_details_key": bool(shared.get(CONF_SERVICE_DETAILS_API_KEY)),
            },
            "tracker_options": tracker_options,
            "notify_options": notify_options,
            "settings": {
                CONF_COMMUTER_NAME: str(cfg.get(CONF_COMMUTER_NAME) or DEFAULT_COMMUTER_NAME),
                CONF_TRACKER_ENTITY: str(cfg.get(CONF_TRACKER_ENTITY) or ""),
                CONF_COMMUTER_NOTIFY_SERVICE: str(cfg.get(CONF_COMMUTER_NOTIFY_SERVICE) or ""),
                CONF_PARTNER_NOTIFY_SERVICE: str(cfg.get(CONF_PARTNER_NOTIFY_SERVICE) or ""),
                CONF_HOME_STATION: str(cfg.get(CONF_HOME_STATION) or DEFAULT_HOME_STATION),
                CONF_WORK_STATION: str(cfg.get(CONF_WORK_STATION) or DEFAULT_WORK_STATION),
                CONF_PRIMARY_VIA: str(cfg.get(CONF_PRIMARY_VIA) or ""),
                CONF_FALLBACK_VIA: str(cfg.get(CONF_FALLBACK_VIA) or ""),
                CONF_APPROACH_RADIUS_M: int(
                    cfg.get(CONF_APPROACH_RADIUS_M, DEFAULT_APPROACH_RADIUS_M)
                ),
                CONF_RESPONSE_TIMEOUT_MIN: int(
                    cfg.get(CONF_RESPONSE_TIMEOUT_MIN, DEFAULT_RESPONSE_TIMEOUT_MIN)
                ),
                CONF_MIN_CHANGE_SEC: int(cfg.get(CONF_MIN_CHANGE_SEC, DEFAULT_MIN_CHANGE_SEC)),
                CONF_DOOR_CLOSE_SEC: int(cfg.get(CONF_DOOR_CLOSE_SEC, DEFAULT_DOOR_CLOSE_SEC)),
                CONF_DELAY_ALERT_MIN: int(cfg.get(CONF_DELAY_ALERT_MIN, DEFAULT_DELAY_ALERT_MIN)),
                CONF_SHORT_FORM_COACHES: int(
                    cfg.get(CONF_SHORT_FORM_COACHES, DEFAULT_SHORT_FORM_COACHES)
                ),
                CONF_MORNING_START_HOUR: int(
                    cfg.get(CONF_MORNING_START_HOUR, DEFAULT_MORNING_START_HOUR)
                ),
                CONF_MORNING_END_HOUR: int(
                    cfg.get(CONF_MORNING_END_HOUR, DEFAULT_MORNING_END_HOUR)
                ),
                CONF_EVENING_START_HOUR: int(
                    cfg.get(CONF_EVENING_START_HOUR, DEFAULT_EVENING_START_HOUR)
                ),
                CONF_EVENING_END_HOUR: int(
                    cfg.get(CONF_EVENING_END_HOUR, DEFAULT_EVENING_END_HOUR)
                ),
            },
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/save_user_settings",
        vol.Required("entry_id"): str,
        vol.Required("settings"): dict,
    }
)
@websocket_api.async_response
async def ws_save_user_settings(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Save profile settings for the selected commuter and hot-reload their coordinator."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Commuter profile not found")
        return

    raw: dict[str, Any] = msg["settings"]
    name = str(raw.get(CONF_COMMUTER_NAME) or DEFAULT_COMMUTER_NAME).strip()
    home = str(raw.get(CONF_HOME_STATION) or DEFAULT_HOME_STATION).strip().upper()
    work = str(raw.get(CONF_WORK_STATION) or DEFAULT_WORK_STATION).strip().upper()
    if not home or not work:
        connection.send_error(msg["id"], "invalid_stations", "Home and Destination CRS required")
        return

    new_options: dict[str, Any] = {
        **entry.options,
        CONF_COMMUTER_NAME: name,
        CONF_TRACKER_ENTITY: str(raw.get(CONF_TRACKER_ENTITY) or "").strip(),
        CONF_COMMUTER_NOTIFY_SERVICE: str(raw.get(CONF_COMMUTER_NOTIFY_SERVICE) or "").strip(),
        CONF_PARTNER_NOTIFY_SERVICE: str(raw.get(CONF_PARTNER_NOTIFY_SERVICE) or "").strip(),
        CONF_HOME_STATION: home,
        CONF_WORK_STATION: work,
        CONF_PRIMARY_VIA: str(raw.get(CONF_PRIMARY_VIA) or "").strip().upper(),
        CONF_FALLBACK_VIA: str(raw.get(CONF_FALLBACK_VIA) or "").strip().upper(),
        CONF_APPROACH_RADIUS_M: max(300, min(5000, int(raw.get(CONF_APPROACH_RADIUS_M, 1800)))),
        CONF_RESPONSE_TIMEOUT_MIN: max(2, min(30, int(raw.get(CONF_RESPONSE_TIMEOUT_MIN, 8)))),
        CONF_MIN_CHANGE_SEC: max(60, min(600, int(raw.get(CONF_MIN_CHANGE_SEC, 120)))),
        CONF_DOOR_CLOSE_SEC: max(0, min(90, int(raw.get(CONF_DOOR_CLOSE_SEC, 30)))),
        CONF_DELAY_ALERT_MIN: max(2, min(30, int(raw.get(CONF_DELAY_ALERT_MIN, 5)))),
        CONF_SHORT_FORM_COACHES: max(2, min(8, int(raw.get(CONF_SHORT_FORM_COACHES, 5)))),
        CONF_MORNING_START_HOUR: max(4, min(11, int(raw.get(CONF_MORNING_START_HOUR, 6)))),
        CONF_MORNING_END_HOUR: max(7, min(14, int(raw.get(CONF_MORNING_END_HOUR, 11)))),
        CONF_EVENING_START_HOUR: max(12, min(20, int(raw.get(CONF_EVENING_START_HOUR, 15)))),
        CONF_EVENING_END_HOUR: max(18, min(23, int(raw.get(CONF_EVENING_END_HOUR, 23)))),
    }

    hass.config_entries.async_update_entry(
        entry,
        title=f"Train Tracker: {name} ({home} ↔ {work})",
        options=new_options,
    )
    await hass.async_block_till_done()

    coord = _resolve_coordinator(hass, entry.entry_id)
    if coord is None:
        connection.send_error(msg["id"], "reload_failed", "Coordinator unavailable after reload")
        return
    connection.send_result(msg["id"], _build_ws_response(hass, coord))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/save_shared_api_keys",
        vol.Optional("departures_api_key"): str,
        vol.Optional("service_details_api_key"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_save_shared_api_keys(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Admin-only update of the global shared Rail Data Marketplace API keys."""
    saved = await async_save_shared_api_keys(
        hass,
        departures_api_key=msg.get("departures_api_key"),
        service_details_api_key=msg.get("service_details_api_key"),
    )
    connection.send_result(
        msg["id"],
        {
            "has_departures_key": bool(saved.get(CONF_DEPARTURES_API_KEY)),
            "has_service_details_key": bool(saved.get(CONF_SERVICE_DETAILS_API_KEY)),
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/delay_repay_log",
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_delay_repay_log(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return all delay repay log entries, newest first."""
    entries = await async_load_delay_repay_log(hass)
    entry_id_filter = msg.get("entry_id")
    if entry_id_filter:
        entries = [e for e in entries if e.get("entry_id") == entry_id_filter]
    connection.send_result(msg["id"], {"entries": list(reversed(entries))})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/delay_repay_add",
        vol.Required("entry_id"): str,
        vol.Required("direction"): str,
        vol.Required("origin_crs"): str,
        vol.Required("destination_crs"): str,
        vol.Required("delay_minutes"): int,
        vol.Optional("origin_name"): str,
        vol.Optional("destination_name"): str,
        vol.Optional("route_label"): str,
        vol.Optional("planned_departure"): str,
        vol.Optional("planned_arrival"): str,
        vol.Optional("actual_arrival"): str,
        vol.Optional("date"): str,
    }
)
@websocket_api.async_response
async def ws_delay_repay_add(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Manually add a delay repay entry (e.g. for journeys not auto-logged)."""
    from datetime import datetime

    actual_hhmm = msg.get("actual_arrival")
    date_str = msg.get("date")
    if date_str:
        naive = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=UTC)
        if actual_hhmm:
            h, m = (int(x) for x in actual_hhmm.split(":"))
            naive = naive.replace(hour=h, minute=m)
        actual_arrival_dt: datetime = naive
    else:
        actual_arrival_dt = datetime.now(tz=UTC)

    entry_id = msg["entry_id"]
    coordinator = _get_coordinators(hass).get(entry_id)
    commuter_name = coordinator.commuter_name if coordinator else entry_id

    await async_add_delay_repay_entry(
        hass,
        commuter_name=commuter_name,
        entry_id=entry_id,
        direction=msg["direction"],
        origin_crs=msg["origin_crs"],
        destination_crs=msg["destination_crs"],
        origin_name=msg.get("origin_name", ""),
        destination_name=msg.get("destination_name", ""),
        route_label=msg.get("route_label", "Direct"),
        planned_departure=msg.get("planned_departure"),
        planned_arrival=msg.get("planned_arrival"),
        actual_arrival_dt=actual_arrival_dt,
        delay_minutes=msg["delay_minutes"],
    )
    connection.send_result(msg["id"], {"added": True})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/delay_repay_mark_claimed",
        vol.Required("delay_id"): str,
        vol.Required("claimed"): bool,
    }
)
@websocket_api.async_response
async def ws_delay_repay_mark_claimed(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Toggle the claimed status on a delay repay log entry."""
    entries = await async_mark_delay_repay_claimed(
        hass,
        delay_id=msg["delay_id"],
        claimed=bool(msg["claimed"]),
    )
    connection.send_result(msg["id"], {"entries": list(reversed(entries))})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/live_departures",
        vol.Required("from_crs"): str,
        vol.Optional("to_crs"): str,
        vol.Optional("num_rows"): vol.All(int, vol.Range(min=1, max=20)),
    }
)
@websocket_api.async_response
async def ws_live_departures(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Fetch live departures for ad-hoc station lookup."""
    coord = next(iter(_get_coordinators(hass).values()), None)
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "No Train Tracker entry configured")
        return

    from_crs = msg["from_crs"].strip().upper()
    to_crs = msg.get("to_crs", "").strip().upper() or None
    num_rows = msg.get("num_rows", 10)

    try:
        services = await coord.client.async_get_departures(
            crs=from_crs,
            filter_crs=to_crs,
            num_rows=num_rows,
        )
    except Exception as err:  # noqa: BLE001
        connection.send_error(msg["id"], "api_error", str(err))
        return

    result = []
    for svc in services:
        cps = svc.calling_points_from_board()
        result.append(
            {
                "service_id": svc.service_id,
                "std": svc.std,
                "etd": svc.etd,
                "status": svc.status_text,
                "platform": svc.platform,
                "is_cancelled": svc.is_cancelled,
                "operator": svc.operator,
                "origin": svc.origin_name,
                "destination": svc.destination_name,
                "coaches": svc.coaches,
                "delay_reason": svc.delay_reason,
                "cancel_reason": svc.cancel_reason,
                "calling_points": [
                    {
                        "crs": cp.crs,
                        "name": cp.name,
                        "std": cp.std,
                        "etd": cp.etd,
                        "sta": cp.sta,
                        "eta": cp.eta,
                    }
                    for cp in cps
                ],
            }
        )

    connection.send_result(
        msg["id"],
        {"services": result, "from_crs": from_crs, "to_crs": to_crs},
    )
