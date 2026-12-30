"""Typed data models for Train Tracker."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .const import (
    CONN_DIRECT,
    DIRECTION_HOMEBOUND,
    LOCK_NONE,
    STATE_IDLE,
)


@dataclass(slots=True)
class CallingPoint:
    """A single stop on a train service."""

    crs: str
    location_name: str
    st: str | None = None  # Scheduled time "HH:MM"
    et: str | None = None  # Estimated time "HH:MM" or "On time" / "Delayed" / "Cancelled"
    at: str | None = None  # Actual time "HH:MM" or "On time" / "Cancelled"
    is_cancelled: bool = False
    is_previous: bool = False  # True if already passed (from previousCallingPoints)

    @property
    def effective_time_str(self) -> str | None:
        """Return best available HH:MM time (actual > estimated > scheduled)."""
        for val in (self.at, self.et, self.st):
            if val and ":" in val:
                return val
        return self.st

    @property
    def has_passed(self) -> bool:
        """True if Darwin reports an actual time (or it is in previousCallingPoints)."""
        if self.is_cancelled:
            return False
        return self.is_previous or (self.at is not None and self.at != "No report")

    def to_dict(self) -> dict[str, Any]:
        return {
            "crs": self.crs,
            "location_name": self.location_name,
            "st": self.st,
            "et": self.et,
            "at": self.at,
            "effective_time": self.effective_time_str,
            "is_cancelled": self.is_cancelled,
            "has_passed": self.has_passed,
        }


@dataclass(slots=True)
class TrainService:
    """A National Rail train service from Darwin LDBWS."""

    service_id: str
    origin_crs: str
    origin_name: str
    destination_crs: str
    destination_name: str
    std: str | None = None  # Scheduled departure "HH:MM"
    etd: str | None = None  # Expected departure "On time", "HH:MM", "Delayed", "Cancelled"
    sta: str | None = None
    eta: str | None = None
    platform: str | None = None
    operator: str = ""
    rsid: str | None = None
    is_cancelled: bool = False
    delay_reason: str | None = None
    cancel_reason: str | None = None
    calling_points: list[CallingPoint] = field(default_factory=list)
    board_crs: str = ""  # Station CRS from which this service was queried

    @property
    def effective_departure(self) -> str | None:
        """Return expected departure HH:MM if known, otherwise scheduled."""
        if self.etd and ":" in self.etd:
            return self.etd
        return self.std

    @property
    def status_text(self) -> str:
        """Human-readable status (On time, Delayed, Cancelled, Exp HH:MM)."""
        if self.is_cancelled or self.etd == "Cancelled":
            return "Cancelled"
        if not self.etd or self.etd == "On time":
            return "On time"
        if self.etd == "Delayed":
            return "Delayed"
        return f"Exp {self.etd}"

    def calling_point(self, crs: str) -> CallingPoint | None:
        """Find a calling point by CRS code (case-insensitive)."""
        target = crs.upper()
        for cp in self.calling_points:
            if cp.crs.upper() == target:
                return cp
        return None

    def calls_at(self, crs: str) -> bool:
        """Return True if this service calls at the given CRS code."""
        return self.calling_point(crs) is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "service_id": self.service_id,
            "rsid": self.rsid,
            "board_crs": self.board_crs,
            "origin_crs": self.origin_crs,
            "origin_name": self.origin_name,
            "destination_crs": self.destination_crs,
            "destination_name": self.destination_name,
            "std": self.std,
            "etd": self.etd,
            "effective_departure": self.effective_departure,
            "platform": self.platform,
            "operator": self.operator,
            "is_cancelled": self.is_cancelled,
            "status_text": self.status_text,
            "delay_reason": self.delay_reason,
            "cancel_reason": self.cancel_reason,
            "calling_points": [cp.to_dict() for cp in self.calling_points],
        }


@dataclass(slots=True)
class JourneyOption:
    """A 1-leg (direct) or 2-leg (interchange) commute option."""

    option_id: str  # Stable ID for UI / notification selection
    route_label: str  # e.g. "Via Weybridge", "Via Virginia Water", "Direct"
    corridor: str  # "primary" | "fallback" | "direct"
    leg1: TrainService
    leg2: TrainService | None = None
    interchange_crs: str | None = None
    interchange_arrival: str | None = None  # HH:MM arrival of leg1 at interchange
    interchange_departure: str | None = None  # HH:MM departure of leg2 from interchange
    destination_crs: str = ""
    destination_arrival: str | None = None  # HH:MM final arrival
    total_duration_min: int | None = None
    connection_margin_sec: int | None = None  # (leg2_etd - door_close) - leg1_eta
    connection_status: str = CONN_DIRECT  # direct|comfortable|tight|at_risk|missed
    is_unofficial_connection: bool = False  # True when < 5 min interchange
    is_viable: bool = True
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "option_id": self.option_id,
            "route_label": self.route_label,
            "corridor": self.corridor,
            "leg1": self.leg1.to_dict(),
            "leg2": self.leg2.to_dict() if self.leg2 else None,
            "interchange_crs": self.interchange_crs,
            "interchange_arrival": self.interchange_arrival,
            "interchange_departure": self.interchange_departure,
            "destination_crs": self.destination_crs,
            "destination_arrival": self.destination_arrival,
            "total_duration_min": self.total_duration_min,
            "connection_margin_sec": self.connection_margin_sec,
            "connection_status": self.connection_status,
            "is_unofficial_connection": self.is_unofficial_connection,
            "is_viable": self.is_viable,
            "notes": self.notes,
        }


@dataclass(slots=True)
class RouteRecommendation:
    """Comparison and recommendation across primary and fallback corridors."""

    direction: str
    origin_crs: str
    destination_crs: str
    recommended_corridor: str  # "primary" | "fallback" | "direct" | "none"
    headline: str  # Human-readable best-route headline
    primary_disrupted: bool = False
    disruption_summary: str | None = None
    options: list[JourneyOption] = field(default_factory=list)
    generated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "direction": self.direction,
            "origin_crs": self.origin_crs,
            "destination_crs": self.destination_crs,
            "recommended_corridor": self.recommended_corridor,
            "headline": self.headline,
            "primary_disrupted": self.primary_disrupted,
            "disruption_summary": self.disruption_summary,
            "options": [o.to_dict() for o in self.options],
            "generated_at": self.generated_at,
        }


@dataclass(slots=True)
class GpsFix:
    """A timestamped GPS location sample from the commuter's device tracker."""

    latitude: float
    longitude: float
    timestamp: datetime
    accuracy_m: float | None = None


@dataclass(slots=True)
class JourneyState:
    """Active journey tracking state held by the integration."""

    status: str = STATE_IDLE
    direction: str = DIRECTION_HOMEBOUND
    lock_mode: str = LOCK_NONE
    active_option: JourneyOption | None = None
    active_leg_index: int = 1  # 1 or 2
    active_service: TrainService | None = None
    connecting_service: TrainService | None = None
    destination_crs: str = "ASN"
    eta_destination: str | None = None
    eta_interchange: str | None = None
    delay_minutes: int = 0
    delay_reason: str | None = None
    connection_margin_sec: int | None = None
    connection_status: str = CONN_DIRECT
    next_stop_name: str | None = None
    next_stop_crs: str | None = None
    next_stop_eta: str | None = None
    last_passed_stop_name: str | None = None
    last_passed_stop_crs: str | None = None
    prompted_at: datetime | None = None
    prompted_options: list[JourneyOption] = field(default_factory=list)
    sent_milestones: set[str] = field(default_factory=set)
    last_notified_eta: str | None = None
    last_notified_delay_reason: str | None = None
    last_connection_alert: str | None = None
    last_platform_notified: str | None = None
    last_connecting_platform_notified: str | None = None
    notification_log: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "direction": self.direction,
            "lock_mode": self.lock_mode,
            "active_leg_index": self.active_leg_index,
            "active_option": self.active_option.to_dict() if self.active_option else None,
            "active_service": self.active_service.to_dict() if self.active_service else None,
            "connecting_service": (
                self.connecting_service.to_dict() if self.connecting_service else None
            ),
            "destination_crs": self.destination_crs,
            "eta_destination": self.eta_destination,
            "eta_interchange": self.eta_interchange,
            "delay_minutes": self.delay_minutes,
            "delay_reason": self.delay_reason,
            "connection_margin_sec": self.connection_margin_sec,
            "connection_status": self.connection_status,
            "next_stop_name": self.next_stop_name,
            "next_stop_crs": self.next_stop_crs,
            "next_stop_eta": self.next_stop_eta,
            "last_passed_stop_name": self.last_passed_stop_name,
            "last_passed_stop_crs": self.last_passed_stop_crs,
            "notification_log": self.notification_log[-20:],
        }
