"""Tests for Rail Data Marketplace JSON parsing."""

from __future__ import annotations

from datetime import datetime

from custom_components.train_tracker.rail_api import (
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




