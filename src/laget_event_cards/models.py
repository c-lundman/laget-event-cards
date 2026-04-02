from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class EventParticipantStatus:
    called: list[str] = field(default_factory=list)
    accepted: list[str] = field(default_factory=list)
    declined: list[str] = field(default_factory=list)
    unanswered: list[str] = field(default_factory=list)


@dataclass
class EventLocation:
    name: str | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None


@dataclass
class WeatherForecast:
    source: str | None = None
    valid_at: datetime | None = None
    temperature_c: float | None = None
    precipitation_mm: float | None = None
    wind_mps: float | None = None
    symbol: str | None = None


@dataclass
class TravelEstimate:
    mode: str | None = None
    duration_minutes: int | None = None
    distance_km: float | None = None
    transfers: int | None = None
    source: str | None = None
    directions_url: str | None = None


@dataclass
class EnrichmentSummary:
    missing_coordinates: int = 0
    geocode_failures: int = 0
    weather_failures: int = 0
    travel_failures: int = 0
    transit_failures: int = 0
    missing_home_address: bool = False
    missing_resrobot_api_key: bool = False


@dataclass
class EventCard:
    source_id: str
    event_id: str | None = None
    site_name: str | None = None
    title: str | None = None
    team_name: str | None = None
    child_name: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    gathering_at: datetime | None = None
    date_label: str | None = None
    time_label: str | None = None
    location: EventLocation = field(default_factory=EventLocation)
    description: str | None = None
    deadline: datetime | None = None
    weather: WeatherForecast | None = None
    travel: TravelEstimate | None = None
    transit: TravelEstimate | None = None
    map_url: str | None = None
    source_url: str | None = None
    has_rsvp: bool = False
    participants: EventParticipantStatus = field(default_factory=EventParticipantStatus)
    raw_fields: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "event_id": self.event_id,
            "site_name": self.site_name,
            "title": self.title,
            "team_name": self.team_name,
            "child_name": self.child_name,
            "starts_at": self.starts_at.isoformat() if self.starts_at else None,
            "ends_at": self.ends_at.isoformat() if self.ends_at else None,
            "gathering_at": self.gathering_at.isoformat() if self.gathering_at else None,
            "date_label": self.date_label,
            "time_label": self.time_label,
            "location": {
                "name": self.location.name,
                "address": self.location.address,
                "latitude": self.location.latitude,
                "longitude": self.location.longitude,
            },
            "description": self.description,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "weather": (
                {
                    "source": self.weather.source,
                    "valid_at": self.weather.valid_at.isoformat() if self.weather.valid_at else None,
                    "temperature_c": self.weather.temperature_c,
                    "precipitation_mm": self.weather.precipitation_mm,
                    "wind_mps": self.weather.wind_mps,
                    "symbol": self.weather.symbol,
                }
                if self.weather
                else None
            ),
            "travel": (
                {
                    "mode": self.travel.mode,
                    "duration_minutes": self.travel.duration_minutes,
                    "distance_km": self.travel.distance_km,
                    "transfers": self.travel.transfers,
                    "source": self.travel.source,
                    "directions_url": self.travel.directions_url,
                }
                if self.travel
                else None
            ),
            "transit": (
                {
                    "mode": self.transit.mode,
                    "duration_minutes": self.transit.duration_minutes,
                    "distance_km": self.transit.distance_km,
                    "transfers": self.transit.transfers,
                    "source": self.transit.source,
                    "directions_url": self.transit.directions_url,
                }
                if self.transit
                else None
            ),
            "map_url": self.map_url,
            "source_url": self.source_url,
            "has_rsvp": self.has_rsvp,
            "participants": {
                "called": self.participants.called,
                "accepted": self.participants.accepted,
                "declined": self.participants.declined,
                "unanswered": self.participants.unanswered,
            },
            "raw_fields": self.raw_fields,
        }
