"""Quick CLI smoke test for your Rail Data Marketplace API key(s).

Usage:
    $env:RDM_DEPARTURES_KEY = "your-consumer-key"
    uv run python scripts/test_api.py --direction homebound
    uv run python scripts/test_api.py --direction outbound
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

import aiohttp

# Allow running directly from repo root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from custom_components.train_tracker.rail_api import RailDataClient
from custom_components.train_tracker.routing import build_route_recommendation, format_margin


async def main() -> None:
    parser = argparse.ArgumentParser(description="Test Rail Data Marketplace live commute routing")
    parser.add_argument(
        "--direction",
        choices=("homebound", "outbound"),
        default="homebound",
        help="homebound (WAT -> ASN) or outbound (ASN -> WAT)",
    )
    parser.add_argument("--dep-key", default=os.environ.get("RDM_DEPARTURES_KEY", ""))
    parser.add_argument("--svc-key", default=os.environ.get("RDM_SERVICE_KEY", ""))
    parser.add_argument("--dep-url", default=os.environ.get("RDM_DEPARTURES_URL", ""))
    args = parser.parse_args()

    if not args.dep_key:
        print("Set RDM_DEPARTURES_KEY or pass --dep-key <consumer-key>.", file=sys.stderr)
        raise SystemExit(1)

    origin, dest = ("WAT", "ASN") if args.direction == "homebound" else ("ASN", "WAT")
    interchanges = ("WYB", "WOK", "VIR")

    async with aiohttp.ClientSession() as session:
        client_kwargs = {
            "session": session,
            "departures_api_key": args.dep_key,
            "service_details_api_key": args.svc_key,
        }
        if args.dep_url:
            client_kwargs["departures_url"] = args.dep_url
        client = RailDataClient(**client_kwargs)
        direct, *legs = await asyncio.gather(
            client.async_get_departures(origin, filter_crs=dest, num_rows=10),
            *(client.async_get_legs(origin, via, dest) for via in interchanges),
        )

        rec = build_route_recommendation(
            direction=args.direction,
            origin_crs=origin,
            destination_crs=dest,
            interchanges=dict(zip(interchanges, legs, strict=True)),
            direct_services=direct,
        )

        print(f"\n=== {args.direction.upper()} ({origin} -> {dest}) ===")
        print(f"Headline: {rec.headline}")
        if rec.disruption_summary:
            print(f"Disruption: {rec.disruption_summary}")
        print()
        for opt in rec.options:
            plat1 = f"Plat {opt.leg1.platform}" if opt.leg1.platform else "Plat TBC"
            conn = ""
            if opt.leg2:
                plat2 = f"Plat {opt.leg2.platform}" if opt.leg2.platform else "Plat TBC"
                conn = (
                    f" | change {opt.interchange_crs} arr {opt.interchange_arrival} -> "
                    f"dep {opt.leg2.effective_departure} ({plat2}) "
                    f"[{opt.connection_status}, {format_margin(opt.connection_margin_sec)}]"
                )
            print(
                f"  {opt.leg1.std} ({opt.leg1.status_text}, {plat1}) {opt.route_label}"
                f"{conn} -> arr {opt.destination_arrival or '?'} ({opt.total_duration_min or '?'}m)"
            )
            if opt.notes:
                print(f"      Note: {opt.notes}")


if __name__ == "__main__":
    asyncio.run(main())
