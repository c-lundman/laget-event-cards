from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from laget_event_cards.scraping.parsing import parse_calendar_month_events, parse_event_details


FIXTURES_DIR = Path(__file__).parent / "fixtures"


class ParseEventDetailsTests(unittest.TestCase):
    def test_rsvp_event_html_is_parsed_into_expected_fields(self) -> None:
        html = (FIXTURES_DIR / "rsvp_event.html").read_text(encoding="utf-8")

        card = parse_event_details(
            html,
            source_id="29928693:2797650:Malarhojden-HagerstenFF-P2015Syd",
        )

        self.assertEqual(card.event_id, "29928693")
        self.assertEqual(card.title, "MHFF Pojkar 2015 - Nord, Väst, Öst och Syd!")
        self.assertIsNone(card.team_name)
        self.assertEqual(card.child_name, "Alfred Jackson Lundman")
        self.assertEqual(card.location.name, "Hägerstensåsens BP")
        self.assertEqual(card.location.address, "Personnevägen 75, 129 35, Hägersten")
        self.assertAlmostEqual(card.location.latitude or 0.0, 59.296519)
        self.assertAlmostEqual(card.location.longitude or 0.0, 17.9759432)
        self.assertEqual(card.starts_at.isoformat(), "2026-04-10T16:30:00")
        self.assertEqual(card.ends_at.isoformat(), "2026-04-10T18:00:00")
        self.assertEqual(card.gathering_at.isoformat(), "2026-04-10T16:00:00")
        self.assertEqual(card.deadline.isoformat(), "2026-04-08T20:30:00")
        self.assertEqual(len(card.participants.accepted), 13)
        self.assertEqual(card.participants.declined, [])
        self.assertEqual(card.participants.unanswered, [])

    def test_calendar_month_events_parse_unique_event_links(self) -> None:
        html = """
        <html>
          <body>
            <a href="/Malarhojden-HagerstenFF-P2015Syd/Event/Month/2026/4/7?eventId=29903941">Träning</a>
            <a href="/Malarhojden-HagerstenFF-P2015Syd/Event/Month/2026/4/7?eventId=29903941">Träning</a>
            <a href="/Malarhojden-HagerstenFF-P2015Syd/Event/Month/2026/4/11?eventId=29884218">Västerhaninge IF Blå (B)</a>
            <a href="/Malarhojden-HagerstenFF-P2015Syd/Event/Month">Kalenderöversikt</a>
          </body>
        </html>
        """

        cards = parse_calendar_month_events(
            html,
            site_name="Mälarhöjden-Hägersten FF P2015 Syd",
            site_url="https://www.laget.se/Malarhojden-HagerstenFF-P2015Syd",
        )

        self.assertEqual(len(cards), 2)
        self.assertEqual(cards[0].event_id, "29903941")
        self.assertEqual(cards[0].title, "Träning")
        self.assertEqual(cards[0].starts_at.isoformat(), "2026-04-07T00:00:00")
        self.assertEqual(cards[1].event_id, "29884218")
        self.assertEqual(cards[1].source_url, "https://www.laget.se/Malarhojden-HagerstenFF-P2015Syd/Event/Month/2026/4/11?eventId=29884218")


if __name__ == "__main__":
    unittest.main()
