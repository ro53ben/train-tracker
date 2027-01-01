"""Journey state machine, live progress tracking, and notification event generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .const import (
    CONN_AT_RISK,
    CONN_DIRECT,
    CONN_MISSED,
    CONN_TIGHT,
    DEFAULT_DELAY_ALERT_MIN,
    DEFAULT_DOOR_CLOSE_SEC,
    DEFAULT_MILESTONE_STATIONS,
    DEFAULT_MIN_CHANGE_SEC,
    DIRECTION_HOMEBOUND,
    LOCK_CONFIRMED,
    LOCK_GPS_GUESSED,
    STATE_ARRIVED,
    STATE_AWAITING_CONFIRMATION,
    STATE_IDLE,
    STATE_TRACKING,
    station_name,
)
from .matcher import (
    guess_train_from_gps,
    has_departed_station,
    is_approaching_station,
    is_heading_to_station,
)
from .models import GpsFix, JourneyOption, JourneyState, TrainService
from .routing import (
    compute_delay_minutes,
    diff_minutes,
    evaluate_connection,
    format_margin,
)


@dataclass(slots=True)
class NotificationEvent:
    """A notification to dispatch to either the commuter or their partner."""

    recipient: str  # "commuter" | "partner"
    kind: str  # prompt|gps_guess|platform_change|connection_risk|started|milestone|delay|arrived
    title: str
    message: str
    tag: str | None = None
    options: list[JourneyOption] = field(default_factory=list)
    extra: dict[str, str] = field(default_factory=dict)


def format_lateness_text(lateness_sec: int | None) -> str | None:
    """Format departure lateness seconds as 'On time +00:00' or 'Late +02:21'.

    Clamps negative track-circuit berth offsets (a few seconds before :00) to +00:00
    since passenger trains do not depart ahead of scheduled departure time.
    """
    if lateness_sec is None:
        return None
    clamped = max(0, lateness_sec)
    mins, secs = divmod(clamped, 60)
    if clamped < 60:
        return f"On time +{mins:02d}:{secs:02d}"
    return f"Late +{mins:02d}:{secs:02d}"


class JourneyEngine:
    """Pure state machine managing commute approach, lock-on, tracking, and alerts."""

    def __init__(
        self,
        *,
        commuter_name: str = "Ben",
        home_station: str = "ASN",
        work_station: str = "WAT",
        interchanges: tuple[str, ...] = ("WYB", "WOK", "VIR"),
        approach_radius_m: int = 1800,
        response_timeout_min: int = 8,
        min_change_sec: int = DEFAULT_MIN_CHANGE_SEC,
        door_close_sec: int = DEFAULT_DOOR_CLOSE_SEC,
        delay_alert_min: int = DEFAULT_DELAY_ALERT_MIN,
        milestone_stations: tuple[str, ...] = DEFAULT_MILESTONE_STATIONS,
    ) -> None:
        self.commuter_name = commuter_name
        self.home_station = home_station.upper()
        self.work_station = work_station.upper()
        self.interchanges = interchanges
        self.approach_radius_m = approach_radius_m
        self.response_timeout_min = response_timeout_min
        self.min_change_sec = min_change_sec
        self.door_close_sec = door_close_sec
        self.delay_alert_min = delay_alert_min
        self.milestone_stations = tuple(s.upper() for s in milestone_stations)

        self.state = JourneyState(destination_crs=self.home_station)
        self._gps_history: list[GpsFix] = []
        self._dismissed_until: datetime | None = None

    @property
    def gps_history(self) -> list[GpsFix]:
        return list(self._gps_history)

    def record_gps_fix(self, fix: GpsFix) -> None:
        """Append a GPS fix and retain the last 30 samples (up to ~2 hours)."""
        self._gps_history.append(fix)
        if len(self._gps_history) > 30:
            self._gps_history = self._gps_history[-30:]

    def is_tracking(self, option_id: str) -> bool:
        """True while this is the journey being tracked, and it hasn't finished."""
        return (
            self.state.status == STATE_TRACKING
            and self.state.active_option is not None
            and self.state.active_option.option_id == option_id
        )

    def dismiss_prompt(self, *, now: datetime, snooze_minutes: int = 45) -> None:
        """User tapped 'Not travelling' — return to idle and suppress re-prompting."""
        self._dismissed_until = now + timedelta(minutes=snooze_minutes)
        # An old prompt can still be on the phone, so it mustn't end a journey it didn't start
        if self.state.status != STATE_TRACKING or self.state.prompted_options:
            self.reset()

    def reset(self) -> None:
        """Reset journey state back to idle while preserving daily short-form dedup set."""
        log = self.state.notification_log[-20:]
        short_alerts = set(list(self.state.sent_short_form_alerts)[-60:])
        self.state = JourneyState(
            status=STATE_IDLE,
            direction=self.state.direction,
            destination_crs=self.home_station,
            sent_short_form_alerts=short_alerts,
            notification_log=log,
        )

    def evaluate_approach_and_timeout(
        self,
        *,
        now: datetime,
        in_evening_window: bool,
        homebound_options: list[JourneyOption],
    ) -> list[NotificationEvent]:
        """Check GPS for Waterloo approach (prompt) or confirmation timeout (GPS guess)."""
        events: list[NotificationEvent] = []

        # 1. Idle -> Approaching Waterloo -> Prompt commuter
        if self.state.status == STATE_IDLE:
            if not in_evening_window:
                return events
            if self._dismissed_until and now < self._dismissed_until:
                return events
            if not is_approaching_station(
                self._gps_history,
                self.work_station,
                radius_m=float(self.approach_radius_m),
            ):
                return events

            viable = [o for o in homebound_options if not o.leg1.is_cancelled][:3]
            self.state.status = STATE_AWAITING_CONFIRMATION
            self.state.direction = DIRECTION_HOMEBOUND
            self.state.destination_crs = self.home_station
            self.state.prompted_at = now
            self.state.prompted_options = viable

            summary_lines = self._format_options_summary(viable)
            events.append(
                NotificationEvent(
                    recipient="commuter",
                    kind="prompt",
                    title=f"Heading home from {station_name(self.work_station)}?",
                    message=(
                        summary_lines
                        if summary_lines
                        else "Tap to open Train Tracker and view live departures."
                    ),
                    tag="train_tracker_prompt",
                    options=viable,
                )
            )
            self._log_event(now, "commuter", f"Prompted approaching {self.work_station}")
            return events

        # 2. Awaiting confirmation -> Check for newly allocated platforms OR timeout GPS guess
        if self.state.status == STATE_AWAITING_CONFIRMATION and self.state.prompted_at:
            fresh_by_sid = {o.leg1.service_id: o for o in homebound_options}
            for prompted_opt in self.state.prompted_options:
                fresh = fresh_by_sid.get(prompted_opt.leg1.service_id)
                if (
                    fresh is not None
                    and prompted_opt.leg1.platform is None
                    and fresh.leg1.platform
                ):
                    prompted_opt.leg1.platform = fresh.leg1.platform
                    if fresh.leg1.coaches:
                        prompted_opt.leg1.coaches = fresh.leg1.coaches
                    dep = prompted_opt.leg1.std or prompted_opt.leg1.effective_departure or "?"
                    coach_str = self._coach_label(prompted_opt.leg1)
                    coach_suffix = f" ({coach_str})" if coach_str else ""
                    msg = (
                        f"Platform {fresh.leg1.platform} allocated for the {dep} "
                        f"{prompted_opt.route_label}{coach_suffix} "
                        f"(due {station_name(self.state.destination_crs)} "
                        f"{prompted_opt.destination_arrival or '?'})."
                    )
                    events.append(
                        NotificationEvent(
                            recipient="commuter",
                            kind="platform_allocated",
                            title=(
                                f"Platform {fresh.leg1.platform} — {dep} Train{coach_suffix}"
                            ),
                            message=msg,
                            tag=f"train_tracker_plat_{prompted_opt.leg1.service_id}",
                            options=self.state.prompted_options,
                        )
                    )
                    self._log_event(now, "commuter", msg)

            candidates = self.state.prompted_options or homebound_options
            # The work station, or the interchange after a missed connection
            origin_crs = (candidates[0].leg1.board_crs if candidates else "") or self.work_station
            elapsed = now - self.state.prompted_at
            departed = has_departed_station(self._gps_history, origin_crs)
            timed_out = elapsed >= timedelta(minutes=self.response_timeout_min)

            if elapsed >= timedelta(minutes=max(45, self.response_timeout_min * 4)):
                # Prompt expired — go back to idle quietly
                self.reset()
            elif timed_out and departed:
                guessed = guess_train_from_gps(
                    self._gps_history,
                    candidates,
                    now=now,
                    origin_crs=origin_crs,
                )
                if guessed is not None:
                    events.extend(
                        self.lock_option(
                            guessed,
                            direction=self.state.direction,
                            lock_mode=LOCK_GPS_GUESSED,
                            now=now,
                        )
                    )

        return events

    def lock_option(
        self,
        option: JourneyOption,
        *,
        direction: str = DIRECTION_HOMEBOUND,
        lock_mode: str = LOCK_CONFIRMED,
        now: datetime | None = None,
    ) -> list[NotificationEvent]:
        """Lock onto a chosen (or GPS-guessed) JourneyOption."""
        ts = now or datetime.now()
        events: list[NotificationEvent] = []

        self.state.status = STATE_TRACKING
        self.state.direction = direction
        self.state.lock_mode = lock_mode
        self.state.active_option = option
        self.state.active_leg_index = 1
        self.state.active_service = option.leg1
        self.state.connecting_service = option.leg2
        self.state.destination_crs = option.destination_crs or self.home_station
        self.state.eta_interchange = option.interchange_arrival
        self.state.eta_destination = option.destination_arrival or option.interchange_arrival
        self.state.connection_margin_sec = option.connection_margin_sec
        self.state.connection_status = option.connection_status
        self.state.delay_minutes = compute_delay_minutes(option.leg1.std, option.leg1.etd)
        self.state.delay_reason = option.leg1.delay_reason or option.leg1.cancel_reason
        self.state.sent_milestones = set()
        self.state.last_notified_eta = self.state.eta_destination
        self.state.last_notified_delay_reason = self.state.delay_reason
        self.state.last_connection_alert = None
        self.state.last_platform_notified = option.leg1.platform
        self.state.last_connecting_platform_notified = (
            option.leg2.platform if option.leg2 else None
        )
        self.state.arrived_at = None

        self._update_next_and_passed_stops(option.leg1)

        # Warn immediately if Leg 1 or Connecting Leg 2 is short-formed
        events.extend(
            self._check_option_short_formed(option.leg1, option.leg2, option.interchange_crs, ts)
        )

        plat_str = f" (Plat {option.leg1.platform})" if option.leg1.platform else ""
        dest_name = station_name(self.state.destination_crs)
        eta_str = self.state.eta_destination or "TBC"

        # If GPS guessed, ask commuter to confirm/override
        if lock_mode == LOCK_GPS_GUESSED:
            msg = (
                f"Auto-matched to {option.leg1.std} {option.route_label}{plat_str}, "
                f"due {dest_name} {eta_str}. Tap if wrong."
            )
            events.append(
                NotificationEvent(
                    recipient="commuter",
                    kind="gps_guess",
                    title="Train Tracker: Auto-matched train",
                    message=msg,
                    tag="train_tracker_guess",
                    options=[option],
                )
            )
            self._log_event(ts, "commuter", msg)

        # Notify Jo ONLY on homebound journeys
        if direction == DIRECTION_HOMEBOUND:
            via = option.interchange_crs or next(
                (
                    crs
                    for crs in self.interchanges
                    if option.leg1.calls_before(crs, self.state.destination_crs)
                ),
                None,
            )
            via_note = f" (via {station_name(via)})" if via else ""

            jo_msg = (
                f"{self.commuter_name} is on the {option.leg1.std} from "
                f"{station_name(option.leg1.board_crs or self.work_station)}"
                f"{via_note}, due at {dest_name} at {eta_str}."
            )
            events.append(
                NotificationEvent(
                    recipient="partner",
                    kind="started",
                    title="Train Update",
                    message=jo_msg,
                    tag="train_tracker_jo",
                )
            )
            self._log_event(ts, "partner", jo_msg)

        return events

    def stop_at_interchange(self, *, now: datetime | None = None) -> list[NotificationEvent]:
        """User opted to end the journey at the interchange (e.g. pickup at Weybridge)."""
        ts = now or datetime.now()
        events: list[NotificationEvent] = []
        if not self.state.active_option or not self.state.active_option.interchange_crs:
            return events

        interchange = self.state.active_option.interchange_crs
        self.state.connecting_service = None
        self.state.destination_crs = interchange
        self.state.eta_destination = self.state.eta_interchange
        self.state.connection_status = CONN_DIRECT
        self.state.connection_margin_sec = None

        if self.state.direction == DIRECTION_HOMEBOUND:
            msg = (
                f"{self.commuter_name} is finishing at {station_name(interchange)} "
                f"(due {self.state.eta_destination or 'TBC'})."
            )
            events.append(
                NotificationEvent(
                    recipient="partner",
                    kind="milestone",
                    title="Train Update",
                    message=msg,
                    tag="train_tracker_jo",
                )
            )
            self._log_event(ts, "partner", msg)
        return events

    def prompt_next_trains(
        self,
        options: list[JourneyOption],
        *,
        now: datetime,
    ) -> NotificationEvent:
        """Missed connection: ask which of the next trains from the interchange to track."""
        destination_crs = self.state.destination_crs
        self.reset()  # keeps the direction
        self.state.status = STATE_AWAITING_CONFIRMATION
        self.state.destination_crs = destination_crs
        self.state.prompted_at = now
        self.state.prompted_options = options

        interchange_crs = options[0].leg1.board_crs
        lines = []
        for i, opt in enumerate(options, start=1):
            dep = opt.leg1.effective_departure or "?"
            plat = f" P{opt.leg1.platform}" if opt.leg1.platform else ""
            lines.append(f"{i}. {dep}{plat} → arr {opt.destination_arrival or '?'}")

        self._log_event(
            now, "commuter", f"Offered the next trains from {station_name(interchange_crs)}"
        )
        return NotificationEvent(
            recipient="commuter",
            kind="prompt",
            title=f"Next trains from {interchange_crs}",
            message=(
                f"Sorry you missed it. Next options to {station_name(destination_crs)}:\n"
                + "\n".join(lines)
            ),
            tag="train_tracker_missed_conn",
            options=options,
        )

    def update_active_service(
        self,
        updated_active: TrainService,
        *,
        updated_connecting: TrainService | None = None,
        now: datetime | None = None,
    ) -> list[NotificationEvent]:
        """Process fresh live data for the locked train (and optional Leg 2 connection)."""
        if self.state.status != STATE_TRACKING:
            return []

        ts = now or datetime.now()
        events: list[NotificationEvent] = []
        self.state.active_service = updated_active
        if updated_connecting is not None:
            self.state.connecting_service = updated_connecting

        self._update_next_and_passed_stops(updated_active)

        # 1. Platform allocation, platform change, and short-form alerts
        origin_cp = updated_active.calling_point_after_board(updated_active.board_crs)
        origin_passed = origin_cp.has_passed if origin_cp else False
        if not origin_passed:
            sf_evt = self._check_service_short_formed(updated_active, ts=ts)
            if sf_evt:
                events.append(sf_evt)
        if not origin_passed and updated_active.platform:
            coach_str = self._coach_label(updated_active)
            coach_suffix = f" ({coach_str})" if coach_str else ""
            if self.state.last_platform_notified is None:
                board_name = station_name(updated_active.board_crs or self.work_station)
                msg = (
                    f"Platform {updated_active.platform} allocated for your "
                    f"{updated_active.std} from {board_name} to "
                    f"{updated_active.destination_name}{coach_suffix} "
                    f"({updated_active.status_text})."
                )
                events.append(
                    NotificationEvent(
                        recipient="commuter",
                        kind="platform_allocated",
                        title=(
                            f"Platform {updated_active.platform} — "
                            f"{updated_active.std} Train{coach_suffix}"
                        ),
                        message=msg,
                        tag="train_tracker_platform",
                    )
                )
                self._log_event(ts, "commuter", msg)
            elif updated_active.platform != self.state.last_platform_notified:
                msg = (
                    f"Platform change for your {updated_active.std} train{coach_suffix}: "
                    f"now Platform {updated_active.platform} "
                    f"(was {self.state.last_platform_notified})."
                )
                events.append(
                    NotificationEvent(
                        recipient="commuter",
                        kind="platform_change",
                        title=f"Platform {updated_active.platform} (Changed){coach_suffix}",
                        message=msg,
                        tag="train_tracker_platform",
                    )
                )
                self._log_event(ts, "commuter", msg)
            self.state.last_platform_notified = updated_active.platform

        # 2. Update ETAs and connection margin
        opt = self.state.active_option
        interchange_crs = opt.interchange_crs if opt else None

        if self.state.active_leg_index == 1 and interchange_crs and self.state.connecting_service:
            inter_cp = updated_active.calling_point_after_board(interchange_crs)
            if inter_cp and inter_cp.effective_time_str:
                self.state.eta_interchange = inter_cp.effective_time_str
                self.state.delay_minutes = compute_delay_minutes(
                    inter_cp.st, inter_cp.effective_time_str
                )

            conn_svc = self.state.connecting_service
            conn_sf_evt = self._check_service_short_formed(
                conn_svc,
                ts=ts,
                is_connection=True,
                interchange_crs=interchange_crs,
            )
            if conn_sf_evt:
                events.append(conn_sf_evt)

            if conn_svc.platform:
                if self.state.last_connecting_platform_notified is None:
                    c_msg = (
                        f"Platform {conn_svc.platform} allocated at "
                        f"{station_name(interchange_crs)} for your {conn_svc.std} connection."
                    )
                    events.append(
                        NotificationEvent(
                            recipient="commuter",
                            kind="platform_allocated",
                            title=(
                                f"Platform {conn_svc.platform} at "
                                f"{station_name(interchange_crs)}"
                            ),
                            message=c_msg,
                            tag="train_tracker_conn_platform",
                        )
                    )
                    self._log_event(ts, "commuter", c_msg)
                elif conn_svc.platform != self.state.last_connecting_platform_notified:
                    c_msg = (
                        f"Platform change at {station_name(interchange_crs)}: "
                        f"{conn_svc.std} connection is now Platform {conn_svc.platform} "
                        f"(was {self.state.last_connecting_platform_notified})."
                    )
                    events.append(
                        NotificationEvent(
                            recipient="commuter",
                            kind="platform_change",
                            title=(
                                f"Platform {conn_svc.platform} at "
                                f"{station_name(interchange_crs)} (Changed)"
                            ),
                            message=c_msg,
                            tag="train_tracker_conn_platform",
                        )
                    )
                    self._log_event(ts, "commuter", c_msg)
                self.state.last_connecting_platform_notified = conn_svc.platform

            margin_sec, conn_status, _ = evaluate_connection(
                self.state.eta_interchange,
                conn_svc.effective_departure,
                min_change_sec=self.min_change_sec,
                door_close_sec=self.door_close_sec,
            )
            self.state.connection_margin_sec = margin_sec
            self.state.connection_status = conn_status

            # Update final destination ETA from Leg 2
            dest_cp = conn_svc.calling_point_after_board(self.state.destination_crs)
            if dest_cp and dest_cp.effective_time_str:
                self.state.eta_destination = dest_cp.effective_time_str

            # Alert commuter ahead of time if connection becomes at-risk or missed
            if conn_status in (CONN_AT_RISK, CONN_MISSED) and (
                self.state.last_connection_alert != conn_status
            ):
                plat = f" (Plat {conn_svc.platform})" if conn_svc.platform else ""
                if conn_status == CONN_MISSED:
                    alert_msg = (
                        f"Likely missing the {conn_svc.std} {interchange_crs}→"
                        f"{self.state.destination_crs}{plat} "
                        f"(margin {format_margin(margin_sec)}). "
                        f"Your train arrives {interchange_crs} at {self.state.eta_interchange}."
                    )
                else:
                    alert_msg = (
                        f"Tight connection at {interchange_crs}! Only "
                        f"{format_margin(margin_sec)} before doors close on the "
                        f"{conn_svc.std}{plat}."
                    )
                events.append(
                    NotificationEvent(
                        recipient="commuter",
                        kind="connection_risk",
                        title=f"{station_name(interchange_crs)} Connection Alert",
                        message=alert_msg,
                        tag="train_tracker_conn",
                        options=[opt],
                    )
                )
                self._log_event(ts, "commuter", alert_msg)
                self.state.last_connection_alert = conn_status

            # Prompt commuter to confirm tight connection when leg1 reaches interchange
            prompt_key = f"connection_prompt:{interchange_crs}"
            if (
                inter_cp
                and (inter_cp.has_passed or inter_cp.is_at_station)
                and conn_status in (CONN_TIGHT, CONN_AT_RISK)
                and prompt_key not in self.state.sent_milestones
            ):
                self.state.sent_milestones.add(prompt_key)
                dep = conn_svc.effective_departure or conn_svc.std or "?"
                plat = f" (Platform {conn_svc.platform})" if conn_svc.platform else ""
                msg = (
                    f"Did you board the {dep}{plat} connection at "
                    f"{station_name(interchange_crs)}?"
                )
                events.append(
                    NotificationEvent(
                        recipient="commuter",
                        kind="connection_prompt",
                        title=f"Did you make the {dep}?",
                        message=msg,
                        tag="train_tracker_conn_prompt",
                        options=[opt],
                    )
                )
                self._log_event(ts, "commuter", msg)

            # Handoff to Leg 2 once Leg 1 arrives at interchange
            if (
                inter_cp
                and (inter_cp.has_passed or inter_cp.is_at_station)
                and conn_status != CONN_MISSED
            ):
                self.state.active_leg_index = 2
                self.state.active_service = conn_svc
                self.state.connecting_service = None
                self.state.last_platform_notified = (
                    self.state.last_connecting_platform_notified or conn_svc.platform
                )
                self._update_next_and_passed_stops(conn_svc)
        else:
            # Single-leg or currently on Leg 2
            dest_cp = updated_active.calling_point_after_board(self.state.destination_crs)
            if dest_cp and dest_cp.effective_time_str:
                self.state.eta_destination = dest_cp.effective_time_str
                self.state.delay_minutes = compute_delay_minutes(
                    dest_cp.st, dest_cp.effective_time_str
                )

        # 3. Delay / cancellation reason updates (Jo on homebound)
        new_reason = updated_active.cancel_reason or updated_active.delay_reason
        self.state.delay_reason = new_reason
        if self.state.direction == DIRECTION_HOMEBOUND:
            events.extend(self._evaluate_partner_updates(updated_active, ts))

        # 4. Check arrival at final destination ONLY when on the final leg (no pending connection)
        #    and strictly at or after board_crs (so a loop train originating at WAT never triggers
        #    premature arrival on Leg 1 ASN -> WYB).
        if self.state.connecting_service is None:
            final_cp = self.state.active_service.calling_point_after_board(
                self.state.destination_crs
            )
            if final_cp and (final_cp.has_passed or final_cp.is_at_station):
                self.state.status = STATE_ARRIVED
                self.state.arrived_at = ts
                if (
                    self.state.direction == DIRECTION_HOMEBOUND
                    and f"arrived:{self.state.destination_crs}" not in self.state.sent_milestones
                ):
                    self.state.sent_milestones.add(f"arrived:{self.state.destination_crs}")
                    arr_time = final_cp.at or final_cp.effective_time_str or ""
                    arr_suffix = f" ({arr_time})" if arr_time and ":" in arr_time else ""
                    msg = (
                        f"{self.commuter_name}'s train has arrived at "
                        f"{station_name(self.state.destination_crs)}{arr_suffix}."
                    )
                    events.append(
                        NotificationEvent(
                            recipient="partner",
                            kind="arrived",
                            title="Train Arrived",
                            message=msg,
                            tag="train_tracker_jo",
                        )
                    )
                    self._log_event(ts, "partner", msg)

        return events

    def _evaluate_partner_updates(
        self,
        service: TrainService,
        ts: datetime,
    ) -> list[NotificationEvent]:
        """Generate deduplicated milestone & delay notifications for Jo."""
        events: list[NotificationEvent] = []
        dest_name = station_name(self.state.destination_crs)

        # A. Delay / ETA slip alert
        eta_shift = 0
        if self.state.last_notified_eta and self.state.eta_destination:
            delta = diff_minutes(self.state.last_notified_eta, self.state.eta_destination)
            if delta is not None:
                eta_shift = delta

        reason_is_new = bool(
            self.state.delay_reason
            and self.state.delay_reason != self.state.last_notified_delay_reason
        )
        if abs(eta_shift) >= self.delay_alert_min or (
            reason_is_new and self.state.delay_minutes >= 3
        ):
            reason_part = f" ({self.state.delay_reason})" if self.state.delay_reason else ""
            delay_part = (
                f"running {self.state.delay_minutes} mins late"
                if self.state.delay_minutes > 0
                else "now back on schedule"
            )
            msg = (
                f"{self.commuter_name}'s train is {delay_part}{reason_part}. "
                f"ETA at {dest_name}: {self.state.eta_destination or 'TBC'}."
            )
            events.append(
                NotificationEvent(
                    recipient="partner",
                    kind="delay",
                    title="Train Delay Update",
                    message=msg,
                    tag="train_tracker_jo",
                )
            )
            self._log_event(ts, "partner", msg)
            self.state.last_notified_eta = self.state.eta_destination
            self.state.last_notified_delay_reason = self.state.delay_reason

        # B. Key intermediate station milestones (only stops from board_crs onward)
        for cp in service.calling_points_from_board():
            crs = cp.crs.upper()
            if crs == self.state.destination_crs:
                continue
            if crs not in self.milestone_stations:
                continue
            if not cp.has_passed:
                continue
            key = f"passed:{crs}"
            if key in self.state.sent_milestones:
                continue
            self.state.sent_milestones.add(key)

            # Skip emitting a "has passed <origin>" milestone for the boarding station
            if crs == service.board_crs:
                continue

            delay_note = (
                f" ({self.state.delay_minutes} min late)"
                if self.state.delay_minutes >= 2
                else ""
            )
            eta_part = (
                f" Due {dest_name} {self.state.eta_destination}."
                if self.state.eta_destination
                else ""
            )
            msg = (
                f"{self.commuter_name}'s train has passed {cp.location_name}"
                f"{delay_note}.{eta_part}"
            )
            events.append(
                NotificationEvent(
                    recipient="partner",
                    kind="milestone",
                    title="Train Update",
                    message=msg,
                    tag="train_tracker_jo",
                )
            )
            self._log_event(ts, "partner", msg)

        return events

    def _update_next_and_passed_stops(self, service: TrainService) -> None:
        last_passed = None
        next_stop = None
        for cp in service.calling_points:
            if cp.has_passed:
                last_passed = cp
            elif not cp.is_cancelled and next_stop is None:
                next_stop = cp

        self.state.last_passed_stop_name = last_passed.location_name if last_passed else None
        self.state.last_passed_stop_crs = last_passed.crs if last_passed else None
        self.state.last_passed_stop_time = last_passed.effective_time_str if last_passed else None
        self.state.last_passed_lateness_sec = last_passed.lateness_sec if last_passed else None
        self.state.last_passed_lateness_text = (
            format_lateness_text(last_passed.lateness_sec) if last_passed else None
        )
        self.state.next_stop_name = next_stop.location_name if next_stop else None
        self.state.next_stop_crs = next_stop.crs if next_stop else None
        self.state.next_stop_eta = next_stop.effective_time_str if next_stop else None
        self.state.next_stop_at_platform = bool(next_stop.is_at_station) if next_stop else False

    def _coach_label(self, svc: TrainService) -> str:
        """Format coach count label for notifications (highlighting short formations)."""
        if not svc.coaches:
            return ""
        if svc.is_short_formed:
            return f"short-formed: {svc.coaches} coaches, usually {svc.usual_coaches}"
        return f"{svc.coaches} coaches"

    def _check_service_short_formed(
        self,
        svc: TrainService,
        *,
        ts: datetime,
        is_connection: bool = False,
        interchange_crs: str | None = None,
    ) -> NotificationEvent | None:
        """Emit a one-time prior warning if `svc` is short-formed."""
        if svc.is_cancelled or not svc.is_short_formed:
            return None
        if svc.service_id in self.state.sent_short_form_alerts:
            return None

        self.state.sent_short_form_alerts.add(svc.service_id)
        if is_connection and interchange_crs:
            title = f"Short-Formed Connection ({svc.coaches} coaches)"
            msg = (
                f"Prior warning: the {svc.std} connecting train at "
                f"{station_name(interchange_crs)} to {svc.destination_name} "
                f"is short-formed ({svc.coaches} coaches, usually {svc.usual_coaches})."
            )
        else:
            board_name = station_name(svc.board_crs or self.work_station)
            title = f"Short-Formed Train ({svc.coaches} coaches)"
            msg = (
                f"Prior warning: the {svc.std} from {board_name} to "
                f"{svc.destination_name} is short-formed "
                f"({svc.coaches} coaches, usually {svc.usual_coaches})."
            )
        self._log_event(ts, "commuter", msg)
        return NotificationEvent(
            recipient="commuter",
            kind="short_formed",
            title=title,
            message=msg,
            tag=f"train_tracker_short_{svc.service_id}",
        )

    def _check_option_short_formed(
        self,
        leg1: TrainService,
        leg2: TrainService | None,
        interchange_crs: str | None,
        ts: datetime,
    ) -> list[NotificationEvent]:
        events: list[NotificationEvent] = []
        e1 = self._check_service_short_formed(leg1, ts=ts)
        if e1:
            events.append(e1)
        if leg2:
            e2 = self._check_service_short_formed(
                leg2,
                ts=ts,
                is_connection=True,
                interchange_crs=interchange_crs,
            )
            if e2:
                events.append(e2)
        return events

    def evaluate_station_short_formations(
        self,
        options: list[JourneyOption],
        *,
        now: datetime,
    ) -> list[NotificationEvent]:
        """Warn about short trains on the way to the home station, before one is chosen.

        A chosen journey warns about its own trains, and the prompt for the way home lists
        coach numbers, so nothing else needs warning about.
        """
        if self.state.status != STATE_IDLE or not is_heading_to_station(
            self._gps_history,
            self.home_station,
            now=now,
            radius_m=float(self.approach_radius_m),
        ):
            return []
        return self.evaluate_corridor_short_formations(options, now=now, horizon_minutes=30)

    def evaluate_corridor_short_formations(
        self,
        options: list[JourneyOption],
        *,
        now: datetime,
        horizon_minutes: int = 60,
    ) -> list[NotificationEvent]:
        """Warn ahead of time if any upcoming commute service within `horizon_minutes` is short."""
        now_hhmm = now.strftime("%H:%M")
        lines: list[str] = []
        first_sid = ""

        for opt in options:
            if not opt.is_viable or opt.leg1.is_cancelled:
                continue
            mins_away = diff_minutes(now_hhmm, opt.leg1.effective_departure)
            if mins_away is None or not (0 <= mins_away <= horizon_minutes):
                continue

            for svc, is_conn in ((opt.leg1, False), (opt.leg2, True)):
                if svc is None or svc.is_cancelled:
                    continue
                if not svc.is_short_formed:
                    continue
                if svc.service_id in self.state.sent_short_form_alerts:
                    continue
                self.state.sent_short_form_alerts.add(svc.service_id)
                if not first_sid:
                    first_sid = svc.service_id
                board_label = (
                    station_name(opt.interchange_crs)
                    if (is_conn and opt.interchange_crs)
                    else station_name(svc.board_crs)
                )
                lines.append(
                    f"• {svc.std} from {board_label} to {svc.destination_name}: "
                    f"{svc.coaches} coaches, usually {svc.usual_coaches}"
                )

        if not lines:
            return []

        title = (
            "Short-Formed Train Warning"
            if len(lines) == 1
            else f"Short-Formed Trains ({len(lines)})"
        )
        msg = "Prior warning — short-formed service(s) upcoming:\n" + "\n".join(lines)
        self._log_event(now, "commuter", msg.replace("\n", " "))
        return [
            NotificationEvent(
                recipient="commuter",
                kind="short_formed",
                title=title,
                message=msg,
                tag=f"train_tracker_short_{first_sid}",
            )
        ]

    def _format_options_summary(self, options: list[JourneyOption]) -> str:
        lines: list[str] = []
        for opt in options[:3]:
            plat = f"Plat {opt.leg1.platform}" if opt.leg1.platform else "Plat TBC"
            coach_str = self._coach_label(opt.leg1)
            plat_coach = f"{plat}, {coach_str}" if coach_str else plat
            dep = opt.leg1.effective_departure or opt.leg1.std or "?"
            arr = opt.destination_arrival or opt.interchange_arrival or "?"
            conn_tag = ""
            if opt.connection_status == CONN_TIGHT:
                conn_tag = f" [tight {format_margin(opt.connection_margin_sec)}]"
            elif opt.connection_status == CONN_AT_RISK:
                conn_tag = f" [risky {format_margin(opt.connection_margin_sec)}]"
            lines.append(f"• {dep} ({plat_coach}) {opt.route_label} → arr {arr}{conn_tag}")
        return "\n".join(lines)

    def _log_event(self, ts: datetime, recipient: str, message: str) -> None:
        self.state.notification_log.append(
            {
                "time": ts.strftime("%H:%M"),
                "recipient": recipient,
                "message": message,
            }
        )
        if len(self.state.notification_log) > 25:
            self.state.notification_log = self.state.notification_log[-25:]
