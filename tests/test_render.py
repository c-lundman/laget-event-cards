from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from laget_event_cards.models import EventCard, EventLocation, EventParticipantStatus, TravelEstimate, WeatherForecast
from laget_event_cards.render.text_cards import format_address, render_event_card


class RenderTests(unittest.TestCase):
    def test_format_address_shortens_geocoded_addresses(self) -> None:
        self.assertEqual(
            format_address(
                "Hanvedens idrottsplats, Löpspår, Västerhaninge, Haninge kommun, Stockholms län, 137 31, Sverige"
            ),
            "Hanvedens idrottsplats, 137 31, Västerhaninge",
        )
        self.assertEqual(
            format_address(
                "Hägerstensåsens bollplan, Personnevägen, Hägerstensåsen, Hägersten-Älvsjö stadsdelsområde, Stockholm, Stockholms kommun, Stockholms län, 129 48, Sverige"
            ),
            "Hägerstensåsens bollplan, 129 48, Stockholm",
        )

    def test_render_places_directions_under_driving_time(self) -> None:
        card = EventCard(
            source_id="demo",
            title="Träning",
            starts_at=datetime(2026, 4, 8, 18, 0),
            ends_at=datetime(2026, 4, 8, 19, 10),
            location=EventLocation(
                name="Hägerstensåsens BP",
                address="Hägerstensåsens bollplan, Personnevägen, Hägerstensåsen, Hägersten-Älvsjö stadsdelsområde, Stockholm, Stockholms kommun, Stockholms län, 129 48, Sverige",
            ),
            weather=WeatherForecast(
                temperature_c=4.2,
                wind_mps=5.1,
                symbol="klart",
            ),
            travel=TravelEstimate(
                mode="driving",
                duration_minutes=1,
                distance_km=0.4,
                directions_url="https://www.google.com/maps/dir/?api=1&origin=a&destination=b&travelmode=driving",
            ),
            description="Kort beskrivning.",
            participants=EventParticipantStatus(),
        )

        rendered = render_event_card(card)

        self.assertIn("Bil:", rendered)
        self.assertIn("Väg:", rendered)
        self.assertNotIn("Karta:", rendered)
        self.assertLess(rendered.index("Bil:"), rendered.index("Väg:"))
        self.assertIn("Hägerstensåsens bollplan, 129 48, Stockholm", rendered)


if __name__ == "__main__":
    unittest.main()
