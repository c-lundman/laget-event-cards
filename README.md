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

By default, `show` now includes:

- geocoding for missing coordinates
- weather
- driving time

You can opt out with:

- `--no-geocode`
- `--no-weather`
- `--no-travel`

Show all upcoming events with the default enrichments:

```bash
laget-event-cards show --all-events
```

Public transport time from your home address:

```bash
laget-event-cards show --all-events --transit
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
  Renders upcoming event cards in the terminal, with geocoding, weather, and driving time enabled by default.

- `laget-event-cards show --no-weather`
  Skips SMHI weather enrichment.

- `laget-event-cards show --no-geocode`
  Skips geocoding for events that do not already have coordinates.

- `laget-event-cards show --no-travel`
  Skips driving time enrichment.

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
