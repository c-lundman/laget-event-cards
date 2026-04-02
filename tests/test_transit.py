from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from laget_event_cards.enrich.transit import count_transfers, parse_iso8601_duration_minutes


class TransitTests(unittest.TestCase):
    def test_parse_iso8601_duration_minutes(self) -> None:
        self.assertEqual(parse_iso8601_duration_minutes("PT47M"), 47)
        self.assertEqual(parse_iso8601_duration_minutes("PT1H12M"), 72)
        self.assertIsNone(parse_iso8601_duration_minutes("P1D"))

    def test_count_transfers_counts_public_journey_legs(self) -> None:
        trip = {
            "LegList": {
                "Leg": [
                    {"type": "WALK"},
                    {"type": "JNY"},
                    {"type": "TRSF"},
                    {"type": "JNY"},
                ]
            }
        }
        self.assertEqual(count_transfers(trip), 1)


if __name__ == "__main__":
    unittest.main()
