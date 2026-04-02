from __future__ import annotations

from dataclasses import asdict, dataclass, field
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
class EventCard:
    source_id: str
    event_id: str | None = None
    site_name: str | None = None
    title: str | None = None
    team_name: str | None = None
    child_name: str | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    gathering_at: str | None = None
    date_label: str | None = None
    time_label: str | None = None
    location: EventLocation = field(default_factory=EventLocation)
    description: str | None = None
    deadline: str | None = None
    map_url: str | None = None
    source_url: str | None = None
    has_rsvp: bool = False
    participants: EventParticipantStatus = field(default_factory=EventParticipantStatus)
    raw_fields: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
