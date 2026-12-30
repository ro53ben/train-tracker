"""Action buttons for Train Tracker."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TrainTrackerCoordinator


@dataclass(frozen=True, kw_only=True)
class TrainTrackerButtonDescription(ButtonEntityDescription):
    """Describes a Train Tracker button."""

    press_fn: Callable[[TrainTrackerCoordinator], Awaitable[None]]


BUTTONS: tuple[TrainTrackerButtonDescription, ...] = (
    TrainTrackerButtonDescription(
        key="refresh_now",
        name="Refresh Live Departures",
        icon="mdi:refresh",
        press_fn=lambda c: c.async_force_refresh_both(),
    ),
    TrainTrackerButtonDescription(
        key="end_journey",
        name="End Active Journey",
        icon="mdi:stop-circle-outline",
        press_fn=lambda c: c.async_cancel_journey(),
    ),
    TrainTrackerButtonDescription(
        key="send_partner_update",
        name="Send Update to Partner",
        icon="mdi:message-arrow-right-outline",
        press_fn=lambda c: c.async_send_manual_partner_update(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Train Tracker buttons."""
    coordinator: TrainTrackerCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TrainTrackerButton(coordinator, entry, desc) for desc in BUTTONS
    )


class TrainTrackerButton(CoordinatorEntity[TrainTrackerCoordinator], ButtonEntity):
    """Representation of a Train Tracker button."""

    entity_description: TrainTrackerButtonDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TrainTrackerCoordinator,
        entry: ConfigEntry,
        description: TrainTrackerButtonDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=(
                f"Train Tracker ({coordinator.commuter_name}: "
                f"{coordinator.home_station} ↔ {coordinator.work_station})"
            ),
            manufacturer="UK National Rail (Darwin)",
            model="Commute Tracker",
        )

    async def async_press(self) -> None:
        await self.entity_description.press_fn(self.coordinator)
