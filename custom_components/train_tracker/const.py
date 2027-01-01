"""Constants for the Train Tracker integration."""

from __future__ import annotations

import re

DOMAIN = "train_tracker"

# Rail Data Marketplace (Darwin LDBSVWS Staff / LDBWS Public REST) defaults
DEFAULT_DEPARTURES_URL = (
    "https://api1.raildata.org.uk/"
    "1010-live-arrival-and-departure-boards---staff-version1_0/LDBSVWS/api/20220120"
)
DEFAULT_SERVICE_DETAILS_URL = (
    "https://api1.raildata.org.uk/"
    "1010-query-services-and-service-details1_0/LDBSVWS/api/20220120"
)
USER_AGENT = "HomeAssistant-TrainTracker/0.1"

# Config & Options keys
CONF_DEPARTURES_API_KEY = "departures_api_key"
CONF_SERVICE_DETAILS_API_KEY = "service_details_api_key"
CONF_DEPARTURES_URL = "departures_url"
CONF_SERVICE_DETAILS_URL = "service_details_url"

CONF_TRACKER_ENTITY = "tracker_entity"
CONF_COMMUTER_NOTIFY_SERVICE = "commuter_notify_service"
CONF_PARTNER_NOTIFY_SERVICE = "partner_notify_service"
CONF_COMMUTER_NAME = "commuter_name"

CONF_HOME_STATION = "home_station"
CONF_WORK_STATION = "work_station"
CONF_PRIMARY_VIA = "primary_via"
CONF_FALLBACK_VIA = "fallback_via"

CONF_APPROACH_RADIUS_M = "approach_radius_m"
CONF_RESPONSE_TIMEOUT_MIN = "response_timeout_min"
CONF_MIN_CHANGE_SEC = "min_change_sec"
CONF_DOOR_CLOSE_SEC = "door_close_sec"
CONF_DELAY_ALERT_MIN = "delay_alert_min"
CONF_SHORT_FORM_COACHES = "short_form_coaches"
CONF_EVENING_START_HOUR = "evening_start_hour"
CONF_EVENING_END_HOUR = "evening_end_hour"
CONF_MORNING_START_HOUR = "morning_start_hour"
CONF_MORNING_END_HOUR = "morning_end_hour"

# Default commute values
DEFAULT_COMMUTER_NAME = "Ben"
DEFAULT_HOME_STATION = "ASN"
DEFAULT_WORK_STATION = "WAT"
DEFAULT_PRIMARY_VIA = "WYB"
DEFAULT_FALLBACK_VIA = "WOK, VIR"  # Addlestone's Sunday trains go to WOK instead of WYB

DEFAULT_APPROACH_RADIUS_M = 1800  # metres from WAT to trigger approach prompt
DEFAULT_RESPONSE_TIMEOUT_MIN = 8  # minutes before GPS auto-guess kicks in
DEFAULT_MIN_CHANGE_SEC = 120  # 2 minutes platform change time at WYB/VIR
DEFAULT_DOOR_CLOSE_SEC = 30  # doors close 30s before scheduled departure
DEFAULT_COMFORTABLE_MARGIN_SEC = 240  # >= 4 min is comfortable
DEFAULT_DELAY_ALERT_MIN = 5  # alert Jo if ETA shifts >= 5 mins
DEFAULT_SHORT_FORM_COACHES = 5  # <= 5 coaches on SWR (single unit) is short-formed

DEFAULT_MORNING_START_HOUR = 6
DEFAULT_MORNING_END_HOUR = 11
DEFAULT_EVENING_START_HOUR = 15
DEFAULT_EVENING_END_HOUR = 23

# Polling intervals (seconds)
POLL_IDLE_SEC = 300  # 5 min when idle outside commute windows
POLL_COMMUTE_WINDOW_SEC = 120  # 2 min during morning/evening commute windows
POLL_ACTIVE_SEC = 60  # 1 min when tracking a train with known platform / in flight
POLL_AWAITING_PLATFORM_SEC = 20  # 20s fast poll while waiting for departure platform allocation

# Direction identifiers
DIRECTION_HOMEBOUND = "homebound"  # WAT -> ASN (via WYB or VIR)
DIRECTION_OUTBOUND = "outbound"  # ASN -> WAT (via WYB or VIR)

# Journey states
STATE_IDLE = "idle"
STATE_APPROACHING = "approaching"
STATE_AWAITING_CONFIRMATION = "awaiting_confirmation"
STATE_TRACKING = "tracking"
STATE_ARRIVED = "arrived"

# Lock confidence modes
LOCK_NONE = "none"
LOCK_CONFIRMED = "confirmed"
LOCK_GPS_GUESSED = "gps_guessed"

# Connection status classifications
CONN_DIRECT = "direct"
CONN_COMFORTABLE = "comfortable"
CONN_TIGHT = "tight"
CONN_AT_RISK = "at_risk"
CONN_MISSED = "missed"

# Notification action prefix & IDs
ACTION_PREFIX = "TRAIN_TRACKER_"
ACTION_SELECT_PREFIX = "SELECT_"
ACTION_NOT_TRAVELLING = "NOT_TRAVELLING"
ACTION_WRONG_TRAIN = "WRONG_TRAIN"
ACTION_STOP_AT_INTERCHANGE = "STOP_INTERCHANGE"
ACTION_END_JOURNEY = "END"
ACTION_CONNECTION_MADE = "CONN_MADE"
ACTION_CONNECTION_MISSED = "CONN_MISSED"


def build_action_id(entry_id: str, suffix: str) -> str:
    """Build a commuter-scoped Companion App notification action ID."""
    return f"{ACTION_PREFIX}{entry_id}_{suffix}"


def parse_action_id(action: str, entry_id: str) -> str | None:
    """Extract suffix if action belongs to entry_id, else None."""
    prefix = f"{ACTION_PREFIX}{entry_id}_"
    if action.startswith(prefix):
        return action.removeprefix(prefix)
    return None

# Sidebar panel registration
PANEL_URL_PATH = "train-tracker"
PANEL_TITLE = "Train Tracker"
PANEL_ICON = "mdi:train"
PANEL_FRONTEND_URL = "/train_tracker_static/train-tracker-panel.js"

# Key SWR stations with WGS84 coordinates (lat, lon) and friendly names
STATIONS: dict[str, tuple[str, float, float]] = {
    "WAT": ("London Waterloo", 51.5031, -0.1132),
    "VXH": ("Vauxhall", 51.4861, -0.1229),
    "CLJ": ("Clapham Junction", 51.4644, -0.1704),
    "WIM": ("Wimbledon", 51.4214, -0.2064),
    "SUR": ("Surbiton", 51.3926, -0.3043),
    "ESH": ("Esher", 51.3796, -0.3532),
    "HER": ("Hersham", 51.3752, -0.3886),
    "WAL": ("Walton-on-Thames", 51.3732, -0.4139),
    "WYB": ("Weybridge", 51.3616, -0.4567),
    "ASN": ("Addlestone", 51.3724, -0.4856),
    "CHY": ("Chertsey", 51.3872, -0.5094),
    "VIR": ("Virginia Water", 51.4024, -0.5618),
    "EGH": ("Egham", 51.4285, -0.5467),
    "SNS": ("Staines", 51.4317, -0.5029),
    "AFS": ("Ashford (Surrey)", 51.4368, -0.4677),
    "FEL": ("Feltham", 51.4481, -0.4090),
    "TWI": ("Twickenham", 51.4503, -0.3296),
    "RMD": ("Richmond", 51.4632, -0.3013),
    "PUT": ("Putney", 51.4611, -0.2165),
    "WOK": ("Woking", 51.3186, -0.5569),
}

# Key stations that trigger milestone notifications to Jo on homebound journeys
DEFAULT_MILESTONE_STATIONS: tuple[str, ...] = (
    "WAT",
    "VXH",
    "SUR",
    "WYB",
    "WOK",
    "VIR",
    "CHY",
    "ASN",
)

# The two lines out of Waterloo, used to tell from GPS which one a train took
MAIN_LINE_CRS: tuple[str, ...] = (
    "WAT",
    "VXH",
    "CLJ",
    "SUR",
    "ESH",
    "WAL",
    "WYB",
    "WOK",
    "ASN",
)
STAINES_LINE_CRS: tuple[str, ...] = (
    "WAT",
    "VXH",
    "CLJ",
    "PUT",
    "RMD",
    "TWI",
    "FEL",
    "SNS",
    "EGH",
    "VIR",
    "CHY",
    "ASN",
)


def parse_crs_list(value: str | None) -> tuple[str, ...]:
    """Split a setting like "wok, vir" into ("WOK", "VIR")."""
    return tuple(dict.fromkeys(re.findall(r"[A-Z]+", (value or "").upper())))


def station_name(crs: str) -> str:
    """Return friendly station name for a CRS code."""
    entry = STATIONS.get(crs.upper())
    return entry[0] if entry else crs.upper()


def station_coords(crs: str) -> tuple[float, float] | None:
    """Return (lat, lon) for a known CRS code."""
    entry = STATIONS.get(crs.upper())
    return (entry[1], entry[2]) if entry else None
