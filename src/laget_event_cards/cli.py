from __future__ import annotations

import argparse
from datetime import datetime
import sys
import getpass
import json
import os
from pathlib import Path
import requests
from urllib.parse import parse_qs, urlparse
from laget_event_cards.config import DEFAULT_CONFIG_PATH, AppConfig, load_config, write_config
from laget_event_cards.models import EnrichmentSummary, EventCard, EventLocation, EventParticipantStatus, TravelEstimate, WeatherForecast
from laget_event_cards.profiling import RunProfiler


def build_parser() -> argparse.ArgumentParser:
    from laget_event_cards.scraping.session import DEFAULT_STATE_PATH

    parser = argparse.ArgumentParser(prog="laget-event-cards")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--state-path", type=Path, default=None)

    subparsers = parser.add_subparsers(dest="command", required=True)

    show_parser = subparsers.add_parser("show", help="Show upcoming event cards.")
    add_common_auth_args(show_parser)
    show_parser.add_argument("--output-dir", type=Path, default=None)
    show_parser.add_argument("--save-html", action="store_true")
    show_parser.add_argument("--from-json", type=Path, default=None)
    show_parser.add_argument(
        "--calendar",
        action="store_true",
        help="Include calendar events in addition to RSVP events.",
    )
    show_parser.add_argument("--days", type=int, default=30, help="Calendar horizon in days when --calendar is used.")
    show_parser.add_argument("--all-events", action="store_true", help="Disable the calendar day horizon and include all calendar events.")
    show_parser.add_argument("--no-weather", action="store_true", help="Skip weather enrichment.")
    show_parser.add_argument("--no-geocode", action="store_true", help="Skip geocoding for missing coordinates.")
    show_parser.add_argument("--no-travel", action="store_true", help="Skip driving-time enrichment.")
    show_parser.add_argument("--transit", action="store_true", help="Fetch public transport time from the configured home address.")
    show_parser.add_argument("--home-address", default=None, help="Override configured home address for travel calculations.")
    show_parser.add_argument("--resrobot-api-key", default=None, help="Override the Trafiklab ResRobot API key for public transport.")
    show_parser.add_argument("--profile", action="store_true", help="Print lightweight timing and cache profiling to stderr.")
    show_parser.add_argument("--show-description", action="store_true", help="Include event description text in cards.")
    show_parser.add_argument("--title-contains", default=None, help="Only show cards whose title contains this text.")
    show_parser.add_argument("--title-excludes", default=None, help="Hide cards whose title contains this text.")

    inspect_home_parser = subparsers.add_parser("inspect-home", help="Log in and inspect the logged-in home page.")
    add_common_auth_args(inspect_home_parser)
    inspect_home_parser.add_argument("--output-dir", type=Path, default=None)

    inspect_events_parser = subparsers.add_parser("inspect-events", help="Fetch candidate event detail pages.")
    add_common_auth_args(inspect_events_parser)
    inspect_events_parser.add_argument("--output-dir", type=Path, default=None)
    inspect_events_parser.add_argument("--save-html", action="store_true")

    inspect_pages_parser = subparsers.add_parser("inspect-pages", help="Fetch the 'Mina sidor' menu payload.")
    add_common_auth_args(inspect_pages_parser)
    inspect_pages_parser.add_argument("--output-dir", type=Path, default=None)

    inspect_site_parser = subparsers.add_parser("inspect-site", help="Fetch and inspect a specific team/site page.")
    add_common_auth_args(inspect_site_parser)
    inspect_site_parser.add_argument("--site", required=True, help="Site slug or full URL, for example Malarhojden-HagerstenFF-P2015Syd")
    inspect_site_parser.add_argument("--output-dir", type=Path, default=None)

    show_cards_parser = subparsers.add_parser("show-cards", help="Scrape events and render terminal event cards.")
    add_common_auth_args(show_cards_parser)
    show_cards_parser.add_argument("--output-dir", type=Path, default=None)
    show_cards_parser.add_argument("--save-html", action="store_true")
    show_cards_parser.add_argument(
        "--calendar",
        action="store_true",
        help="Include calendar events in addition to RSVP events.",
    )
    show_cards_parser.add_argument("--days", type=int, default=30, help="Calendar horizon in days when --calendar is used.")
    show_cards_parser.add_argument("--all-events", action="store_true", help="Disable the calendar day horizon and include all calendar events.")
    show_cards_parser.add_argument(
        "--from-json",
        type=Path,
        default=None,
        help="Render cards from an existing event_cards.json file instead of scraping live.",
    )
    show_cards_parser.add_argument("--no-weather", action="store_true", help="Skip weather enrichment.")
    show_cards_parser.add_argument("--no-geocode", action="store_true", help="Skip geocoding for missing coordinates.")
    show_cards_parser.add_argument("--no-travel", action="store_true", help="Skip driving-time enrichment.")
    show_cards_parser.add_argument("--transit", action="store_true", help="Fetch public transport time from the configured home address.")
    show_cards_parser.add_argument("--home-address", default=None, help="Override configured home address for travel calculations.")
    show_cards_parser.add_argument("--resrobot-api-key", default=None, help="Override the Trafiklab ResRobot API key for public transport.")
    show_cards_parser.add_argument("--profile", action="store_true", help="Print lightweight timing and cache profiling to stderr.")
    show_cards_parser.add_argument("--show-description", action="store_true", help="Include event description text in cards.")
    show_cards_parser.add_argument("--title-contains", default=None, help="Only show cards whose title contains this text.")
    show_cards_parser.add_argument("--title-excludes", default=None, help="Hide cards whose title contains this text.")

    init_config_parser = subparsers.add_parser("init-config", help="Create or update a local config file.")
    init_config_parser.add_argument("--output-dir", type=Path, default=Path(".local/debug"))
    init_config_parser.add_argument("--state-path", type=Path, default=DEFAULT_STATE_PATH)

    return parser


def add_common_auth_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--email")
    parser.add_argument("--password")


def main() -> int:
    from laget_event_cards.scraping.session import DEFAULT_STATE_PATH, LagetSession

    parser = build_parser()
    args = parser.parse_args(normalize_argv(sys.argv[1:]))
    config = load_config(args.config)
    email = resolve_value(getattr(args, "email", None), os.environ.get("LAGET_EMAIL"), config.email)
    password = resolve_value(getattr(args, "password", None), os.environ.get("LAGET_PASSWORD"), config.password)
    output_dir = resolve_path(getattr(args, "output_dir", None), config.output_dir, Path(".local/debug"))
    state_path = resolve_path(args.state_path, config.state_path, DEFAULT_STATE_PATH)
    home_address = resolve_value(
        getattr(args, "home_address", None),
        os.environ.get("LAGET_HOME_ADDRESS"),
        config.home_address,
    )
    resrobot_api_key = resolve_value(
        getattr(args, "resrobot_api_key", None),
        os.environ.get("LAGET_RESROBOT_API_KEY"),
        config.resrobot_api_key,
    )
    use_geocode = not getattr(args, "no_geocode", False)
    use_weather = not getattr(args, "no_weather", False)
    use_travel = not getattr(args, "no_travel", False)
    session = LagetSession(state_path=state_path)
    profiler = RunProfiler() if getattr(args, "profile", False) else None

    if args.command == "init-config":
        init_config(args.config, output_dir=args.output_dir, state_path=args.state_path)
        return 0

    if args.command == "show":
        print(render_show_command(
            args=args,
            session=session,
            email=email,
            password=password,
            output_dir=output_dir,
            home_address=home_address,
            resrobot_api_key=resrobot_api_key,
            use_geocode=use_geocode,
            use_weather=use_weather,
            use_travel=use_travel,
            profiler=profiler,
        ))
        return 0

    if args.command == "inspect-home":
        from laget_event_cards.scraping.probe import inspect_home

        links = session.run_with_context(
            email=email,
            password=password,
            callback=lambda http_session: inspect_home(http_session, output_dir=output_dir),
        )
        print(json.dumps(links, indent=2, ensure_ascii=False))
        return 0

    if args.command == "inspect-events":
        from laget_event_cards.scraping.probe import inspect_events

        cards = session.run_with_context(
            email=email,
            password=password,
            callback=lambda http_session: inspect_events(
                http_session,
                output_dir=output_dir,
                save_html=args.save_html,
            ),
        )
        print(json.dumps(cards, indent=2, ensure_ascii=False))
        return 0

    if args.command == "inspect-pages":
        from laget_event_cards.scraping.probe import inspect_pages_menu

        payload = session.run_with_context(
            email=email,
            password=password,
            callback=lambda http_session: inspect_pages_menu(
                http_session,
                output_dir=output_dir,
            ),
        )
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    if args.command == "inspect-site":
        from laget_event_cards.scraping.probe import inspect_site

        payload = session.run_with_context(
            email=email,
            password=password,
            callback=lambda http_session: inspect_site(
                http_session,
                site=args.site,
                output_dir=output_dir,
            ),
        )
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    if args.command == "show-cards":
        print(render_show_command(
            args=args,
            session=session,
            email=email,
            password=password,
            output_dir=output_dir,
            home_address=home_address,
            resrobot_api_key=resrobot_api_key,
            use_geocode=use_geocode,
            use_weather=use_weather,
            use_travel=use_travel,
            profiler=profiler,
        ))
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 2


def event_card_from_dict(payload: dict) -> EventCard:
    location_payload = payload.get("location", {})
    map_url = payload.get("map_url")
    latitude = location_payload.get("latitude")
    longitude = location_payload.get("longitude")
    if latitude is None or longitude is None:
        parsed_latitude, parsed_longitude = parse_coordinates_from_map_url(map_url)
        latitude = latitude if latitude is not None else parsed_latitude
        longitude = longitude if longitude is not None else parsed_longitude
    participants_payload = payload.get("participants", {})
    called = participants_payload.get("called", [])
    accepted = participants_payload.get("accepted", [])
    declined = participants_payload.get("declined", [])
    unanswered = participants_payload.get("unanswered", [])
    if not called and (accepted or declined or unanswered):
        called = dedupe_names([*accepted, *declined, *unanswered])

    return EventCard(
        source_id=payload["source_id"],
        event_id=payload.get("event_id"),
        site_name=payload.get("site_name"),
        title=payload.get("title"),
        team_name=payload.get("team_name"),
        child_name=payload.get("child_name"),
        starts_at=parse_datetime(payload.get("starts_at")),
        ends_at=parse_datetime(payload.get("ends_at")),
        gathering_at=parse_datetime(payload.get("gathering_at")),
        date_label=payload.get("date_label"),
        time_label=payload.get("time_label"),
        location=EventLocation(
            name=location_payload.get("name"),
            address=location_payload.get("address"),
            latitude=latitude,
            longitude=longitude,
        ),
        description=payload.get("description"),
        deadline=parse_datetime(payload.get("deadline")),
        weather=weather_from_dict(payload.get("weather")),
        travel=travel_from_dict(payload.get("travel")),
        transit=travel_from_dict(payload.get("transit")),
        map_url=map_url,
        source_url=payload.get("source_url"),
        has_rsvp=payload.get("has_rsvp", False),
        participants=EventParticipantStatus(
            called=called,
            accepted=accepted,
            declined=declined,
            unanswered=unanswered,
        ),
        raw_fields=payload.get("raw_fields", {}),
    )


def render_show_command(
    *,
    args,
    session,
    email: str | None,
    password: str | None,
    output_dir: Path,
    home_address: str | None,
    resrobot_api_key: str | None,
    use_geocode: bool,
    use_weather: bool,
    use_travel: bool,
    profiler: RunProfiler | None,
) -> str:
    from laget_event_cards.render.text_cards import render_event_cards
    from laget_event_cards.scraping.probe import inspect_combined_events, inspect_events

    if args.from_json is not None:
        with profile_phase(profiler, "load json"):
            card_dicts = json.loads(args.from_json.read_text(encoding="utf-8"))
    else:
        include_calendar = args.calendar or args.all_events
        if include_calendar:
            day_horizon = None if args.all_events else args.days
            card_dicts = session.run_with_context(
                email=email,
                password=password,
                callback=lambda http_session: inspect_combined_events(
                    http_session,
                    output_dir=output_dir,
                    save_html=args.save_html,
                    days=day_horizon,
                    profiler=profiler,
                ),
                profiler=profiler,
            )
        else:
            card_dicts = session.run_with_context(
                email=email,
                password=password,
                callback=lambda http_session: inspect_events(
                    http_session,
                    output_dir=output_dir,
                    save_html=args.save_html,
                    profiler=profiler,
                ),
                profiler=profiler,
            )

    with profile_phase(profiler, "normalize"):
        cards = [event_card_from_dict(card_dict) for card_dict in card_dicts]
        cards = filter_cards(cards, include_calendar=args.calendar or args.all_events)
        cards = filter_cards_by_title(
            cards,
            title_contains=args.title_contains,
            title_excludes=args.title_excludes,
        )

    summary = EnrichmentSummary()
    if use_geocode or use_weather or use_travel or args.transit:
        from laget_event_cards.enrich.geocoding import Geocoder

        cards = Geocoder(session=create_geocoding_session(), profiler=profiler).enrich_cards(cards, summary=summary)
    if use_travel:
        from laget_event_cards.enrich.travel import enrich_cards_with_driving_time

        cards = enrich_cards_with_driving_time(
            routing_session=create_routing_session(),
            geocoding_session=create_geocoding_session(),
            cards=cards,
            home_address=home_address,
            summary=summary,
            profiler=profiler,
        )
    if args.transit:
        from laget_event_cards.enrich.transit import enrich_cards_with_transit_time

        cards = enrich_cards_with_transit_time(
            transit_session=create_transit_session(),
            geocoding_session=create_geocoding_session(),
            cards=cards,
            home_address=home_address,
            api_key=resrobot_api_key,
            summary=summary,
            profiler=profiler,
        )
    if use_weather:
        from laget_event_cards.enrich.weather import enrich_cards_with_weather

        cards = enrich_cards_with_weather(
            session=create_weather_session(),
            cards=cards,
            summary=summary,
            profiler=profiler,
        )

    print(render_enrichment_summary(summary), file=sys.stderr, end="")
    with profile_phase(profiler, "render"):
        rendered = render_event_cards(cards, show_description=args.show_description)
    if profiler is not None:
        return f"{rendered}\n\n{profiler.render().rstrip()}"
    return rendered


def dedupe_names(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return parse_swedish_datetime(value)


def parse_swedish_datetime(value: str) -> datetime | None:
    months = {
        "jan": 1, "januari": 1,
        "feb": 2, "februari": 2,
        "mar": 3, "mars": 3,
        "apr": 4, "april": 4,
        "maj": 5,
        "jun": 6, "juni": 6,
        "jul": 7, "juli": 7,
        "aug": 8, "augusti": 8,
        "sep": 9, "september": 9,
        "okt": 10, "oktober": 10,
        "nov": 11, "november": 11,
        "dec": 12, "december": 12,
    }

    parts = value.strip().lower().split(",", 1)
    date_match = None
    import re
    date_match = re.search(r"(\d{1,2})\s+([a-zåäö]+)", parts[0])
    if not date_match:
        return None

    day = int(date_match.group(1))
    month = months.get(date_match.group(2))
    if month is None:
        return None

    hour = 0
    minute = 0
    if len(parts) > 1:
        time_match = re.search(r"(\d{1,2}):(\d{2})", parts[1])
        if time_match:
            hour = int(time_match.group(1))
            minute = int(time_match.group(2))

    return datetime(datetime.now().year, month, day, hour, minute)


def weather_from_dict(payload: dict | None) -> WeatherForecast | None:
    if not payload:
        return None
    return WeatherForecast(
        source=payload.get("source"),
        valid_at=parse_datetime(payload.get("valid_at")),
        temperature_c=payload.get("temperature_c"),
        precipitation_mm=payload.get("precipitation_mm"),
        wind_mps=payload.get("wind_mps"),
        symbol=payload.get("symbol"),
    )


def travel_from_dict(payload: dict | None) -> TravelEstimate | None:
    if not payload:
        return None
    return TravelEstimate(
        mode=payload.get("mode"),
        duration_minutes=payload.get("duration_minutes"),
        distance_km=payload.get("distance_km"),
        transfers=payload.get("transfers"),
        source=payload.get("source"),
        directions_url=payload.get("directions_url"),
    )


def filter_cards(cards: list[EventCard], *, include_calendar: bool) -> list[EventCard]:
    if include_calendar:
        return cards
    return [card for card in cards if card.has_rsvp]


def filter_cards_by_title(
    cards: list[EventCard],
    *,
    title_contains: str | None,
    title_excludes: str | None,
) -> list[EventCard]:
    filtered = list(cards)
    if title_contains:
        needle = title_contains.casefold()
        filtered = [card for card in filtered if needle in (card.title or "").casefold()]
    if title_excludes:
        needle = title_excludes.casefold()
        filtered = [card for card in filtered if needle not in (card.title or "").casefold()]
    return filtered


def render_enrichment_summary(summary: EnrichmentSummary) -> str:
    lines: list[str] = []
    if summary.missing_home_address:
        lines.append("Travel enrichment skipped: missing home address.")
    if summary.missing_resrobot_api_key:
        lines.append("Transit enrichment skipped: missing ResRobot API key.")
    if summary.geocode_failures:
        lines.append(f"Geocoding unavailable for {summary.geocode_failures} events.")
    if summary.weather_failures:
        lines.append(f"Weather unavailable for {summary.weather_failures} events.")
    if summary.travel_failures:
        lines.append(f"Driving time unavailable for {summary.travel_failures} events.")
    if summary.transit_failures:
        lines.append(f"Transit unavailable for {summary.transit_failures} events.")
    if not lines:
        return ""
    return "\n".join(lines) + "\n\n"


def create_weather_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/135.0.0.0 Safari/537.36"
            )
        }
    )
    return session


def create_geocoding_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "laget-event-cards/0.1 (local CLI geocoder)"
            )
        }
    )
    return session


def create_routing_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "laget-event-cards/0.1 (local CLI routing)"
            )
        }
    )
    return session


def create_transit_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "laget-event-cards/0.1 (local CLI transit)"
            )
        }
    )
    return session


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


def parse_coordinates_from_map_url(map_url: str | None) -> tuple[float | None, float | None]:
    if not map_url:
        return None, None
    query = parse_qs(urlparse(map_url).query)
    raw_query = first_value_from_query(query, "query")
    if not raw_query:
        return None, None
    try:
        latitude, longitude = raw_query.split(",", 1)
        return float(latitude), float(longitude)
    except ValueError:
        return None, None


def first_value_from_query(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    return values[0]


def resolve_value(*values: str | None) -> str | None:
    for value in values:
        if value:
            return value
    return None


def resolve_path(cli_value: Path | None, config_value: Path | None, fallback: Path) -> Path:
    return cli_value or config_value or fallback


def normalize_argv(argv: list[str]) -> list[str]:
    command_names = {
        "show",
        "show-cards",
        "inspect-home",
        "inspect-events",
        "inspect-pages",
        "inspect-site",
        "init-config",
    }
    if not argv:
        return ["show"]
    if argv[0] in command_names:
        return argv
    return ["show", *argv]


def init_config(config_path: Path, *, output_dir: Path, state_path: Path) -> None:
    existing = load_config(config_path)
    email = input(f"Laget.se email [{existing.email or ''}]: ").strip() or existing.email
    password = getpass.getpass("Laget.se password (leave blank to keep existing): ").strip() or existing.password
    home_address = input(f"Home address [{existing.home_address or ''}]: ").strip() or existing.home_address
    resrobot_api_key = getpass.getpass("ResRobot API key (leave blank to keep existing): ").strip() or existing.resrobot_api_key
    config = AppConfig(
        email=email,
        password=password,
        home_address=home_address,
        resrobot_api_key=resrobot_api_key,
        output_dir=output_dir,
        state_path=state_path,
    )
    write_config(config_path, config)
    print(f"Saved config to {config_path}")


if __name__ == "__main__":
    raise SystemExit(main())
