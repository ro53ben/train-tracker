"""Shared global storage for Rail Data Marketplace API keys across all commuters."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import (
    CONF_DEPARTURES_API_KEY,
    CONF_DEPARTURES_URL,
    CONF_SERVICE_DETAILS_API_KEY,
    CONF_SERVICE_DETAILS_URL,
    DEFAULT_DEPARTURES_URL,
    DEFAULT_SERVICE_DETAILS_URL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

_API_STORE_KEY = f"{DOMAIN}.api_keys"
_CACHE_KEY = f"{DOMAIN}_shared_api_keys"

_API_FIELDS = (
    CONF_DEPARTURES_API_KEY,
    CONF_SERVICE_DETAILS_API_KEY,
    CONF_DEPARTURES_URL,
    CONF_SERVICE_DETAILS_URL,
)


async def async_load_or_migrate_api_keys(hass: HomeAssistant) -> dict[str, str]:
    """Load shared API keys from HA Store, migrating and scrubbing any legacy entry keys."""
    store: Store[dict[str, str]] = Store(hass, 1, _API_STORE_KEY)
    stored: dict[str, str] = dict(await store.async_load() or {})
    dirty = False

    # Migrate any API keys still sitting in individual user config entries
    for entry in hass.config_entries.async_entries(DOMAIN):
        new_data = dict(entry.data)
        new_opts = dict(entry.options)
        entry_changed = False

        for container in (new_data, new_opts):
            for key in _API_FIELDS:
                val = str(container.get(key) or "").strip()
                if val and not stored.get(key):
                    stored[key] = val
                    dirty = True
                if key in container:
                    container.pop(key, None)
                    entry_changed = True

        if entry_changed:
            hass.config_entries.async_update_entry(entry, data=new_data, options=new_opts)
            _LOGGER.info("Migrated shared Rail Data API keys out of entry %s", entry.title)

    stored.setdefault(CONF_DEPARTURES_API_KEY, "")
    stored.setdefault(CONF_SERVICE_DETAILS_API_KEY, "")
    stored.setdefault(CONF_DEPARTURES_URL, DEFAULT_DEPARTURES_URL)
    stored.setdefault(CONF_SERVICE_DETAILS_URL, DEFAULT_SERVICE_DETAILS_URL)

    if dirty:
        await store.async_save(stored)

    hass.data[_CACHE_KEY] = stored
    return stored


def get_cached_api_keys(hass: HomeAssistant) -> dict[str, str]:
    """Return cached shared API keys (after async_load_or_migrate_api_keys has run)."""
    cached: dict[str, str] | None = hass.data.get(_CACHE_KEY)
    if cached is not None:
        return cached
    return {
        CONF_DEPARTURES_API_KEY: "",
        CONF_SERVICE_DETAILS_API_KEY: "",
        CONF_DEPARTURES_URL: DEFAULT_DEPARTURES_URL,
        CONF_SERVICE_DETAILS_URL: DEFAULT_SERVICE_DETAILS_URL,
    }


async def async_save_shared_api_keys(
    hass: HomeAssistant,
    *,
    departures_api_key: str | None = None,
    service_details_api_key: str | None = None,
    departures_url: str | None = None,
    service_details_url: str | None = None,
) -> dict[str, str]:
    """Persist updated shared API keys to HA Store and refresh in-memory cache."""
    current = dict(await async_load_or_migrate_api_keys(hass))
    if departures_api_key is not None and departures_api_key.strip():
        current[CONF_DEPARTURES_API_KEY] = departures_api_key.strip()
    if service_details_api_key is not None:
        current[CONF_SERVICE_DETAILS_API_KEY] = service_details_api_key.strip()
    if departures_url is not None and departures_url.strip():
        current[CONF_DEPARTURES_URL] = departures_url.strip()
    if service_details_url is not None and service_details_url.strip():
        current[CONF_SERVICE_DETAILS_URL] = service_details_url.strip()

    store: Store[dict[str, str]] = Store(hass, 1, _API_STORE_KEY)
    await store.async_save(current)
    hass.data[_CACHE_KEY] = current

    # Live-update any loaded coordinators immediately
    coordinators: dict[str, Any] = hass.data.get(DOMAIN, {})
    for coord in coordinators.values():
        if hasattr(coord, "update_api_keys"):
            coord.update_api_keys(current)

    return current
