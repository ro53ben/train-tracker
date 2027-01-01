"""Whole journeys through the real coordinator, with a fake clock, rail API and phone."""

from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from custom_components.train_tracker.const import (
    DIRECTION_HOMEBOUND,
    DIRECTION_OUTBOUND,
    STATE_ARRIVED,
    STATE_AWAITING_CONFIRMATION,
    STATE_IDLE,
    STATE_TRACKING,
    STATIONS,
)
from custom_components.train_tracker.coordinator import TrainTrackerCoordinator
from custom_components.train_tracker.models import CallingPoint, TrainService
from custom_components.train_tracker.rail_api import RailDataClient

WEEKDAY = {
    # To work: Addlestone, change at Weybridge, Waterloo
    "asn_1534": [("ASN", "15:34"), ("WYB", "15:39")],
    "wyb_1543": [("WYB", "15:43"), ("SUR", "15:54"), ("WAT", "16:21")],
    "wyb_1557": [("WYB", "15:57"), ("SUR", "16:08"), ("WAT", "16:35")],
    # Home again
    "wat_1635": [("WAT", "16:35"), ("SUR", "16:53"), ("WYB", "17:06")],
    "wyb_1711": [("WYB", "17:11"), ("ASN", "17:15")],
    "wat_1735": [("WAT", "17:35"), ("VXH", "17:39"), ("SUR", "17:53"), ("WYB", "18:06")],
    "wyb_1810": [("WYB", "18:10"), ("ASN", "18:14")],
    "wat_1750": [("WAT", "17:50"), ("VXH", "17:54"), ("SUR", "18:08"), ("WYB", "18:21")],
    "wyb_1825": [("WYB", "18:25"), ("ASN", "18:29")],
}

# On Sundays and some bank holidays, Addlestone's trains go to Woking instead of Weybridge
SUNDAY = {
    # To work
    "asn_1558": [("ASN", "15:58"), ("WOK", "16:11")],
    "wok_1616": [("WOK", "16:16"), ("SUR", "16:38"), ("WAT", "17:05")],
    "wok_1625": [("WOK", "16:25"), ("WAT", "16:54")],  # overtakes the 16:16
    "wok_1652": [("WOK", "16:52"), ("ASN", "17:04"), ("SNS", "17:30"), ("WAT", "18:13")],
    "wok_1655": [("WOK", "16:55"), ("WAT", "17:24")],
    # Home again
    "wat_1735": [("WAT", "17:35"), ("SUR", "17:53"), ("WYB", "18:06")],
    "wat_1750": [("WAT", "17:50"), ("VIR", "18:42"), ("ASN", "18:58"), ("WOK", "19:15")],
    "wat_1807": [("WAT", "18:07"), ("WOK", "18:33")],
    "wok_1852": [("WOK", "18:52"), ("ASN", "19:04")],
}


class FakeRail(RailDataClient):
    """Runs trains to a timetable, plus any delay in minutes set by a test."""

    has_service_details_key = True

    def __init__(self, ha: Any, timetable: dict[str, list[tuple[str, str]]]) -> None:
        self._ha = ha
        self._timetable = timetable
        self.delays: dict[str, int] = {}

    def _service(self, train: str, board_crs: str) -> TrainService:
        stops = []
        for crs, scheduled in self._timetable[train]:
            due = self._ha.time(scheduled) + timedelta(minutes=self.delays.get(train, 0))
            gone = due <= self._ha.now
            hhmm = f"{due:%H:%M}"
            stops.append(
                CallingPoint(
                    crs,
                    STATIONS[crs][0],
                    st=scheduled,
                    et=hhmm,
                    at=hhmm if gone else None,
                    is_previous=gone,
                )
            )
        here = next(stop for stop in stops if stop.crs == board_crs)
        return TrainService(
            service_id=train,
            origin_crs=stops[0].crs,
            origin_name=stops[0].location_name,
            destination_crs=stops[-1].crs,
            destination_name=stops[-1].location_name,
            std=here.st,
            etd=here.et,
            platform="1",
            coaches=10,
            calling_points=stops,
            board_crs=board_crs,
        )

    async def async_get_departures(
        self, crs: str, filter_crs: str | None = None, num_rows: int = 10, time_offset: int = 0
    ) -> list[TrainService]:
        start = self._ha.now + timedelta(minutes=time_offset)
        services = [
            self._service(train, crs)
            for train, stops in self._timetable.items()
            if crs in dict(stops[:-1])
        ]
        upcoming = [
            svc
            for svc in services
            if not svc.calling_point(crs).has_passed
            and start <= self._ha.time(svc.calling_point(crs).et) <= start + timedelta(hours=2)
            and (not filter_crs or svc.calls_at(filter_crs))
        ]
        return sorted(upcoming, key=lambda svc: svc.std)[:num_rows]

    async def async_get_service_details(self, service_id: str, board_crs: str) -> TrainService:
        return self._service(service_id, board_crs)


class Tracker:
    """One commuter's coordinator, driven by the clock, their phone's GPS and button taps."""

    def __init__(self, ha: Any, timetable: Any = WEEKDAY, **settings: str) -> None:
        self.ha = ha
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self._tasks: list[Any] = []
        hass = SimpleNamespace(
            data={},
            config_entries=SimpleNamespace(async_entries=lambda _: []),
            services=SimpleNamespace(async_call=self._notify),
            async_create_task=self._tasks.append,
        )
        config = {
            "home_station": "ASN",
            "work_station": "WAT",
            "primary_via": "WYB",
            "commuter_notify_service": "notify.commuter",
            "partner_notify_service": "notify.partner",
            **settings,
        }
        self.coordinator = TrainTrackerCoordinator(
            hass, SimpleNamespace(entry_id="entry", data=config, options={})
        )
        self.coordinator.client = self.rail = FakeRail(ha, timetable)

    async def _notify(self, domain: str, service: str, data: Any, blocking: bool) -> None:
        self.sent.append((service, data))

    @property
    def status(self) -> str:
        return self.coordinator.engine.state.status

    @property
    def direction(self) -> str:
        return self.coordinator.engine.state.direction

    @property
    def train(self) -> str | None:
        service = self.coordinator.engine.state.active_service
        return service.service_id if service else None

    @property
    def delay_repay(self) -> list[dict[str, Any]]:
        return json.loads(self.ha.saved.get("train_tracker.delay_repay", '{"entries": []}'))[
            "entries"
        ]

    def messages(self, recipient: str) -> list[str]:
        return [data["message"] for service, data in self.sent if service == recipient]

    def button(self, title: str) -> str:
        """Return the action behind the newest notification button with this title."""
        return next(
            action["action"]
            for _, data in reversed(self.sent)
            for action in data["data"].get("actions", [])
            if title in action["title"]
        )

    async def at(self, *times: str) -> None:
        """Run the regular update at each time."""
        for hhmm in times:
            self.ha.now = self.ha.time(hhmm)
            await self.coordinator._async_update_data()

    async def gps(self, hhmm: str, crs: str, metres_away: int = 0) -> None:
        self.ha.now = self.ha.time(hhmm)
        _, latitude, longitude = STATIONS[crs]
        position = {"latitude": latitude + metres_away / 111_320, "longitude": longitude}
        state = SimpleNamespace(attributes=position)
        self.coordinator._handle_tracker_update(SimpleNamespace(data={"new_state": state}))
        await self._finish_tasks()

    async def tap(self, action: str) -> None:
        self.coordinator._handle_notification_action(SimpleNamespace(data={"action": action}))
        await self._finish_tasks()

    async def _finish_tasks(self) -> None:
        while self._tasks:
            await self._tasks.pop(0)

    async def pick(self, hhmm: str, train: str, direction: str) -> None:
        """Choose a train in the panel."""
        await self.at(hhmm)
        await self.coordinator.async_force_refresh_both()
        homebound = direction == DIRECTION_HOMEBOUND
        rec = self.coordinator.homebound_rec if homebound else self.coordinator.outbound_rec
        option = next(o for o in rec.options if o.leg1.service_id == train and o.is_viable)
        assert await self.coordinator.async_select_option_by_id(option.option_id, direction)

    async def travel_to_work_until_asked(self) -> str:
        """Take the 15:34 until asked about the 15:43 connection. Returns "No, missed it"."""
        await self.pick("15:30", "asn_1534", DIRECTION_OUTBOUND)
        await self.at("15:40")
        return self.button("No, missed it")

    async def walk_to_waterloo(self) -> None:
        """Get the "Heading home?" prompt, then reach the station."""
        await self.at("17:20")
        await self.gps("17:22", "WAT", metres_away=2500)
        await self.gps("17:25", "WAT", metres_away=1500)
        await self.gps("17:32", "WAT")
        assert self.status == STATE_AWAITING_CONFIRMATION


@pytest.fixture
def tracker(ha: Any) -> Tracker:
    return Tracker(ha)


async def test_late_missed_it_tap_leaves_the_current_train_alone(tracker: Tracker) -> None:
    missed_1543 = await tracker.travel_to_work_until_asked()
    await tracker.at("16:22", "16:43")
    assert tracker.status == STATE_IDLE

    await tracker.pick("17:46", "wat_1750", DIRECTION_HOMEBOUND)
    await tracker.at("17:57")
    await tracker.tap(missed_1543)
    assert (tracker.status, tracker.train) == (STATE_TRACKING, "wat_1750")

    await tracker.at("18:22", "18:30")
    assert "arrived at Addlestone" in tracker.messages("partner")[-1]


async def test_old_buttons_cannot_end_a_later_journey(tracker: Tracker) -> None:
    await tracker.walk_to_waterloo()
    not_travelling = tracker.button("Not travelling")
    await tracker.at("17:49")
    await tracker.gps("17:54", "VXH")
    not_on_train = tracker.button("Not on train")
    await tracker.coordinator.async_cancel_journey()

    tracker.ha.now += timedelta(days=1)
    await tracker.pick("15:30", "asn_1534", DIRECTION_OUTBOUND)
    await tracker.tap(not_travelling)
    await tracker.tap(not_on_train)
    assert (tracker.status, tracker.train) == (STATE_TRACKING, "asn_1534")


async def test_buttons_work_on_their_own_journey(ha: Any) -> None:
    tracker = Tracker(ha)
    await tracker.walk_to_waterloo()
    await tracker.tap(tracker.button("Not travelling"))
    assert tracker.status == STATE_IDLE

    tracker = Tracker(ha)
    await tracker.walk_to_waterloo()
    await tracker.at("17:49")
    await tracker.gps("17:54", "VXH")
    await tracker.tap(tracker.button("Not on train"))
    assert tracker.status == STATE_IDLE

    tracker = Tracker(ha)
    await tracker.pick("17:46", "wat_1750", DIRECTION_HOMEBOUND)
    tracker.rail.delays["wat_1750"] = 2
    await tracker.at("17:56")
    await tracker.tap(tracker.button("Stop at interchange"))
    assert tracker.coordinator.engine.state.destination_crs == "WYB"


async def test_missed_connection_offers_later_trains(tracker: Tracker) -> None:
    missed_1543 = await tracker.travel_to_work_until_asked()
    await tracker.tap(missed_1543)  # at 15:40, so the 15:43 is still on the board
    assert "15:43" not in tracker.messages("commuter")[-1]

    await tracker.tap(tracker.button("15:57"))
    assert (tracker.train, tracker.direction) == ("wyb_1557", DIRECTION_OUTBOUND)
    assert tracker.messages("partner") == []


async def test_missed_connection_unanswered_is_matched_by_gps(tracker: Tracker) -> None:
    missed_1543 = await tracker.travel_to_work_until_asked()
    await tracker.gps("15:41", "WYB")
    await tracker.tap(missed_1543)
    await tracker.at("15:55")
    assert tracker.status == STATE_AWAITING_CONFIRMATION

    await tracker.gps("16:08", "SUR")
    assert (tracker.train, tracker.direction) == ("wyb_1557", DIRECTION_OUTBOUND)
    assert tracker.messages("partner") == []


async def test_missed_connection_unanswered_expires(tracker: Tracker) -> None:
    await tracker.tap(await tracker.travel_to_work_until_asked())
    await tracker.at("16:20")
    assert tracker.status == STATE_AWAITING_CONFIRMATION
    await tracker.at("16:26")
    assert tracker.status == STATE_IDLE

    # The abandoned journey's times aren't used to judge the next one
    await tracker.pick("17:46", "wat_1750", DIRECTION_HOMEBOUND)
    await tracker.at("18:22", "18:30")
    assert tracker.status == STATE_ARRIVED
    assert tracker.delay_repay == []


async def test_gps_match_ignores_the_walk_to_the_station(tracker: Tracker) -> None:
    await tracker.walk_to_waterloo()
    await tracker.at("17:49")
    await tracker.gps("17:54", "VXH")
    assert tracker.train == "wat_1750"


async def test_expired_prompt_is_not_matched_after_a_restart(tracker: Tracker) -> None:
    await tracker.walk_to_waterloo()

    restarted = Tracker(tracker.ha)
    await restarted.coordinator.async_restore_state()
    await restarted.gps("19:30", "ASN")
    assert restarted.status == STATE_IDLE
    assert restarted.messages("partner") == []


async def test_delay_repay_logs_the_second_journey_of_the_day(tracker: Tracker) -> None:
    await tracker.travel_to_work_until_asked()
    await tracker.at("16:22", "16:43")
    await tracker.walk_to_waterloo()
    await tracker.tap(tracker.button("17:50"))
    tracker.rail.delays = {"wat_1750": 20, "wyb_1825": 20}
    await tracker.at("18:42", "18:50")

    [entry] = tracker.delay_repay
    assert (entry["origin_crs"], entry["destination_crs"]) == ("WAT", "ASN")
    assert (entry["planned_arrival"], entry["delay_minutes"]) == ("18:29", 21)


async def test_delay_repay_after_a_gps_match_and_a_restart(tracker: Tracker) -> None:
    await tracker.walk_to_waterloo()
    await tracker.at("17:49")
    await tracker.gps("17:54", "VXH")
    delays = tracker.rail.delays = {"wat_1750": 20, "wyb_1825": 20}
    await tracker.at("18:42", "18:50")
    assert [entry["origin_crs"] for entry in tracker.delay_repay] == ["WAT"]

    restarted = Tracker(tracker.ha)
    restarted.rail.delays = delays
    await restarted.coordinator.async_restore_state()
    await restarted.at("18:52")
    assert restarted.status == STATE_ARRIVED
    assert len(restarted.delay_repay) == 1


async def test_delay_repay_judges_a_quick_return_on_its_own_times(tracker: Tracker) -> None:
    await tracker.travel_to_work_until_asked()
    await tracker.at("16:22")
    await tracker.pick("16:30", "wat_1635", DIRECTION_HOMEBOUND)
    await tracker.at("17:07", "17:16")
    assert tracker.status == STATE_ARRIVED
    assert tracker.delay_repay == []


@pytest.fixture
def sunday(ha: Any) -> Tracker:
    return Tracker(ha, SUNDAY, fallback_via="wok, VIR")


async def test_sunday_route_is_via_woking_and_not_disrupted(sunday: Tracker) -> None:
    await sunday.at("15:40")
    to_work = sunday.coordinator.outbound_rec
    assert to_work.headline == "Via Woking is fastest (dep 15:58, arr 16:54)"
    assert to_work.primary_disrupted is False

    # Trains still run from Waterloo to Weybridge, but nothing goes on to Addlestone
    await sunday.at("17:30")
    home = sunday.coordinator.homebound_rec
    assert [
        (o.leg1.std, o.route_label, o.corridor, o.destination_arrival) for o in home.options
    ] == [
        ("17:50", "Direct via Virginia Water", "direct", "18:58"),
        ("18:07", "Via Woking", "primary", "19:04"),
        ("17:35", "Via Weybridge (to WYB only)", "fallback", None),
    ]
    assert home.primary_disrupted is False


@pytest.mark.parametrize(
    ("train", "route", "arrives"),
    [("wat_1807", "via Woking", "19:04"), ("wat_1750", "via Virginia Water", "18:58")],
)
async def test_sunday_journey_home(sunday: Tracker, train: str, route: str, arrives: str) -> None:
    await sunday.pick("17:45", train, DIRECTION_HOMEBOUND)
    await sunday.at("18:34", "18:53", arrives)
    started, *_, arrived = sunday.messages("partner")
    assert f"from London Waterloo ({route}), due at Addlestone at {arrives}." in started
    assert arrived == f"Ben's train has arrived at Addlestone ({arrives})."


async def test_missed_connection_at_woking_never_goes_back_to_addlestone(sunday: Tracker) -> None:
    await sunday.pick("15:50", "asn_1558", DIRECTION_OUTBOUND)
    await sunday.at("16:12")
    sunday.ha.now = sunday.ha.time("16:26")
    await sunday.coordinator.async_handle_missed_connection()
    assert "1. 16:55 P1 → arr 17:24" in sunday.messages("commuter")[-1]


async def test_tracked_train_is_flagged_when_shorter_than_on_earlier_days(
    tracker: Tracker,
) -> None:
    # The fake trains all have 10 coaches, so say this one usually has 12
    days = {f"2026-05-0{day}": 12 for day in (1, 2, 3)}
    tracker.ha.saved["train_tracker_train_lengths"] = json.dumps({"ASN|15:34|WYB|weekday": days})

    await tracker.pick("15:30", "asn_1534", DIRECTION_OUTBOUND)
    await tracker.at("15:32")

    assert tracker.coordinator.engine.state.active_service.is_short_formed
    warnings = [m for m in tracker.messages("commuter") if "short-formed" in m]
    assert warnings == [
        "Prior warning: the 15:34 from Addlestone to Weybridge is short-formed "
        "(10 coaches, usually 12)."
    ]
    learnt = json.loads(tracker.ha.saved["train_tracker_train_lengths"])
    assert learnt["WYB|15:43|WAT|weekday"] == {"2026-05-04": 10}
