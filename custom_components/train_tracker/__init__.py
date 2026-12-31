"""The Train Tracker Home Assistant custom integration."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING

from .const import (
    DOMAIN,
    PANEL_FRONTEND_URL,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL_PATH,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

_FRONTEND_REGISTERED_KEY = f"{DOMAIN}_frontend_registered"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Train Tracker from a config entry."""
    from homeassistant.const import Platform

    from .api_store import async_load_or_migrate_api_keys
    from .coordinator import TrainTrackerCoordinator
    from .websocket_api import async_register_websocket_api

    platforms = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]
    hass.data.setdefault(DOMAIN, {})
    await async_load_or_migrate_api_keys(hass)

    coordinator = TrainTrackerCoordinator(hass, entry)
    await coordinator.async_restore_state()
    await coordinator.async_config_entry_first_refresh()
    coordinator.async_setup_listeners()

    hass.data[DOMAIN][entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, platforms)

    if not hass.data.get(_FRONTEND_REGISTERED_KEY):
        # Set flag synchronously before awaiting so concurrent multi-user config entries
        # never race to register the same sidebar panel twice on startup.
        hass.data[_FRONTEND_REGISTERED_KEY] = True
        try:
            await _async_register_frontend(hass)
            async_register_websocket_api(hass)
        except Exception:
            hass.data.pop(_FRONTEND_REGISTERED_KEY, None)
            raise

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Serve the bundled JS module and register the Train Tracker sidebar panel."""
    from homeassistant.components import panel_custom
    from homeassistant.components.http import StaticPathConfig

    frontend_dir = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                "/train_tracker_static",
                str(frontend_dir),
                cache_headers=False,
            )
        ]
    )

    manifest_path = Path(__file__).parent / "manifest.json"
    try:
        version = json.loads(manifest_path.read_text(encoding="utf-8")).get("version", "0")
    except OSError:
        version = "0"

    await panel_custom.async_register_panel(
        hass,
        # Browsers can't redefine a custom element, so with a fixed name any tab left open across
        # an update would keep running the old panel until it was refreshed.
        webcomponent_name=f"train-tracker-panel-{version.replace('.', '-')}",
        frontend_url_path=PANEL_URL_PATH,
        module_url=f"{PANEL_FRONTEND_URL}?v={version}",
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON,
        require_admin=False,
    )
    _LOGGER.info("Registered Train Tracker sidebar panel at /%s", PANEL_URL_PATH)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Train Tracker config entry."""
    from homeassistant.components import frontend
    from homeassistant.const import Platform

    platforms = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        coordinator.async_unload_listeners()

    unload_ok = await hass.config_entries.async_unload_platforms(entry, platforms)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        if not hass.data[DOMAIN]:
            frontend.async_remove_panel(hass, PANEL_URL_PATH)
            hass.data.pop(_FRONTEND_REGISTERED_KEY, None)
    return unload_ok


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
