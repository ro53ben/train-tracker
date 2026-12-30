"""Config flow and Options flow for Train Tracker."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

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
    CONF_TRACKER_ENTITY,
    CONF_WORK_STATION,
    DEFAULT_APPROACH_RADIUS_M,
    DEFAULT_COMMUTER_NAME,
    DEFAULT_DELAY_ALERT_MIN,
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
    DEFAULT_WORK_STATION,
    DOMAIN,
)
from .rail_api import RailApiAuthError, RailApiError, RailDataClient

_LOGGER = logging.getLogger(__name__)


class TrainTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Train Tracker."""

    VERSION = 1

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle the initial setup step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            session = async_get_clientsession(self.hass)
            client = RailDataClient(
                session=session,
                departures_api_key=user_input[CONF_DEPARTURES_API_KEY],
                service_details_api_key=user_input.get(CONF_SERVICE_DETAILS_API_KEY, ""),
            )
            try:
                await client.async_validate_connection(
                    crs=user_input.get(CONF_WORK_STATION, DEFAULT_WORK_STATION)
                )
            except RailApiAuthError:
                errors["base"] = "invalid_auth"
            except RailApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error validating Rail Data API")
                errors["base"] = "unknown"
            else:
                home = user_input.get(CONF_HOME_STATION, DEFAULT_HOME_STATION).upper()
                work = user_input.get(CONF_WORK_STATION, DEFAULT_WORK_STATION).upper()
                user_input[CONF_HOME_STATION] = home
                user_input[CONF_WORK_STATION] = work
                user_input[CONF_PRIMARY_VIA] = user_input.get(
                    CONF_PRIMARY_VIA, DEFAULT_PRIMARY_VIA
                ).upper()
                user_input[CONF_FALLBACK_VIA] = user_input.get(
                    CONF_FALLBACK_VIA, DEFAULT_FALLBACK_VIA
                ).upper()

                await self.async_set_unique_id(f"{home}_{work}")
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=f"Train Tracker ({home} ↔ {work})",
                    data=user_input,
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_DEPARTURES_API_KEY): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
                vol.Optional(CONF_SERVICE_DETAILS_API_KEY, default=""): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
                vol.Optional(CONF_COMMUTER_NAME, default=DEFAULT_COMMUTER_NAME): str,
                vol.Optional(CONF_TRACKER_ENTITY, default=""): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["device_tracker", "person"])
                ),
                vol.Optional(CONF_COMMUTER_NOTIFY_SERVICE, default=""): str,
                vol.Optional(CONF_PARTNER_NOTIFY_SERVICE, default=""): str,
                vol.Required(CONF_HOME_STATION, default=DEFAULT_HOME_STATION): str,
                vol.Required(CONF_WORK_STATION, default=DEFAULT_WORK_STATION): str,
                vol.Required(CONF_PRIMARY_VIA, default=DEFAULT_PRIMARY_VIA): str,
                vol.Required(CONF_FALLBACK_VIA, default=DEFAULT_FALLBACK_VIA): str,
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return TrainTrackerOptionsFlow(config_entry)


class TrainTrackerOptionsFlow(OptionsFlow):
    """Handle options for Train Tracker."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Manage commute tuning options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        cfg = {**self._entry.data, **self._entry.options}

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SERVICE_DETAILS_API_KEY,
                    default=cfg.get(CONF_SERVICE_DETAILS_API_KEY, ""),
                ): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
                vol.Optional(
                    CONF_TRACKER_ENTITY,
                    default=cfg.get(CONF_TRACKER_ENTITY, ""),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["device_tracker", "person"])
                ),
                vol.Optional(
                    CONF_COMMUTER_NOTIFY_SERVICE,
                    default=cfg.get(CONF_COMMUTER_NOTIFY_SERVICE, ""),
                ): str,
                vol.Optional(
                    CONF_PARTNER_NOTIFY_SERVICE,
                    default=cfg.get(CONF_PARTNER_NOTIFY_SERVICE, ""),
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
