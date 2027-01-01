"""Tests for GPS approach detection and spatio-temporal train matching."""

from __future__ import annotations

from datetime import datetime

from custom_components.train_tracker.const import STATIONS
from custom_components.train_tracker.matcher import (
    guess_train_from_gps,
    has_departed_station,
    is_approaching_station,
)
from custom_components.train_tracker.models import CallingPoint, GpsFix, JourneyOption, TrainService


def _fix(crs: str, hour: int, minute: int) -> GpsFix:
    _, lat, lon = STATIONS[crs]
    return GpsFix(latitude=lat, longitude=lon, timestamp=datetime(2026, 5, 4, hour, minute))


def test_is_approaching_waterloo_detects_movement_toward_station() -> None:
    # Moving from ~2.1km away (near Vauxhall) to ~1.0km away -> approaching
    fixes = [
        GpsFix(51.4861, -0.1229, datetime(2026, 5, 4, 17, 5)),  # VXH (~2.0km from WAT)
        GpsFix(51.4950, -0.1180, datetime(2026, 5, 4, 17, 8)),  # ~950m from WAT
    ]
    assert is_approaching_station(fixes, "WAT", radius_m=1800) is True

    # Moving away from Waterloo (from concourse to ~1.4km away) -> not approaching
    leaving = [
        GpsFix(51.5031, -0.1132, datetime(2026, 5, 4, 17, 20)),
        GpsFix(51.4910, -0.1200, datetime(2026, 5, 4, 17, 23)),
    ]
    assert is_approaching_station(leaving, "WAT", radius_m=1800) is False
    assert has_departed_station(leaving, "WAT", depart_radius_m=900) is True


def test_guess_train_distinguishes_main_line_from_staines_line() -> None:
    main_line_svc = TrainService(
        service_id="wat_wyb",
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="WYB",
        destination_name="Weybridge",
        std="17:20",
        etd="On time",
        board_crs="WAT",
        calling_points=[
            CallingPoint("WAT", "London Waterloo", st="17:20", et="17:20"),
            CallingPoint("SUR", "Surbiton", st="17:37", et="17:37"),
            CallingPoint("WYB", "Weybridge", st="17:48", et="17:48"),
        ],
    )
    staines_line_svc = TrainService(
        service_id="wat_vir",
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="ASN",
        destination_name="Addlestone",
        std="17:22",
        etd="On time",
        board_crs="WAT",
        calling_points=[
            CallingPoint("WAT", "London Waterloo", st="17:22", et="17:22"),
            CallingPoint("TWI", "Twickenham", st="17:42", et="17:42"),
            CallingPoint("SNS", "Staines", st="17:55", et="17:55"),
            CallingPoint("VIR", "Virginia Water", st="18:05", et="18:05"),
            CallingPoint("ASN", "Addlestone", st="18:15", et="18:15"),
        ],
    )

    candidates = [
        JourneyOption(
            option_id="main_line",
            route_label="Via Weybridge",
            corridor="fallback",  # doesn't say which line it's on
            leg1=main_line_svc,
            interchange_crs="WYB",
            destination_crs="ASN",
        ),
        JourneyOption(
            option_id="staines_line",
            route_label="Direct via Virginia Water",
            corridor="direct",
            leg1=staines_line_svc,
            destination_crs="ASN",
        ),
    ]

    # GPS shows commuter at Waterloo at 17:19, then passing Twickenham at 17:42 -> Staines line!
    fixes_vir = [_fix("WAT", 17, 19), _fix("TWI", 17, 42)]
    picked_vir = guess_train_from_gps(
        fixes_vir, candidates, now=datetime(2026, 5, 4, 17, 43), origin_crs="WAT"
    )
    assert picked_vir is not None
    assert picked_vir.option_id == "staines_line"

    # GPS shows commuter at Waterloo at 17:19, then passing Surbiton at 17:37 -> main line!
    fixes_wyb = [_fix("WAT", 17, 19), _fix("SUR", 17, 37)]
    picked_wyb = guess_train_from_gps(
        fixes_wyb, candidates, now=datetime(2026, 5, 4, 17, 38), origin_crs="WAT"
    )
    assert picked_wyb is not None
    assert picked_wyb.option_id == "main_line"
