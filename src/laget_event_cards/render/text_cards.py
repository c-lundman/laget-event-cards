from __future__ import annotations

from laget_event_cards.models import EventCard

RESET = "\033[0m"
BOLD = "\033[1m"
CYAN = "\033[36m"
DIM = "\033[2m"


def render_event_cards(cards: list[EventCard]) -> str:
    return "\n\n".join(render_event_card(card) for card in cards)


def render_event_card(card: EventCard) -> str:
    title = card.title or "Okänd aktivitet"
    lines = [style(f"{title}", BOLD, CYAN), style("=" * len(title), DIM)]

    time_line = format_time_line(card)
    if time_line:
        lines.append(f"{style('Tid:', BOLD)} {time_line}")

    if card.gathering_at:
        lines.append(f"{style('Samling:', BOLD)} {card.gathering_at}")
    if card.deadline:
        lines.append(f"{style('Osa senast:', BOLD)} {card.deadline}")
    if card.location.name:
        lines.append(f"{style('Plats:', BOLD)} {card.location.name}")
    if card.location.address:
        lines.append(f"{style('Adress:', BOLD)} {card.location.address}")

    if card.description:
        lines.append("")
        lines.append(style("Beskrivning:", BOLD))
        lines.extend(wrap_text(card.description, width=78))

    if card.has_rsvp:
        lines.append("")
        lines.append(style("Deltagare:", BOLD))
        lines.extend(render_participant_section("Kommer", card.participants.accepted))
        lines.extend(render_participant_section("Kommer inte", card.participants.declined))
        lines.extend(render_participant_section("Ej svarat", card.participants.unanswered))

    if card.map_url:
        lines.append("")
        lines.append(f"{style('Karta:', BOLD)} {card.map_url}")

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
