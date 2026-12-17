"""Generate a static, client-side data bundle for the GitHub Page.

Reads the local on-disk cache (produced by `python3 app.py --prefetch`) and
writes trimmed JSON files to `docs/data/`:

  - plants.json   : one record per plant (id, symbol, names, family, native,
                    growth habits, durations, and the curated data points)
  - facets.json   : filter options (families, habits, durations, moisture, shade)
  - locale.json   : sanitized locale info (no street address / PII)

The bundle contains NO personal information — only public USDA plant data.

Usage:
    python3 generate_static.py
"""

from __future__ import annotations

import json
import os
from html import unescape

from plant_engine import DATA_POINT_KEYS

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(HERE, "data", "cache")
OUT_DIR = os.path.join(HERE, "docs", "data")
CONFIG_PATH = os.path.join(HERE, "config.json")

with open(CONFIG_PATH, "r", encoding="utf-8") as _f:
    _CONFIG = json.load(_f)
IMAGE_LIBRARY_URL = _CONFIG["usda_api"]["image_library_url"].rstrip("/")


def _strip_html(value):
    if not value:
        return value
    return unescape(value).replace("<i>", "").replace("</i>", "").replace("<I>", "").replace("</I>", "")


def _load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _build_plants() -> list:
    catalog = _load(os.path.join(CACHE_DIR, "catalog.json"))
    records = []
    missing = 0
    for item in catalog:
        symbol = item["symbol"]
        plant_id = item["id"]
        record = {
            "id": plant_id,
            "symbol": symbol,
            "common_name": item.get("commonName"),
            "scientific_name": _strip_html(item.get("scientificName")),
            "family": item.get("familyName"),
            "image_count": item.get("imageCount") or 0,
        }

        # Profile (native status, growth habits, durations, profile image)
        record["profile_image_url"] = None
        prof_path = os.path.join(CACHE_DIR, "profile", f"{symbol}.json")
        if os.path.exists(prof_path):
            prof = _load(prof_path)
            statuses = prof.get("NativeStatuses") or []
            record["native_status"] = [s.get("Type") for s in statuses if s.get("Status") == "N"]
            record["is_native"] = bool(record["native_status"])
            record["growth_habits"] = prof.get("GrowthHabits") or []
            record["durations"] = prof.get("Durations") or []
            filename = prof.get("ProfileImageFilename")
            if filename:
                record["profile_image_url"] = f"{IMAGE_LIBRARY_URL}/standard/{filename}"
        else:
            record["native_status"] = []
            record["is_native"] = False
            record["growth_habits"] = []
            record["durations"] = []

        # Characteristics -> curated data points
        char_path = os.path.join(CACHE_DIR, "characteristics", f"{symbol}.json")
        data_points = {}
        if os.path.exists(char_path):
            chars = _load(char_path)
            char_map = {c["PlantCharacteristicName"]: c["PlantCharacteristicValue"] for c in chars}
            for key, usda_name in DATA_POINT_KEYS.items():
                data_points[key] = char_map.get(usda_name)
        else:
            missing += 1
        record["data_points"] = data_points

        records.append(record)

    if missing:
        print(f"  warn: {missing} plants missing characteristics cache (data_points = nulls)")
    return records


def _build_facets(plants: list) -> dict:
    families = sorted({p["family"] for p in plants if p["family"]})
    habits = sorted({h for p in plants for h in p["growth_habits"]})
    durations = sorted({d for p in plants for d in p["durations"]})
    return {
        "families": families,
        "growth_habits": habits,
        "durations": durations,
        "moisture_use": ["Low", "Medium", "High"],
        "shade_tolerance": ["Low", "Medium", "High"],
        "sort_fields": ["common_name", "scientific_name", "family", "symbol"],
        "data_point_keys": list(DATA_POINT_KEYS.keys()),
    }


def _build_locale() -> dict:
    return _CONFIG["locale"]


def main():
    os.makedirs(OUT_DIR, exist_ok=True)

    print("Building static bundle from cache...")
    plants = _build_plants()
    facets = _build_facets(plants)
    locale = _build_locale()

    paths = {
        "plants.json": plants,
        "facets.json": facets,
        "locale.json": locale,
    }
    for name, obj in paths.items():
        out = os.path.join(OUT_DIR, name)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(obj, f, separators=(",", ":") if name == "plants.json" else None)
        size = os.path.getsize(out)
        print(f"  wrote {name}: {len(obj) if isinstance(obj, list) else 'object'} entries, {size/1024:.0f} KB")

    total = sum(os.path.getsize(os.path.join(OUT_DIR, n)) for n in paths)
    print(f"\nDone. Total bundle size: {total/1024:.0f} KB")
    print(f"Output directory: {OUT_DIR}")


if __name__ == "__main__":
    main()
