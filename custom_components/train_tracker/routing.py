"""Multi-leg commute routing, unofficial tight connections, and corridor advisor."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from .const import (
    CONN_AT_RISK,
    CONN_COMFORTABLE,
    CONN_DIRECT,
    CONN_MISSED,
    CONN_TIGHT,
    DEFAULT_COMFORTABLE_MARGIN_SEC,
    DEFAULT_DOOR_CLOSE_SEC,
    DEFAULT_MIN_CHANGE_SEC,
    station_name,
)
from .models import JourneyOption, RouteRecommendation, TrainService


def parse_hhmm_to_minutes(hhmm: str | None) -> int | None:
    """Convert 'HH:MM' to minutes since midnight (0..1439)."""
    if not hhmm or ":" not in hhmm:
        return None
    try:
        parts = hhmm.strip().split(":")
        h, m = int(parts[0]), int(parts[1])
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except (ValueError, IndexError):
        return None
    return None


def diff_minutes(start_hhmm: str | None, end_hhmm: str | None) -> int | None:
    """Compute signed minutes from start_hhmm to end_hhmm, handling midnight rollover.

    Assumes differences are within [-4 hours, +20 hours].
    """
    s = parse_hhmm_to_minutes(start_hhmm)
    e = parse_hhmm_to_minutes(end_hhmm)
    if s is None or e is None:
        return None
    delta = e - s
    if delta < -240:
        delta += 1440
    elif delta > 1200:
        delta -= 1440
    return delta


def compute_delay_minutes(scheduled: str | None, expected: str | None) -> int:
    """Compute delay in minutes (0 if on time or unknown)."""
    if not scheduled or not expected or expected in ("On time", "Delayed", "Cancelled"):
        return 0
    delta = diff_minutes(scheduled, expected)
    return max(0, delta) if delta is not None else 0


def evaluate_connection(
    leg1_arrival_hhmm: str | None,
    leg2_departure_hhmm: str | None,
    *,
    min_change_sec: int = DEFAULT_MIN_CHANGE_SEC,
    door_close_sec: int = DEFAULT_DOOR_CLOSE_SEC,
    comfortable_margin_sec: int = DEFAULT_COMFORTABLE_MARGIN_SEC,
) -> tuple[int | None, str, bool]:
    """Evaluate a platform-to-platform connection with a door-close buffer.

    Returns:
        (margin_sec, connection_status, is_unofficial_connection)
        where margin_sec = (leg2_departure - door_close_sec) - leg1_arrival.
    """
    raw_min = diff_minutes(leg1_arrival_hhmm, leg2_departure_hhmm)
    if raw_min is None:
        return None, CONN_AT_RISK, False

    raw_sec = raw_min * 60
    margin_sec = raw_sec - door_close_sec
    is_unofficial = 0 < raw_sec < 300  # Official UK rail planners hide < 5 min at WYB/VIR

    if margin_sec < min_change_sec - 30 or margin_sec < 0:
        status = CONN_MISSED
    elif margin_sec < min_change_sec:
        status = CONN_AT_RISK
    elif margin_sec < comfortable_margin_sec:
        status = CONN_TIGHT
    else:
        status = CONN_COMFORTABLE

    return margin_sec, status, is_unofficial


def format_margin(margin_sec: int | None) -> str:
    """Format connection margin seconds as e.g. '2m 30s' or '-1m 0s'."""
    if margin_sec is None:
        return "unknown"
    sign = "-" if margin_sec < 0 else ""
    abs_sec = abs(margin_sec)
    mins, secs = divmod(abs_sec, 60)
    if secs:
        return f"{sign}{mins}m {secs}s"
    return f"{sign}{mins}m"


def _is_cancelled(service: TrainService, target_crs: str) -> bool:
    """Return True if the train is cancelled, or cut short before it gets to target_crs."""
    cp = service.calling_point_after_board(target_crs)
    return service.is_cancelled or (cp is not None and cp.is_cancelled)


def _stitch_corridor_options(
    *,
    leg1_services: list[TrainService],
    leg2_services: list[TrainService],
    direct_services: list[TrainService],
    origin_crs: str,
    interchange_crs: str,
    destination_crs: str,
    corridor: str,
    min_change_sec: int,
    door_close_sec: int,
) -> list[JourneyOption]:
    """Pair each train to interchange_crs with the onward one that reaches destination_crs first."""
    options: list[JourneyOption] = []
    route_label = f"Via {station_name(interchange_crs)}"
    valid_leg2 = [
        s
        for s in leg2_services
        if not s.is_cancelled
        and s.arrival_at(destination_crs)
        # Some go back the way you came, e.g. from Woking to Waterloo through Addlestone
        and not s.calls_before(origin_crs, destination_crs)
    ]
    direct_departures = {s.service_id: s.effective_departure for s in direct_services}

    for leg1 in leg1_services:
        arr_interchange = leg1.arrival_at(interchange_crs)
        if leg1.is_cancelled or not arr_interchange:
            continue

        # Of the leg2 trains that can be caught (even if tight/at-risk), find the first to arrive.
        # It isn't always the first to leave, as fast trains overtake stopping ones.
        chosen_leg2: TrainService | None = None
        chosen_eval: tuple[int | None, str, bool] = (None, CONN_MISSED, False)
        chosen_rank: tuple[int, int] | None = None
        tight_missed_note = ""

        for leg2 in valid_leg2:
            dep_interchange = leg2.effective_departure
            margin_sec, status, is_unofficial = evaluate_connection(
                arr_interchange,
                dep_interchange,
                min_change_sec=min_change_sec,
                door_close_sec=door_close_sec,
            )
            if margin_sec is None or leg2.service_id == leg1.service_id:
                continue
            # Ignore trains that already left well before leg1 arrives
            if margin_sec < -180:
                continue
            if status == CONN_MISSED:
                # Only mention a near-miss if the train departs around or after leg1's arrival
                if -60 <= margin_sec < min_change_sec - 30 and not tight_missed_note:
                    tight_missed_note = (
                        f"Likely misses {leg2.std} from {interchange_crs} "
                        f"({format_margin(margin_sec)} margin)"
                    )
                continue
            minutes = diff_minutes(arr_interchange, leg2.arrival_at(destination_crs)) or 0
            rank = (minutes, -margin_sec)
            if chosen_rank is None or rank < chosen_rank:
                chosen_rank = rank
                chosen_leg2 = leg2
                chosen_eval = (margin_sec, status, is_unofficial)

        # If leg1 is a direct train, only suggest changing when that gets there sooner
        stay_on = diff_minutes(arr_interchange, leg1.arrival_at(destination_crs))
        if stay_on is not None and (chosen_rank is None or stay_on <= chosen_rank[0]):
            continue
        # If leg2 is a direct train, only suggest it when it leaves the origin before leg1 does
        if chosen_leg2 and chosen_leg2.service_id in direct_departures:
            wait = diff_minutes(
                leg1.effective_departure, direct_departures[chosen_leg2.service_id]
            )
            if wait is not None and wait >= 0:
                continue

        if chosen_leg2 is None:
            # No connecting train found in the current window — still surface leg1
            # so Ben knows he can get to WYB/VIR (e.g., for pickup or waiting)
            options.append(
                JourneyOption(
                    option_id=f"{interchange_crs}:{leg1.service_id}:none",
                    route_label=f"{route_label} (to {interchange_crs} only)",
                    corridor=corridor,
                    leg1=leg1,
                    leg2=None,
                    interchange_crs=interchange_crs,
                    interchange_arrival=arr_interchange,
                    destination_crs=destination_crs,
                    destination_arrival=None,
                    total_duration_min=diff_minutes(leg1.effective_departure, arr_interchange),
                    connection_margin_sec=None,
                    connection_status=CONN_MISSED,
                    is_unofficial_connection=False,
                    is_viable=False,
                    notes=(
                        tight_missed_note
                        or f"No onward {interchange_crs}→{destination_crs} found"
                    ),
                )
            )
            continue

        margin_sec, status, is_unofficial = chosen_eval
        final_arr = chosen_leg2.arrival_at(destination_crs)
        total_dur = diff_minutes(leg1.effective_departure, final_arr)

        notes_parts: list[str] = []
        if tight_missed_note:
            notes_parts.append(tight_missed_note)
        if status == CONN_TIGHT:
            tag = "Unofficial tight change" if is_unofficial else "Tight change"
            notes_parts.append(
                f"{tag} at {interchange_crs}: {format_margin(margin_sec)} before doors close"
            )
        elif status == CONN_AT_RISK:
            notes_parts.append(
                f"At risk at {interchange_crs}: only {format_margin(margin_sec)} before doors close"
            )

        options.append(
            JourneyOption(
                option_id=f"{interchange_crs}:{leg1.service_id}:{chosen_leg2.service_id}",
                route_label=route_label,
                corridor=corridor,
                leg1=leg1,
                leg2=chosen_leg2,
                interchange_crs=interchange_crs,
                interchange_arrival=arr_interchange,
                interchange_departure=chosen_leg2.effective_departure,
                destination_crs=destination_crs,
                destination_arrival=final_arr,
                total_duration_min=total_dur,
                connection_margin_sec=margin_sec,
                connection_status=status,
                is_unofficial_connection=is_unofficial,
                is_viable=True,
                notes=" • ".join(notes_parts),
            )
        )

    return options


def build_route_recommendation(
    *,
    direction: str,
    origin_crs: str,
    destination_crs: str,
    interchanges: Mapping[str, tuple[list[TrainService], list[TrainService]]] | None = None,
    direct_services: list[TrainService] | None = None,
    min_change_sec: int = DEFAULT_MIN_CHANGE_SEC,
    door_close_sec: int = DEFAULT_DOOR_CLOSE_SEC,
    now: datetime | None = None,
) -> RouteRecommendation:
    """Build ranked multi-leg + direct commute options and recommend the best route.

    `interchanges` gives the places to change, in order of preference, each with the trains to it
    and the trains on from it.
    """
    options: list[JourneyOption] = []
    interchanges = interchanges or {}
    direct_services = direct_services or []

    # The main route is through the first interchange with trains timetabled on both legs. On
    # Sundays that's Woking, as Addlestone's trains don't go to Weybridge.
    main_via = next(
        (crs for crs, legs in interchanges.items() if all(legs)),
        next(iter(interchanges), ""),
    )

    # 1. Direct trains (e.g., Waterloo -> Addlestone via Staines/VIR, or Addlestone -> Egham)
    for svc in direct_services:
        if svc.is_cancelled or not svc.calls_at(destination_crs):
            continue
        final_arr = svc.arrival_at(destination_crs)
        via = next((crs for crs in interchanges if svc.calls_before(crs, destination_crs)), None)
        options.append(
            JourneyOption(
                option_id=f"direct:{svc.service_id}",
                route_label=f"Direct via {station_name(via)}" if via else "Direct",
                corridor="primary" if via == main_via else "direct",
                leg1=svc,
                leg2=None,
                interchange_crs=None,
                destination_crs=destination_crs,
                destination_arrival=final_arr,
                total_duration_min=diff_minutes(svc.effective_departure, final_arr),
                connection_margin_sec=None,
                connection_status=CONN_DIRECT,
                is_unofficial_connection=False,
                is_viable=True,
                notes="No change required",
            )
        )

    # 2. Trains with a change
    for crs, (to_interchange, onward) in interchanges.items():
        options.extend(
            _stitch_corridor_options(
                leg1_services=to_interchange,
                leg2_services=onward,
                direct_services=[svc for svc in direct_services if not svc.is_cancelled],
                origin_crs=origin_crs,
                interchange_crs=crs,
                destination_crs=destination_crs,
                corridor="primary" if crs == main_via else "fallback",
                min_change_sec=min_change_sec,
                door_close_sec=door_close_sec,
            )
        )

    to_main, from_main = interchanges.get(main_via, ([], []))
    disruption_reasons: list[str] = []
    for svc in (*to_main[:3], *from_main[:3], *direct_services[:3]):
        if svc.cancel_reason and svc.cancel_reason not in disruption_reasons:
            disruption_reasons.append(svc.cancel_reason)
        elif svc.delay_reason and svc.delay_reason not in disruption_reasons:
            disruption_reasons.append(svc.delay_reason)

    # Sort options: viable first, then earliest destination arrival, then shortest duration
    def _sort_key(opt: JourneyOption) -> tuple[int, int, int]:
        viable_rank = 0 if opt.is_viable else 1
        arr_min = parse_hhmm_to_minutes(opt.destination_arrival)
        if arr_min is None:
            arr_min = 9999
        # Handle late-night rollover relative to departure
        dep_min = parse_hhmm_to_minutes(opt.leg1.effective_departure) or 0
        if arr_min < dep_min - 240:
            arr_min += 1440
        dur = opt.total_duration_min if opt.total_duration_min is not None else 999
        return (viable_rank, arr_min, dur)

    options.sort(key=_sort_key)

    viable_options = [o for o in options if o.is_viable]

    # The main route is disrupted if its trains are cancelled, or the best ones are running late.
    # Having none timetabled isn't disruption.
    main_options = [o for o in options if o.corridor == "primary"]
    cancelled = (
        sum(_is_cancelled(svc, main_via) for svc in to_main[:3]),
        sum(_is_cancelled(svc, destination_crs) for svc in from_main[:3]),
    )
    late = any(
        compute_delay_minutes(svc.std, svc.etd) >= 15
        for opt in main_options[:2]
        for svc in (opt.leg1, opt.leg2)
        if svc
    )
    main_works = any(o.is_viable for o in main_options)
    primary_disrupted = max(cancelled) >= 2 or late or (any(cancelled) and not main_works)

    # Pick recommended corridor & human-readable headline
    if not viable_options:
        recommended = "none"
        headline = f"No viable {origin_crs}→{destination_crs} services found right now"
    else:
        best = viable_options[0]
        recommended = best.corridor
        if primary_disrupted and best.corridor != "primary":
            headline = (
                f"Go {best.route_label} (arr {best.destination_arrival or '?'}) — "
                f"{station_name(main_via)} route disrupted"
            )
        elif best.corridor == "primary":
            extra = ""
            if best.connection_status == CONN_TIGHT:
                extra = f", tight {format_margin(best.connection_margin_sec)} change"
            elif best.connection_status == CONN_AT_RISK:
                extra = f", risky {format_margin(best.connection_margin_sec)} change"
            arr_str = best.destination_arrival or "?"
            headline = (
                f"{best.route_label} is fastest "
                f"(dep {best.leg1.effective_departure}, arr {arr_str}{extra})"
            )
        else:
            headline = (
                f"{best.route_label} is fastest right now "
                f"(dep {best.leg1.effective_departure}, arr {best.destination_arrival or '?'})"
            )

    return RouteRecommendation(
        direction=direction,
        origin_crs=origin_crs,
        destination_crs=destination_crs,
        recommended_corridor=recommended,
        headline=headline,
        primary_disrupted=primary_disrupted,
        disruption_summary="; ".join(disruption_reasons) if disruption_reasons else None,
        options=options[:10],
        generated_at=(now or datetime.now()).isoformat(timespec="seconds"),
    )
