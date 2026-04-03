from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from laget_event_cards.cli import event_card_from_dict, filter_cards, filter_cards_by_title, normalize_argv, render_enrichment_summary
from laget_event_cards.models import EnrichmentSummary


FIXTURES_DIR = Path(__file__).parent / "fixtures"


class CliFixtureTests(unittest.TestCase):
    def test_combined_fixture_round_trips_into_event_cards(self) -> None:
        payload = json.loads((FIXTURES_DIR / "combined_event_cards.json").read_text(encoding="utf-8"))

        cards = [event_card_from_dict(item) for item in payload]

        self.assertEqual(len(cards), 5)
        self.assertEqual(cards[0].title, "Träning")
        self.assertEqual(cards[0].starts_at.isoformat(), "2026-04-07T17:00:00")
        self.assertEqual(cards[2].child_name, "Alfred Jackson Lundman")
        self.assertTrue(cards[2].has_rsvp)
        self.assertAlmostEqual(cards[2].location.latitude or 0.0, 59.296519)

    def test_show_default_filters_to_rsvp_cards(self) -> None:
        payload = json.loads((FIXTURES_DIR / "combined_event_cards.json").read_text(encoding="utf-8"))
        cards = [event_card_from_dict(item) for item in payload]

        filtered = filter_cards(cards, include_calendar=False)

        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].event_id, "29928693")

    def test_calendar_filter_keeps_all_cards(self) -> None:
        payload = json.loads((FIXTURES_DIR / "combined_event_cards.json").read_text(encoding="utf-8"))
        cards = [event_card_from_dict(item) for item in payload]

        filtered = filter_cards(cards, include_calendar=True)

        self.assertEqual(len(filtered), 5)

    def test_render_enrichment_summary(self) -> None:
        summary = EnrichmentSummary(
            missing_home_address=True,
            missing_resrobot_api_key=True,
            geocode_failures=2,
            weather_failures=1,
        )

        rendered = render_enrichment_summary(summary)

        self.assertIn("Travel enrichment skipped: missing home address.", rendered)
        self.assertIn("Transit enrichment skipped: missing ResRobot API key.", rendered)
        self.assertIn("Geocoding unavailable for 2 events.", rendered)
        self.assertIn("Weather unavailable for 1 events.", rendered)

    def test_title_contains_filter_is_case_insensitive(self) -> None:
        payload = json.loads((FIXTURES_DIR / "combined_event_cards.json").read_text(encoding="utf-8"))
        cards = [event_card_from_dict(item) for item in payload]

        filtered = filter_cards_by_title(cards, title_contains="TRÄNING", title_excludes=None)

        self.assertEqual(len(filtered), 3)
        self.assertTrue(all("träning" in (card.title or "").casefold() for card in filtered))

    def test_title_excludes_filter_is_case_insensitive(self) -> None:
        payload = json.loads((FIXTURES_DIR / "combined_event_cards.json").read_text(encoding="utf-8"))
        cards = [event_card_from_dict(item) for item in payload]

        filtered = filter_cards_by_title(cards, title_contains=None, title_excludes="träning")

        self.assertEqual(len(filtered), 2)
        self.assertTrue(all("träning" not in (card.title or "").casefold() for card in filtered))

    def test_normalize_argv_defaults_to_show(self) -> None:
        self.assertEqual(normalize_argv([]), ["show"])
        self.assertEqual(normalize_argv(["--calendar"]), ["show", "--calendar"])

    def test_normalize_argv_keeps_explicit_command(self) -> None:
        self.assertEqual(normalize_argv(["show", "--calendar"]), ["show", "--calendar"])
        self.assertEqual(normalize_argv(["inspect-home"]), ["inspect-home"])


if __name__ == "__main__":
    unittest.main()
