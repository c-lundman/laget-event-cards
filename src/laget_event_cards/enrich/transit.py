from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import re
from typing import Any
from urllib.parse import quote_plus
import requests

from laget_event_cards.enrich.geocoding import Geocoder, swedenize
from laget_event_cards.models import EventCard, TravelEstimate


RESROBOT_TRIP_URL = "https://api.resrobot.se/v2.1/trip"


def enrich_cards_with_transit_time(
    transit_session: requests.Session,
    geocoding_session: requests.Session,
    cards: list[EventCard],
    *,
    home_address: str | None,
    api_key: str | None,
) -> list[EventCard]:
    if not home_address or not api_key:
        return cards

    geocoder = Geocoder(session=geocoding_session)
    home_result = geocoder.lookup(swedenize(home_address))
    if home_result is None:
        return cards

    home_lat = home_result.get("lat")
    home_lon = home_result.get("lon")
    if home_lat is None or home_lon is None:
        return cards

    cache: dict[tuple[float, float, str], TravelEstimate | None] = {}
    enriched: list[EventCard] = []

    for card in cards:
        if card.starts_at is None:
            enriched.append(card)
            continue
        lat = card.location.latitude
        lon = card.location.longitude
        if lat is None or lon is None:
            enriched.append(card)
            continue

        cache_key = (round(lat, 4), round(lon, 4), card.starts_at.isoformat())
        estimate = cache.get(cache_key)
        if estimate is None and cache_key not in cache:
            estimate = fetch_transit_estimate(
                transit_session,
                api_key=api_key,
                home_lat=home_lat,
                home_lon=home_lon,
                event_lat=lat,
                event_lon=lon,
                starts_at=card.starts_at,
                home_address=home_address,
            )
            cache[cache_key] = estimate

        if estimate is None:
            enriched.append(card)
            continue
        enriched.append(replace(card, transit=estimate))

    return enriched


def fetch_transit_estimate(
    session: requests.Session,
    *,
    api_key: str,
    home_lat: float,
    home_lon: float,
    event_lat: float,
    event_lon: float,
    starts_at: datetime,
    home_address: str,
) -> TravelEstimate | None:
    try:
        response = session.get(
            RESROBOT_TRIP_URL,
            params={
                "format": "json",
                "accessId": api_key,
                "originCoordLat": f"{home_lat:.6f}",
                "originCoordLong": f"{home_lon:.6f}",
                "destCoordLat": f"{event_lat:.6f}",
                "destCoordLong": f"{event_lon:.6f}",
                "date": starts_at.strftime("%Y-%m-%d"),
                "time": starts_at.strftime("%H:%M"),
                "numF": 1,
                "searchForArrival": 1,
            },
            timeout=20,
        )
        response.raise_for_status()
    except requests.RequestException:
        return None

    payload = response.json()
    trips = payload.get("Trip") or []
    if not trips:
        return None
    trip = trips[0]
    duration_minutes = parse_iso8601_duration_minutes(trip.get("duration"))
    if duration_minutes is None:
        return None

    transfers = count_transfers(trip)
    return TravelEstimate(
        mode="transit",
        duration_minutes=duration_minutes,
        source="ResRobot",
        directions_url=build_google_transit_url(
            home_address=home_address,
            event_lat=event_lat,
            event_lon=event_lon,
        ),
        transfers=transfers,
    )


def parse_iso8601_duration_minutes(value: str | None) -> int | None:
    if not value:
        return None
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", value)
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    return hours * 60 + minutes


def count_transfers(trip: dict[str, Any]) -> int | None:
    leg_list = trip.get("LegList", {})
    legs = leg_list.get("Leg", [])
    if not isinstance(legs, list):
        return None
    public_legs = [leg for leg in legs if leg.get("type") == "JNY"]
    if not public_legs:
        return 0
    return max(0, len(public_legs) - 1)


def build_google_transit_url(*, home_address: str, event_lat: float, event_lon: float) -> str:
    origin = quote_plus(home_address)
    destination = f"{event_lat:.6f},{event_lon:.6f}"
    return (
        "https://www.google.com/maps/dir/?api=1"
        f"&origin={origin}"
        f"&destination={destination}"
        "&travelmode=transit"
    )
