"""Sensors for Train Tracker."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TrainTrackerCoordinator
from .routing import format_margin


@dataclass(frozen=True, kw_only=True)
class TrainTrackerSensorDescription(SensorEntityDescription):
    """Describes a Train Tracker sensor."""

    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _journey(data: dict[str, Any]) -> dict[str, Any]:
    return data.get("journey") or {}


def _outbound(data: dict[str, Any]) -> dict[str, Any]:
    return data.get("outbound") or {}


def _homebound(data: dict[str, Any]) -> dict[str, Any]:
    return data.get("homebound") or {}


SENSORS: tuple[TrainTrackerSensorDescription, ...] = (
    TrainTrackerSensorDescription(
        key="journey_status",
        name="Journey Status",
        icon="mdi:train",
        value_fn=lambda d: _journey(d).get("status", "idle"),
        attrs_fn=lambda d: {
            "direction": _journey(d).get("direction"),
            "lock_mode": _journey(d).get("lock_mode"),
            "active_leg": _journey(d).get("active_leg_index"),
            "destination": _journey(d).get("destination_crs"),
            "delay_reason": _journey(d).get("delay_reason"),
        },
    ),
    TrainTrackerSensorDescription(
        key="destination_eta",
        name="Destination ETA",
        icon="mdi:clock-outline",
        value_fn=lambda d: _journey(d).get("eta_destination") or "None",
        attrs_fn=lambda d: {
            "destination_crs": _journey(d).get("destination_crs"),
            "interchange_eta": _journey(d).get("eta_interchange"),
            "delay_minutes": _journey(d).get("delay_minutes", 0),
        },
    ),
    TrainTrackerSensorDescription(
        key="active_service",
        name="Active Train Service",
        icon="mdi:train-variant",
        value_fn=lambda d: (
            f"{svc['std']} to {svc['destination_name']}"
            if (svc := _journey(d).get("active_service"))
            else "None"
        ),
        attrs_fn=lambda d: _journey(d).get("active_service") or {},
    ),
    TrainTrackerSensorDescription(
        key="next_stop",
        name="Next Stop",
        icon="mdi:map-marker-path",
        value_fn=lambda d: _journey(d).get("next_stop_name") or "None",
        attrs_fn=lambda d: {
            "next_stop_crs": _journey(d).get("next_stop_crs"),
            "next_stop_eta": _journey(d).get("next_stop_eta"),
            "last_passed": _journey(d).get("last_passed_stop_name"),
            "last_passed_time": _journey(d).get("last_passed_stop_time"),
            "last_passed_lateness": _journey(d).get("last_passed_lateness_text"),
        },
    ),
    TrainTrackerSensorDescription(
        key="connection_margin",
        name="Connection Margin",
        icon="mdi:transfer",
        value_fn=lambda d: (
            format_margin(_journey(d).get("connection_margin_sec"))
            if _journey(d).get("connection_margin_sec") is not None
            else _journey(d).get("connection_status", "direct")
        ),
        attrs_fn=lambda d: {
            "status": _journey(d).get("connection_status"),
            "margin_seconds": _journey(d).get("connection_margin_sec"),
            "connecting_service": _journey(d).get("connecting_service"),
        },
    ),
    TrainTrackerSensorDescription(
        key="morning_route_advice",
        name="Morning Route Advice",
        icon="mdi:weather-sunset-up",
        value_fn=lambda d: _outbound(d).get("headline") or "No data",
        attrs_fn=lambda d: {
            "recommended_corridor": _outbound(d).get("recommended_corridor"),
            "primary_disrupted": _outbound(d).get("primary_disrupted"),
            "disruption_summary": _outbound(d).get("disruption_summary"),
            "options_count": len(_outbound(d).get("options") or []),
        },
    ),
    TrainTrackerSensorDescription(
        key="evening_route_advice",
        name="Evening Route Advice",
        icon="mdi:weather-sunset-down",
        value_fn=lambda d: _homebound(d).get("headline") or "No data",
        attrs_fn=lambda d: {
            "recommended_corridor": _homebound(d).get("recommended_corridor"),
            "primary_disrupted": _homebound(d).get("primary_disrupted"),
            "disruption_summary": _homebound(d).get("disruption_summary"),
            "options_count": len(_homebound(d).get("options") or []),
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Train Tracker sensors."""
    coordinator: TrainTrackerCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TrainTrackerSensor(coordinator, entry, desc) for desc in SENSORS
    )


class TrainTrackerSensor(CoordinatorEntity[TrainTrackerCoordinator], SensorEntity):
    """Representation of a Train Tracker sensor."""

    entity_description: TrainTrackerSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TrainTrackerCoordinator,
        entry: ConfigEntry,
        description: TrainTrackerSensorDescription,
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
    def native_value(self) -> Any:
        if not self.coordinator.data:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if not self.coordinator.data or not self.entity_description.attrs_fn:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)
