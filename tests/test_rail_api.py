"""Tests for Rail Data Marketplace JSON parsing."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from custom_components.train_tracker import rail_api
from custom_components.train_tracker.const import (
    FALLBACK_CORRIDOR_CRS,
    PRIMARY_CORRIDOR_CRS,
    STATIONS,
)
from custom_components.train_tracker.models import TrainService
from custom_components.train_tracker.rail_api import (
    RailDataClient,
    find_staff_service_by_rid,
    parse_departure_board,
    parse_service_details,
    parse_staff_board,
    target_hhmm_to_ldbsvws_time,
)


def test_parse_departure_board_extracts_calling_points_and_metadata() -> None:
    payload = {
        "locationName": "London Waterloo",
        "crs": "WAT",
        "trainServices": [
            {
                "serviceID": "1234567WAT____",
                "rsid": "SW123400",
                "std": "17:20",
                "etd": "17:22",
                "platform": "12",
                "operator": "South Western Railway",
                "delayReason": "This train has been delayed by a signalling problem",
                "origin": [{"locationName": "London Waterloo", "crs": "WAT"}],
                "destination": [{"locationName": "Basingstoke", "crs": "BSK"}],
                "subsequentCallingPoints": [
                    {
                        "callingPoint": [
                            {
                                "locationName": "Surbiton",
                                "crs": "SUR",
                                "st": "17:37",
                                "et": "17:39",
                            },
                            {
                                "locationName": "Weybridge",
                                "crs": "WYB",
                                "st": "17:48",
                                "et": "17:50",
                            },
                        ]
                    }
                ],
            }
        ],
    }

    services = parse_departure_board(payload, board_crs="WAT")
    assert len(services) == 1
    svc = services[0]
    assert svc.service_id == "1234567WAT____"
    assert svc.platform == "12"
    assert svc.std == "17:20"
    assert svc.etd == "17:22"
    assert svc.effective_departure == "17:22"
    assert svc.status_text == "Exp 17:22"
    assert svc.calls_at("SUR")
    assert svc.calls_at("WYB")
    assert svc.calling_point("WYB").effective_time_str == "17:50"
    assert "signalling" in (svc.delay_reason or "")


def test_parse_service_details_marks_previous_and_actual_times() -> None:
    payload = {
        "locationName": "Surbiton",
        "crs": "SUR",
        "std": "17:37",
        "atd": "17:39",
        "platform": "3",
        "operator": "South Western Railway",
        "previousCallingPoints": [
            {
                "callingPoint": [
                    {
                        "locationName": "London Waterloo",
                        "crs": "WAT",
                        "st": "17:20",
                        "at": "17:22",
                    }
                ]
            }
        ],
        "subsequentCallingPoints": [
            {
                "callingPoint": [
                    {
                        "locationName": "Weybridge",
                        "crs": "WYB",
                        "st": "17:48",
                        "et": "17:50",
                    }
                ]
            }
        ],
    }

    svc = parse_service_details(payload, service_id="1234567WAT____")
    assert svc is not None
    assert svc.calling_point("WAT").has_passed is True
    assert svc.calling_point("SUR").has_passed is True
    assert svc.calling_point("WYB").has_passed is False
    assert svc.calling_point("WYB").effective_time_str == "17:50"


def test_parse_staff_board_handles_iso_times_rid_and_skips_arrivals_and_passes() -> None:
    payload = {
        "locationName": "London Waterloo",
        "crs": "WAT",
        "trainServices": [
            # Terminating arrival (no std) -> should be skipped
            {
                "rid": "202612300000001",
                "sta": "2026-12-30T17:18:00",
                "ata": "2026-12-30T17:19:00",
                "origin": [{"locationName": "Weybridge", "crs": "WYB"}],
                "destination": [{"locationName": "London Waterloo", "crs": "WAT"}],
            },
            # Departing service with passing point and real stop
            {
                "rid": "202612307135845",
                "trainid": "2S54",
                "std": "2026-12-30T17:20:00",
                "etd": "2026-12-30T17:23:00",
                "platform": "12",
                "operator": "South Western Railway",
                "origin": [{"locationName": "London Waterloo", "crs": "WAT"}],
                "destination": [{"locationName": "Weybridge", "crs": "WYB"}],
                "subsequentLocations": [
                    {
                        "locationName": "Clapham Junction",
                        "crs": "CLJ",
                        "isPass": True,
                        "std": "2026-12-30T17:27:00",
                    },
                    {
                        "locationName": "Surbiton",
                        "crs": "SUR",
                        "sta": "2026-12-30T17:37:00",
                        "eta": "2026-12-30T17:40:00",
                    },
                    {
                        "locationName": "Weybridge",
                        "crs": "WYB",
                        "sta": "2026-12-30T17:48:00",
                        "eta": "2026-12-30T17:51:00",
                    },
                ],
            },
        ],
    }

    services = parse_staff_board(payload, board_crs="WAT")
    assert len(services) == 1
    svc = services[0]
    assert svc.service_id == "202612307135845"
    assert svc.std == "17:20"
    assert svc.etd == "17:23"
    assert svc.platform == "12"
    assert svc.calls_at("CLJ") is False  # passing point excluded
    assert svc.calls_at("SUR") is True
    assert svc.calling_point("WYB").effective_time_str == "17:51"


def test_find_staff_service_by_rid_tracks_inflight_previous_locations_and_arrivals() -> None:
    payload = {
        "locationName": "Weybridge",
        "crs": "WYB",
        "trainServices": [
            {
                "rid": "202612301920001",
                "sta": "2026-12-30T19:58:00",
                "eta": "2026-12-30T19:58:00",
                "std": "2026-12-30T19:58:30",
                "etd": "2026-12-30T19:58:30",
                "origin": [{"locationName": "London Waterloo", "crs": "WAT"}],
                "destination": [{"locationName": "Woking", "crs": "WOK"}],
                "previousLocations": [
                    {
                        "locationName": "London Waterloo",
                        "crs": "WAT",
                        "std": "2026-12-30T19:20:00",
                        "atd": "2026-12-30T19:19:00",
                    },
                    {
                        "locationName": "Vauxhall",
                        "crs": "VXH",
                        "std": "2026-12-30T19:22:00",
                        "atd": "2026-12-30T19:22:00",
                    },
                    {
                        "locationName": "Surbiton",
                        "crs": "SUR",
                        "std": "2026-12-30T19:44:00",
                        "etd": "2026-12-30T19:44:00",
                    },
                ],
                "subsequentLocations": [
                    {
                        "locationName": "Woking",
                        "crs": "WOK",
                        "sta": "2026-12-30T20:08:00",
                        "eta": "2026-12-30T20:08:00",
                    }
                ],
            }
        ],
    }

    svc = find_staff_service_by_rid(payload, board_crs="WYB", rid="202612301920001")
    assert svc is not None
    assert svc.calling_point("WAT").has_passed is True
    assert svc.calling_point("VXH").has_passed is True
    # Surbiton is still upcoming (no atd/ata, only etd) -> must NOT be marked passed!
    assert svc.calling_point("SUR").has_passed is False
    assert svc.calling_point("WYB").has_passed is False

    # The Live Trains board lists only the stops from the searched station onward
    board = svc.to_board_dict()
    assert board["destination_name"] == "Woking"
    assert board["status_text"] == "On time"
    assert [(cp["location_name"], cp["effective_time"]) for cp in board["calling_points"]] == [
        ("Weybridge", "19:58"),
        ("Woking", "20:08"),
    ]


def test_target_hhmm_to_ldbsvws_time_anchors_and_handles_midnight() -> None:
    now = datetime(2026, 12, 30, 21, 25)
    assert target_hhmm_to_ldbsvws_time("21:58", now=now) == "20261230T215500"

    # Past-time lookback (at 22:30 looking up 21:58) stays on same day
    later = datetime(2026, 12, 30, 22, 30)
    assert target_hhmm_to_ldbsvws_time("21:58", now=later) == "20261230T215500"

    # Midnight rollover forward (at 23:50 looking up 00:10 -> next day)
    late = datetime(2026, 12, 30, 23, 50)
    assert target_hhmm_to_ldbsvws_time("00:10", now=late) == "20261231T000700"


def test_parse_service_details_staff_rid_extracts_board_platform_and_progress() -> None:
    payload = {
        "rid": "202612308143774",
        "trainid": "2F65",
        "operator": "South Western Railway",
        "locations": [
            {
                "locationName": "London Waterloo",
                "crs": "WAT",
                "platform": "3",
                "length": 10,
                "std": "2026-12-30T21:20:00",
                "atd": "2026-12-30T21:19:37",
            },
            {
                "locationName": "Vauxhall",
                "crs": "VXH",
                "platform": "7",
                "length": 10,
                "sta": "2026-12-30T21:23:00",
                "std": "2026-12-30T21:23:00",
                "ata": "2026-12-30T21:24:10",
                "atd": "2026-12-30T21:25:21",
            },
            {
                "locationName": "Surbiton",
                "crs": "SUR",
                "sta": "2026-12-30T21:44:00",
                "std": "2026-12-30T21:44:00",
                "ata": "2026-12-30T21:41:56",
            },
            {
                "locationName": "Weybridge",
                "crs": "WYB",
                "sta": "2026-12-30T21:58:00",
                "eta": "2026-12-30T21:59:00",
            },
        ],
    }

    svc = parse_service_details(payload, service_id="202612308143774", board_crs="WAT")
    assert svc is not None
    assert svc.std == "21:20"
    assert svc.platform == "3"
    assert svc.coaches == 10
    assert svc.board_crs == "WAT"
    assert svc.calling_point("WAT").has_passed is True
    assert svc.calling_point("WAT").lateness_sec == -23
    assert svc.calling_point("VXH").has_passed is True
    assert svc.calling_point("VXH").lateness_sec == 141  # +02:21
    # Surbiton arrived early (ata) and is waiting for std (no atd yet) -> dwelling at platform!
    assert svc.calling_point("SUR").is_at_station is True
    assert svc.calling_point("SUR").has_passed is False
    assert svc.calling_point("WYB").effective_time_str == "21:59"


async def test_next_departures_fetches_second_page_when_arrivals_fill_the_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 31, 18, 20)
    monkeypatch.setattr(rail_api, "_now_uk", lambda: now)

    def row(kind: str, minute: int) -> dict[str, Any]:
        at = (now + timedelta(minutes=minute)).isoformat()
        return {"rid": f"{kind}{minute}", "std" if kind == "dep" else "sta": at}

    # A terminus: every minute has one arrival and one departure, 10 rows to a page
    timetable = [row(kind, minute) for minute in range(1, 60) for kind in ("arr", "dep")]
    board_times: list[str] = []

    async def fake_get_json(url: str, api_key: str, params: dict[str, Any]) -> dict[str, Any]:
        board_times.append(url.rsplit("/", 1)[1])
        start = datetime.strptime(board_times[-1], "%Y%m%dT%H%M%S").isoformat()
        upcoming = [r for r in timetable if (r.get("std") or r["sta"]) >= start]
        return {"trainServices": upcoming[: params["numRows"]]}

    client = RailDataClient(session=None, departures_api_key="key")  # type: ignore[arg-type]
    monkeypatch.setattr(client, "_get_json", fake_get_json)

    services = await client.async_get_next_departures("WAT")

    assert board_times == ["20261231T182000", "20261231T182500"]
    assert [svc.service_id for svc in services] == [f"dep{minute}" for minute in range(1, 10)]


def test_live_trains_station_list_has_real_unique_codes() -> None:
    js = Path(rail_api.__file__).parent.joinpath("frontend", "stations.js")
    pairs = re.findall(r'^  \["(.*?)", "(.*?)"\],$', js.read_text(encoding="utf-8"), flags=re.M)
    stations = dict(pairs)

    assert len(stations) == len(pairs) > 2500
    assert len(set(stations.values())) == len(pairs)
    assert all(re.fullmatch("[A-Z]{3}", crs) for crs in stations)
    assert stations["WAT"] == "London Waterloo"
    assert stations["WYB"] == "Weybridge"
    assert stations["ASN"] == "Addlestone"

    # The stations used for GPS matching have the same codes
    assert {*PRIMARY_CORRIDOR_CRS, *FALLBACK_CORRIDOR_CRS} <= STATIONS.keys()
    for crs, (name, _, _) in STATIONS.items():
        assert stations[crs].startswith(name)


@pytest.mark.parametrize(
    ("etd", "expected"),
    [
        ("23:58", "On time"),  # already left, on time
        ("23:57", "On time"),  # left a few seconds early
        ("00:03", "Exp 00:03"),
        ("Delayed", "Delayed"),
        ("Cancelled", "Cancelled"),
    ],
)
def test_status_text(etd: str, expected: str) -> None:
    service = TrainService("rid", "WAT", "", "WOK", "", std="23:58", etd=etd)
    assert service.status_text == expected
