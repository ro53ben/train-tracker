"""Config flow and Options flow for Train Tracker (multi-user with global API key store)."""

from __future__ import annotations

import logging
import re
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api_store import async_load_or_migrate_api_keys, async_save_shared_api_keys
from .const import (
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
    DEFAULT_FALLBACK_VIA,
    DEFAULT_HOME_STATION,
    DEFAULT_MIN_CHANGE_SEC,
    DEFAULT_MORNING_END_HOUR,
    DEFAULT_MORNING_START_HOUR,
    DEFAULT_PRIMARY_VIA,
    DEFAULT_RESPONSE_TIMEOUT_MIN,
    DEFAULT_SERVICE_DETAILS_URL,
    DEFAULT_SHORT_FORM_COACHES,
    DEFAULT_WORK_STATION,
    DOMAIN,
    parse_crs_list,
)
from .rail_api import RailApiAuthError, RailApiError, RailDataClient

_LOGGER = logging.getLogger(__name__)


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_") or "commuter"


def _notify_service_selector(hass: Any, current_value: str = "") -> selector.SelectSelector:
    """Build a dropdown selector of available notify.* services (mobile_app_* first)."""
    notify_services = hass.services.async_services().get("notify", {})
    names = sorted(
        (f"notify.{svc}" for svc in notify_services),
        key=lambda s: (0 if s.startswith("notify.mobile_app_") else 1, s),
    )
    if current_value and current_value not in names:
        names.insert(0, current_value)
    options = [
        selector.SelectOptionDict(value="", label="(None)"),
        *(selector.SelectOptionDict(value=n, label=n) for n in names),
    ]
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=options,
            mode=selector.SelectSelectorMode.DROPDOWN,
            custom_value=True,
        )
    )


class TrainTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Train Tracker."""

    VERSION = 1

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle adding a commuter (only prompts for API keys on first-ever setup)."""
        errors: dict[str, str] = {}
        shared_keys = await async_load_or_migrate_api_keys(self.hass)
        shared_dep_key = shared_keys.get(CONF_DEPARTURES_API_KEY, "")
        shared_svc_key = shared_keys.get(CONF_SERVICE_DETAILS_API_KEY, "")
        shared_dep_url = shared_keys.get(CONF_DEPARTURES_URL, DEFAULT_DEPARTURES_URL)
        shared_svc_url = shared_keys.get(CONF_SERVICE_DETAILS_URL, DEFAULT_SERVICE_DETAILS_URL)
        has_shared_key = bool(shared_dep_key)

        if user_input is not None:
            entered_dep_key = str(user_input.pop(CONF_DEPARTURES_API_KEY, "") or "").strip()
            entered_svc_key = str(user_input.pop(CONF_SERVICE_DETAILS_API_KEY, "") or "").strip()
            effective_dep_key = entered_dep_key or shared_dep_key
            effective_svc_key = entered_svc_key or shared_svc_key

            if not effective_dep_key:
                errors["base"] = "invalid_auth"
            else:
                home = str(user_input.get(CONF_HOME_STATION, DEFAULT_HOME_STATION)).strip().upper()
                work = str(user_input.get(CONF_WORK_STATION, DEFAULT_WORK_STATION)).strip().upper()
                primary_via = str(user_input.get(CONF_PRIMARY_VIA) or "").strip().upper()
                fallback_via = ", ".join(parse_crs_list(user_input.get(CONF_FALLBACK_VIA)))
                commuter_name = (
                    str(user_input.get(CONF_COMMUTER_NAME) or DEFAULT_COMMUTER_NAME).strip()
                )

                session = async_get_clientsession(self.hass)
                client = RailDataClient(
                    session=session,
                    departures_api_key=effective_dep_key,
                    service_details_api_key=effective_svc_key,
                    departures_url=shared_dep_url,
                    service_details_url=shared_svc_url,
                )
                try:
                    await client.async_validate_connection(crs=work)
                except RailApiAuthError:
                    errors["base"] = "invalid_auth"
                except RailApiError:
                    errors["base"] = "cannot_connect"
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Unexpected error validating Rail Data API")
                    errors["base"] = "unknown"
                else:
                    if entered_dep_key or entered_svc_key:
                        await async_save_shared_api_keys(
                            self.hass,
                            departures_api_key=effective_dep_key,
                            service_details_api_key=effective_svc_key,
                        )

                    user_input[CONF_COMMUTER_NAME] = commuter_name
                    user_input[CONF_HOME_STATION] = home
                    user_input[CONF_WORK_STATION] = work
                    user_input[CONF_PRIMARY_VIA] = primary_via
                    user_input[CONF_FALLBACK_VIA] = fallback_via

                    uid = f"{_slugify(commuter_name)}_{home}_{work}"
                    await self.async_set_unique_id(uid)
                    self._abort_if_unique_id_configured()

                    return self.async_create_entry(
                        title=f"Train Tracker: {commuter_name} ({home} ↔ {work})",
                        data=user_input,
                    )

        fields: dict[Any, Any] = {
            vol.Required(
                CONF_COMMUTER_NAME,
                default="" if has_shared_key else DEFAULT_COMMUTER_NAME,
            ): str,
            vol.Optional(CONF_TRACKER_ENTITY, default=""): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["device_tracker", "person"])
            ),
            vol.Optional(CONF_COMMUTER_NOTIFY_SERVICE, default=""): _notify_service_selector(
                self.hass
            ),
            vol.Optional(CONF_PARTNER_NOTIFY_SERVICE, default=""): _notify_service_selector(
                self.hass
            ),
            vol.Required(CONF_HOME_STATION, default=DEFAULT_HOME_STATION): str,
            vol.Required(
                CONF_WORK_STATION,
                default="" if has_shared_key else DEFAULT_WORK_STATION,
            ): str,
            vol.Optional(
                CONF_PRIMARY_VIA,
                default="" if has_shared_key else DEFAULT_PRIMARY_VIA,
            ): str,
            vol.Optional(
                CONF_FALLBACK_VIA,
                default="" if has_shared_key else DEFAULT_FALLBACK_VIA,
            ): str,
        }

        # Only prompt for API keys on the very first install when none are stored yet
        if not has_shared_key:
            fields[vol.Required(CONF_DEPARTURES_API_KEY)] = selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            )
            fields[vol.Optional(CONF_SERVICE_DETAILS_API_KEY, default="")] = (
                selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                )
            )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(fields),
            errors=errors,
            description_placeholders={
                "api_key_note": (
                    "Using your shared Rail Data Marketplace API credentials."
                    if has_shared_key
                    else "Enter your Rail Data Marketplace API key(s) once — they will be stored "
                    "globally and shared across all commuters."
                )
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return TrainTrackerOptionsFlow(config_entry)


class TrainTrackerOptionsFlow(OptionsFlow):
    """Per-user profile settings (without global API key clutter)."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Manage user commute profile and tuning options."""
        if user_input is not None:
            for key in (CONF_HOME_STATION, CONF_WORK_STATION, CONF_PRIMARY_VIA):
                if key in user_input and isinstance(user_input[key], str):
                    user_input[key] = user_input[key].strip().upper()
            if CONF_FALLBACK_VIA in user_input:
                user_input[CONF_FALLBACK_VIA] = ", ".join(
                    parse_crs_list(user_input[CONF_FALLBACK_VIA])
                )
            if CONF_COMMUTER_NAME in user_input:
                user_input[CONF_COMMUTER_NAME] = str(user_input[CONF_COMMUTER_NAME]).strip()

            cfg = {**self._entry.data, **self._entry.options, **user_input}
            name = cfg.get(CONF_COMMUTER_NAME, DEFAULT_COMMUTER_NAME)
            home = cfg.get(CONF_HOME_STATION, DEFAULT_HOME_STATION)
            work = cfg.get(CONF_WORK_STATION, DEFAULT_WORK_STATION)
            self.hass.config_entries.async_update_entry(
                self._entry,
                title=f"Train Tracker: {name} ({home} ↔ {work})",
            )
            return self.async_create_entry(title="", data=user_input)

        cfg = {**self._entry.data, **self._entry.options}

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_COMMUTER_NAME,
                    default=cfg.get(CONF_COMMUTER_NAME, DEFAULT_COMMUTER_NAME),
                ): str,
                vol.Optional(
                    CONF_TRACKER_ENTITY,
                    default=cfg.get(CONF_TRACKER_ENTITY, ""),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["device_tracker", "person"])
                ),
                vol.Optional(
                    CONF_COMMUTER_NOTIFY_SERVICE,
                    default=cfg.get(CONF_COMMUTER_NOTIFY_SERVICE, ""),
                ): _notify_service_selector(
                    self.hass, str(cfg.get(CONF_COMMUTER_NOTIFY_SERVICE) or "")
                ),
                vol.Optional(
                    CONF_PARTNER_NOTIFY_SERVICE,
                    default=cfg.get(CONF_PARTNER_NOTIFY_SERVICE, ""),
                ): _notify_service_selector(
                    self.hass, str(cfg.get(CONF_PARTNER_NOTIFY_SERVICE) or "")
                ),
                vol.Required(
                    CONF_HOME_STATION,
                    default=cfg.get(CONF_HOME_STATION, DEFAULT_HOME_STATION),
                ): str,
                vol.Required(
                    CONF_WORK_STATION,
                    default=cfg.get(CONF_WORK_STATION, DEFAULT_WORK_STATION),
                ): str,
                vol.Optional(
                    CONF_PRIMARY_VIA,
                    default=cfg.get(CONF_PRIMARY_VIA, ""),
                ): str,
                vol.Optional(
                    CONF_FALLBACK_VIA,
                    default=cfg.get(CONF_FALLBACK_VIA, ""),
                ): str,
                vol.Optional(
                    CONF_APPROACH_RADIUS_M,
                    default=cfg.get(CONF_APPROACH_RADIUS_M, DEFAULT_APPROACH_RADIUS_M),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=300, max=5000, step=100, unit_of_measurement="m", mode="box"
                    )
                ),
                vol.Optional(
                    CONF_RESPONSE_TIMEOUT_MIN,
                    default=cfg.get(CONF_RESPONSE_TIMEOUT_MIN, DEFAULT_RESPONSE_TIMEOUT_MIN),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=2, max=30, step=1, unit_of_measurement="min", mode="box"
                    )
                ),
                vol.Optional(
                    CONF_MIN_CHANGE_SEC,
                    default=cfg.get(CONF_MIN_CHANGE_SEC, DEFAULT_MIN_CHANGE_SEC),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=60, max=600, step=15, unit_of_measurement="s", mode="box"
                    )
                ),
                vol.Optional(
                    CONF_DOOR_CLOSE_SEC,
                    default=cfg.get(CONF_DOOR_CLOSE_SEC, DEFAULT_DOOR_CLOSE_SEC),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=90, step=5, unit_of_measurement="s", mode="box"
                    )
                ),
                vol.Optional(
                    CONF_DELAY_ALERT_MIN,
                    default=cfg.get(CONF_DELAY_ALERT_MIN, DEFAULT_DELAY_ALERT_MIN),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=2, max=30, step=1, unit_of_measurement="min", mode="box"
                    )
                ),
                vol.Optional(
                    CONF_SHORT_FORM_COACHES,
                    default=cfg.get(CONF_SHORT_FORM_COACHES, DEFAULT_SHORT_FORM_COACHES),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=2, max=8, step=1, unit_of_measurement="coaches", mode="box"
                    )
                ),
                vol.Optional(
                    CONF_MORNING_START_HOUR,
                    default=cfg.get(CONF_MORNING_START_HOUR, DEFAULT_MORNING_START_HOUR),
                ): vol.All(vol.Coerce(int), vol.Range(min=4, max=11)),
                vol.Optional(
                    CONF_MORNING_END_HOUR,
                    default=cfg.get(CONF_MORNING_END_HOUR, DEFAULT_MORNING_END_HOUR),
                ): vol.All(vol.Coerce(int), vol.Range(min=7, max=14)),
                vol.Optional(
                    CONF_EVENING_START_HOUR,
                    default=cfg.get(CONF_EVENING_START_HOUR, DEFAULT_EVENING_START_HOUR),
                ): vol.All(vol.Coerce(int), vol.Range(min=12, max=20)),
                vol.Optional(
                    CONF_EVENING_END_HOUR,
                    default=cfg.get(CONF_EVENING_END_HOUR, DEFAULT_EVENING_END_HOUR),
                ): vol.All(vol.Coerce(int), vol.Range(min=18, max=23)),
            }
        )

        return self.async_show_form(step_id="init", data_schema=schema)
