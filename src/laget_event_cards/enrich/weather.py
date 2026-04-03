from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
import requests

from laget_event_cards.enrich.cache import JsonCache
from laget_event_cards.models import EnrichmentSummary, EventCard, WeatherForecast


SMHI_FORECAST_URL_TEMPLATE = (
    "https://opendata-download-metfcst.smhi.se/api/category/snow1g/version/1/"
    "geotype/point/lon/{lon}/lat/{lat}/data.json"
)
DEFAULT_WEATHER_CACHE_PATH = Path(".local/state/weather-cache.json")
DEFAULT_WEATHER_TTL = timedelta(hours=3)
DEFAULT_FORECAST_MATCH_WINDOW = timedelta(hours=6)
LOCAL_TIMEZONE = ZoneInfo("Europe/Stockholm")

WEATHER_SYMBOLS = {
    1: "klart",
    2: "mest klart",
    3: "växlande molnighet",
    4: "halvklart",
    5: "molnigt",
    6: "mulet",
    7: "dimma",
    8: "lätta regnskurar",
    9: "måttliga regnskurar",
    10: "kraftiga regnskurar",
    11: "åska",
    12: "lätta byar av blötsnö",
    13: "måttliga byar av blötsnö",
    14: "kraftiga byar av blötsnö",
    15: "lätta snöbyar",
    16: "måttliga snöbyar",
    17: "kraftiga snöbyar",
    18: "lätt regn",
    19: "måttligt regn",
    20: "kraftigt regn",
    21: "åska",
    22: "lätt blötsnö",
    23: "måttlig blötsnö",
    24: "kraftig blötsnö",
    25: "lätt snöfall",
    26: "måttligt snöfall",
    27: "kraftigt snöfall",
}


def enrich_cards_with_weather(
    session,
    cards: list[EventCard],
    *,
    cache_path: Path = DEFAULT_WEATHER_CACHE_PATH,
    now: datetime | None = None,
    ttl: timedelta = DEFAULT_WEATHER_TTL,
    match_window: timedelta = DEFAULT_FORECAST_MATCH_WINDOW,
    summary: EnrichmentSummary | None = None,
    profiler=None,
) -> list[EventCard]:
    cache = JsonCache(cache_path)
    enriched: list[EventCard] = []
    current_time = ensure_utc(now or datetime.now(UTC))

    with profile_phase(profiler, "weather"):
        for card in cards:
            if card.starts_at is None:
                if profiler is not None:
                    profiler.increment("weather.missing_start_time")
                enriched.append(card)
                continue
            lat = card.location.latitude
            lon = card.location.longitude
            if lat is None or lon is None:
                if summary is not None:
                    summary.missing_coordinates += 1
                if profiler is not None:
                    profiler.increment("weather.missing_coordinates")
                enriched.append(card)
                continue

            cache_key = weather_cache_key(lat=lat, lon=lon)
            cache_entry = cache.get(cache_key)
            payload = extract_fresh_weather_payload(cache_entry, now=current_time, ttl=ttl)
            if payload is None:
                if profiler is not None:
                    profiler.increment("weather.cache_misses")
                    profiler.increment("weather.requests")
                try:
                    payload = fetch_smhi_forecast(session, lat=lat, lon=lon)
                except requests.RequestException:
                    if summary is not None:
                        summary.weather_failures += 1
                    if profiler is not None:
                        profiler.increment("weather.failures")
                    enriched.append(card)
                    continue
                cache.set(cache_key, weather_cache_entry(payload, fetched_at=current_time))
            else:
                if profiler is not None:
                    profiler.increment("weather.cache_hits")

            forecast = find_best_forecast(payload, starts_at=card.starts_at, match_window=match_window)
            if forecast is None:
                if summary is not None:
                    summary.weather_failures += 1
                if profiler is not None:
                    profiler.increment("weather.no_forecast")
                enriched.append(card)
                continue
            if profiler is not None:
                profiler.increment("weather.successes")
            enriched.append(replace(card, weather=forecast))

    return enriched


def fetch_smhi_forecast(session, *, lat: float, lon: float) -> dict[str, Any]:
    response = session.get(
        SMHI_FORECAST_URL_TEMPLATE.format(
            lon=format_coordinate(lon),
            lat=format_coordinate(lat),
        ),
        timeout=20,
    )
    response.raise_for_status()
    return response.json()


def find_best_forecast(
    payload: dict[str, Any],
    *,
    starts_at: datetime,
    match_window: timedelta = DEFAULT_FORECAST_MATCH_WINDOW,
) -> WeatherForecast | None:
    time_series = payload.get("timeSeries") or []
    if not time_series:
        return None

    starts_at_utc = ensure_utc(starts_at)
    best_entry = None
    best_distance = None

    for entry in time_series:
        valid_at = parse_valid_time(entry.get("time") or entry.get("validTime"))
        if valid_at is None:
            continue
        distance = abs((valid_at - starts_at_utc).total_seconds())
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_entry = entry

    if best_entry is None or best_distance is None:
        return None

    if best_distance > match_window.total_seconds():
        return None

    data = best_entry.get("data")
    if isinstance(data, dict):
        symbol_code = to_float(data.get("symbol_code"))
        symbol = WEATHER_SYMBOLS.get(int(symbol_code)) if symbol_code is not None else None
        return WeatherForecast(
            source="SMHI SNOW1gv1",
            valid_at=parse_valid_time(best_entry.get("time")),
            temperature_c=to_float(data.get("air_temperature")),
            precipitation_mm=to_float(data.get("precipitation_amount_mean")),
            wind_mps=to_float(data.get("wind_speed")),
            symbol=symbol,
        )

    params = {
        parameter.get("name"): parameter.get("values", [])
        for parameter in best_entry.get("parameters", [])
        if parameter.get("name")
    }
    symbol_code = first_value(params.get("Wsymb2"))
    symbol = WEATHER_SYMBOLS.get(int(symbol_code)) if symbol_code is not None else None

    return WeatherForecast(
        source="SMHI SNOW1gv1",
        valid_at=parse_valid_time(best_entry.get("time") or best_entry.get("validTime")),
        temperature_c=first_value(params.get("t")),
        precipitation_mm=first_value(params.get("pmean")),
        wind_mps=first_value(params.get("ws")),
        symbol=symbol,
    )


def parse_valid_time(value: str | None) -> datetime | None:
    if not value:
        return None
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=LOCAL_TIMEZONE).astimezone(UTC)
    return value.astimezone(UTC)


def first_value(values: list[Any] | None) -> float | None:
    if not values:
        return None
    raw = values[0]
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def to_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def format_coordinate(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".")


def weather_cache_key(*, lat: float, lon: float) -> str:
    return f"{round(lat, 4):.4f},{round(lon, 4):.4f}"


def weather_cache_entry(payload: dict[str, Any], *, fetched_at: datetime) -> dict[str, Any]:
    return {
        "fetched_at": ensure_utc(fetched_at).isoformat(),
        "payload": payload,
    }


def extract_fresh_weather_payload(
    cache_entry: dict[str, Any] | None,
    *,
    now: datetime,
    ttl: timedelta,
) -> dict[str, Any] | None:
    if not cache_entry:
        return None
    if "payload" not in cache_entry:
        return None
    fetched_at = parse_valid_time(cache_entry.get("fetched_at"))
    if fetched_at is None:
        return None
    if ensure_utc(now) - fetched_at > ttl:
        return None
    payload = cache_entry.get("payload")
    return payload if isinstance(payload, dict) else None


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
