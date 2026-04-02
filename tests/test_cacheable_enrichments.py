from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from laget_event_cards.enrich.travel import (
    DEFAULT_TRAVEL_TTL,
    cache_entry as driving_cache_entry,
    driving_cache_key,
    estimate_from_cache_payload as driving_from_cache,
    estimate_to_cache_payload as driving_to_cache,
)
from laget_event_cards.enrich.transit import (
    DEFAULT_TRANSIT_TTL,
    cache_entry as transit_cache_entry,
    estimate_from_cache_payload as transit_from_cache,
    estimate_to_cache_payload as transit_to_cache,
    transit_cache_key,
)
from laget_event_cards.enrich.weather import (
    DEFAULT_WEATHER_TTL,
    find_best_forecast,
    extract_fresh_weather_payload,
    weather_cache_entry,
    weather_cache_key,
)
from laget_event_cards.models import TravelEstimate


class CacheableEnrichmentTests(unittest.TestCase):
    def test_weather_cache_key_rounds_coordinates(self) -> None:
        self.assertEqual(weather_cache_key(lat=59.296519, lon=17.9759432), "59.2965,17.9759")

    def test_weather_cache_entry_expires_after_ttl(self) -> None:
        fetched_at = datetime(2026, 4, 2, 12, 0, tzinfo=UTC)
        payload = {"timeSeries": [{"time": "2026-04-02T13:00:00Z"}]}
        entry = weather_cache_entry(payload, fetched_at=fetched_at)

        self.assertEqual(
            extract_fresh_weather_payload(
                entry,
                now=fetched_at + timedelta(hours=2),
                ttl=DEFAULT_WEATHER_TTL,
            ),
            payload,
        )
        self.assertIsNone(
            extract_fresh_weather_payload(
                entry,
                now=fetched_at + timedelta(hours=4),
                ttl=DEFAULT_WEATHER_TTL,
            )
        )

    def test_weather_forecast_uses_stockholm_local_time_for_naive_event_start(self) -> None:
        payload = {
            "timeSeries": [
                {
                    "validTime": "2026-04-08T15:00:00Z",
                    "parameters": [
                        {"name": "t", "values": [7]},
                        {"name": "Wsymb2", "values": [3]},
                    ],
                },
                {
                    "validTime": "2026-04-08T16:00:00Z",
                    "parameters": [
                        {"name": "t", "values": [8]},
                        {"name": "Wsymb2", "values": [5]},
                    ],
                },
            ]
        }

        forecast = find_best_forecast(payload, starts_at=datetime(2026, 4, 8, 18, 0))

        self.assertIsNotNone(forecast)
        self.assertEqual(forecast.valid_at.isoformat(), "2026-04-08T16:00:00+00:00")
        self.assertEqual(forecast.temperature_c, 8.0)

    def test_weather_forecast_returns_none_when_event_is_outside_smhi_horizon(self) -> None:
        payload = {
            "timeSeries": [
                {
                    "validTime": "2026-04-08T16:00:00Z",
                    "parameters": [
                        {"name": "t", "values": [8]},
                        {"name": "Wsymb2", "values": [5]},
                    ],
                },
            ]
        }

        forecast = find_best_forecast(payload, starts_at=datetime(2026, 4, 12, 15, 0))

        self.assertIsNone(forecast)

    def test_driving_cache_round_trip(self) -> None:
        estimate = TravelEstimate(mode="driving", duration_minutes=33, distance_km=30.1, source="OSRM")
        payload = driving_to_cache(estimate)
        entry = driving_cache_entry(payload, fetched_at=datetime(2026, 4, 2, 12, 0, tzinfo=UTC))
        restored = driving_from_cache(entry, now=datetime(2026, 4, 2, 13, 0, tzinfo=UTC), ttl=DEFAULT_TRAVEL_TTL)
        self.assertEqual(restored.duration_minutes, 33)
        self.assertEqual(restored.distance_km, 30.1)
        self.assertIsNone(
            driving_from_cache(
                entry,
                now=datetime(2026, 4, 3, 13, 0, tzinfo=UTC),
                ttl=DEFAULT_TRAVEL_TTL,
            )
        )
        self.assertEqual(
            driving_cache_key(home_lat=59.3, home_lon=18.0, event_lat=59.1, event_lon=18.1),
            "59.3000,18.0000->59.1000,18.1000",
        )

    def test_transit_cache_round_trip(self) -> None:
        estimate = TravelEstimate(
            mode="transit",
            duration_minutes=47,
            transfers=1,
            source="ResRobot",
            directions_url="https://example.test",
        )
        payload = transit_to_cache(estimate)
        entry = transit_cache_entry(payload, fetched_at=datetime(2026, 4, 2, 12, 0, tzinfo=UTC))
        restored = transit_from_cache(entry, now=datetime(2026, 4, 2, 13, 0, tzinfo=UTC), ttl=DEFAULT_TRANSIT_TTL)
        self.assertEqual(restored.duration_minutes, 47)
        self.assertEqual(restored.transfers, 1)
        self.assertEqual(restored.directions_url, "https://example.test")
        self.assertIsNone(
            transit_from_cache(
                entry,
                now=datetime(2026, 4, 3, 1, 0, tzinfo=UTC),
                ttl=DEFAULT_TRANSIT_TTL,
            )
        )
        self.assertEqual(
            transit_cache_key(
                home_lat=59.3,
                home_lon=18.0,
                event_lat=59.1,
                event_lon=18.1,
                starts_at=datetime(2026, 4, 11, 13, 30),
            ),
            "59.3000,18.0000->59.1000,18.1000@2026-04-11T13:30:00",
        )


if __name__ == "__main__":
    unittest.main()
