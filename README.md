# 🌱 Garden Tool

**A secret santa gift** — a searchable, filterable, sortable tool to learn which
plants will grow on your property, with an API for querying specific
growing-condition data points (temperature, moisture, sunlight, seasonality, and more).

Built for: **11780 Grass Lake Rd, Hillsdale, MI 49242** (USDA Hardiness Zone **5b / 6a**).

---

## What it does

- **Search & filter** a catalog of **2,186 plants** by name, family, growth habit
  (tree/shrub/forb/vine…), lifecycle (annual/perennial/biennial), and
  **native status**.
- **Growing-condition filters** — find plants that survive Hillsdale winters
  (minimum temperature), match a moisture level, or a shade tolerance.
- **Sort** by common name, scientific name, family, or symbol.
- **Learn** — every plant has a rich profile with 20+ curated "data points"
  (see below), plus a link to its full USDA profile.
- **REST API** — query any plant's data points programmatically.

## Data source

All data comes from the **USDA PLANTS Database** — the U.S. Department of
Agriculture's (Natural Resources Conservation Service) authoritative plant
database. It is public, credible, and government-maintained.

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

## Project layout

```
app.py              # HTTP server + REST API (stdlib only)
usda_client.py      # USDA API client (stdlib only)
plant_engine.py     # data model + search/filter/sort engine
config.json         # locale + server configuration
web/                # the browser UI (HTML/CSS/JS)
  index.html
  style.css
  app.js
data/cache/         # on-disk cache (auto-populated, gitignored)
```

## Customizing the location

Edit `config.json` → `locale` to point at a different property. The USDA zone
and climate notes drive the "plants that can grow here" filters.

---

Data courtesy of the **USDA PLANTS Database**, U.S. Department of Agriculture,
Natural Resources Conservation Service. This tool is for personal/educational use.
