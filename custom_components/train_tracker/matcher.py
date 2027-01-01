"""GPS geometry, station approach detection, and spatio-temporal train matching."""

from __future__ import annotations

import math
from datetime import datetime

from .const import (
    MAIN_LINE_CRS,
    STAINES_LINE_CRS,
    STATIONS,
    station_coords,
)
from .models import GpsFix, JourneyOption
from .routing import parse_hhmm_to_minutes

_EARTH_RADIUS_M = 6_371_000.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS84 coordinates in metres."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * _EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def distance_to_station_m(lat: float, lon: float, crs: str) -> float | None:
    """Return distance in metres from (lat, lon) to a known station CRS."""
    coords = station_coords(crs)
    if coords is None:
        return None
    return haversine_m(lat, lon, coords[0], coords[1])


def nearest_station(lat: float, lon: float) -> tuple[str, float]:
    """Return (crs, distance_m) of the closest known SWR station."""
    best_crs = ""
    best_dist = float("inf")
    for crs, (_, slat, slon) in STATIONS.items():
        d = haversine_m(lat, lon, slat, slon)
        if d < best_dist:
            best_dist = d
            best_crs = crs
    return best_crs, best_dist


def is_approaching_station(
    fixes: list[GpsFix],
    target_crs: str,
    *,
    radius_m: float = 1800.0,
    concourse_radius_m: float = 450.0,
) -> bool:
    """Return True if the commuter is at or moving toward target_crs within radius_m."""
    if not fixes:
        return False
    latest = fixes[-1]
    latest_dist = distance_to_station_m(latest.latitude, latest.longitude, target_crs)
    if latest_dist is None or latest_dist > radius_m:
        return False

    # Already right at the station concourse / platforms
    if latest_dist <= concourse_radius_m:
        return True

    # If we only have one fix inside radius_m, treat as approaching
    if len(fixes) < 2:
        return True

    # Check if distance to target_crs decreased relative to a recent earlier fix
    for prev in reversed(fixes[:-1]):
        prev_dist = distance_to_station_m(prev.latitude, prev.longitude, target_crs)
        if prev_dist is None:
            continue
        # Ignore tiny GPS jitter (< 40m)
        if prev_dist - latest_dist >= 40.0:
            return True
        if latest_dist - prev_dist >= 120.0:
            # Clearly moving away from the station
            return False
    return True


def is_heading_to_station(
    fixes: list[GpsFix],
    target_crs: str,
    *,
    now: datetime,
    radius_m: float = 1800.0,
) -> bool:
    """Return True if the commuter has just arrived at target_crs, or is moving towards it.

    Unlike is_approaching_station, standing still nearby doesn't count, as home can be
    within the approach radius of the station.
    """
    if not fixes or (now - fixes[-1].timestamp).total_seconds() > 600:
        return False
    latest = distance_to_station_m(fixes[-1].latitude, fixes[-1].longitude, target_crs)
    if latest is None or latest > radius_m:
        return False
    if latest <= 250.0:
        return True
    if len(fixes) < 2:
        return False
    previous = distance_to_station_m(fixes[-2].latitude, fixes[-2].longitude, target_crs)
    return previous is not None and previous - latest >= 150.0


def has_departed_station(
    fixes: list[GpsFix],
    origin_crs: str,
    *,
    depart_radius_m: float = 900.0,
) -> bool:
    """Return True if the latest fix is more than depart_radius_m away from origin_crs."""
    if not fixes:
        return False
    latest = fixes[-1]
    dist = distance_to_station_m(latest.latitude, latest.longitude, origin_crs)
    return dist is not None and dist >= depart_radius_m


def _corridor_min_distance_m(lat: float, lon: float, corridor_stations: tuple[str, ...]) -> float:
    """Shortest distance from (lat, lon) to any station on the given corridor."""
    best = float("inf")
    for crs in corridor_stations:
        d = distance_to_station_m(lat, lon, crs)
        if d is not None and d < best:
            best = d
    return best


def _minutes_between_hhmm_and_dt(hhmm: str | None, dt: datetime) -> float | None:
    """Signed difference in minutes: (dt_minutes - hhmm_minutes), midnight-safe."""
    target_min = parse_hhmm_to_minutes(hhmm)
    if target_min is None:
        return None
    dt_min = dt.hour * 60 + dt.minute + dt.second / 60.0
    delta = dt_min - target_min
    if delta > 720:
        delta -= 1440
    elif delta < -720:
        delta += 1440
    return delta


def guess_train_from_gps(
    fixes: list[GpsFix],
    candidates: list[JourneyOption],
    *,
    now: datetime,
    origin_crs: str = "WAT",
) -> JourneyOption | None:
    """Score candidate JourneyOptions against GPS fixes and return the most likely train.

    Lower score is better. Combines:
      1. Which line the fixes follow (main line or Staines line) once > 5km from origin.
      2. Spatio-temporal match when a fix is within 2.5km of a calling point on the train.
      3. Departure timing match relative to when the commuter left origin_crs.
    """
    viable = [c for c in candidates if not c.leg1.is_cancelled]
    if not viable:
        return None
    if not fixes:
        return viable[0]

    # Estimate departure time as the first fix > 900m from origin (or latest fix)
    depart_fix: GpsFix | None = None
    post_depart_fixes: list[GpsFix] = []
    for fix in fixes:
        d = distance_to_station_m(fix.latitude, fix.longitude, origin_crs)
        if d is None:
            continue
        if d < 900.0:
            # At the station, so any earlier fixes were the journey to it
            depart_fix = None
            post_depart_fixes = []
        else:
            if depart_fix is None:
                depart_fix = fix
            post_depart_fixes.append(fix)

    ref_time = depart_fix.timestamp if depart_fix else now

    # Determine whether post-departure fixes clearly favour the main line or the Staines line
    # (only distinguishable once past Clapham Junction, i.e., > 5km from Waterloo)
    far_fixes = [
        f
        for f in post_depart_fixes
        if (distance_to_station_m(f.latitude, f.longitude, origin_crs) or 0) > 5000.0
    ]

    best_option: JourneyOption | None = None
    best_score = float("inf")

    for opt in viable:
        score = 0.0
        svc = opt.leg1

        # 1. Departure timing score: how close is leg1's effective departure to ref_time?
        dep_delta = _minutes_between_hhmm_and_dt(svc.effective_departure, ref_time)
        if dep_delta is not None:
            # Slight preference for trains that departed shortly *before* depart_fix
            # (since GPS takes ~1-3 min after departure to pass 900m from WAT).
            adjusted = abs(dep_delta - 2.0)
            score += adjusted * 2.0
            # Heavily penalize trains that haven't departed yet by > 6 min if commuter already left
            if depart_fix is not None and dep_delta < -6.0:
                score += 40.0
        else:
            score += 20.0

        # 2. Line geometry score (main line vs Staines line)
        if far_fixes:
            on_staines_line = svc.calls_at("SNS") or svc.calls_at("VIR")
            corridor_pts = STAINES_LINE_CRS if on_staines_line else MAIN_LINE_CRS
            other_pts = MAIN_LINE_CRS if on_staines_line else STAINES_LINE_CRS
            own_dist = sum(
                _corridor_min_distance_m(f.latitude, f.longitude, corridor_pts) for f in far_fixes
            ) / len(far_fixes)
            other_dist = sum(
                _corridor_min_distance_m(f.latitude, f.longitude, other_pts) for f in far_fixes
            ) / len(far_fixes)
            if own_dist > other_dist + 800.0:
                score += 35.0
            elif other_dist > own_dist + 800.0:
                score -= 10.0

        # 3. Spatio-temporal calling-point alignment
        cp_matches = 0
        cp_error_sum = 0.0
        for fix in post_depart_fixes:
            near_crs, near_dist = nearest_station(fix.latitude, fix.longitude)
            if near_dist > 2200.0:
                continue
            cp = svc.calling_point(near_crs)
            if cp is None:
                continue
            err = _minutes_between_hhmm_and_dt(cp.effective_time_str, fix.timestamp)
            if err is not None:
                cp_matches += 1
                cp_error_sum += abs(err)

        if cp_matches > 0:
            score += (cp_error_sum / cp_matches) * 3.0 - (cp_matches * 4.0)

        if score < best_score:
            best_score = score
            best_option = opt

    return best_option
