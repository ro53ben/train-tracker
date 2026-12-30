"""Tests for multi-leg routing, unofficial tight connections, and morning advisor."""

from __future__ import annotations

from custom_components.train_tracker.const import (
    CONN_AT_RISK,
    CONN_COMFORTABLE,
    CONN_MISSED,
    CONN_TIGHT,
    DIRECTION_HOMEBOUND,
    DIRECTION_OUTBOUND,
)
from custom_components.train_tracker.models import CallingPoint, TrainService
from custom_components.train_tracker.routing import (
    build_route_recommendation,
    diff_minutes,
    evaluate_connection,
)


def _svc(
    sid: str,
    board: str,
    std: str,
    stops: list[tuple[str, str, str]],
    *,
    etd: str = "On time",
    platform: str = "1",
    is_cancelled: bool = False,
    cancel_reason: str | None = None,
) -> TrainService:
    cps = [CallingPoint(crs=board, location_name=board, st=std, et=std)]
    for crs, name, t in stops:
        cps.append(CallingPoint(crs=crs, location_name=name, st=t, et=t))
    dest_crs, dest_name, _ = stops[-1]
    return TrainService(
        service_id=sid,
        origin_crs=board,
        origin_name=board,
        destination_crs=dest_crs,
        destination_name=dest_name,
        std=std,
        etd=etd,
        platform=platform,
        is_cancelled=is_cancelled,
        cancel_reason=cancel_reason,
        calling_points=cps,
        board_crs=board,
    )


def test_diff_minutes_handles_midnight_rollover() -> None:
    assert diff_minutes("23:50", "00:15") == 25
    assert diff_minutes("00:05", "23:55") == -10


def test_evaluate_connection_door_close_buffer_and_unofficial_flag() -> None:
    # 3 min gap -> 2m 30s before doors close -> Tight & unofficial (<5m)
    margin, status, unofficial = evaluate_connection("17:48", "17:51")
    assert margin == 150
    assert status == CONN_TIGHT
    assert unofficial is True

    # 2 min gap -> 1m 30s before doors close -> At risk (<120s min change)
    margin, status, unofficial = evaluate_connection("17:49", "17:51")
    assert margin == 90
    assert status == CONN_AT_RISK
    assert unofficial is True

    # 1 min gap -> 30s before doors close -> Missed
    margin, status, unofficial = evaluate_connection("17:50", "17:51")
    assert margin == 30
    assert status == CONN_MISSED

    # 5 min gap -> 4m 30s before doors close -> Comfortable & official
    margin, status, unofficial = evaluate_connection("17:46", "17:51")
    assert margin == 270
    assert status == CONN_COMFORTABLE
    assert unofficial is False


def test_evening_recommendation_surfaces_unofficial_tight_wyb_connection() -> None:
    wat_wyb = [
        _svc(
            "wat_wyb_1",
            "WAT",
            "17:20",
            [("SUR", "Surbiton", "17:37"), ("WYB", "Weybridge", "17:48")],
            platform="12",
        )
    ]
    wyb_asn = [
        _svc(
            "wyb_asn_1",
            "WYB",
            "17:51",
            [("ASN", "Addlestone", "17:56")],
            platform="1",
        )
    ]
    direct_via_vir = [
        _svc(
            "wat_asn_direct",
            "WAT",
            "17:22",
            [("VIR", "Virginia Water", "18:05"), ("ASN", "Addlestone", "18:15")],
            platform="19",
        )
    ]

    rec = build_route_recommendation(
        direction=DIRECTION_HOMEBOUND,
        origin_crs="WAT",
        destination_crs="ASN",
        primary_via="WYB",
        fallback_via="VIR",
        origin_to_primary=wat_wyb,
        primary_to_dest=wyb_asn,
        origin_to_fallback=[],
        fallback_to_dest=[],
        direct_services=direct_via_vir,
    )

    assert rec.recommended_corridor == "primary"
    assert rec.options[0].connection_status == CONN_TIGHT
    assert rec.options[0].is_unofficial_connection is True
    assert rec.options[0].destination_arrival == "17:56"
    assert "tight 2m 30s" in rec.headline.lower()


def test_morning_advisor_recommends_virginia_water_when_weybridge_disrupted() -> None:
    asn_wyb = [
        _svc(
            "asn_wyb_c1",
            "ASN",
            "07:45",
            [("WYB", "Weybridge", "07:50")],
            is_cancelled=True,
            cancel_reason="Points failure at Weybridge",
        ),
        _svc(
            "asn_wyb_c2",
            "ASN",
            "08:15",
            [("WYB", "Weybridge", "08:20")],
            is_cancelled=True,
            cancel_reason="Points failure at Weybridge",
        ),
    ]
    asn_vir = [
        _svc("asn_vir_1", "ASN", "07:52", [("VIR", "Virginia Water", "08:02")], platform="2")
    ]
    vir_wat = [
        _svc("vir_wat_1", "VIR", "08:07", [("WAT", "London Waterloo", "08:49")], platform="1")
    ]

    rec = build_route_recommendation(
        direction=DIRECTION_OUTBOUND,
        origin_crs="ASN",
        destination_crs="WAT",
        primary_via="WYB",
        fallback_via="VIR",
        origin_to_primary=asn_wyb,
        primary_to_dest=[],
        origin_to_fallback=asn_vir,
        fallback_to_dest=vir_wat,
        direct_services=[],
    )

    assert rec.primary_disrupted is True
    assert rec.recommended_corridor == "fallback"
    assert "Virginia Water" in rec.headline
    assert "Points failure" in (rec.disruption_summary or "")


def test_direct_only_route_without_interchanges_for_frazer_asn_egh() -> None:
    direct = [
        _svc(
            "asn_egh_1",
            "ASN",
            "08:07",
            [
                ("CHY", "Chertsey", "08:11"),
                ("VIR", "Virginia Water", "08:17"),
                ("EGH", "Egham", "08:21"),
            ],
            platform="2",
        )
    ]
    rec = build_route_recommendation(
        direction=DIRECTION_OUTBOUND,
        origin_crs="ASN",
        destination_crs="EGH",
        primary_via="",
        fallback_via="",
        direct_services=direct,
    )
    assert rec.primary_disrupted is False
    assert rec.recommended_corridor == "direct"
    assert len(rec.options) == 1
    assert rec.options[0].destination_arrival == "08:21"
    assert rec.options[0].total_duration_min == 14
    assert "Direct" in rec.headline

