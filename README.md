# laget-event-cards

`laget-event-cards` is a proof-of-concept Python CLI that logs into `laget.se`, scrapes upcoming activities, and renders them as terminal event cards.

The cards are enhanced with extra information that is not normally available directly in `laget.se`, such as weather forecasts and travel time from your home address.

This project was built together with OpenAI Codex as a coding assistant.

It can show:
- RSVP events for your child
- broader calendar events for the team
- weather from SMHI
- driving time from your home address
- optional public transport time via Trafiklab ResRobot

## Quick Start

### 1. Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### 2. Create a local config

```bash
laget-event-cards init-config
```

The config can store:
- `Laget.se` email
- `Laget.se` password
- home address for driving time
- optional ResRobot API key for public transport

You can also use environment variables instead:

```bash
export LAGET_EMAIL='your@email'
export LAGET_PASSWORD='your-password'
export LAGET_HOME_ADDRESS='Street 1, City'
export LAGET_RESROBOT_API_KEY='optional-key'
```

### 3. Show cards

Default view:

```bash
laget-event-cards show
```

This shows only events that currently have an active RSVP / kallelse for your child. That is usually the fastest and most useful view.

## Common Commands

Upcoming RSVP events only:

```bash
laget-event-cards
```

`laget-event-cards` and `laget-event-cards show` are equivalent.

Include team calendar events too, limited to the next 30 days:

```bash
laget-event-cards show --calendar
```

Include team calendar events for a longer horizon:

```bash
laget-event-cards show --calendar --days 60
```

Include all calendar events with no horizon limit:

```bash
laget-event-cards show --all-events
```

Only show practice sessions:

```bash
laget-event-cards show --calendar --title-contains träning
```

Hide practice sessions:

```bash
laget-event-cards show --calendar --title-excludes träning
```

Show descriptions as well:

```bash
laget-event-cards show --calendar --show-description
```

Show timing and cache profiling at the end of the output:

```bash
laget-event-cards show --calendar --profile
```

Add public transport time:

```bash
laget-event-cards show --calendar --transit
```

## Default Behavior

`show` enables these enrichments by default:
- geocoding for events that lack coordinates
- weather
- driving time

You can disable them individually:

```bash
laget-event-cards show --no-geocode
laget-event-cards show --no-weather
laget-event-cards show --no-travel
```

## Configuration Priority

Values are resolved in this order:

1. CLI flags
2. Environment variables
3. Local config file

Useful flags:
- `--home-address`
- `--resrobot-api-key`
- `--show-description`
- `--title-contains`
- `--title-excludes`
- `--profile`

Useful environment variables:
- `LAGET_EMAIL`
- `LAGET_PASSWORD`
- `LAGET_HOME_ADDRESS`
- `LAGET_RESROBOT_API_KEY`

## Notes

- Weather comes from SMHI.
- Driving time uses OSRM.
- Public transport uses Trafiklab ResRobot and requires an API key.
- Some venue names on `laget.se` are not precise enough to geocode reliably. In those cases, travel time and weather may be unavailable for that event.
- Future events far outside SMHI's forecast horizon will show `Väder: ännu ingen prognos`.

## Tests

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
```

## Debug Commands

These are mainly for scraping/debugging work:

```bash
laget-event-cards inspect-home
laget-event-cards inspect-events
laget-event-cards inspect-pages
laget-event-cards inspect-site --site Malarhojden-HagerstenFF-P2015Syd
```

To save fetched HTML and merged JSON while running the main command:

```bash
laget-event-cards show --calendar --save-html
```
