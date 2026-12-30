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
from custom_components.train_tracker.journey import JourneyEngine
from custom_components.train_tracker.models import CallingPoint, GpsFix, JourneyOption, TrainService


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

