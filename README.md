# laget-event-cards

Proof-of-concept Python CLI for scraping `laget.se` event and attendance data.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Tests

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
```

## First run

Create a local config file:

```bash
laget-event-cards init-config
```

Then show upcoming cards:

```bash
laget-event-cards show
```

With weather enrichment from SMHI for events that have coordinates:

```bash
laget-event-cards show --weather
```

If an event only has a place name or address, geocoding can resolve coordinates first:

```bash
laget-event-cards show --geocode --weather
```

Driving time from your home address:

```bash
laget-event-cards show --all-events --geocode --travel
```

Public transport time from your home address:

```bash
laget-event-cards show --all-events --geocode --transit
```

Credentials can still be provided via:

- `--email` and `--password`
- `LAGET_EMAIL` and `LAGET_PASSWORD`
- the local config file

Home address for travel time can be provided via:

- `--home-address`
- `LAGET_HOME_ADDRESS`
- the local config file

ResRobot API key for public transport can be provided via:

- `--resrobot-api-key`
- `LAGET_RESROBOT_API_KEY`
- the local config file

## Commands

- `laget-event-cards show`
  Renders upcoming event cards in the terminal.

- `laget-event-cards show --weather`
  Adds SMHI forecast data for events where the scraper can resolve coordinates, using a local cache per event location. Weather cache entries refresh after 3 hours.

- `laget-event-cards show --geocode`
  Resolves missing coordinates from place or address names using Nominatim and a local cache.

- `laget-event-cards show --travel`
  Adds driving time from your configured home address using OSRM and a local cache. Driving cache entries refresh after 24 hours.

- `laget-event-cards show --transit`
  Adds public transport time from your configured home address using Trafiklab ResRobot and a local cache. Transit cache entries refresh after 12 hours. Requires a ResRobot API key.

- `laget-event-cards show --save-html`
  Also saves fetched HTML and merged JSON under `.local/debug`.

- `laget-event-cards init-config`
  Creates or updates the local config file.

- `laget-event-cards inspect-home`
- `laget-event-cards inspect-events`
- `laget-event-cards inspect-pages`
- `laget-event-cards inspect-site --site ...`
  Debug-oriented inspection commands kept for scraping work.
