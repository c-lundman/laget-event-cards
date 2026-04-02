from __future__ import annotations

import re
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup

from laget_event_cards.models import EventCard, EventLocation, EventParticipantStatus


INVITATION_PATH = "/Common/Rsvp/ModalContent"


def parse_invitation_links(html: str, base_url: str) -> list[dict[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    for tag in soup.find_all("a", href=True):
        href = tag["href"]
        if INVITATION_PATH not in href:
            continue

        absolute_url = urljoin(base_url, href)
        query = parse_qs(urlparse(absolute_url).query)
        pk = first_query_value(query, "pk")
        child_id = first_query_value(query, "childId")
        site = first_query_value(query, "site")
        if not pk or not child_id or not site:
            continue

        key = (pk, child_id, site)
        if key in seen:
            continue
        seen.add(key)

        links.append(
            {
                "pk": pk,
                "child_id": child_id,
                "site": site,
                "url": absolute_url,
                "label": clean_text(tag.get_text(" ", strip=True)),
            }
        )

    return links


def parse_event_details(html: str, source_id: str) -> EventCard:
    soup = BeautifulSoup(html, "html.parser")
    raw_fields: dict[str, str] = {}

    title = text_or_none(soup.select_one("p.invitation__title"))

    subtitles = [clean_text(node.get_text(" ", strip=True)) for node in soup.select("p.invitation__subTitle")]
    team_name = None
    child_name = None
    for subtitle in subtitles:
        if subtitle.lower().startswith("anmälning för "):
            child_name = subtitle[len("Anmälning för ") :].strip()
        elif team_name is None:
            team_name = subtitle

    for label in soup.select("span.invitation__label--noWidth"):
        label_text = clean_text(label.get_text(" ", strip=True)).rstrip(":")
        value = extract_label_value(label)
        if label_text and value:
            raw_fields[label_text] = value

    description = text_or_none(soup.select_one("div.invitation__comment p"))
    address = text_or_none(soup.select_one("span.invitation__place__address"))

    map_link = soup.find("a", href=re.compile(r"google\.com/maps|maps\.google"))
    map_url = map_link.get("href") if map_link else None

    participants = parse_participants(soup)

    return EventCard(
        source_id=source_id,
        event_id=extract_event_id(source_id),
        title=title,
        team_name=team_name,
        child_name=child_name,
        date_label=raw_fields.get("Datum"),
        time_label=raw_fields.get("Tid"),
        gathering_at=raw_fields.get("Samling"),
        deadline=raw_fields.get("Anmälningsstopp"),
        location=EventLocation(
            name=raw_fields.get("Plats"),
            address=address,
        ),
        description=description,
        map_url=map_url,
        has_rsvp=True,
        participants=participants,
        raw_fields=raw_fields,
    )


def parse_site_upcoming_events(html: str, site_name: str, site_url: str) -> list[EventCard]:
    soup = BeautifulSoup(html, "html.parser")
    cards: list[EventCard] = []

    for row in soup.select("#activities tr.table__row"):
        href = row.get("href") or ""
        link = row.select_one("a[href]")
        title = text_or_none(link)
        time_text = text_or_none(row.select_one("td.upcomingEvents__time small"))
        event_id = extract_event_id(href)
        if not href or not title or not event_id:
            continue

        cards.append(
            EventCard(
                source_id=f"{site_name}:{event_id}",
                event_id=event_id,
                site_name=site_name,
                title=title,
                team_name=site_name,
                time_label=time_text,
                source_url=urljoin(site_url, href),
            )
        )

    return cards


def parse_site_event_page_details(
    html: str,
    *,
    event_id: str,
    title_hint: str | None = None,
) -> EventCard:
    soup = BeautifulSoup(html, "html.parser")
    title = title_hint or find_event_title_from_page(soup, event_id)
    details_root = find_selected_event_details_root(soup, event_id)

    location_name = None
    description = None

    if details_root is not None:
        place_node = details_root.select_one(".fullCalendar__icon--place")
        if place_node and place_node.parent is not None:
            location_name = clean_text(place_node.parent.get_text(" ", strip=True))

        note_label = details_root.find(string=re.compile(r"Anteckning:", re.IGNORECASE))
        if note_label:
            note_container = getattr(note_label, "parent", None)
            while note_container is not None and getattr(note_container, "name", None) != "div":
                note_container = getattr(note_container, "parent", None)
            if note_container is not None:
                note_text = clean_text(note_container.get_text(" ", strip=True))
                note_text = re.sub(r"^Anteckning:\s*", "", note_text, flags=re.IGNORECASE).strip()
                description = note_text or None

    return EventCard(
        source_id=event_id,
        event_id=event_id,
        title=title,
        location=EventLocation(name=location_name),
        description=description,
    )


def parse_participants(soup: BeautifulSoup) -> EventParticipantStatus:
    participants = EventParticipantStatus()

    # First try to infer grouped lists by nearby headings.
    for list_node in soup.select("ul"):
        heading = nearest_heading_text(list_node)
        items = [clean_text(item.get_text(" ", strip=True)) for item in list_node.select("li")]
        items = [item for item in items if item]
        if not heading or not items:
            continue

        heading_lower = heading.lower()
        if "kallad" in heading_lower:
            participants.called.extend(items)
        elif "kommer" in heading_lower or "accepter" in heading_lower or "ja" == heading_lower:
            participants.accepted.extend(items)
        elif "kan inte" in heading_lower or "neka" in heading_lower or "nej" == heading_lower:
            participants.declined.extend(items)
        elif "ej svar" in heading_lower or "inte svarat" in heading_lower or "obesvar" in heading_lower:
            participants.unanswered.extend(items)

    # Fallback: old scraper found a single attendee list.
    if not any(
        [
            participants.called,
            participants.accepted,
            participants.declined,
            participants.unanswered,
        ]
    ):
        attendee_nodes = soup.select("ul.attendingsList__list li.attendingsList__row")
        for row in attendee_nodes:
            name_cell = row.select_one("div.attendingsList__cell")
            if not name_cell:
                continue
            name = clean_text(name_cell.get_text(" ", strip=True))
            status_text = clean_text(row.get_text(" ", strip=True)).lower()
            if not name:
                continue
            if "kommer inte" in status_text:
                participants.declined.append(name)
            elif "kommer" in status_text:
                participants.accepted.append(name)
            elif "ej svar" in status_text or "inte svarat" in status_text:
                participants.unanswered.append(name)
            else:
                participants.called.append(name)

    dedupe_in_place(participants.called)
    dedupe_in_place(participants.accepted)
    dedupe_in_place(participants.declined)
    dedupe_in_place(participants.unanswered)
    if not participants.called and (
        participants.accepted or participants.declined or participants.unanswered
    ):
        participants.called = dedupe_copy(
            [
                *participants.accepted,
                *participants.declined,
                *participants.unanswered,
            ]
        )
    return participants


def nearest_heading_text(node) -> str | None:
    sibling = node.previous_sibling
    while sibling is not None:
        name = getattr(sibling, "name", None)
        if name in {"h1", "h2", "h3", "h4", "p", "span", "div", "strong"}:
            text = clean_text(getattr(sibling, "get_text", lambda *args, **kwargs: "")(" ", strip=True))
            if text:
                return text
        sibling = getattr(sibling, "previous_sibling", None)

    parent = getattr(node, "parent", None)
    if parent is not None and parent is not node:
        parent_heading = parent.find(["h1", "h2", "h3", "h4", "strong"])
        if parent_heading:
            return clean_text(parent_heading.get_text(" ", strip=True))
    return None


def extract_label_value(label) -> str:
    sibling = label.find_next_sibling()
    if sibling is not None:
        text = clean_text(sibling.get_text(" ", strip=True))
        if text:
            return text

    parent = label.parent
    if parent is not None:
        text = clean_text(parent.get_text(" ", strip=True).replace(label.get_text(" ", strip=True), ""))
        if text:
            return text
    return ""


def text_or_none(node) -> str | None:
    if node is None:
        return None
    text = clean_text(node.get_text(" ", strip=True))
    return text or None


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def dedupe_in_place(values: list[str]) -> None:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        deduped.append(value)
    values[:] = deduped


def dedupe_copy(values: list[str]) -> list[str]:
    copied = list(values)
    dedupe_in_place(copied)
    return copied


def first_query_value(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    return values[0]


def extract_event_id(value: str) -> str | None:
    match = re.search(r"eventId=(\d+)", value)
    if match:
        return match.group(1)
    query_match = re.search(r"(?:^|[?&])pk=(\d+)", value)
    if query_match:
        return query_match.group(1)
    parts = value.split(":")
    if parts and parts[-1].isdigit():
        return parts[-1]
    if parts and parts[0].isdigit():
        return parts[0]
    return None


def find_event_title_from_page(soup: BeautifulSoup, event_id: str) -> str | None:
    anchor = soup.find("a", href=re.compile(rf"eventId={re.escape(event_id)}\b", re.IGNORECASE))
    return text_or_none(anchor)


def find_selected_event_details_root(soup: BeautifulSoup, event_id: str):
    for container in soup.select(".js-selected-event-details-placeholder"):
        hidden = container.select_one(f'input[name="eventId"][value="{event_id}"]')
        if hidden is not None:
            return container
    return None
