"""Home Assistant Companion App notification dispatcher & action handler."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant

from .const import (
    ACTION_CONNECTION_MADE,
    ACTION_CONNECTION_MISSED,
    ACTION_END_JOURNEY,
    ACTION_NOT_TRAVELLING,
    ACTION_SELECT_PREFIX,
    ACTION_STOP_AT_INTERCHANGE,
    ACTION_WRONG_TRAIN,
    PANEL_URL_PATH,
    build_action_id,
)
from .journey import NotificationEvent

_LOGGER = logging.getLogger(__name__)


def _split_notify_service(service_name: str) -> tuple[str, str] | None:
    """Split 'notify.mobile_app_foo' or 'mobile_app_foo' into (domain, service)."""
    cleaned = service_name.strip()
    if not cleaned:
        return None
    if "." in cleaned:
        domain, svc = cleaned.split(".", 1)
        return domain, svc
    return "notify", cleaned


class NotificationDispatcher:
    """Dispatches NotificationEvents to commuter and partner HA notify services."""

    def __init__(
        self,
        hass: HomeAssistant,
        commuter_service: str,
        partner_service: str,
        entry_id: str = "default",
    ) -> None:
        self._hass = hass
        self._commuter_service = commuter_service
        self._partner_service = partner_service
        self._entry_id = entry_id

    async def async_dispatch_all(self, events: list[NotificationEvent]) -> None:
        """Send all generated NotificationEvents."""
        for event in events:
            await self.async_dispatch(event)

    async def async_dispatch(self, event: NotificationEvent) -> None:
        """Send a single NotificationEvent via Home Assistant notify service."""
        raw_service = (
            self._commuter_service if event.recipient == "commuter" else self._partner_service
        )
        parsed = _split_notify_service(raw_service)
        if not parsed:
            _LOGGER.debug("No notify service configured for recipient %s", event.recipient)
            return

        domain, service = parsed
        base_tag = event.tag or f"train_tracker_{event.kind}"
        data_payload: dict[str, Any] = {
            "tag": f"{base_tag}_{self._entry_id}",
            "group": f"train_tracker_{self._entry_id}",
            "clickAction": f"/{PANEL_URL_PATH}",
            "url": f"/{PANEL_URL_PATH}",
        }

        if event.kind in (
            "platform_allocated",
            "platform_change",
            "connection_risk",
            "connection_prompt",
            "short_formed",
        ):
            data_payload["ttl"] = 0
            data_payload["priority"] = "high"
            data_payload["channel"] = "Train Tracker Alerts"
            data_payload["importance"] = "high"
            data_payload["push"] = {"interruption-level": "time-sensitive"}

        actions = self._build_actions(event)
        if actions:
            data_payload["actions"] = actions

        service_data = {
            "title": event.title,
            "message": event.message,
            "data": data_payload,
        }

        try:
            await self._hass.services.async_call(
                domain,
                service,
                service_data,
                blocking=False,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning(
                "Failed to send Train Tracker notification via %s.%s: %s",
                domain,
                service,
                err,
            )

    def _build_actions(self, event: NotificationEvent) -> list[dict[str, str]]:
        """Build HA Companion App actionable buttons scoped to this commuter entry."""
        if event.kind == "prompt" or (event.kind == "platform_allocated" and event.options):
            actions: list[dict[str, str]] = []
            for idx, opt in enumerate(event.options[:2]):
                dep = opt.leg1.effective_departure or opt.leg1.std or "?"
                plat = f" P{opt.leg1.platform}" if opt.leg1.platform else ""
                via = opt.interchange_crs or "Direct"
                actions.append(
                    {
                        "action": build_action_id(self._entry_id, f"{ACTION_SELECT_PREFIX}{idx}"),
                        "title": f"{dep}{plat} ({via})",
                    }
                )
            actions.append(
                {
                    "action": build_action_id(self._entry_id, ACTION_NOT_TRAVELLING),
                    "title": "Not travelling",
                }
            )
            return actions

        # These buttons change a journey, so say which one: they can be tapped long after it's over
        option_id = event.options[0].option_id if event.options else ""

        if event.kind == "gps_guess":
            return [
                {
                    "action": build_action_id(self._entry_id, ACTION_WRONG_TRAIN),
                    "title": "Wrong train",
                    "uri": f"/{PANEL_URL_PATH}",
                },
                {
                    "action": build_action_id(self._entry_id, f"{ACTION_END_JOURNEY}:{option_id}"),
                    "title": "Not on train",
                },
            ]

        if event.kind == "connection_risk":
            return [
                {
                    "action": build_action_id(
                        self._entry_id, f"{ACTION_STOP_AT_INTERCHANGE}:{option_id}"
                    ),
                    "title": "Stop at interchange",
                },
                {
                    "action": "URI",
                    "title": "Open Train Tracker",
                    "uri": f"/{PANEL_URL_PATH}",
                },
            ]

        if event.kind == "connection_prompt":
            return [
                {
                    "action": build_action_id(self._entry_id, ACTION_CONNECTION_MADE),
                    "title": "Yes, on it ✓",
                },
                {
                    "action": build_action_id(
                        self._entry_id, f"{ACTION_CONNECTION_MISSED}:{option_id}"
                    ),
                    "title": "No, missed it ✗",
                },
            ]

        return []
