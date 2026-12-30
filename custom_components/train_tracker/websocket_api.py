"""WebSocket API commands powering the multi-user Train Tracker sidebar panel."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DIRECTION_HOMEBOUND, DIRECTION_OUTBOUND, DOMAIN
from .coordinator import TrainTrackerCoordinator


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
