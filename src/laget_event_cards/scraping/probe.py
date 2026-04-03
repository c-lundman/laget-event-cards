from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin
from laget_event_cards.scraping.parsing import (
    extract_event_id,
    parse_calendar_month_events,
    parse_event_details,
    parse_invitation_links,
    parse_site_event_page_details,
    parse_site_upcoming_events,
)
from laget_event_cards.scraping.session import BASE_URL, save_json


DEFAULT_OUTPUT_DIR = Path(".local/debug")


def inspect_home(session, output_dir: Path = DEFAULT_OUTPUT_DIR) -> list[dict[str, str]]:
    response = session.get(BASE_URL)
    response.raise_for_status()
    html = response.text
    save_json(output_dir / "home_meta.json", {"url": str(response.url), "title": extract_title(html)})
    (output_dir / "home.html").write_text(html, encoding="utf-8")
    links = parse_invitation_links(html, BASE_URL)
    save_json(output_dir / "home_links.json", links)
    return links


def inspect_events(
    session,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    save_html: bool = False,
    profiler=None,
) -> list[dict]:
    links = inspect_home(session, output_dir=output_dir)
    cards: list[dict] = []

    with profile_phase(profiler, "rsvp details"):
        for index, link in enumerate(links, start=1):
            if profiler is not None:
                profiler.increment("rsvp details.requests")
            response = session.get(link["url"])
            response.raise_for_status()
            html = response.text
            source_id = f'{link["pk"]}:{link["child_id"]}:{link["site"]}'
            card = parse_event_details(html, source_id=source_id).to_dict()
            card["source_url"] = link["url"]
            card["source_label"] = link["label"]
            cards.append(card)

            if save_html:
                filename = sanitize_filename(f"{index:02d}-{link['pk']}-{link['child_id']}.html")
                (output_dir / "event_html").mkdir(parents=True, exist_ok=True)
                (output_dir / "event_html" / filename).write_text(html, encoding="utf-8")

    save_json(output_dir / "event_cards.json", cards)
    return cards


def inspect_combined_events(
    session,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    save_html: bool = False,
    days: int | None = None,
    profiler=None,
) -> list[dict]:
    rsvp_cards = inspect_events(session, output_dir=output_dir, save_html=save_html, profiler=profiler)
    pages_menu = inspect_pages_menu(session, output_dir=output_dir)
    site_entries = [
        page for page in pages_menu["pages"]
        if page["url"].startswith("https://www.laget.se/")
        and "Admin" not in page["label"]
        and "Ledarsidan" not in page["label"]
        and "Ungdomsledare" not in page["label"]
    ]

    combined_by_event_id: dict[str, dict] = {}
    for card in rsvp_cards:
        event_id = card.get("event_id") or extract_event_id(card.get("source_id", "")) or extract_event_id_from_url(card.get("source_url", ""))
        if event_id:
            card["event_id"] = event_id
            combined_by_event_id[event_id] = card

    site_dir = output_dir / "sites"
    site_dir.mkdir(parents=True, exist_ok=True)

    for entry in site_entries:
        site_slug = entry["url"].rstrip("/").split("/")[-1]
        response = session.get(entry["url"])
        response.raise_for_status()
        html = response.text
        site_output_dir = site_dir / sanitize_filename(site_slug)
        site_output_dir.mkdir(parents=True, exist_ok=True)
        (site_output_dir / "page.html").write_text(html, encoding="utf-8")

        upcoming_cards = []
        calendar_months_dir = site_output_dir / "calendar_months"
        calendar_months_dir.mkdir(parents=True, exist_ok=True)
        seen_event_ids: set[str] = set()

        with profile_phase(profiler, "calendar months"):
            for index, month_url in enumerate(calendar_month_urls(entry["url"], days=days), start=1):
                if profiler is not None:
                    profiler.increment("calendar months.requests")
                month_response = session.get(month_url)
                month_response.raise_for_status()
                month_html = month_response.text
                if save_html:
                    (calendar_months_dir / f"{index:02d}.html").write_text(month_html, encoding="utf-8")

                parsed_month_cards = parse_calendar_month_events(month_html, site_name=entry["label"], site_url=entry["url"])
                if profiler is not None:
                    profiler.increment("calendar months.events", len(parsed_month_cards))
                for parsed_card in parsed_month_cards:
                    if not parsed_card.event_id or parsed_card.event_id in seen_event_ids:
                        continue
                    seen_event_ids.add(parsed_card.event_id)
                    upcoming_cards.append(parsed_card.to_dict())

        if not upcoming_cards:
            upcoming_cards = [
                card.to_dict() for card in parse_site_upcoming_events(html, site_name=entry["label"], site_url=entry["url"])
            ]

        if days is not None:
            upcoming_cards = [card for card in upcoming_cards if event_within_days(card, days=days)]

        save_json(site_output_dir / "upcoming.json", upcoming_cards)

        with profile_phase(profiler, "event details"):
            for card in upcoming_cards:
                event_id = card.get("event_id")
                if not event_id:
                    continue
                if profiler is not None:
                    profiler.increment("event details.requests")
                event_response = session.get(card["source_url"])
                event_response.raise_for_status()
                event_html = event_response.text
                if save_html:
                    event_pages_dir = site_output_dir / "event_pages"
                    event_pages_dir.mkdir(parents=True, exist_ok=True)
                    (event_pages_dir / f"{sanitize_filename(event_id)}.html").write_text(event_html, encoding="utf-8")

                enriched = parse_site_event_page_details(
                    event_html,
                    event_id=event_id,
                    title_hint=card.get("title"),
                ).to_dict()
                card = merge_event_dicts(card, enriched)
                existing = combined_by_event_id.get(event_id)
                if existing is None:
                    combined_by_event_id[event_id] = card
                    continue
                combined_by_event_id[event_id] = merge_event_dicts(card, existing)

    merged = sorted(combined_by_event_id.values(), key=sort_key_for_event)
    save_json(output_dir / "combined_event_cards.json", merged)
    return merged


def inspect_pages_menu(session, output_dir: Path = DEFAULT_OUTPUT_DIR) -> dict:
    response = session.get(f"{BASE_URL}/Common/UserMenu/Pages")
    response.raise_for_status()
    html = response.text
    (output_dir / "pages_menu.html").write_text(html, encoding="utf-8")

    pages = parse_pages_menu_links(html)
    payload = {
        "url": str(response.url),
        "pages": pages,
    }
    save_json(output_dir / "pages_menu.json", payload)
    return payload


def inspect_site(session, site: str, output_dir: Path = DEFAULT_OUTPUT_DIR) -> dict:
    site_url = build_site_url(site)
    response = session.get(site_url)
    response.raise_for_status()
    html = response.text

    site_dir = output_dir / "sites" / sanitize_filename(site)
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "page.html").write_text(html, encoding="utf-8")

    payload = {
        "url": str(response.url),
        "title": extract_title(html),
        "candidate_links": parse_site_candidate_links(html, base_url=str(response.url)),
    }
    save_json(site_dir / "page.json", payload)
    return payload


def sanitize_filename(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in {"-", "_", "."} else "_" for ch in value)


def extract_title(html: str) -> str | None:
    start = html.find("<title>")
    end = html.find("</title>")
    if start == -1 or end == -1 or end <= start:
        return None
    return html[start + len("<title>") : end].strip()


def parse_pages_menu_links(html: str) -> list[dict[str, str]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    pages: list[dict[str, str]] = []

    for link in soup.find_all("a", href=True):
        href = link["href"]
        label = " ".join(link.stripped_strings)
        if not label:
            continue
        pages.append(
            {
                "label": label,
                "url": urljoin(BASE_URL, href),
            }
        )

    return pages


def parse_site_candidate_links(html: str, base_url: str) -> list[dict[str, str]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    candidates: list[dict[str, str]] = []
    seen: set[str] = set()
    patterns = (
        "kalender",
        "aktiv",
        "match",
        "traning",
        "träning",
        "event",
        "calendar",
        "schedule",
        "activity",
    )

    for link in soup.find_all("a", href=True):
        href = link["href"]
        label = " ".join(link.stripped_strings)
        haystack = f"{href} {label}".lower()
        if not any(pattern in haystack for pattern in patterns):
            continue

        absolute_url = urljoin(base_url, href)
        if absolute_url in seen:
            continue
        seen.add(absolute_url)
        candidates.append(
            {
                "label": label,
                "url": absolute_url,
            }
        )

    return candidates


def build_site_url(site: str) -> str:
    if site.startswith("http://") or site.startswith("https://"):
        return site
    return urljoin(BASE_URL + "/", site)


def calendar_month_urls(site_url: str, months_ahead: int = 6, days: int | None = None) -> list[str]:
    site_url = site_url.rstrip("/")
    base_url = f"{site_url}/Event/Month"
    year = datetime.now().year
    month = datetime.now().month
    urls: list[str] = []
    if days is not None:
        months_ahead = max(0, months_needed_for_days(days) - 1)

    for offset in range(months_ahead + 1):
        month_index = (month - 1) + offset
        target_year = year + (month_index // 12)
        target_month = (month_index % 12) + 1
        urls.append(f"{base_url}/{target_year}/{target_month}/1")

    return urls


def months_needed_for_days(days: int) -> int:
    if days <= 31:
        return 2
    target = datetime.now() + timedelta(days=days)
    return ((target.year - datetime.now().year) * 12) + (target.month - datetime.now().month) + 1


def event_within_days(card: dict, *, days: int) -> bool:
    starts_at = card.get("starts_at")
    if isinstance(starts_at, str):
        try:
            starts_at = datetime.fromisoformat(starts_at)
        except ValueError:
            starts_at = None
    if starts_at is None:
        starts_at = parse_sort_datetime(card)
    if starts_at is None:
        return False
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    cutoff = today + timedelta(days=days)
    return today <= starts_at <= cutoff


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


def merge_event_dicts(base: dict, overlay: dict) -> dict:
    merged = dict(base)
    for key, value in overlay.items():
        if key in {"location", "participants", "raw_fields"}:
            merged[key] = merge_nested_dicts(base.get(key, {}), value or {})
            continue
        if value not in (None, "", [], {}):
            merged[key] = value
    merged["has_rsvp"] = bool(base.get("has_rsvp") or overlay.get("has_rsvp"))
    return merged


def merge_nested_dicts(base: dict, overlay: dict) -> dict:
    merged = dict(base)
    for key, value in overlay.items():
        if value not in (None, "", [], {}):
            merged[key] = value
    return merged


def extract_event_id_from_url(url: str) -> str | None:
    if not url:
        return None
    for part in url.split("?")[1:]:
        for item in part.split("&"):
            if item.startswith("eventId="):
                return item.split("=", 1)[1]
    return None


def sort_key_for_event(card: dict) -> tuple[str, str]:
    sort_dt = card.get("starts_at")
    if isinstance(sort_dt, str):
        try:
            return (datetime.fromisoformat(sort_dt).isoformat(), card.get("title") or "")
        except ValueError:
            pass
    sort_dt = parse_sort_datetime(card)
    if sort_dt is None:
        return ("9999-12-31T23:59", card.get("title") or "")
    return (sort_dt.isoformat(), card.get("title") or "")


def parse_sort_datetime(card: dict) -> datetime | None:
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

    year = datetime.now().year
    combined = " ".join(filter(None, [card.get("date_label"), card.get("time_label")])).lower()
    if not combined:
        return None

    import re

    date_match = re.search(r"(\d{1,2})\s+([a-zåäö]+)", combined)
    if not date_match:
        return None

    day = int(date_match.group(1))
    month = months.get(date_match.group(2))
    if month is None:
        return None

    time_match = re.search(r"(\d{1,2}):(\d{2})", combined)
    hour = int(time_match.group(1)) if time_match else 0
    minute = int(time_match.group(2)) if time_match else 0
    return datetime(year, month, day, hour, minute)
