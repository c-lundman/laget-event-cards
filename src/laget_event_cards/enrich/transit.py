from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote_plus
import requests

from laget_event_cards.enrich.cache import JsonCache
from laget_event_cards.enrich.geocoding import Geocoder, swedenize
from laget_event_cards.models import EnrichmentSummary, EventCard, TravelEstimate


RESROBOT_TRIP_URL = "https://api.resrobot.se/v2.1/trip"
DEFAULT_TRANSIT_CACHE_PATH = Path(".local/state/transit-cache.json")
DEFAULT_TRANSIT_TTL = timedelta(hours=12)


def enrich_cards_with_transit_time(
    transit_session: requests.Session,
    geocoding_session: requests.Session,
    cards: list[EventCard],
    *,
    home_address: str | None,
    api_key: str | None,
    cache_path: Path = DEFAULT_TRANSIT_CACHE_PATH,
    now: datetime | None = None,
    ttl: timedelta = DEFAULT_TRANSIT_TTL,
    summary: EnrichmentSummary | None = None,
    profiler=None,
) -> list[EventCard]:
    if not home_address or not api_key:
        if summary is not None:
            if not home_address:
                summary.missing_home_address = True
            if not api_key:
                summary.missing_resrobot_api_key = True
        return cards

    geocoder = Geocoder(session=geocoding_session, profiler=profiler)
    with profile_phase(profiler, "transit"):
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

    with profile_phase(profiler, "transit"):
        for card in cards:
            if card.starts_at is None:
                if profiler is not None:
                    profiler.increment("transit.missing_start_time")
                enriched.append(card)
                continue
            lat = card.location.latitude
            lon = card.location.longitude
            if lat is None or lon is None:
                if summary is not None:
                    summary.missing_coordinates += 1
                if profiler is not None:
                    profiler.increment("transit.missing_coordinates")
                enriched.append(card)
                continue

            cache_key = transit_cache_key(
                home_lat=home_lat,
                home_lon=home_lon,
                event_lat=lat,
                event_lon=lon,
                starts_at=card.starts_at,
            )
            cached_payload = cache.get(cache_key)
            estimate = estimate_from_cache_payload(cached_payload, now=current_time, ttl=ttl)
            if estimate is not None:
                if profiler is not None:
                    profiler.increment("transit.cache_hits")
            if estimate is None and not is_cache_entry_fresh(cached_payload, now=current_time, ttl=ttl):
                if profiler is not None:
                    profiler.increment("transit.cache_misses")
                    profiler.increment("transit.requests")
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
                cache.set(cache_key, cache_entry(estimate_to_cache_payload(estimate), fetched_at=current_time))

            if estimate is None:
                if summary is not None:
                    summary.transit_failures += 1
                if profiler is not None:
                    profiler.increment("transit.failures")
                enriched.append(card)
                continue
            if profiler is not None:
                profiler.increment("transit.successes")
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


def transit_cache_key(
    *,
    home_lat: float,
    home_lon: float,
    event_lat: float,
    event_lon: float,
    starts_at: datetime,
) -> str:
    return (
        f"{round(home_lat, 4):.4f},{round(home_lon, 4):.4f}"
        f"->{round(event_lat, 4):.4f},{round(event_lon, 4):.4f}"
        f"@{starts_at.isoformat()}"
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
        "directions_url": estimate.directions_url,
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
        directions_url=payload.get("directions_url"),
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
