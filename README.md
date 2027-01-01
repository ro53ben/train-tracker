# Train Tracker — Home Assistant Custom Integration

A Home Assistant custom integration (with a built-in **Train Tracker** sidebar panel) for UK National Rail commuters travelling between **Addlestone (`ASN`)** and **London Waterloo (`WAT`)** via **Weybridge (`WYB`)**, **Woking (`WOK`)** or **Virginia Water (`VIR`)**.

## Features
- **Service-based tracking (not flaky GPS zones)**: Locks onto a real National Rail Darwin service so partner updates stay accurate even when your phone loses signal in tunnels or sleeps.
- **Unofficial tight connections at Weybridge & Virginia Water**: Queries legs independently and calculates real-time connection margins using a **30-second door-close cutoff** and your configurable platform-change time (default 2 minutes), surfacing connections that official journey planners hide.
- **Follows the day's timetable**: List your interchanges in order and only the ones with trains are used. On Sundays and some bank holidays Addlestone's trains run to Woking instead of Weybridge, so that becomes the main route rather than being reported as disruption.
- **Short-train warnings**: Learns how long each train usually is, and warns only when one is shorter than that, for the train you're tracking or when you're heading to the station in the morning. It needs to see a train on three days first.
- **Live connection-risk alerts**: While travelling on Leg 1 (`WAT → WYB`), continuously recalculates whether you'll make your connecting `WYB → ASN` train and alerts you ahead of time if it becomes tight or missed.
- **Waterloo approach prompt + GPS fallback**: Detects when you approach Waterloo during your evening window, prompts you with live departure options & platforms via actionable notifications, and automatically falls back to GPS trajectory matching if you don't respond before the timeout.
- **Morning route advisor (`ASN → WAT`)**: Compares every route in real time, highlighting the fastest option and flagging when trains on the main route are cancelled or badly delayed — while keeping partner notifications silent in the morning.
- **Built-in Home Assistant Sidebar Panel**: Live departures, platforms, 1-tap "I'm on this train" lock-on, calling-point progress timeline, and notification log.

## Rail Data Marketplace Setup (Free)
1. Sign in at [raildata.org.uk](https://raildata.org.uk) and open the **Data Product Catalogue**.
2. Subscribe to **Live Departure Board** (free tier) and copy your **Consumer key** from the product's **API access / Specification** tab.
3. *(Recommended)* Also subscribe to **Service Details** (free tier) and copy its **Consumer key** for full in-flight calling-point tracking after a train leaves the origin station. (If omitted, the integration falls back to board matching automatically.)

## Quick Local API Test
```powershell
$env:RDM_DEPARTURES_KEY = "your-live-departure-board-consumer-key"
uv run python scripts/test_api.py --direction homebound
uv run python scripts/test_api.py --direction outbound
```

## Development & Tests
```powershell
uv run pytest
uv run ruff check .
```
