"""Tests for JourneyEngine state machine, connection risk alerts, and Jo notifications."""

from __future__ import annotations

from datetime import datetime

from custom_components.train_tracker.const import (
    ACTION_NOT_TRAVELLING,
    ACTION_SELECT_PREFIX,
    CONN_MISSED,
    CONN_TIGHT,
    DIRECTION_HOMEBOUND,
    DIRECTION_OUTBOUND,
    LOCK_CONFIRMED,
    LOCK_GPS_GUESSED,
    STATE_ARRIVED,
    STATE_AWAITING_CONFIRMATION,
    STATE_IDLE,
    STATE_TRACKING,
    STATIONS,
    build_action_id,
    parse_action_id,
)
from custom_components.train_tracker.journey import JourneyEngine, format_lateness_text
from custom_components.train_tracker.models import (
    CallingPoint,
    GpsFix,
    JourneyOption,
    JourneyState,
    TrainService,
)


def _make_homebound_option() -> JourneyOption:
    leg1 = TrainService(
        service_id="wat_wyb_1720",
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="BSK",
        destination_name="Basingstoke",
        std="17:20",
        etd="On time",
        platform="12",
        board_crs="WAT",
        calling_points=[
            CallingPoint("WAT", "London Waterloo", st="17:20", et="17:20"),
            CallingPoint("SUR", "Surbiton", st="17:37", et="17:37"),
            CallingPoint("WYB", "Weybridge", st="17:48", et="17:48"),
        ],
    )
    leg2 = TrainService(
        service_id="wyb_asn_1751",
        origin_crs="WYB",
        origin_name="Weybridge",
        destination_crs="WAT",
        destination_name="London Waterloo",
        std="17:51",
        etd="On time",
        platform="1",
        board_crs="WYB",
        calling_points=[
            CallingPoint("WYB", "Weybridge", st="17:51", et="17:51"),
            CallingPoint("ASN", "Addlestone", st="17:56", et="17:56"),
        ],
    )
    return JourneyOption(
        option_id="primary:wat_wyb_1720:wyb_asn_1751",
        route_label="Via Weybridge",
        corridor="primary",
        leg1=leg1,
        leg2=leg2,
        interchange_crs="WYB",
        interchange_arrival="17:48",
        interchange_departure="17:51",
        destination_crs="ASN",
        destination_arrival="17:56",
        total_duration_min=36,
        connection_margin_sec=150,
        connection_status=CONN_TIGHT,
        is_unofficial_connection=True,
    )


def test_approach_prompt_timeout_gps_guess_and_connection_risk_alert() -> None:
    engine = JourneyEngine(response_timeout_min=5)
    opt = _make_homebound_option()

    # 1. Ben approaches Waterloo at 17:12 -> prompt sent to Ben, nothing to Jo yet
    _, wat_lat, wat_lon = STATIONS["WAT"]
    engine.record_gps_fix(GpsFix(wat_lat, wat_lon, datetime(2026, 5, 4, 17, 12)))
    events = engine.evaluate_approach_and_timeout(
        now=datetime(2026, 5, 4, 17, 12),
        in_evening_window=True,
        homebound_options=[opt],
    )
    assert engine.state.status == STATE_AWAITING_CONFIRMATION
    assert len(events) == 1
    assert events[0].recipient == "commuter"
    assert events[0].kind == "prompt"
    assert "Plat 12" in events[0].message

    # 2. Ben doesn't respond; 12 mins later GPS is at Surbiton -> auto-guesses train!
    _, sur_lat, sur_lon = STATIONS["SUR"]
    engine.record_gps_fix(GpsFix(sur_lat, sur_lon, datetime(2026, 5, 4, 17, 37)))
    events = engine.evaluate_approach_and_timeout(
        now=datetime(2026, 5, 4, 17, 37),
        in_evening_window=True,
        homebound_options=[opt],
    )
    assert engine.state.status == STATE_TRACKING
    assert engine.state.lock_mode == LOCK_GPS_GUESSED
    kinds = {(e.recipient, e.kind) for e in events}
    assert ("commuter", "gps_guess") in kinds
    assert ("partner", "started") in kinds

    # 3. Leg 1 slips by 3 mins (now arrives WYB 17:51 -> misses 17:51 WYB->ASN!)
    #    and passes Surbiton -> Ben gets connection_risk alert, Jo gets Surbiton milestone.
    delayed_leg1 = TrainService(
        service_id="wat_wyb_1720",
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="BSK",
        destination_name="Basingstoke",
        std="17:20",
        etd="17:20",
        platform="12",
        board_crs="WAT",
        calling_points=[
            CallingPoint("WAT", "London Waterloo", st="17:20", at="17:20", is_previous=True),
            CallingPoint("SUR", "Surbiton", st="17:37", at="17:40", is_previous=True),
            CallingPoint("WYB", "Weybridge", st="17:48", et="17:51"),
        ],
    )
    events = engine.update_active_service(
        delayed_leg1,
        updated_connecting=opt.leg2,
        now=datetime(2026, 5, 4, 17, 41),
    )
    assert engine.state.connection_status == CONN_MISSED
    assert any(e.recipient == "commuter" and e.kind == "connection_risk" for e in events)
    assert any(
        e.recipient == "partner" and e.kind == "milestone" and "Surbiton" in e.message
        for e in events
    )

    # 4. Calling update again with same state sends NO duplicate notifications
    dup_events = engine.update_active_service(
        delayed_leg1,
        updated_connecting=opt.leg2,
        now=datetime(2026, 5, 4, 17, 42),
    )
    assert dup_events == []


def test_morning_outbound_never_notifies_partner() -> None:
    engine = JourneyEngine()
    opt = _make_homebound_option()
    opt.destination_crs = "WAT"

    events = engine.lock_option(
        opt,
        direction=DIRECTION_OUTBOUND,
        lock_mode=LOCK_CONFIRMED,
        now=datetime(2026, 5, 4, 7, 50),
    )
    assert all(e.recipient != "partner" for e in events)


def test_stop_at_interchange_and_arrival() -> None:
    engine = JourneyEngine()
    opt = _make_homebound_option()
    engine.lock_option(opt, direction=DIRECTION_HOMEBOUND, now=datetime(2026, 5, 4, 17, 20))

    stop_events = engine.stop_at_interchange(now=datetime(2026, 5, 4, 17, 35))
    assert engine.state.destination_crs == "WYB"
    assert engine.state.connecting_service is None
    assert any(e.recipient == "partner" and "Weybridge" in e.message for e in stop_events)

    arrived_leg1 = TrainService(
        service_id="wat_wyb_1720",
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="BSK",
        destination_name="Basingstoke",
        std="17:20",
        board_crs="WAT",
        calling_points=[
            CallingPoint("WAT", "London Waterloo", st="17:20", at="17:20", is_previous=True),
            CallingPoint("WYB", "Weybridge", st="17:48", at="17:49", is_previous=True),
        ],
    )
    arr_events = engine.update_active_service(arrived_leg1, now=datetime(2026, 5, 4, 17, 49))
    assert engine.state.status == STATE_ARRIVED
    assert any(e.recipient == "partner" and e.kind == "arrived" for e in arr_events)


def test_dismiss_prompt_snoozes_reprompting() -> None:
    engine = JourneyEngine()
    opt = _make_homebound_option()
    _, wat_lat, wat_lon = STATIONS["WAT"]
    engine.record_gps_fix(GpsFix(wat_lat, wat_lon, datetime(2026, 5, 4, 17, 10)))

    engine.evaluate_approach_and_timeout(
        now=datetime(2026, 5, 4, 17, 10),
        in_evening_window=True,
        homebound_options=[opt],
    )
    assert engine.state.status == STATE_AWAITING_CONFIRMATION

    engine.dismiss_prompt(now=datetime(2026, 5, 4, 17, 11), snooze_minutes=45)
    assert engine.state.status == STATE_IDLE

    # 10 minutes later still at Waterloo -> must not re-prompt
    events = engine.evaluate_approach_and_timeout(
        now=datetime(2026, 5, 4, 17, 21),
        in_evening_window=True,
        homebound_options=[opt],
    )
    assert events == []


def test_action_ids_are_scoped_per_commuter_entry() -> None:
    ben_act = build_action_id("entry_ben", f"{ACTION_SELECT_PREFIX}0")
    frazer_act = build_action_id("entry_frazer", ACTION_NOT_TRAVELLING)

    assert parse_action_id(ben_act, "entry_ben") == "SELECT_0"
    assert parse_action_id(ben_act, "entry_frazer") is None
    assert parse_action_id(frazer_act, "entry_frazer") == ACTION_NOT_TRAVELLING
    assert parse_action_id(frazer_act, "entry_ben") is None


def test_platform_allocated_and_changed_alerts_for_leg1_and_leg2() -> None:
    engine = JourneyEngine()
    opt = _make_homebound_option()
    # Both Leg 1 and Leg 2 start as Plat TBC (None)
    opt.leg1.platform = None
    assert opt.leg2 is not None
    opt.leg2.platform = None

    engine.lock_option(opt, direction=DIRECTION_HOMEBOUND, now=datetime(2026, 5, 4, 17, 10))
    assert engine.state.last_platform_notified is None
    assert engine.state.last_connecting_platform_notified is None

    # 1. Leg 1 platform allocated (Plat 12) + Leg 2 platform allocated (Plat 1)
    leg1_with_plat = TrainService(
        service_id=opt.leg1.service_id,
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="BSK",
        destination_name="Basingstoke",
        std="17:20",
        etd="On time",
        platform="12",
        board_crs="WAT",
        calling_points=opt.leg1.calling_points,
    )
    leg2_with_plat = TrainService(
        service_id=opt.leg2.service_id,
        origin_crs="WYB",
        origin_name="Weybridge",
        destination_crs="WAT",
        destination_name="London Waterloo",
        std="17:51",
        etd="On time",
        platform="1",
        board_crs="WYB",
        calling_points=opt.leg2.calling_points,
    )

    events = engine.update_active_service(
        leg1_with_plat,
        updated_connecting=leg2_with_plat,
        now=datetime(2026, 5, 4, 17, 12),
    )
    plat_events = [e for e in events if e.kind == "platform_allocated"]
    assert len(plat_events) == 2
    assert any("Platform 12" in e.title for e in plat_events)
    assert any("Platform 1 at Weybridge" in e.title for e in plat_events)

    # 2. Same platforms on next poll -> no duplicate alerts
    assert (
        engine.update_active_service(
            leg1_with_plat,
            updated_connecting=leg2_with_plat,
            now=datetime(2026, 5, 4, 17, 13),
        )
        == []
    )

    # 3. Last-minute platform alteration at Waterloo (12 -> 14) before departure
    leg1_changed = TrainService(
        service_id=opt.leg1.service_id,
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="BSK",
        destination_name="Basingstoke",
        std="17:20",
        etd="On time",
        platform="14",
        board_crs="WAT",
        calling_points=opt.leg1.calling_points,
    )
    chg_events = engine.update_active_service(
        leg1_changed,
        updated_connecting=leg2_with_plat,
        now=datetime(2026, 5, 4, 17, 15),
    )
    assert any(e.kind == "platform_change" and "Platform 14" in e.title for e in chg_events)


def test_platform_allocated_while_awaiting_confirmation_notifies_immediately() -> None:
    engine = JourneyEngine()
    opt_tbc = _make_homebound_option()
    opt_tbc.leg1.platform = None

    _, wat_lat, wat_lon = STATIONS["WAT"]
    engine.record_gps_fix(GpsFix(wat_lat, wat_lon, datetime(2026, 5, 4, 17, 10)))

    # Initial prompt at Waterloo while Plat TBC
    events = engine.evaluate_approach_and_timeout(
        now=datetime(2026, 5, 4, 17, 10),
        in_evening_window=True,
        homebound_options=[opt_tbc],
    )
    assert len(events) == 1 and events[0].kind == "prompt"

    # Next poll: Darwin allocates Platform 12 while commuter is still on concourse
    opt_allocated = _make_homebound_option()
    opt_allocated.leg1.platform = "12"
    alloc_events = engine.evaluate_approach_and_timeout(
        now=datetime(2026, 5, 4, 17, 11),
        in_evening_window=True,
        homebound_options=[opt_allocated],
    )
    assert len(alloc_events) == 1
    assert alloc_events[0].kind == "platform_allocated"
    assert "Platform 12" in alloc_events[0].title
    assert len(alloc_events[0].options) == 1


def test_journey_state_persists_across_ha_restart_without_duplicate_alerts() -> None:
    engine = JourneyEngine()
    opt = _make_homebound_option()
    engine.lock_option(opt, direction=DIRECTION_HOMEBOUND, now=datetime(2026, 5, 4, 17, 20))
    engine.state.sent_milestones.add("passed:SUR")

    stored = engine.state.to_storage_dict(datetime(2026, 5, 4, 17, 38))

    # Simulate HA restart 2 minutes later
    restored = JourneyState.from_storage_dict(stored, now=datetime(2026, 5, 4, 17, 40))
    assert restored is not None
    assert restored.status == STATE_TRACKING
    assert restored.active_service is not None
    assert restored.active_service.service_id == "wat_wyb_1720"
    assert restored.connecting_service is not None
    assert restored.connecting_service.service_id == "wyb_asn_1751"
    assert "passed:SUR" in restored.sent_milestones
    assert restored.last_platform_notified == "12"

    # Re-attach to a fresh engine after restart: Surbiton milestone must NOT re-fire!
    new_engine = JourneyEngine()
    new_engine.state = restored
    in_flight = TrainService(
        service_id="wat_wyb_1720",
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="BSK",
        destination_name="Basingstoke",
        std="17:20",
        etd="On time",
        platform="12",
        board_crs="WAT",
        calling_points=[
            CallingPoint("WAT", "London Waterloo", st="17:20", at="17:20", is_previous=True),
            CallingPoint("SUR", "Surbiton", st="17:37", at="17:37", is_previous=True),
            CallingPoint("WYB", "Weybridge", st="17:48", et="17:48"),
        ],
    )
    assert (
        new_engine.update_active_service(
            in_flight,
            updated_connecting=opt.leg2,
            now=datetime(2026, 5, 4, 17, 41),
        )
        == []
    )

    # Stale snapshot (> 6 hours old) is discarded cleanly
    expired = JourneyState.from_storage_dict(stored, now=datetime(2026, 5, 5, 8, 0))
    assert expired is None


def test_last_passed_lateness_formatting_and_short_formed_prior_warnings() -> None:
    assert format_lateness_text(0) == "On time +00:00"
    assert format_lateness_text(23) == "On time +00:23"
    assert format_lateness_text(141) == "Late +02:21"
    # Negative signal-berth offsets clamp to +00:00 (trains don't depart early)
    assert format_lateness_text(-23) == "On time +00:00"

    engine = JourneyEngine()
    opt = _make_homebound_option()
    opt.leg1.coaches, opt.leg1.usual_coaches = 5, 10
    assert opt.leg2 is not None
    opt.leg2.coaches, opt.leg2.usual_coaches = 5, 5  # small, but always is

    # 1. Prior corridor warning fires once during commute window (30 min before departure)
    corridor_events = engine.evaluate_corridor_short_formations(
        [opt],
        now=datetime(2026, 5, 4, 16, 50),
    )
    assert len(corridor_events) == 1
    assert corridor_events[0].kind == "short_formed"
    assert "5 coaches" in corridor_events[0].message

    # 2. Subsequent poll does not re-warn for the same service_id
    assert (
        engine.evaluate_corridor_short_formations(
            [opt],
            now=datetime(2026, 5, 4, 16, 52),
        )
        == []
    )

    # 3. Locking on and passing Vauxhall (+02:21 late) populates last_passed_lateness_text
    engine.lock_option(opt, direction=DIRECTION_HOMEBOUND, now=datetime(2026, 5, 4, 17, 20))
    in_flight = TrainService(
        service_id="wat_wyb_1720",
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="BSK",
        destination_name="Basingstoke",
        std="17:20",
        etd="On time",
        platform="12",
        coaches=5,
        board_crs="WAT",
        calling_points=[
            CallingPoint(
                "WAT",
                "London Waterloo",
                st="17:20",
                at="17:20",
                lateness_sec=0,
                is_previous=True,
            ),
            CallingPoint(
                "VXH",
                "Vauxhall",
                st="17:23",
                at="17:25",
                lateness_sec=141,
                is_previous=True,
            ),
            CallingPoint("SUR", "Surbiton", st="17:37", et="17:39"),
            CallingPoint("WYB", "Weybridge", st="17:48", et="17:50"),
        ],
    )
    engine.update_active_service(
        in_flight,
        updated_connecting=opt.leg2,
        now=datetime(2026, 5, 4, 17, 26),
    )
    assert engine.state.last_passed_stop_name == "Vauxhall"
    assert engine.state.last_passed_lateness_sec == 141
    assert engine.state.last_passed_lateness_text == "Late +02:21"


def test_morning_loop_leg1_originating_at_wat_does_not_prematurely_arrive() -> None:
    """Regression: 08:34 ASN -> WYB loop train originated at WAT (07:21) before ASN.

    With destination_crs='WAT', WAT at index 0 (already passed!) must NOT trigger
    premature STATE_ARRIVED while still on Leg 1 at Chertsey / Addlestone.
    """
    engine = JourneyEngine()
    leg1 = TrainService(
        service_id="loop_wat_asn_wyb",
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="WYB",
        destination_name="Weybridge",
        std="08:34",
        etd="On time",
        platform="1",
        board_crs="ASN",
        calling_points=[
            CallingPoint("WAT", "London Waterloo", st="07:21", at="07:21", is_previous=True),
            CallingPoint("VIR", "Virginia Water", st="08:26", at="08:26", is_previous=True),
            CallingPoint("CHY", "Chertsey", st="08:31", at="08:31", is_previous=True),
            CallingPoint("ASN", "Addlestone", st="08:34", et="08:34"),
            CallingPoint("WYB", "Weybridge", st="08:38", et="08:38"),
        ],
    )
    leg2 = TrainService(
        service_id="wyb_wat_0843",
        origin_crs="WYB",
        origin_name="Weybridge",
        destination_crs="WAT",
        destination_name="London Waterloo",
        std="08:43",
        etd="On time",
        platform="2",
        board_crs="WYB",
        calling_points=[
            CallingPoint("WYB", "Weybridge", st="08:43", et="08:43"),
            CallingPoint("SUR", "Surbiton", st="08:54", et="08:54"),
            CallingPoint("WAT", "London Waterloo", st="09:22", et="09:22"),
        ],
    )
    opt = JourneyOption(
        option_id="primary:loop_wat_asn_wyb:wyb_wat_0843",
        route_label="Via Weybridge",
        corridor="primary",
        leg1=leg1,
        leg2=leg2,
        interchange_crs="WYB",
        interchange_arrival="08:38",
        interchange_departure="08:43",
        destination_crs="WAT",
        destination_arrival="09:22",
        connection_margin_sec=270,
    )

    # Confirm loop train originating at WAT does not claim to call at WAT *after* ASN
    assert leg1.calls_at("WAT") is False
    assert leg1.calls_at("WYB") is True

    engine.lock_option(opt, direction=DIRECTION_OUTBOUND, now=datetime(2026, 12, 31, 8, 31))
    engine.update_active_service(leg1, updated_connecting=leg2, now=datetime(2026, 12, 31, 8, 32))

    # Must still be tracking Leg 1 approaching Addlestone — NOT arrived!
    assert engine.state.status == STATE_TRACKING
    assert engine.state.active_leg_index == 1
    assert engine.state.next_stop_crs == "ASN"

    # Train arrives at Weybridge -> hands off to Leg 2
    leg1_at_wyb = TrainService(
        service_id="loop_wat_asn_wyb",
        origin_crs="WAT",
        origin_name="London Waterloo",
        destination_crs="WYB",
        destination_name="Weybridge",
        std="08:34",
        etd="08:34",
        platform="1",
        board_crs="ASN",
        calling_points=[
            CallingPoint("WAT", "London Waterloo", st="07:21", at="07:21", is_previous=True),
            CallingPoint("ASN", "Addlestone", st="08:34", at="08:34", is_previous=True),
            CallingPoint("WYB", "Weybridge", st="08:38", at="08:38", is_previous=True),
        ],
    )
    engine.update_active_service(
        leg1_at_wyb, updated_connecting=leg2, now=datetime(2026, 12, 31, 8, 38)
    )
    assert engine.state.status == STATE_TRACKING
    assert engine.state.active_leg_index == 2
    assert engine.state.connecting_service is None

    # Leg 2 arrives at Waterloo -> NOW journey marks STATE_ARRIVED!
    leg2_arrived = TrainService(
        service_id="wyb_wat_0843",
        origin_crs="WYB",
        origin_name="Weybridge",
        destination_crs="WAT",
        destination_name="London Waterloo",
        std="08:43",
        etd="08:43",
        platform="2",
        board_crs="WYB",
        calling_points=[
            CallingPoint("WYB", "Weybridge", st="08:43", at="08:43", is_previous=True),
            CallingPoint("SUR", "Surbiton", st="08:54", at="08:54", is_previous=True),
            CallingPoint("WAT", "London Waterloo", st="09:22", at="09:22", is_previous=True),
        ],
    )
    engine.update_active_service(leg2_arrived, now=datetime(2026, 12, 31, 9, 22))
    assert engine.state.status == STATE_ARRIVED
    assert engine.state.arrived_at == datetime(2026, 12, 31, 9, 22)


def test_short_trains_are_only_flagged_on_the_way_to_the_station() -> None:
    _, lat, lon = STATIONS["ASN"]

    def warnings(*metres_away: int, minutes_old: int = 0) -> int:
        engine = JourneyEngine()
        option = _make_homebound_option()
        option.leg1.coaches, option.leg1.usual_coaches = 5, 10
        for metres in metres_away:
            fix_time = datetime(2026, 5, 4, 17, 0)
            engine.record_gps_fix(GpsFix(lat + metres / 111_320, lon, fix_time))
        now = datetime(2026, 5, 4, 17, minutes_old)
        return len(engine.evaluate_station_short_formations([option], now=now))

    assert warnings() == 0
    assert warnings(820) == 0  # at home
    assert warnings(820, 840) == 0  # GPS drift
    assert warnings(820, 500) == 1  # walking to the station
    assert warnings(100) == 1  # at the station
    assert warnings(500, 820) == 0  # walking away
    assert warnings(820, 500, minutes_old=15) == 0
