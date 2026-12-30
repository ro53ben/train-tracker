"""Binary sensors for Train Tracker."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONN_AT_RISK, CONN_MISSED, DOMAIN, STATE_TRACKING
from .coordinator import TrainTrackerCoordinator


@dataclass(frozen=True, kw_only=True)
class TrainTrackerBinarySensorDescription(BinarySensorEntityDescription):
    """Describes a Train Tracker binary sensor."""

    is_on_fn: Callable[[dict[str, Any]], bool]


BINARY_SENSORS: tuple[TrainTrackerBinarySensorDescription, ...] = (
    TrainTrackerBinarySensorDescription(
        key="tracking_active",
        name="Journey Tracking Active",
        icon="mdi:train-car",
        is_on_fn=lambda d: (d.get("journey") or {}).get("status") == STATE_TRACKING,
    ),
    TrainTrackerBinarySensorDescription(
        key="connection_at_risk",
        name="Connection At Risk",
        device_class=BinarySensorDeviceClass.PROBLEM,
        icon="mdi:alert-circle-outline",
        is_on_fn=lambda d: (d.get("journey") or {}).get("connection_status")
        in (CONN_AT_RISK, CONN_MISSED),
    ),
    TrainTrackerBinarySensorDescription(
        key="primary_route_disrupted",
        name="Primary Route Disrupted",
        device_class=BinarySensorDeviceClass.PROBLEM,
        icon="mdi:train-variant",
        is_on_fn=lambda d: bool(
            (d.get("outbound") or {}).get("primary_disrupted")
            or (d.get("homebound") or {}).get("primary_disrupted")
        ),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Train Tracker binary sensors."""
    coordinator: TrainTrackerCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TrainTrackerBinarySensor(coordinator, entry, desc) for desc in BINARY_SENSORS
    )


class TrainTrackerBinarySensor(CoordinatorEntity[TrainTrackerCoordinator], BinarySensorEntity):
    """Representation of a Train Tracker binary sensor."""

    entity_description: TrainTrackerBinarySensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TrainTrackerCoordinator,
        entry: ConfigEntry,
        description: TrainTrackerBinarySensorDescription,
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

    @property
    def is_on(self) -> bool:
        if not self.coordinator.data:
            return False
        return self.entity_description.is_on_fn(self.coordinator.data)
