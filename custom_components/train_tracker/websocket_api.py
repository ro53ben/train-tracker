"""WebSocket API commands powering the Train Tracker sidebar panel."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DIRECTION_HOMEBOUND, DIRECTION_OUTBOUND, DOMAIN
from .coordinator import TrainTrackerCoordinator


def _get_coordinator(hass: HomeAssistant) -> TrainTrackerCoordinator | None:
    coordinators: dict[str, TrainTrackerCoordinator] = hass.data.get(DOMAIN, {})
    for coord in coordinators.values():
        if isinstance(coord, TrainTrackerCoordinator):
            return coord
    return None


@callback
def async_register_websocket_api(hass: HomeAssistant) -> None:
    """Register all Train Tracker WebSocket commands."""
    websocket_api.async_register_command(hass, ws_get_state)
    websocket_api.async_register_command(hass, ws_refresh)
    websocket_api.async_register_command(hass, ws_select_option)
    websocket_api.async_register_command(hass, ws_cancel_journey)
    websocket_api.async_register_command(hass, ws_stop_at_interchange)
    websocket_api.async_register_command(hass, ws_send_update)


@websocket_api.websocket_command({vol.Required("type"): "train_tracker/state"})
@callback
def ws_get_state(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return the latest Train Tracker snapshot."""
    coord = _get_coordinator(hass)
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    connection.send_result(msg["id"], coord.data or coord._build_snapshot())


@websocket_api.websocket_command({vol.Required("type"): "train_tracker/refresh"})
@websocket_api.async_response
async def ws_refresh(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Force an immediate refresh of live rail boards."""
    coord = _get_coordinator(hass)
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    await coord.async_force_refresh_both()
    connection.send_result(msg["id"], coord.data or coord._build_snapshot())


@websocket_api.websocket_command(
    {
        vol.Required("type"): "train_tracker/select_option",
        vol.Required("option_id"): str,
        vol.Optional("direction", default=DIRECTION_HOMEBOUND): vol.In(
            [DIRECTION_HOMEBOUND, DIRECTION_OUTBOUND]
        ),
    }
)
@websocket_api.async_response
async def ws_select_option(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Lock onto a chosen train option from the sidebar panel."""
    coord = _get_coordinator(hass)
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    ok = await coord.async_select_option_by_id(msg["option_id"], direction=msg["direction"])
    if not ok:
        connection.send_error(msg["id"], "not_found", "Selected train option not found")
        return
    connection.send_result(msg["id"], coord.data or coord._build_snapshot())


@websocket_api.websocket_command({vol.Required("type"): "train_tracker/cancel_journey"})
@websocket_api.async_response
async def ws_cancel_journey(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """End/cancel active journey tracking."""
    coord = _get_coordinator(hass)
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    await coord.async_cancel_journey()
    connection.send_result(msg["id"], coord.data or coord._build_snapshot())


@websocket_api.websocket_command({vol.Required("type"): "train_tracker/stop_at_interchange"})
@websocket_api.async_response
async def ws_stop_at_interchange(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Finish the active journey at the interchange station (e.g. Weybridge)."""
    coord = _get_coordinator(hass)
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    await coord.async_stop_at_interchange()
    connection.send_result(msg["id"], coord.data or coord._build_snapshot())


@websocket_api.websocket_command({vol.Required("type"): "train_tracker/send_update"})
@websocket_api.async_response
async def ws_send_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send an on-demand train update to Jo."""
    coord = _get_coordinator(hass)
    if coord is None:
        connection.send_error(msg["id"], "not_configured", "Train Tracker is not configured")
        return
    await coord.async_send_manual_partner_update()
    connection.send_result(msg["id"], coord.data or coord._build_snapshot())
