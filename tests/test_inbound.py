"""Tests for finding the earlier working that feeds an evening train."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from custom_components.train_tracker.inbound import InboundFinder
from custom_components.train_tracker.models import Association, CallingPoint, TrainService
from custom_components.train_tracker.rail_api import parse_service_details

TUESDAY = datetime(2027, 1, 5, 17, 30)


def _service(rid: str, std: str, links: list[Association] | None = None) -> TrainService:
    return TrainService(
        service_id=rid,
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="WYB",
        destination_name="Weybridge",
        std=std,
        board_crs="WAT",
        associations=links or [],
    )


def _link(rid: str, category: str = "Join", *, cancelled: bool = False) -> Association:
    return Association(
        category=category, rid=rid, headcode="1B22", at_crs="WAT", is_cancelled=cancelled
    )


def _inbound_service(late_sec: int | None) -> TrainService:
    return TrainService(
        service_id="IN1",
        origin_crs="RDG",
        origin_name="Reading",
        destination_crs="WAT",
        destination_name="London Waterloo",
        std="17:05",
        rsid="1B22",
        calling_points=[
            CallingPoint(
                crs="WAT",
                location_name="London Waterloo",
                st="17:50",
                et="17:56",
                lateness_sec=late_sec,
            ),
        ],
    )


class FakeClient:
    def __init__(self, details: dict[str, TrainService]) -> None:
        self.details = details
        self.calls: list[str] = []

    async def async_get_service_details(self, service_id: str, *, board_crs: str = "") -> Any:
        self.calls.append(service_id)
        return self.details.get(service_id)


async def test_watched_departure_gets_its_inbound_and_lateness() -> None:
    client = FakeClient(
        {
            "OUT1": _service("OUT1", "18:50", [_link("IN1")]),
            "IN1": _inbound_service(late_sec=360),
        }
    )
    services = [_service("OUT1", "18:50")]

    await InboundFinder(client).async_attach(services, origin_crs="WAT", via_crs="WYB", now=TUESDAY)

    inbound = services[0].inbound
    assert inbound is not None
    assert (inbound.headcode, inbound.origin_name, inbound.at_crs) == ("1B22", "Reading", "WAT")
    assert (inbound.scheduled, inbound.expected, inbound.lateness_sec) == ("17:50", "17:56", 360)


async def test_unwatched_departures_are_not_looked_up() -> None:
    client = FakeClient({})
    services = [_service("A", "18:35"), _service("B", "16:50")]

    await InboundFinder(client).async_attach(services, origin_crs="WAT", via_crs="WYB", now=TUESDAY)

    assert client.calls == []
    assert all(svc.inbound is None for svc in services)


async def test_lookup_is_cached_for_the_day() -> None:
    client = FakeClient(
        {
            "OUT1": _service("OUT1", "18:50", [_link("IN1")]),
            "IN1": _inbound_service(late_sec=0),
        }
    )
    finder = InboundFinder(client)

    await finder.async_attach(
        [_service("OUT1", "18:50")], origin_crs="WAT", via_crs="WYB", now=TUESDAY
    )
    await finder.async_attach(
        [_service("OUT1", "18:50")], origin_crs="WAT", via_crs="WYB", now=TUESDAY
    )
    assert client.calls == ["OUT1", "IN1"]

    next_day = TUESDAY.replace(day=6)
    await finder.async_attach(
        [_service("OUT1", "18:50")], origin_crs="WAT", via_crs="WYB", now=next_day
    )
    assert client.calls.count("OUT1") == 2


async def test_cancelled_and_divide_links_are_ignored() -> None:
    client = FakeClient(
        {
            "OUT1": _service("OUT1", "18:50", [_link("IN1", cancelled=True), _link("X", "Divide")]),
        }
    )
    services = [_service("OUT1", "18:50")]

    await InboundFinder(client).async_attach(services, origin_crs="WAT", via_crs="WYB", now=TUESDAY)

    assert services[0].inbound is None
    assert client.calls == ["OUT1"]


def test_parse_service_details_reads_darwin_associations() -> None:
    payload = {
        "rid": "202701058000001",
        "locations": [
            {
                "crs": "WAT",
                "std": "2027-01-05T18:50:00",
                "platform": "11",
                "associations": [
                    {
                        "category": "Join",
                        "rid": "202701055000002",
                        "trainid": "1B22",
                        "isCancelled": "false",
                    },
                    {"category": "Divide", "rid": "202701055000009", "trainid": "1B99"},
                    {
                        "category": "Join",
                        "rid": "202701055000003",
                        "trainid": "1B33",
                        "isCancelled": "true",
                    },
                ],
            },
            {"crs": "WYB", "sta": "2027-01-05T19:00:00"},
        ],
    }

    svc = parse_service_details(payload, service_id="202701058000001", board_crs="WAT")

    assert svc is not None
    assert [
        (a.category, a.rid, a.headcode, a.at_crs, a.is_cancelled) for a in svc.associations
    ] == [
        ("Join", "202701055000002", "1B22", "WAT", False),
        ("Divide", "202701055000009", "1B99", "WAT", False),
        ("Join", "202701055000003", "1B33", "WAT", True),
    ]
