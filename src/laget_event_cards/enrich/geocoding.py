from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path
from typing import Any
import requests

from laget_event_cards.models import EnrichmentSummary, EventCard, EventLocation


NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
DEFAULT_GEOCODE_CACHE_PATH = Path(".local/state/geocode-cache.json")


class Geocoder:
    def __init__(self, session: requests.Session, cache_path: Path = DEFAULT_GEOCODE_CACHE_PATH):
        self.session = session
        self.cache_path = cache_path
        self.cache = self.load_cache()
        self.last_request_at = 0.0

    def enrich_cards(
        self,
        cards: list[EventCard],
        *,
        summary: EnrichmentSummary | None = None,
    ) -> list[EventCard]:
        enriched: list[EventCard] = []

        for card in cards:
            if card.location.latitude is not None and card.location.longitude is not None:
                enriched.append(card)
                continue

            query = build_geocode_query(card)
            if not query:
                if summary is not None:
                    summary.missing_coordinates += 1
                enriched.append(card)
                continue

            try:
                result = self.lookup(query)
            except requests.RequestException:
                if summary is not None:
                    summary.geocode_failures += 1
                enriched.append(card)
                continue
            if result is None:
                if summary is not None:
                    summary.geocode_failures += 1
                enriched.append(card)
                continue

            latitude = result.get("lat")
            longitude = result.get("lon")
            if latitude is None or longitude is None:
                if summary is not None:
                    summary.geocode_failures += 1
                enriched.append(card)
                continue

            updated_location = replace(
                card.location,
                latitude=latitude,
                longitude=longitude,
                address=card.location.address or result.get("display_name"),
            )
            enriched.append(
                replace(
                    card,
                    location=updated_location,
                    map_url=card.map_url or build_google_maps_url(latitude=latitude, longitude=longitude),
                )
            )
        return enriched

    def lookup(self, query: str) -> dict[str, Any] | None:
        candidates = geocode_candidates(query)
        for candidate in candidates:
            normalized = normalize_query(candidate)
            if normalized in self.cache:
                cached = self.cache[normalized]
                if cached is not None:
                    return cached
                continue

            self.rate_limit()
            response = self.session.get(
                NOMINATIM_SEARCH_URL,
                params={
                    "q": candidate,
                    "format": "jsonv2",
                    "limit": 1,
                    "countrycodes": "se",
                    "addressdetails": 1,
                },
                timeout=20,
            )
            response.raise_for_status()
            payload = response.json()
            first = payload[0] if payload else None
            result = None
            if first:
                try:
                    result = {
                        "lat": float(first["lat"]),
                        "lon": float(first["lon"]),
                        "display_name": first.get("display_name"),
                    }
                except (KeyError, TypeError, ValueError):
                    result = None

            self.cache[normalized] = result
            self.save_cache()
            if result is not None:
                return result

        return None

    def rate_limit(self) -> None:
        elapsed = time.monotonic() - self.last_request_at
        if elapsed < 1.0:
            time.sleep(1.0 - elapsed)
        self.last_request_at = time.monotonic()

    def load_cache(self) -> dict[str, dict[str, Any] | None]:
        if not self.cache_path.exists():
            return {}
        return json.loads(self.cache_path.read_text(encoding="utf-8"))

    def save_cache(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self.cache, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )


def build_geocode_query(card: EventCard) -> str | None:
    if card.location.address:
        return swedenize(card.location.address)
    if card.location.name:
        return swedenize(card.location.name)
    return None


def swedenize(value: str) -> str:
    lowered = value.casefold()
    if "sverige" in lowered or "sweden" in lowered:
        return value
    return f"{value}, Sverige"


def normalize_query(value: str) -> str:
    return " ".join(value.casefold().split())


def build_google_maps_url(*, latitude: float, longitude: float) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={latitude:.6f}%2c{longitude:.6f}"


def geocode_candidates(query: str) -> list[str]:
    pending = [query]
    deduped: list[str] = []
    seen: set[str] = set()

    while pending:
        candidate = pending.pop(0)
        normalized = normalize_query(candidate)
        if normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(candidate)

        lowered = candidate.casefold()
        if " parkering" in lowered:
            pending.append(candidate.replace(" parkering", "").replace(" Parkering", ""))
        if " bp" in lowered:
            pending.append(candidate.replace(" BP", " bollplan").replace(" bp", " bollplan"))
        if "stockholm" not in lowered:
            pending.append(candidate.replace(", Sverige", ", Stockholm, Sverige"))

    return deduped
