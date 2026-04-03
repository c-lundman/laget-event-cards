from __future__ import annotations

from datetime import datetime, timedelta
from laget_event_cards.models import EventCard

RESET = "\033[0m"
BOLD = "\033[1m"
CYAN = "\033[36m"
DIM = "\033[2m"
BLUE = "\033[34m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
FORECAST_HORIZON = timedelta(days=10)


def render_event_cards(cards: list[EventCard], *, show_description: bool = False) -> str:
    return "\n\n".join(render_event_card(card, show_description=show_description) for card in cards)


def render_event_card(card: EventCard, *, show_description: bool = False) -> str:
    title = card.title or "Okänd aktivitet"
    lines = [style(f"{title}", BOLD, CYAN), style("=" * len(title), DIM)]

    time_line = format_time_line(card)
    if time_line:
        lines.append(f"{style('Tid:', BOLD)} {time_line}")

    if card.gathering_at:
        lines.append(f"{style('Samling:', BOLD)} {format_single_datetime(card.gathering_at)}")
    if card.deadline:
        lines.append(f"{style('Osa senast:', BOLD)} {format_single_datetime(card.deadline)}")
    if card.location.name:
        lines.append(f"{style('Plats:', BOLD)} {card.location.name}")
    if card.location.address:
        lines.append(f"{style('Adress:', BOLD)} {format_address(card.location.address)}")
    if card.weather:
        lines.append(f"{style('Väder:', BOLD)} {format_weather(card)}")
    elif should_show_weather_placeholder(card):
        lines.append(f"{style('Väder:', BOLD)} {style('ännu ingen prognos', DIM)}")
    if card.travel:
        lines.append(f"{style('Bil:', BOLD)} {format_travel(card)}")
        if card.travel.directions_url:
            lines.append(f"{style('Väg:', BOLD)} {card.travel.directions_url}")
    if card.transit:
        lines.append(f"{style('Kollektivt:', BOLD)} {format_transit(card)}")
        if card.transit.directions_url:
            lines.append(f"{style('Resväg:', BOLD)} {card.transit.directions_url}")

    if show_description and card.description:
        lines.append("")
        lines.append(style("Beskrivning:", BOLD))
        lines.extend(wrap_text(card.description, width=78))

    if card.has_rsvp:
        lines.append("")
        lines.append(style("Deltagare:", BOLD))
        lines.extend(render_participant_section("Kommer", card.participants.accepted))
        lines.extend(render_participant_section("Kommer inte", card.participants.declined))
        lines.extend(render_participant_section("Ej svarat", card.participants.unanswered))

    return "\n".join(lines)


def render_participant_section(label: str, names: list[str]) -> list[str]:
    if not names:
        return [f"- {style(label + ':', BOLD)} 0"]
    sorted_names = sorted(names, key=sort_name_key)
    rendered = [f"- {style(label + ':', BOLD)} {len(names)}"]
    rendered.extend(f"  {name}" for name in sorted_names)
    return rendered


def wrap_text(value: str, width: int) -> list[str]:
    words = value.split()
    if not words:
        return []

    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if len(candidate) <= width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def format_time_line(card: EventCard) -> str | None:
    if card.starts_at:
        return format_event_time_line(card.starts_at, card.ends_at)
    if card.date_label and card.time_label:
        date_label = normalize_swedish_months(card.date_label)
        time_label = normalize_swedish_months(card.time_label)
        if time_label.lower().startswith(date_label.lower()):
            return time_label
        return f"{date_label}, {time_label}"
    return normalize_swedish_months(card.time_label or card.date_label)


def normalize_swedish_months(value: str | None) -> str | None:
    if value is None:
        return None
    replacements = {
        "januari": "jan",
        "februari": "feb",
        "mars": "mar",
        "april": "apr",
        "juni": "jun",
        "juli": "jul",
        "augusti": "aug",
        "september": "sep",
        "oktober": "okt",
        "november": "nov",
        "december": "dec",
    }

    normalized = value
    for source, target in replacements.items():
        normalized = normalized.replace(source, target)
        normalized = normalized.replace(source.capitalize(), target.capitalize())
    return normalized


def sort_name_key(value: str) -> str:
    return value.casefold()


def style(value: str, *codes: str) -> str:
    return f"{''.join(codes)}{value}{RESET}"


def format_event_time_line(starts_at: datetime, ends_at: datetime | None) -> str:
    month = swedish_month_abbrev(starts_at.month)
    date_part = f"{starts_at.day} {month}"
    start_part = starts_at.strftime("%H:%M")
    if ends_at and ends_at.date() == starts_at.date():
        return f"{date_part}, {start_part}-{ends_at.strftime('%H:%M')}"
    return f"{date_part}, {start_part}"


def format_single_datetime(value: datetime) -> str:
    month = swedish_month_abbrev(value.month)
    if value.hour == 0 and value.minute == 0:
        return f"{value.day} {month}"
    return f"{value.day} {month}, {value.strftime('%H:%M')}"


def format_weather(card: EventCard) -> str:
    weather = card.weather
    if weather is None:
        return ""

    parts: list[str] = []
    if weather.temperature_c is not None:
        parts.append(style(f"{round(weather.temperature_c)}°C", weather_temperature_color(weather.temperature_c)))
    if weather.symbol:
        parts.append(style(weather.symbol, weather_symbol_color(weather.symbol)))
    if weather.precipitation_mm is not None and weather.precipitation_mm > 0:
        parts.append(style(f"{weather.precipitation_mm:.1f} mm/h nederbörd", BLUE))
    if weather.wind_mps is not None:
        parts.append(f"vind {weather.wind_mps:.1f} m/s")
    return ", ".join(parts)


def should_show_weather_placeholder(card: EventCard) -> bool:
    if card.weather is not None or card.starts_at is None:
        return False
    if card.location.latitude is None or card.location.longitude is None:
        return False
    return card.starts_at > datetime.now() + FORECAST_HORIZON


def format_travel(card: EventCard) -> str:
    travel = card.travel
    if travel is None:
        return ""
    parts: list[str] = []
    if travel.duration_minutes is not None:
        parts.append(style(f"{travel.duration_minutes} min", travel_duration_color(travel.duration_minutes)))
    if travel.distance_km is not None:
        parts.append(f"{travel.distance_km:.1f} km")
    return ", ".join(parts)


def format_transit(card: EventCard) -> str:
    transit = card.transit
    if transit is None:
        return ""
    parts: list[str] = []
    if transit.duration_minutes is not None:
        parts.append(f"{transit.duration_minutes} min")
    if transit.transfers is not None:
        parts.append(f"{transit.transfers} byte" if transit.transfers == 1 else f"{transit.transfers} byten")
    return ", ".join(parts)


def weather_temperature_color(value: float) -> str:
    if value <= 0:
        return BLUE
    if value <= 10:
        return CYAN
    if value <= 15:
        return GREEN
    if value <= 20:
        return YELLOW
    if value <= 25:
        return YELLOW
    return RED


def weather_symbol_color(symbol: str) -> str:
    lowered = symbol.casefold()
    if "regn" in lowered or "snö" in lowered or "åska" in lowered:
        return BLUE
    if "klart" in lowered:
        return YELLOW
    if "moln" in lowered or "mulet" in lowered or "dimma" in lowered:
        return DIM
    return GREEN


def travel_duration_color(value: int) -> str:
    if value <= 10:
        return GREEN
    if value <= 25:
        return CYAN
    if value <= 45:
        return YELLOW
    return RED


def format_address(value: str) -> str:
    parts = [part.strip() for part in value.split(",") if part.strip()]
    if len(parts) <= 3:
        return value

    if looks_like_geocoded_address(parts):
        shortened = build_short_geocoded_address(parts)
        if shortened:
            return shortened
    return value


def looks_like_geocoded_address(parts: list[str]) -> bool:
    geocoder_markers = {
        "sverige",
        "stockholms kommun",
        "stockholms län",
        "haninge kommun",
    }
    lowered = {part.casefold() for part in parts}
    return any(marker in lowered for marker in geocoder_markers)


def build_short_geocoded_address(parts: list[str]) -> str | None:
    postal_index = None
    for index, part in enumerate(parts):
        compact = "".join(ch for ch in part if ch.isdigit())
        if len(compact) == 5:
            postal_index = index
            break

    street = find_street_part(parts)
    locality = find_locality_part(parts, postal_index)

    if street and postal_index is not None and locality:
        return f"{street}, {parts[postal_index]}, {locality}"
    if street and locality:
        return f"{street}, {locality}"
    if street:
        return street
    venue = find_venue_part(parts)
    if venue and postal_index is not None and locality:
        return f"{venue}, {parts[postal_index]}, {locality}"
    if venue and locality:
        return f"{venue}, {locality}"
    if venue:
        return venue
    return None


def find_street_part(parts: list[str]) -> str | None:
    street_suffixes = (
        "vägen",
        "gatan",
        "väg",
        "plan",
        "gränd",
        "allé",
        "stigen",
        "torget",
    )
    for part in parts:
        lowered = part.casefold()
        if any(suffix in lowered for suffix in street_suffixes):
            return part
    return None


def find_venue_part(parts: list[str]) -> str | None:
    venue_markers = (
        "ip",
        "idrottsplats",
        "bollplan",
        "arena",
        "plan",
        "sporthall",
        "hallen",
    )
    for part in parts:
        lowered = part.casefold()
        if any(marker in lowered for marker in venue_markers):
            return part
    return None


def find_locality_part(parts: list[str], postal_index: int | None) -> str | None:
    excluded = (
        "kommun",
        "län",
        "sverige",
        "stadsdelsområde",
    )

    search_end = postal_index if postal_index is not None else len(parts)
    for part in reversed(parts[:search_end]):
        lowered = part.casefold()
        if any(marker in lowered for marker in excluded):
            continue
        if part == find_street_part(parts):
            continue
        return part
    return None


def swedish_month_abbrev(month: int) -> str:
    values = {
        1: "jan",
        2: "feb",
        3: "mar",
        4: "apr",
        5: "maj",
        6: "jun",
        7: "jul",
        8: "aug",
        9: "sep",
        10: "okt",
        11: "nov",
        12: "dec",
    }
    return values[month]
