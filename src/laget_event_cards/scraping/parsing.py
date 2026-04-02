from __future__ import annotations

from datetime import datetime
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
    latitude, longitude = extract_coordinates_from_map_url(map_url)

    participants = parse_participants(soup)
    starts_at, ends_at = parse_rsvp_event_times(raw_fields.get("Datum"), raw_fields.get("Tid"))
    gathering_at = parse_swedish_datetime(raw_fields.get("Samling"))
    deadline = parse_swedish_datetime(raw_fields.get("Anmälningsstopp"))

    return EventCard(
        source_id=source_id,
        event_id=extract_event_id(source_id),
        title=title,
        team_name=team_name,
        child_name=child_name,
        starts_at=starts_at,
        ends_at=ends_at,
        date_label=raw_fields.get("Datum"),
        time_label=raw_fields.get("Tid"),
        gathering_at=gathering_at,
        deadline=deadline,
        location=EventLocation(
            name=raw_fields.get("Plats"),
            address=address,
            latitude=latitude,
            longitude=longitude,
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
        starts_at = parse_site_row_datetime(href, time_text)

        cards.append(
            EventCard(
                source_id=f"{site_name}:{event_id}",
                event_id=event_id,
                site_name=site_name,
                title=title,
                team_name=site_name,
                starts_at=starts_at,
                time_label=time_text,
                source_url=urljoin(site_url, href),
            )
        )

    return cards


def parse_calendar_month_events(html: str, site_name: str, site_url: str) -> list[EventCard]:
    soup = BeautifulSoup(html, "html.parser")
    cards: list[EventCard] = []
    seen_event_ids: set[str] = set()
    page_year, page_month = parse_calendar_page_year_month(soup)

    for day_node in soup.select("li.fullCalendar__day[data-day]"):
        day_value = day_node.get("data-day")
        if not day_value or not day_value.isdigit() or page_year is None or page_month is None:
            continue
        day = int(day_value)

        for item in day_node.select("li.fullCalendar__item"):
            toggle = item.select_one(".js-singleEvent-toggle")
            if toggle is None:
                continue

            data_src = toggle.get("data-src") or ""
            event_id = extract_event_id(data_src)
            if not event_id or event_id in seen_event_ids:
                continue

            title = text_or_none(toggle.select_one("p.fullCalendar__text"))
            if not title:
                continue

            time_nodes = item.select(".fullCalendar__time")
            start_time = extract_time_from_text(time_nodes[0].get_text(" ", strip=True)) if len(time_nodes) >= 1 else None
            end_time = extract_time_from_text(time_nodes[1].get_text(" ", strip=True)) if len(time_nodes) >= 2 else None
            base_date = datetime(page_year, page_month, day)
            starts_at = combine_date_time(base_date, start_time) or base_date
            ends_at = combine_date_time(base_date, end_time) if end_time else None
            source_url = f"{site_url.rstrip('/')}/Event/Month/{page_year}/{page_month}/{day}?eventId={event_id}"

            seen_event_ids.add(event_id)
            cards.append(
                EventCard(
                    source_id=f"{site_name}:{event_id}",
                    event_id=event_id,
                    site_name=site_name,
                    title=title,
                    team_name=site_name,
                    starts_at=starts_at,
                    ends_at=ends_at,
                    source_url=source_url,
                )
            )

    for link in soup.find_all("a", href=True):
        href = link["href"]
        event_id = extract_event_id(href)
        if not event_id or event_id in seen_event_ids:
            continue
        if "/Event/Month/" not in href:
            continue

        absolute_url = urljoin(site_url, href)
        path_match = re.search(r"/Event/Month/(\d{4})/(\d{1,2})/(\d{1,2})", href)
        starts_at = None
        if path_match:
            year, month, day = map(int, path_match.groups())
            starts_at = datetime(year, month, day)

        title = text_or_none(link)
        if not title:
            continue

        seen_event_ids.add(event_id)
        cards.append(
            EventCard(
                source_id=f"{site_name}:{event_id}",
                event_id=event_id,
                site_name=site_name,
                title=title,
                team_name=site_name,
                starts_at=starts_at,
                source_url=absolute_url,
            )
        )

    return cards


def parse_calendar_page_year_month(soup: BeautifulSoup) -> tuple[int | None, int | None]:
    datepicker = soup.select_one("#js-module-datepicker")
    page_date = datepicker.get("data-date") if datepicker is not None else None
    if page_date:
        match = re.match(r"(\d{4})-(\d{1,2})-\d{1,2}", page_date)
        if match:
            return int(match.group(1)), int(match.group(2))

    title = text_or_none(soup.find("title"))
    if title:
        match = re.match(r"(\d{4})-(\d{1,2})-\d{1,2}", title)
        if match:
            return int(match.group(1)), int(match.group(2))

    return None, None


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
        start_time, end_time = parse_selected_event_times(details_root)
    else:
        start_time, end_time = (None, None)

    return EventCard(
        source_id=event_id,
        event_id=event_id,
        title=title,
        starts_at=start_time,
        ends_at=end_time,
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


def parse_rsvp_event_times(date_label: str | None, time_label: str | None) -> tuple[datetime | None, datetime | None]:
    if not date_label or not time_label:
        return None, None
    base_date = parse_swedish_date(date_label)
    if base_date is None:
        return None, None
    start_time, end_time = parse_time_range(time_label)
    start_dt = combine_date_time(base_date, start_time)
    end_dt = combine_date_time(base_date, end_time) if end_time else None
    return start_dt, end_dt


def parse_site_row_datetime(href: str, time_text: str | None) -> datetime | None:
    path_match = re.search(r"/Event/Month/(\d{4})/(\d{1,2})/(\d{1,2})", href)
    if not path_match:
        return None
    year, month, day = map(int, path_match.groups())
    hour = 0
    minute = 0
    if time_text:
        time_match = re.search(r"(\d{1,2}):(\d{2})", time_text)
        if time_match:
            hour = int(time_match.group(1))
            minute = int(time_match.group(2))
    return datetime(year, month, day, hour, minute)


def parse_selected_event_times(details_root) -> tuple[datetime | None, datetime | None]:
    hidden = details_root.select_one('input[name="eventId"]')
    event_id = hidden.get("value") if hidden else None
    item = details_root.find_parent("li", class_="fullCalendar__item")
    if item is None:
        return None, None
    day = None
    year = None
    month = None
    day_container = item.find_parent("li", class_="fullCalendar__day")
    if day_container is not None:
        day_value = day_container.get("data-day")
        day = int(day_value) if day_value and day_value.isdigit() else None
    src_node = item.select_one(".js-singleEvent-toggle")
    src = src_node.get("data-src") if src_node else ""
    src_match = re.search(r"Year=(\d{4}).*Month=(\d{1,2})", src)
    if src_match:
        year, month = map(int, src_match.groups())
    elif item is not None:
        document_root = item.find_parent("html") or item
        year, month = parse_calendar_page_year_month(document_root)
    if year is None or month is None or day is None:
        current = datetime.now()
        year = year or current.year
        month = month or current.month
        if day is None:
            return None, None

    time_nodes = item.select(".fullCalendar__time")
    start = extract_time_from_text(time_nodes[0].get_text(" ", strip=True)) if len(time_nodes) >= 1 else None
    end = extract_time_from_text(time_nodes[1].get_text(" ", strip=True)) if len(time_nodes) >= 2 else None
    try:
        base_date = datetime(year, month, day)
    except ValueError:
        return None, None
    start_dt = combine_date_time(base_date, start)
    end_dt = combine_date_time(base_date, end) if end else None
    return start_dt, end_dt


def parse_swedish_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    date = parse_swedish_date(value)
    if date is None:
        return None
    time_match = re.search(r"(\d{1,2}):(\d{2})", value)
    if not time_match:
        return date
    hour = int(time_match.group(1))
    minute = int(time_match.group(2))
    return datetime(date.year, date.month, date.day, hour, minute)


def parse_swedish_date(value: str) -> datetime | None:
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
    match = re.search(r"(\d{1,2})\s+([A-Za-zåäöÅÄÖ]+)", value)
    if not match:
        return None
    day = int(match.group(1))
    month = months.get(match.group(2).lower())
    if month is None:
        return None
    return datetime(datetime.now().year, month, day)


def parse_time_range(value: str) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    matches = re.findall(r"(\d{1,2}):(\d{2})", value)
    if not matches:
        return None, None
    start = (int(matches[0][0]), int(matches[0][1]))
    end = (int(matches[1][0]), int(matches[1][1])) if len(matches) > 1 else None
    return start, end


def extract_time_from_text(value: str) -> tuple[int, int] | None:
    match = re.search(r"(\d{1,2}):(\d{2})", value)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def combine_date_time(base_date: datetime, time_value: tuple[int, int] | None) -> datetime | None:
    if time_value is None:
        return None
    return datetime(base_date.year, base_date.month, base_date.day, time_value[0], time_value[1])


def extract_coordinates_from_map_url(map_url: str | None) -> tuple[float | None, float | None]:
    if not map_url:
        return None, None

    query = parse_qs(urlparse(map_url).query)
    raw_query = first_query_value(query, "query")
    if raw_query:
        match = re.search(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", raw_query)
        if match:
            return float(match.group(1)), float(match.group(2))

    for key in ("q", "query_place_id"):
        raw_value = first_query_value(query, key)
        if not raw_value:
            continue
        match = re.search(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", raw_value)
        if match:
            return float(match.group(1)), float(match.group(2))

    return None, None
