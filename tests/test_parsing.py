from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from laget_event_cards.scraping.parsing import parse_calendar_month_events, parse_event_details
from laget_event_cards.scraping.probe import event_within_days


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
            <div id="js-module-datepicker" data-date="2026-04-02"></div>
            <ul class="fullCalendar">
              <li class="fullCalendar__day" data-day="7">
                <ul class="fullCalendar__list">
                  <li class="fullCalendar__item" id="js-event-7-29903941">
                    <div class="fullCalendar__itemInner js-singleEvent-toggle" data-src="/Malarhojden-HagerstenFF-P2015Syd/Event/Single?eventId=29903941">
                      <span class="fullCalendar__time">17:00</span>
                      <p class="fullCalendar__text"><i class="fullCalendar__icon--green icon-calendar-empty"></i>Träning</p>
                    </div>
                    <span class="fullCalendar__time float--left"><i class="icon-long-arrow-down"></i><br>18:10</span>
                  </li>
                  <li class="fullCalendar__item" id="js-event-7-29903941">
                    <div class="fullCalendar__itemInner js-singleEvent-toggle" data-src="/Malarhojden-HagerstenFF-P2015Syd/Event/Single?eventId=29903941">
                      <span class="fullCalendar__time">17:00</span>
                      <p class="fullCalendar__text">Träning</p>
                    </div>
                  </li>
                </ul>
              </li>
              <li class="fullCalendar__day" data-day="11">
                <ul class="fullCalendar__list">
                  <li class="fullCalendar__item" id="js-event-11-29884218">
                    <div class="fullCalendar__itemInner js-singleEvent-toggle" data-src="/Malarhojden-HagerstenFF-P2015Syd/Event/Single?eventId=29884218">
                      <span class="fullCalendar__time">13:30</span>
                      <p class="fullCalendar__text">Västerhaninge IF Blå (B)</p>
                    </div>
                    <span class="fullCalendar__time float--left"><i class="icon-long-arrow-down"></i><br>15:00</span>
                  </li>
                </ul>
              </li>
            </ul>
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
        self.assertEqual(cards[0].starts_at.isoformat(), "2026-04-07T17:00:00")
        self.assertEqual(cards[0].ends_at.isoformat(), "2026-04-07T18:10:00")
        self.assertEqual(cards[1].event_id, "29884218")
        self.assertEqual(cards[1].source_url, "https://www.laget.se/Malarhojden-HagerstenFF-P2015Syd/Event/Month/2026/4/11?eventId=29884218")

    def test_event_within_days_uses_horizon_cutoff(self) -> None:
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        within = {"starts_at": (today.replace(hour=17) + timedelta(days=10)).isoformat(), "title": "Träning"}
        outside = {"starts_at": (today.replace(hour=17) + timedelta(days=40)).isoformat(), "title": "Träning"}

        self.assertTrue(event_within_days(within, days=30))
        self.assertFalse(event_within_days(outside, days=30))


if __name__ == "__main__":
    unittest.main()
