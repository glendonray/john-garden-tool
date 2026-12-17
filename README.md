# 🌱 Garden Tool

**A secret santa gift** — a searchable, filterable, sortable tool to learn which
plants will grow on your property, with an API for querying specific
growing-condition data points (temperature, moisture, sunlight, seasonality, and more).

Built for: **Hillsdale County, Michigan** (USDA Hardiness Zone **5b / 6a**).

---

## What it does

- **Search & filter** a catalog of **2,186 plants** by name, family, growth habit
  (tree/shrub/forb/vine…), lifecycle (annual/perennial/biennial), and
  **native status**.
- **Growing-condition filters** — find plants that survive zone 5b winters
  (minimum temperature), match a moisture level, or a shade tolerance.
- **Sort** by planting viability (the default), common name, scientific name,
  family, or symbol. Viable plants get a glowing potted-plant badge on their card.
- **Learn** — every plant has a rich profile with 20+ curated "data points"
  (see below), plus a link to its full USDA profile.
- **Plant now?** — every plant also gets a live `planting_viability` score
  (0–100 + label) computed from *current weather* and its growing conditions,
  so John can see what's worth planting today.
- **REST API** — query any plant's data points programmatically.

## Data source

Plant data comes from the **USDA PLANTS Database** — the U.S. Department of
Agriculture's (Natural Resources Conservation Service) authoritative plant
database. It is public, credible, and government-maintained. The
`planting_viability` data point additionally uses **current weather** from
[Open-Meteo](https://open-meteo.com) (a free, API-key-free weather service).

- Site: <https://plants.usda.gov>
- API: `https://plantsservices.sc.egov.usda.gov/api/`

## Data points available per plant

| Key | Meaning |
|-----|---------|
| `temperature_min_f` | Minimum surviving winter temperature (°F) |
| `frost_free_days_min` | Minimum frost-free days required |
| `precipitation_min_in` / `max_in` | Annual precipitation range (in) |
| `moisture_use` | Low / Medium / High |
| `drought_tolerance` | None / Low / Medium / High |
| `shade_tolerance` | Intolerant / Intermediate / Tolerant (sunlight) |
| `ph_min` / `ph_max` | Soil pH range |
| `salinity_tolerance`, `fire_tolerance`, `fertility_requirement` | Site/soil conditions |
| `caCO3_tolerance`, `anaerobic_tolerance`, `cold_stratification_required` | Soil/seed specifics |
| `growth_rate`, `height_mature_ft`, `lifespan` | Growth characteristics |
| `active_growth_period`, `bloom_period`, `fruit_seed_period_begin`/`end` | **Seasonality / grow cycles** |
| `flower_color`, `foliage_color` | Appearance |
| `planting_viability` | **Computed** 0–100 score + label (Not recommended → Excellent) for how viable it is to plant this plant *right now*, based on current weather (Open-Meteo) vs the plant's cold tolerance, season, and — for annuals — remaining frost-free days |

## Quick start

Requires **only Python 3** (no pip installs, no dependencies).

```bash
# First run (optional but recommended): pre-download all plant data.
# This makes every filter instant and the tool fully offline-capable.
python3 app.py --prefetch

# Start the tool
python3 app.py
```

Then open **<http://127.0.0.1:8000>** in your browser.

> If you skip `--prefetch`, the growing-condition filters (temperature, moisture,
> shade) will trigger a one-time download on first use (~2–4 minutes) and be
> instant afterward. Basic search/filter/sort works immediately.

## Hosting on a GitHub Page (static site)

The same tool can be published as a **fully static** site on GitHub Pages —
no server, no API, no backend. It ships a pre-bundled JSON snapshot of the
data, so everything runs in the browser.

### 1. Generate the static bundle

```bash
python3 app.py --prefetch     # (once) downloads & caches plant data
python3 generate_static.py    # writes trimmed JSON into docs/data/
```

Or use the one-command helper (recommended):

```bash
./deploy.sh            # ensure cache + regenerate bundle
./deploy.sh --commit   # …and also create a git commit
```

### 2. Enable GitHub Pages

In the repo, go to **Settings → Pages** and set **Source** to
**"Deploy from a branch"** → branch **`main`** → folder **`/docs`**.

The site is then available at `https://<user>.github.io/<repo>/`.

### What's static

- `docs/index.html` — the search/filter/sort UI (all logic in the browser)
- `docs/static.js` — client-side filter/sort engine
- `docs/data/plants.json` — the full catalog + data points (~2 MB)
- `docs/data/facets.json`, `docs/data/locale.json` — filter options & location

> The committed data contains **no personal information** — only the public
> USDA plant data and a generic location label ("Hillsdale County, Michigan").
> To refresh the snapshot, re-run `generate_static.py` and commit.

## API

Base URL: `http://127.0.0.1:8000`

### Endpoints

| Method & path | Description |
|---------------|-------------|
| `GET /api/health` | Status + catalog size |
| `GET /api/locale` | The configured property/location + USDA zone |
| `GET /api/plants` | List plants (supports `q`, `family`, `growth_habit`, `duration`, `native`, `min_temperature_f`, `moisture_use`, `shade_tolerance`, `sort_by`, `sort_dir`, `limit`) |
| `POST /api/plants/search` | Same filters, via JSON body; returns `{total, offset, count, results}` |
| `GET /api/plants/{symbol}` | Full plant detail including `data_points` |
| `GET /api/facets` | Available filter options |
| `GET /api/reference/datapoints` | Data-point reference |
| `GET /api/weather` | Current weather + 10-day forecast snapshot (powers `planting_viability`) |

### Examples

```bash
# Search for maples
curl "http://127.0.0.1:8000/api/plants/search?q=maple"

# Native trees that survive a 5b winter (min temp -15°F)
curl "http://127.0.0.1:8000/api/plants/search?native=true&growth_habit=Tree&min_temperature_f=-15"

# Shade-tolerant plants
curl "http://127.0.0.1:8000/api/plants/search?shade_tolerance=Tolerant"

# Get sugar maple data points (temperature, moisture, sunlight, seasonality)
curl "http://127.0.0.1:8000/api/plants/ACSA3"
```

The `data_points` object (e.g. `temperature_min_f`, `shade_tolerance`,
`bloom_period`) is the programmatic interface for tool-calling specific values.

## AI agents (MCP)

The tool can also be connected directly to AI agents (Claude Desktop, Cursor,
Codex, etc.) via the **Model Context Protocol**, so John can ask an agent
*“what should I plant”* and *“how do I care for X”* and get answers grounded in
his property and the plant data.

- **`mcp_server.py`** — a zero-dependency MCP server (stdio, stdlib only) that
  exposes four tools: `garden_info`, `search_plants`, `get_plant`, and
  `list_data_points`.
- **`AGENTS.md`** — the agent instructions/context: property facts (zone 5b/6a,
  -15°F winter low, ~140–160 frost-free days), the workflow for planting
  recommendations, and how to turn data points into care & maintenance advice.
- **`mcp/README.md`** — how to run it and connect it to Claude Desktop, Cursor,
  and other MCP clients (with config snippets).

```bash
python3 mcp_server.py --prefetch   # one-time: cache all data (instant answers)
python3 mcp_server.py              # then point an MCP client at this script
```

## Project layout

```
app.py              # HTTP server + REST API (stdlib only)
mcp_server.py       # MCP server for AI agents (stdlib only, stdio)
AGENTS.md           # agent instructions/context (planting + care guidance)
mcp/                # MCP connection docs & config examples
  README.md
usda_client.py      # USDA API client (stdlib only)
plant_engine.py     # data model + search/filter/sort engine + data-point guide
generate_static.py  # builds the static data bundle for GitHub Pages
deploy.sh           # one-command refresh: cache → bundle → (optional) commit
config.json         # locale + server configuration
web/                # local (server-powered) browser UI
  index.html
  style.css
  app.js
docs/               # GitHub Pages static site
  index.html        # static search/filter/sort UI (no server)
  static.js         # client-side filter/sort engine
  style.css
  data/             # pre-bundled plant data (committed)
    plants.json
    facets.json
    locale.json
  .nojekyll
data/cache/         # on-disk cache (auto-populated, gitignored)
```

## Customizing the location

Edit `config.json` → `locale` to point at a different property. The USDA zone
and climate notes drive the "plants that can grow here" filters. (The committed
files intentionally contain **no street address / PII** — only a general
location label and USDA zone.)

---

Data courtesy of the **USDA PLANTS Database**, U.S. Department of Agriculture,
Natural Resources Conservation Service. This tool is for personal/educational use.
