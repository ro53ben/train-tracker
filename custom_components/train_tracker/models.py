"""Typed data models for Train Tracker."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .const import (
    CONN_DIRECT,
    DIRECTION_HOMEBOUND,
    LOCK_NONE,
    STATE_ARRIVED,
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
    lateness_sec: int | None = None  # Signed seconds vs schedule (+141 => +02:21 late)
    is_cancelled: bool = False
    is_previous: bool = False  # True once departed (or arrived at terminus)
    is_at_station: bool = False  # True when arrived (ata) and dwelling before departure (atd)

    @property
    def effective_time_str(self) -> str | None:
        """Return best available HH:MM time (actual > estimated > scheduled)."""
        for val in (self.at, self.et, self.st):
            if val and ":" in val:
                return val
        return self.st

    @property
    def has_passed(self) -> bool:
        """True once the train has departed an intermediate stop (or arrived at terminus)."""
        if self.is_cancelled or self.is_at_station:
            return False
        return self.is_previous or (self.at is not None and self.at != "No report")

    def to_dict(self) -> dict[str, Any]:
        return {
            "crs": self.crs,
            "location_name": self.location_name,
            "st": self.st,
            "et": self.et,
            "at": self.at,
            "lateness_sec": self.lateness_sec,
            "effective_time": self.effective_time_str,
            "is_cancelled": self.is_cancelled,
            "is_previous": self.is_previous,
            "is_at_station": self.is_at_station,
            "has_passed": self.has_passed,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CallingPoint:
        raw_late = data.get("lateness_sec")
        lateness_sec = int(raw_late) if isinstance(raw_late, int) else None
        return cls(
            crs=str(data.get("crs") or ""),
            location_name=str(data.get("location_name") or ""),
            st=data.get("st"),
            et=data.get("et"),
            at=data.get("at"),
            lateness_sec=lateness_sec,
            is_cancelled=bool(data.get("is_cancelled", False)),
            is_previous=bool(data.get("is_previous", False)),
            is_at_station=bool(data.get("is_at_station", False)),
        )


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
    coaches: int | None = None
    operator: str = ""
    rsid: str | None = None
    is_cancelled: bool = False
    delay_reason: str | None = None
    cancel_reason: str | None = None
    calling_points: list[CallingPoint] = field(default_factory=list)
    board_crs: str = ""  # Station CRS from which this service was queried
    usual_coaches: int | None = None  # Learnt from earlier days; None until known
    inbound: InboundLink | None = None  # Earlier working feeding this train, if Darwin links one
    associations: list[Association] = field(default_factory=list)  # Darwin links, from details

    @property
    def effective_departure(self) -> str | None:
        """Return expected departure HH:MM if known, otherwise scheduled."""
        if self.etd and ":" in self.etd:
            return self.etd
        return self.std

    @property
    def status_text(self) -> str:
        """Human-readable status (On time, Delayed, Cancelled, Exp HH:MM)."""
        from .routing import compute_delay_minutes  # routing imports this module

        if self.is_cancelled or self.etd == "Cancelled":
            return "Cancelled"
        if self.etd == "Delayed":
            return "Delayed"
        # Once a train has left, etd is the time it went
        if compute_delay_minutes(self.std, self.etd) == 0:
            return "On time"
        return f"Exp {self.etd}"

    def calling_point(self, crs: str) -> CallingPoint | None:
        """Find a calling point by CRS code (case-insensitive)."""
        target = crs.upper()
        for cp in self.calling_points:
            if cp.crs.upper() == target:
                return cp
        return None

    def calling_points_from_board(self) -> list[CallingPoint]:
        """Return calling points starting from board_crs onward (if board_crs is present)."""
        if self.board_crs:
            board = self.board_crs.upper()
            for idx, cp in enumerate(self.calling_points):
                if cp.crs.upper() == board:
                    return self.calling_points[idx:]
        return self.calling_points

    def calling_point_after_board(self, crs: str) -> CallingPoint | None:
        """Find a calling point at or after board_crs (safe for circular/loop services)."""
        target = crs.upper()
        for cp in self.calling_points_from_board():
            if cp.crs.upper() == target:
                return cp
        return None

    def calls_at(self, crs: str) -> bool:
        """Return True if this service calls at `crs` at or after board_crs."""
        cp = self.calling_point_after_board(crs)
        return cp is not None and not cp.is_cancelled

    def calls_before(self, crs: str, end_crs: str) -> bool:
        """Return True if this service calls at `crs` between board_crs and `end_crs`."""
        for cp in self.calling_points_from_board()[1:]:
            if cp.crs.upper() == end_crs.upper():
                break
            if cp.crs.upper() == crs.upper() and not cp.is_cancelled:
                return True
        return False

    def arrival_at(self, crs: str) -> str | None:
        """Return when this service gets to `crs` (HH:MM), or None if it doesn't call there."""
        cp = self.calling_point_after_board(crs)
        return cp.effective_time_str if cp and not cp.is_cancelled else None

    @property
    def is_short_formed(self) -> bool:
        """Return True if this train is shorter today than it usually is."""
        if not self.coaches or not self.usual_coaches:
            return False
        return self.coaches < self.usual_coaches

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
            "sta": self.sta,
            "eta": self.eta,
            "effective_departure": self.effective_departure,
            "platform": self.platform,
            "coaches": self.coaches,
            "usual_coaches": self.usual_coaches,
            "is_short_formed": self.is_short_formed,
            "inbound": self.inbound.to_dict() if self.inbound else None,
            "operator": self.operator,
            "is_cancelled": self.is_cancelled,
            "status_text": self.status_text,
            "delay_reason": self.delay_reason,
            "cancel_reason": self.cancel_reason,
            "calling_points": [cp.to_dict() for cp in self.calling_points],
        }

    def to_board_dict(self) -> dict[str, Any]:
        """Serialize for a departure board: only the stops from board_crs onward."""
        return {
            **self.to_dict(),
            "calling_points": [cp.to_dict() for cp in self.calling_points_from_board()],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TrainService:
        raw_coaches = data.get("coaches")
        coaches = int(raw_coaches) if isinstance(raw_coaches, int) and raw_coaches > 0 else None
        return cls(
            service_id=str(data.get("service_id") or ""),
            origin_crs=str(data.get("origin_crs") or ""),
            origin_name=str(data.get("origin_name") or ""),
            destination_crs=str(data.get("destination_crs") or ""),
            destination_name=str(data.get("destination_name") or ""),
            std=data.get("std"),
            etd=data.get("etd"),
            sta=data.get("sta"),
            eta=data.get("eta"),
            platform=str(data["platform"]) if data.get("platform") is not None else None,
            coaches=coaches,
            usual_coaches=data.get("usual_coaches"),
            inbound=_inbound_from(data.get("inbound")),
            operator=str(data.get("operator") or ""),
            rsid=data.get("rsid"),
            is_cancelled=bool(data.get("is_cancelled", False)),
            delay_reason=data.get("delay_reason"),
            cancel_reason=data.get("cancel_reason"),
            calling_points=[
                CallingPoint.from_dict(cp)
                for cp in (data.get("calling_points") or [])
                if isinstance(cp, dict)
            ],
            board_crs=str(data.get("board_crs") or ""),
        )


@dataclass(slots=True)
class JourneyOption:
    """A 1-leg (direct) or 2-leg (interchange) commute option."""

    option_id: str  # Stable ID for UI / notification selection
    route_label: str  # e.g. "Via Weybridge", "Via Virginia Water", "Direct"
    corridor: str  # "primary" (through today's main interchange) | "fallback" | "direct"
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

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> JourneyOption:
        leg2_raw = data.get("leg2")
        return cls(
            option_id=str(data.get("option_id") or ""),
            route_label=str(data.get("route_label") or ""),
            corridor=str(data.get("corridor") or "primary"),
            leg1=TrainService.from_dict(data.get("leg1") or {}),
            leg2=TrainService.from_dict(leg2_raw) if isinstance(leg2_raw, dict) else None,
            interchange_crs=data.get("interchange_crs"),
            interchange_arrival=data.get("interchange_arrival"),
            interchange_departure=data.get("interchange_departure"),
            destination_crs=str(data.get("destination_crs") or ""),
            destination_arrival=data.get("destination_arrival"),
            total_duration_min=data.get("total_duration_min"),
            connection_margin_sec=data.get("connection_margin_sec"),
            connection_status=str(data.get("connection_status") or CONN_DIRECT),
            is_unofficial_connection=bool(data.get("is_unofficial_connection", False)),
            is_viable=bool(data.get("is_viable", True)),
            notes=str(data.get("notes") or ""),
        )


@dataclass(slots=True)
class RouteRecommendation:
    """Comparison and recommendation across every route to the destination."""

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
    next_stop_at_platform: bool = False
    last_passed_stop_name: str | None = None
    last_passed_stop_crs: str | None = None
    last_passed_stop_time: str | None = None
    last_passed_lateness_sec: int | None = None
    last_passed_lateness_text: str | None = None
    prompted_at: datetime | None = None
    arrived_at: datetime | None = None
    prompted_options: list[JourneyOption] = field(default_factory=list)
    sent_milestones: set[str] = field(default_factory=set)
    last_notified_eta: str | None = None
    last_notified_delay_reason: str | None = None
    last_connection_alert: str | None = None
    last_platform_notified: str | None = None
    last_connecting_platform_notified: str | None = None
    sent_short_form_alerts: set[str] = field(default_factory=set)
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
            "next_stop_at_platform": self.next_stop_at_platform,
            "last_passed_stop_name": self.last_passed_stop_name,
            "last_passed_stop_crs": self.last_passed_stop_crs,
            "last_passed_stop_time": self.last_passed_stop_time,
            "last_passed_lateness_sec": self.last_passed_lateness_sec,
            "last_passed_lateness_text": self.last_passed_lateness_text,
            "notification_log": self.notification_log[-20:],
        }

    def to_storage_dict(self, saved_at: datetime) -> dict[str, Any]:
        """Serialize full journey state (including deduplication markers) for HA Store."""
        payload = self.to_dict()
        payload["saved_at"] = saved_at.isoformat()
        payload["prompted_at"] = self.prompted_at.isoformat() if self.prompted_at else None
        payload["arrived_at"] = self.arrived_at.isoformat() if self.arrived_at else None
        payload["prompted_options"] = [o.to_dict() for o in self.prompted_options]
        payload["sent_milestones"] = sorted(self.sent_milestones)
        payload["last_notified_eta"] = self.last_notified_eta
        payload["last_notified_delay_reason"] = self.last_notified_delay_reason
        payload["last_connection_alert"] = self.last_connection_alert
        payload["last_platform_notified"] = self.last_platform_notified
        payload["last_connecting_platform_notified"] = self.last_connecting_platform_notified
        payload["sent_short_form_alerts"] = sorted(self.sent_short_form_alerts)
        return payload

    @classmethod
    def from_storage_dict(
        cls,
        data: dict[str, Any] | None,
        *,
        now: datetime,
        max_age_hours: float = 6.0,
    ) -> JourneyState | None:
        """Restore JourneyState from HA Store if fresh; return None if missing or expired."""
        if not data or not isinstance(data, dict):
            return None
        raw_saved = data.get("saved_at")
        if not raw_saved or not isinstance(raw_saved, str):
            return None
        try:
            saved_at = datetime.fromisoformat(raw_saved)
        except ValueError:
            return None

        # Normalize tz-awareness before comparing
        if saved_at.tzinfo is None and now.tzinfo is not None:
            saved_at = saved_at.replace(tzinfo=now.tzinfo)
        elif saved_at.tzinfo is not None and now.tzinfo is None:
            saved_at = saved_at.replace(tzinfo=None)

        age = now - saved_at
        if age > timedelta(hours=max_age_hours):
            return None

        status = str(data.get("status") or STATE_IDLE)
        if status == STATE_ARRIVED and age > timedelta(minutes=30):
            status = STATE_IDLE

        prompted_at: datetime | None = None
        if isinstance(data.get("prompted_at"), str):
            try:
                prompted_at = datetime.fromisoformat(data["prompted_at"])
            except ValueError:
                prompted_at = None

        arrived_at: datetime | None = None
        if isinstance(data.get("arrived_at"), str):
            try:
                arrived_at = datetime.fromisoformat(data["arrived_at"])
            except ValueError:
                arrived_at = None

        if status == STATE_IDLE:
            return cls(
                status=STATE_IDLE,
                direction=str(data.get("direction") or DIRECTION_HOMEBOUND),
                destination_crs=str(data.get("destination_crs") or "ASN"),
                sent_short_form_alerts=set(data.get("sent_short_form_alerts") or []),
                notification_log=list(data.get("notification_log") or [])[-20:],
            )

        active_opt_raw = data.get("active_option")
        active_svc_raw = data.get("active_service")
        conn_svc_raw = data.get("connecting_service")

        return cls(
            status=status,
            direction=str(data.get("direction") or DIRECTION_HOMEBOUND),
            lock_mode=str(data.get("lock_mode") or LOCK_NONE),
            active_option=(
                JourneyOption.from_dict(active_opt_raw)
                if isinstance(active_opt_raw, dict)
                else None
            ),
            active_leg_index=int(data.get("active_leg_index") or 1),
            active_service=(
                TrainService.from_dict(active_svc_raw)
                if isinstance(active_svc_raw, dict)
                else None
            ),
            connecting_service=(
                TrainService.from_dict(conn_svc_raw)
                if isinstance(conn_svc_raw, dict)
                else None
            ),
            destination_crs=str(data.get("destination_crs") or "ASN"),
            eta_destination=data.get("eta_destination"),
            eta_interchange=data.get("eta_interchange"),
            delay_minutes=int(data.get("delay_minutes") or 0),
            delay_reason=data.get("delay_reason"),
            connection_margin_sec=data.get("connection_margin_sec"),
            connection_status=str(data.get("connection_status") or CONN_DIRECT),
            next_stop_name=data.get("next_stop_name"),
            next_stop_crs=data.get("next_stop_crs"),
            next_stop_eta=data.get("next_stop_eta"),
            next_stop_at_platform=bool(data.get("next_stop_at_platform", False)),
            last_passed_stop_name=data.get("last_passed_stop_name"),
            last_passed_stop_crs=data.get("last_passed_stop_crs"),
            last_passed_stop_time=data.get("last_passed_stop_time"),
            last_passed_lateness_sec=(
                int(data["last_passed_lateness_sec"])
                if isinstance(data.get("last_passed_lateness_sec"), int)
                else None
            ),
            last_passed_lateness_text=data.get("last_passed_lateness_text"),
            prompted_at=prompted_at,
            arrived_at=arrived_at,
            prompted_options=[
                JourneyOption.from_dict(o)
                for o in (data.get("prompted_options") or [])
                if isinstance(o, dict)
            ],
            sent_milestones=set(data.get("sent_milestones") or []),
            last_notified_eta=data.get("last_notified_eta"),
            last_notified_delay_reason=data.get("last_notified_delay_reason"),
            last_connection_alert=data.get("last_connection_alert"),
            last_platform_notified=data.get("last_platform_notified"),
            last_connecting_platform_notified=data.get("last_connecting_platform_notified"),
            sent_short_form_alerts=set(data.get("sent_short_form_alerts") or []),
            notification_log=list(data.get("notification_log") or [])[-20:],
        )

@dataclass(slots=True)
class Association:
    """A Darwin link from a service to another service, at one of its locations."""

    category: str  # Join, Divide, Linked-From or Linked-To
    rid: str  # RID of the associated service
    headcode: str
    at_crs: str  # Location where the link applies
    is_cancelled: bool = False


def _inbound_from(raw: Any) -> InboundLink | None:
    return InboundLink.from_dict(raw) if isinstance(raw, dict) else None


@dataclass(slots=True)
class InboundLink:
    """The earlier working that feeds a train, and how late it is at the link point."""

    category: str
    headcode: str
    origin_name: str
    at_crs: str
    scheduled: str | None = None  # HH:MM at at_crs
    expected: str | None = None  # HH:MM (actual or forecast) at at_crs
    lateness_sec: int | None = None  # Signed seconds vs schedule at at_crs
    is_cancelled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "headcode": self.headcode,
            "origin_name": self.origin_name,
            "at_crs": self.at_crs,
            "scheduled": self.scheduled,
            "expected": self.expected,
            "lateness_sec": self.lateness_sec,
            "is_cancelled": self.is_cancelled,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> InboundLink:
        late = data.get("lateness_sec")
        return cls(
            category=str(data.get("category") or ""),
            headcode=str(data.get("headcode") or ""),
            origin_name=str(data.get("origin_name") or ""),
            at_crs=str(data.get("at_crs") or ""),
            scheduled=data.get("scheduled"),
            expected=data.get("expected"),
            lateness_sec=int(late) if isinstance(late, int) else None,
            is_cancelled=bool(data.get("is_cancelled")),
        )
