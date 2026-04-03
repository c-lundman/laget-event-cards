from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from laget_event_cards.enrich.geocoding import geocode_candidates


class GeocodingTests(unittest.TestCase):
    def test_geocode_candidates_strip_trailing_venue_number(self) -> None:
        candidates = geocode_candidates("Aspuddens IP 2, Sverige")

        self.assertIn("Aspuddens IP 2, Sverige", candidates)
        self.assertIn("Aspuddens IP, Sverige", candidates)
        self.assertIn("Aspuddens idrottsplats 2, Sverige", candidates)


if __name__ == "__main__":
    unittest.main()
