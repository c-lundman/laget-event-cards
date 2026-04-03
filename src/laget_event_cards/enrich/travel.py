from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from math import ceil
from pathlib import Path
from typing import Any
import requests
from urllib.parse import quote_plus

from laget_event_cards.enrich.cache import JsonCache
from laget_event_cards.enrich.geocoding import Geocoder, swedenize
from laget_event_cards.models import EnrichmentSummary, EventCard, TravelEstimate


OSRM_ROUTE_URL_TEMPLATE = "https://router.project-osrm.org/route/v1/driving/{coordinates}"
DEFAULT_TRAVEL_CACHE_PATH = Path(".local/state/driving-cache.json")
DEFAULT_TRAVEL_TTL = timedelta(hours=24)


def enrich_cards_with_driving_time(
    routing_session: requests.Session,
    geocoding_session: requests.Session,
    cards: list[EventCard],
    *,
    home_address: str | None,
    cache_path: Path = DEFAULT_TRAVEL_CACHE_PATH,
    now: datetime | None = None,
    ttl: timedelta = DEFAULT_TRAVEL_TTL,
    summary: EnrichmentSummary | None = None,
    profiler=None,
) -> list[EventCard]:
    if not home_address:
        if summary is not None:
            summary.missing_home_address = True
        return cards

    geocoder = Geocoder(session=geocoding_session, profiler=profiler)
    with profile_phase(profiler, "driving"):
        home_result = geocoder.lookup(swedenize(home_address))
    if home_result is None:
        if summary is not None:
            summary.missing_home_address = True
        return cards

    home_lat = home_result.get("lat")
    home_lon = home_result.get("lon")
    if home_lat is None or home_lon is None:
        if summary is not None:
            summary.missing_home_address = True
        return cards

    cache = JsonCache(cache_path)
    enriched: list[EventCard] = []
    current_time = ensure_utc(now or datetime.now(UTC))

    with profile_phase(profiler, "driving"):
        for card in cards:
            lat = card.location.latitude
            lon = card.location.longitude
            if lat is None or lon is None:
                if summary is not None:
                    summary.missing_coordinates += 1
                if profiler is not None:
                    profiler.increment("driving.missing_coordinates")
                enriched.append(card)
                continue

            cache_key = driving_cache_key(
                home_lat=home_lat,
                home_lon=home_lon,
                event_lat=lat,
                event_lon=lon,
            )
            cached_payload = cache.get(cache_key)
            estimate = estimate_from_cache_payload(cached_payload, now=current_time, ttl=ttl)
            if estimate is not None:
                if profiler is not None:
                    profiler.increment("driving.cache_hits")
            if estimate is None and not is_cache_entry_fresh(cached_payload, now=current_time, ttl=ttl):
                if profiler is not None:
                    profiler.increment("driving.cache_misses")
                    profiler.increment("driving.requests")
                estimate = fetch_driving_estimate(
                    routing_session,
                    home_lat=home_lat,
                    home_lon=home_lon,
                    event_lat=lat,
                    event_lon=lon,
                )
                cache.set(cache_key, cache_entry(estimate_to_cache_payload(estimate), fetched_at=current_time))

            if estimate is None:
                if summary is not None:
                    summary.travel_failures += 1
                if profiler is not None:
                    profiler.increment("driving.failures")
                enriched.append(card)
                continue
            if profiler is not None:
                profiler.increment("driving.successes")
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


def estimate_from_cache_payload(
    payload: dict[str, Any] | None,
    *,
    now: datetime,
    ttl: timedelta,
) -> TravelEstimate | None:
    if not is_cache_entry_fresh(payload, now=now, ttl=ttl):
        return None
    payload = payload.get("payload")
    if not payload:
        return None
    return TravelEstimate(
        mode=payload.get("mode"),
        duration_minutes=payload.get("duration_minutes"),
        distance_km=payload.get("distance_km"),
        transfers=payload.get("transfers"),
        source=payload.get("source"),
    )


def cache_entry(payload: dict[str, Any] | None, *, fetched_at: datetime) -> dict[str, Any]:
    return {
        "fetched_at": ensure_utc(fetched_at).isoformat(),
        "payload": payload,
    }


def is_cache_entry_fresh(payload: dict[str, Any] | None, *, now: datetime, ttl: timedelta) -> bool:
    if not payload:
        return False
    fetched_at = parse_cache_datetime(payload.get("fetched_at"))
    if fetched_at is None:
        return False
    return ensure_utc(now) - fetched_at <= ttl


def parse_cache_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class profile_phase:
    def __init__(self, profiler, name: str):
        self.profiler = profiler
        self.name = name
        self._context = None

    def __enter__(self):
        if self.profiler is None:
            return None
        self._context = self.profiler.phase(self.name)
        return self._context.__enter__()

    def __exit__(self, exc_type, exc, tb):
        if self._context is None:
            return False
        return self._context.__exit__(exc_type, exc, tb)
