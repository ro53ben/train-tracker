"""Tests for multi-leg routing, unofficial tight connections, and morning advisor."""

from __future__ import annotations

from typing import Any

from custom_components.train_tracker.const import (
    CONN_AT_RISK,
    CONN_COMFORTABLE,
    CONN_MISSED,
    CONN_TIGHT,
    DIRECTION_HOMEBOUND,
    DIRECTION_OUTBOUND,
)
from custom_components.train_tracker.models import (
    CallingPoint,
    RouteRecommendation,
    TrainService,
)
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
        interchanges={"WYB": (wat_wyb, wyb_asn), "VIR": ([], [])},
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
    wyb_wat = [_svc("wyb_wat_1", "WYB", "07:57", [("WAT", "London Waterloo", "08:35")])]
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
        interchanges={"WYB": (asn_wyb, wyb_wat), "VIR": (asn_vir, vir_wat)},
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
        direct_services=direct,
    )
    assert rec.primary_disrupted is False
    assert rec.recommended_corridor == "direct"
    assert len(rec.options) == 1
    assert rec.options[0].destination_arrival == "08:21"
    assert rec.options[0].total_duration_min == 14
    assert "Direct" in rec.headline


def _sunday(
    to_woking: list[TrainService], from_woking: list[TrainService] | None = None
) -> RouteRecommendation:
    """Recommend a route to Waterloo on a day when Addlestone's trains don't go to Weybridge."""
    onward = [
        _svc("stopping", "WOK", "16:36", [("WAT", "London Waterloo", "17:25")]),
        _svc("fast", "WOK", "16:45", [("WAT", "London Waterloo", "17:14")]),
    ]
    stops = [("VIR", "Virginia Water", "16:40"), ("WAT", "London Waterloo", "17:33")]
    return build_route_recommendation(
        direction=DIRECTION_OUTBOUND,
        origin_crs="ASN",
        destination_crs="WAT",
        interchanges={
            "WYB": ([], []),
            "WOK": (to_woking, onward if from_woking is None else from_woking),
            "VIR": ([], []),
        },
        direct_services=[_svc("direct", "ASN", "16:24", stops)],
    )


def _to_woking(dep: str = "16:17", arr: str = "16:31", **kwargs: Any) -> TrainService:
    return _svc(f"to_wok_{dep}", "ASN", dep, [("WOK", "Woking", arr)], **kwargs)


def test_sunday_trains_to_woking_are_the_main_route_not_disruption() -> None:
    rec = _sunday([_to_woking()])
    assert rec.primary_disrupted is False
    assert rec.recommended_corridor == "primary"
    # The fast train gets there first, although the stopping one leaves before it
    assert rec.headline == "Via Woking is fastest (dep 16:17, arr 17:14)"
    assert [opt.route_label for opt in rec.options] == ["Via Woking", "Direct via Virginia Water"]


def test_cancelled_sunday_trains_are_disruption() -> None:
    cancelled = _to_woking(is_cancelled=True)
    cut_short = _to_woking("17:17", "17:31")
    cut_short.calling_points[-1].is_cancelled = True
    rec = _sunday([cancelled, cut_short])
    assert rec.primary_disrupted is True
    assert rec.headline == "Go Direct via Virginia Water (arr 17:33) — Woking route disrupted"
    assert [opt.route_label for opt in rec.options] == ["Direct via Virginia Water"]

    # Two of the next three trains is still disruption, even if the other one runs
    running = _to_woking("18:17", "18:31")
    onward = [_svc("onward", "WOK", "18:36", [("WAT", "London Waterloo", "19:05")])]
    rec = _sunday([cancelled, cut_short, running], onward)
    assert rec.primary_disrupted is True
    assert [opt.route_label for opt in rec.options] == ["Direct via Virginia Water", "Via Woking"]


def test_only_late_trains_you_would_catch_are_disruption() -> None:
    # Too late for either train from Woking
    assert _sunday([_to_woking(arr="16:46", etd="16:32")]).primary_disrupted is True

    on_time = _svc("on_time", "WOK", "16:45", [("WAT", "London Waterloo", "17:14")])
    late = _svc("late", "WOK", "16:36", [("WAT", "London Waterloo", "17:45")], etd="16:56")
    assert _sunday([_to_woking()], [late, on_time]).primary_disrupted is False
    assert _sunday([_to_woking()], [late]).primary_disrupted is True


def test_connection_never_goes_back_through_the_origin() -> None:
    stops = [("ASN", "Addlestone", "17:04"), ("WAT", "London Waterloo", "18:13")]
    rec = _sunday([_to_woking()], [_svc("loop", "WOK", "16:52", stops)])
    assert [(opt.route_label, opt.is_viable) for opt in rec.options] == [
        ("Direct via Virginia Water", True),
        ("Via Woking (to WOK only)", False),
    ]


def test_changing_off_a_direct_train_is_only_suggested_if_it_is_quicker() -> None:
    direct = _svc(
        "direct", "ASN", "08:07", [("VIR", "Virginia Water", "08:17"), ("EGH", "Egham", "08:31")]
    )
    same_train = _svc("direct", "VIR", "08:17", [("EGH", "Egham", "08:31")])

    def routes(next_train: TrainService) -> list[str]:
        rec = build_route_recommendation(
            direction=DIRECTION_OUTBOUND,
            origin_crs="ASN",
            destination_crs="EGH",
            interchanges={"VIR": ([direct], [same_train, next_train])},
            direct_services=[direct],
        )
        return [f"{opt.route_label} {opt.destination_arrival} {opt.notes}" for opt in rec.options]

    stay_on = "Direct via Virginia Water 08:31 No change required"
    assert routes(_svc("later", "VIR", "08:47", [("EGH", "Egham", "08:51")])) == [stay_on]
    assert routes(_svc("fast", "VIR", "08:24", [("EGH", "Egham", "08:28")])) == [
        "Via Virginia Water 08:28 ",
        stay_on,
    ]


def test_direct_trains_through_the_main_interchange_are_the_main_route() -> None:
    def recommend(**first_train: Any) -> RouteRecommendation:
        direct, onward = [], []
        for dep, vir, egh in (("08:07", "08:17", "08:21"), ("08:37", "08:47", "08:51")):
            stops = [("VIR", "Virginia Water", vir), ("EGH", "Egham", egh)]
            kwargs = {} if direct else first_train
            direct.append(_svc(dep, "ASN", dep, stops, **kwargs))
            onward.append(_svc(dep, "VIR", vir, stops[1:], **kwargs))
        return build_route_recommendation(
            direction=DIRECTION_OUTBOUND,
            origin_crs="ASN",
            destination_crs="EGH",
            interchanges={"VIR": (direct, onward)},
            direct_services=direct,
        )

    assert recommend().primary_disrupted is False
    assert recommend(is_cancelled=True).primary_disrupted is False  # the next one runs
    late = recommend(etd="08:27")
    assert late.primary_disrupted is True
    assert late.headline.startswith("Direct via Virginia Water is fastest")


def test_changing_onto_a_direct_train_is_only_suggested_to_catch_it_up() -> None:
    stops = [("VIR", "Virginia Water", "17:49"), ("ASN", "Addlestone", "17:58")]
    direct = _svc("direct", "WAT", "16:50", stops)
    onward = [_svc("direct", "VIR", "17:49", stops[1:])]

    def routes(dep: str, arr: str) -> list[str]:
        to_vir = [_svc("to_vir", "WAT", dep, [("VIR", "Virginia Water", arr)])]
        rec = build_route_recommendation(
            direction=DIRECTION_HOMEBOUND,
            origin_crs="WAT",
            destination_crs="ASN",
            interchanges={"VIR": (to_vir, onward)},
            direct_services=[direct],
        )
        return [opt.route_label for opt in rec.options]

    assert routes("16:39", "17:24") == ["Direct via Virginia Water"]
    assert routes("16:55", "17:40") == ["Via Virginia Water", "Direct via Virginia Water"]

    direct.is_cancelled = True  # from Waterloo, but it still runs from Virginia Water
    assert routes("16:39", "17:24") == ["Via Virginia Water"]

