from __future__ import annotations

from dataclasses import replace
from math import ceil
from pathlib import Path
from typing import Any
import requests
from urllib.parse import quote_plus

from laget_event_cards.enrich.cache import JsonCache
from laget_event_cards.enrich.geocoding import Geocoder, swedenize
from laget_event_cards.models import EventCard, TravelEstimate


OSRM_ROUTE_URL_TEMPLATE = "https://router.project-osrm.org/route/v1/driving/{coordinates}"
DEFAULT_TRAVEL_CACHE_PATH = Path(".local/state/driving-cache.json")


def enrich_cards_with_driving_time(
    routing_session: requests.Session,
    geocoding_session: requests.Session,
    cards: list[EventCard],
    *,
    home_address: str | None,
    cache_path: Path = DEFAULT_TRAVEL_CACHE_PATH,
) -> list[EventCard]:
    if not home_address:
        return cards

    geocoder = Geocoder(session=geocoding_session)
    home_result = geocoder.lookup(swedenize(home_address))
    if home_result is None:
        return cards

    home_lat = home_result.get("lat")
    home_lon = home_result.get("lon")
    if home_lat is None or home_lon is None:
        return cards

    cache = JsonCache(cache_path)
    enriched: list[EventCard] = []

    for card in cards:
        lat = card.location.latitude
        lon = card.location.longitude
        if lat is None or lon is None:
            enriched.append(card)
            continue

        cache_key = driving_cache_key(
            home_lat=home_lat,
            home_lon=home_lon,
            event_lat=lat,
            event_lon=lon,
        )
        cached_payload = cache.get(cache_key)
        estimate = estimate_from_cache_payload(cached_payload)
        if estimate is None and cached_payload is None:
            estimate = fetch_driving_estimate(
                routing_session,
                home_lat=home_lat,
                home_lon=home_lon,
                event_lat=lat,
                event_lon=lon,
            )
            cache.set(cache_key, estimate_to_cache_payload(estimate))

        if estimate is None:
            enriched.append(card)
            continue
        enriched.append(
            replace(
                card,
                travel=replace(
                    estimate,
                    directions_url=build_google_directions_url(
                        home_address=home_address,
                        event_lat=lat,
                        event_lon=lon,
                    ),
                ),
            )
        )

    return enriched


def fetch_driving_estimate(
    session: requests.Session,
    *,
    home_lat: float,
    home_lon: float,
    event_lat: float,
    event_lon: float,
) -> TravelEstimate | None:
    coordinates = f"{home_lon:.6f},{home_lat:.6f};{event_lon:.6f},{event_lat:.6f}"
    try:
        response = session.get(
            OSRM_ROUTE_URL_TEMPLATE.format(coordinates=coordinates),
            params={
                "overview": "false",
            },
            timeout=20,
        )
        response.raise_for_status()
    except requests.RequestException:
        return None

    payload = response.json()
    routes = payload.get("routes") or []
    if not routes:
        return None
    route = routes[0]
    duration_seconds = to_float(route.get("duration"))
    distance_meters = to_float(route.get("distance"))
    if duration_seconds is None or distance_meters is None:
        return None

    return TravelEstimate(
        mode="driving",
        duration_minutes=max(1, ceil(duration_seconds / 60)),
        distance_km=round(distance_meters / 1000, 1),
        transfers=None,
        source="OSRM",
    )


def to_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_google_directions_url(*, home_address: str, event_lat: float, event_lon: float) -> str:
    origin = quote_plus(home_address)
    destination = f"{event_lat:.6f},{event_lon:.6f}"
    return (
        "https://www.google.com/maps/dir/?api=1"
        f"&origin={origin}"
        f"&destination={destination}"
        "&travelmode=driving"
    )


def driving_cache_key(*, home_lat: float, home_lon: float, event_lat: float, event_lon: float) -> str:
    return (
        f"{round(home_lat, 4):.4f},{round(home_lon, 4):.4f}"
        f"->{round(event_lat, 4):.4f},{round(event_lon, 4):.4f}"
    )


def estimate_to_cache_payload(estimate: TravelEstimate | None) -> dict[str, Any] | None:
    if estimate is None:
        return None
    return {
        "mode": estimate.mode,
        "duration_minutes": estimate.duration_minutes,
        "distance_km": estimate.distance_km,
        "transfers": estimate.transfers,
        "source": estimate.source,
    }


def estimate_from_cache_payload(payload: dict[str, Any] | None) -> TravelEstimate | None:
    if not payload:
        return None
    return TravelEstimate(
        mode=payload.get("mode"),
        duration_minutes=payload.get("duration_minutes"),
        distance_km=payload.get("distance_km"),
        transfers=payload.get("transfers"),
        source=payload.get("source"),
    )
