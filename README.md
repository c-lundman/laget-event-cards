# laget-event-cards

Proof-of-concept Python CLI for scraping `laget.se` event and attendance data.

## Current status

The current implementation is a scraper probe, not a polished end-user CLI. Its job is to answer one question:

Can we reliably log in and extract the event data we need?

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## First run

Login with credentials from environment variables:

```bash
export LAGET_EMAIL="you@example.com"
export LAGET_PASSWORD="your_password"
laget-event-cards inspect-home
```

This will:

- log in to `laget.se`
- save session cookies to `.local/state/session-cookies.json`
- inspect the logged-in home page for invitation links
- print extracted event summaries as JSON

## Fetching event details

After the first run, fetch detail pages for candidate events:

```bash
laget-event-cards inspect-events
```

To save raw HTML snapshots for debugging:

```bash
laget-event-cards inspect-events --save-html
```

## Notes

- Credentials can be passed with `--email` and `--password`, set via `LAGET_EMAIL` and `LAGET_PASSWORD`, or entered interactively.
- This project currently targets investigation and proof-of-concept scraping only.
