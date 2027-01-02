"""Tests for the read-only Learning tab data: usual lengths and the daily inbound log."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

from custom_components.train_tracker.inbound import InboundFinder, get_inbound_log
from custom_components.train_tracker.models import (
    Association,
    CallingPoint,
    InboundLink,
    TrainService,
)
from custom_components.train_tracker.train_lengths import get_train_lengths

MONDAY = datetime(2027, 1, 4, 18, 30)


def _train(coaches: int, std: str = "18:50") -> TrainService:
    return TrainService(
        "rid",
        "WAT",
        "London Waterloo",
        "WYB",
        "Weybridge",
        std=std,
        coaches=coaches,
        board_crs="WAT",
    )


async def test_snapshot_shows_usual_length_once_enough_days_are_seen(ha: Any) -> None:
    hass = SimpleNamespace(data={})
    for day, coaches in enumerate((10, 10, 10, 8)):
        await get_train_lengths(hass).async_observe([_train(coaches)], MONDAY + timedelta(days=day))

    rows = await get_train_lengths(SimpleNamespace(data={})).async_snapshot()

    assert len(rows) == 1
    row = rows[0]
    assert (row["train"], row["day_type"], row["days_seen"]) == ("WAT 18:50 to WYB", "weekday", 4)
    assert row["usual_coaches"] == 10
    assert row["history"] == {
        "2027-01-04": 10,
        "2027-01-05": 10,
        "2027-01-06": 10,
        "2027-01-07": 8,
    }


async def test_snapshot_has_no_usual_length_before_three_days(ha: Any) -> None:
    hass = SimpleNamespace(data={})
    await get_train_lengths(hass).async_observe([_train(10)], MONDAY)

    rows = await get_train_lengths(hass).async_snapshot()

    assert rows[0]["usual_coaches"] is None
    assert rows[0]["days_seen"] == 1


async def test_inbound_log_keeps_the_first_result_of_each_day(ha: Any) -> None:
    hass = SimpleNamespace(data={})
    log = get_inbound_log(hass)
    link = InboundLink(
        category="Join",
        headcode="1B22",
        origin_name="Reading",
        at_crs="WAT",
        scheduled="17:50",
        expected="17:56",
        lateness_sec=360,
    )
    service = _train(10)
    service.inbound = link

    await log.async_record(MONDAY, service, link)
    await log.async_record(MONDAY + timedelta(minutes=1), service, None)

    days = await get_inbound_log(SimpleNamespace(data={})).async_snapshot()
    assert [d["date"] for d in days] == ["2027-01-04"]
    (entry,) = days[0]["trains"]
    assert entry["train"] == "WAT 18:50 to WYB"
    assert entry["checked_at"] == "18:30"
    assert entry["inbound"]["headcode"] == "1B22"
    assert entry["inbound"]["lateness_sec"] == 360


async def test_finder_records_watched_trains_including_those_with_no_link(ha: Any) -> None:
    class Client:
        async def async_get_service_details(self, service_id: str, *, board_crs: str = "") -> Any:
            if service_id == "OUT1":
                svc = _train(10)
                svc.service_id = "OUT1"
                svc.associations = [
                    Association(category="Join", rid="IN1", headcode="1B22", at_crs="WAT")
                ]
                return svc
            if service_id == "IN1":
                return TrainService(
                    "IN1",
                    "RDG",
                    "Reading",
                    "WAT",
                    "London Waterloo",
                    calling_points=[
                        CallingPoint(
                            crs="WAT", location_name="London Waterloo", st="17:50", at="17:50"
                        )
                    ],
                )
            return None

    hass = SimpleNamespace(data={})
    finder = InboundFinder(Client(), get_inbound_log(hass))
    watched = _train(10)
    watched.service_id = "OUT1"
    unlinked = _train(10, std="19:20")
    unlinked.service_id = "OUT2"

    await finder.async_attach([watched, unlinked], origin_crs="WAT", via_crs="WYB", now=MONDAY)

    days = await get_inbound_log(SimpleNamespace(data={})).async_snapshot()
    trains = {t["train"]: t for t in days[0]["trains"]}
    assert trains["WAT 18:50 to WYB"]["inbound"]["headcode"] == "1B22"
    assert trains["WAT 19:20 to WYB"]["inbound"] is None
