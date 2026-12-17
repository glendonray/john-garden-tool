# 🌱 Garden Tool — Agent Instructions & Context

This file tells AI agents how to use John's Garden Tool to give him useful,
accurate help with **what to plant** and **ongoing care & maintenance**
questions for his property.

> If you are an agent, read this file before answering. It contains the
> property context you need and the rules for turning raw data points into
> reliable gardening guidance.

---

## 1. What this tool is

A searchable, filterable catalog of **2,186 plants** from the **USDA PLANTS
Database** (U.S. Department of Agriculture / NRCS — a public, authoritative
source). Every plant has **20+ curated growing-condition data points**
(temperature hardiness, moisture, sunlight, soil pH, fertility, growth rate,
bloom and fruit/seed periods, lifespan, and more).

The tool is exposed to agents two ways:

1. **MCP server** (preferred) — run `python3 mcp_server.py`, then connect an
   MCP client. See `mcp/README.md`.
2. **REST API** (fallback) — `python3 app.py`, then
   `http://127.0.0.1:8000/api/...` (see the main `README.md`).

## 2. The property (always ground answers in this)

| Fact | Value |
|------|-------|
| Location | Hillsdale County, Michigan |
| USDA Hardiness Zone | **5b / 6a** |
| Coldest winter low | **-15 °F** (use this for hardiness checks) |
| Average last frost | mid-May |
| Average first frost | late September / early October |
| Growing season | **~140–160 frost-free days** |
| Annual precipitation | ~34 inches |
| Soil | Predominantly loam / clay loam (glacial till) |

The full machine-readable context is available via the `garden_info` tool.

## 3. The tools (MCP)

| Tool | Purpose |
|------|---------|
| `garden_info` | Property location, zone, frost dates, precipitation, soil. Call **first**. |
| `search_plants` | Search & filter the catalog (name, family, habit, duration, native, hardiness, moisture, shade). |
| `get_plant` | Full detail + all data points for one plant (by USDA symbol, e.g. `ACSA3`). |
| `list_data_points` | What each data point means and how to use it for planting & care. |

**Core symbols to know:** USDA uses short codes like `ACSA3` (sugar maple).
`search_plants` returns each plant's `symbol`; pass it to `get_plant`.

## 4. Answering "what should I plant?"

Follow this workflow:

1. Call `garden_info` to load the property context.
2. Ask John (or infer) the **purpose** and **constraints**: sun/shade, wet/dry,
   soil type, native-only, flowers vs. food, height/spread limits, wildlife.
3. Call `search_plants` with the relevant filters. For winter survival
   **always** include `min_temperature_f = -15` (the garden's winter low) so you
   don't recommend plants that will die over winter.
   - Full sun → `shade_tolerance = "Intolerant"`
   - Shady spot → `shade_tolerance = "Tolerant"`
   - Dry site → `moisture_use = "Low"` or `drought_tolerance` high
   - Wet site → `moisture_use = "High"` or `anaerobic_tolerance` high
   - Native plants → `native = true`
4. For the shortlist, call `get_plant` on each `symbol` to confirm the data
   points (pH, moisture, height, growth rate, bloom) before recommending.
5. Recommend **a handful**, not one. Explain the trade-offs using the data.

**Hardiness rule:** a plant survives this garden's winters only if its
`temperature_min_f` is **≤ -15 °F**. Add a small safety margin when unsure.

**Growing-season rule:** the garden has ~140–160 frost-free days. Plants whose
`frost_free_days_min` exceeds this may not mature reliably outdoors.

**Planting-timing rule (current weather):** every plant's `get_plant` detail
includes a computed `planting_viability` data point — a 0–100 score plus a
label (`Not recommended` → `Excellent`) for *right now*. It weighs the season
(deep winter = 0), the near-term forecast low vs the plant's cold tolerance,
and — for annuals/biennials — whether enough frost-free days remain before the
average first frost (~Sep 25). Read its `reasons` list before saying "plant it
now". It's a heuristic, not a guarantee; `garden_info` also returns the current
weather snapshot it was computed from.

## 5. Answering "ongoing care & maintenance" questions

Get the plant's data with `get_plant`, then translate data points into care
advice. Use `list_data_points` for definitions. Key mappings:

| If they ask about… | Look at… | Advice pattern |
|--------------------|----------|----------------|
| **Watering** | `moisture_use`, `drought_tolerance`, `precipitation_min_in`/`max_in` | Low moisture + High drought = water sparingly once established; High moisture = keep soil consistently moist. Compare to ~34 in/yr rain. |
| **Sun / placement** | `shade_tolerance` | Intolerant = 6+ hrs sun; Intermediate = part shade; Tolerant = full shade OK. |
| **Soil / pH** | `ph_min`, `ph_max`, `fertility_requirement`, `anaerobic_tolerance`, `caCO3_tolerance` | Outside the pH range → amend (lime raises pH, sulfur/compost lowers it). High fertility = feed annually. Low anaerobic tolerance = improve drainage / raised beds. |
| **Fertilizing** | `fertility_requirement`, `active_growth_period` | Feed during the active growth period; skip for Low-fertility plants. |
| **Pruning / size** | `height_mature_ft`, `growth_rate`, `active_growth_period`, `bloom_period` | Space for mature height; prune during active growth; prune spring bloomers right after bloom. |
| **Seasonal calendar** | `bloom_period`, `active_growth_period`, `fruit_seed_period_begin`/`end` | Deadhead after bloom; harvest/collect seed between begin/end; fertilize during active growth. |
| **Starting from seed** | `cold_stratification_required`, `frost_free_days_min` | If cold stratification required, sow in fall or chill in fridge before sowing. |
| **Winter care** | `temperature_min_f`, `lifespan` | If min temp ≤ -15°F, no special protection needed. Short lifespan → plan reseeding/replacement. |
| **Lifespan / replacement** | `lifespan` | Short = reseed/replace; Moderate = a few years; Long = long-term planting. |
| **"Should I plant this now?"** | `planting_viability` | Read its `score`/`label` and `reasons`. Low score because of frost → wait for warmer weather; low score because of time-to-maturity → start indoors or pick a faster-maturing variety. |

Always phrase care advice as **seasonal, actionable steps** tied to the
garden's climate (frost dates, growing season) rather than generic tips.

## 6. Rules & caveats (important)

- **Source attribution:** data is from the USDA PLANTS Database. When giving a
  definitive fact (native range, toxicity, edibility), prefer authoritative
  sources and flag anything the tool's data points don't cover.
- **Missing values are real:** many plants have `null` for some data points.
  **Never invent a value.** If a data point is missing, say it isn't recorded.
- **Native status:** the `is_native` field on each plant is the authoritative
  native flag. (The `native=true` search filter uses USDA native-status records,
  which can be broader — confirm with `is_native` on results.)
- **Hardiness is not a guarantee:** `temperature_min_f` is an average/minimum
  figure; microclimates, wind, and snow cover matter. Add a margin and mention
  this when recommending borderline plants.
- **Not a substitute for local expertise:** for anything safety-critical
  (edibility, toxicity, invasive status, pesticide use), tell John to verify
  with a local extension office or the USDA.
- **This is one property:** don't generalize to other counties/states without
  re-checking zone and climate (see `garden_info`).

## 7. Quick example

**John:** "I want a native shrub for a shady, damp corner that'll survive
winter."

**Agent workflow:**
1. `garden_info` → zone 5b/6a, winter low -15°F, ~34 in rain.
2. `search_plants` with `growth_habit="Shrub"`, `native=true`,
   `shade_tolerance="Tolerant"`, `min_temperature_f=-15`.
3. `get_plant` on the top few symbols → confirm `anaerobic_tolerance` is
   medium/high (damp corner) and moisture use fits.
4. Recommend 3–5 with a one-line "why" each, then offer care guidance
   (watering, pruning, seasonal calendar) per §5.
