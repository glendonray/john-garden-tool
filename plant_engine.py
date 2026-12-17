"""Plant data model and search/filter/sort engine.

Builds rich Plant objects by joining:
  - the USDA characteristics-searchable catalog (id, symbol, names, family)
  - the per-plant profile (native status, growth habit, duration, distribution)
  - the per-plant characteristics (temperature, moisture, sunlight, seasonality, etc.)

All filtering is done locally against a cached catalog; profile/characteristic
details are fetched (and cached) lazily per plant.
"""

from __future__ import annotations

import json
import os
import threading
from html import unescape
from typing import Any, Dict, List, Optional

from usda_client import USDAClient

CACHE_DIR = os.path.join(os.path.dirname(__file__), "data", "cache")


def _strip_html(value: Optional[str]) -> Optional[str]:
    """Remove <i> tags etc. from USDA scientific names."""
    if not value:
        return value
    return unescape(value).replace("<i>", "").replace("</i>", "").replace("<I>", "").replace("</I>", "")


# The characteristics we surface as "data points" for the API.
# Each maps to the exact USDA characteristic name string.
DATA_POINT_KEYS = {
    "temperature_min_f": "Temperature, Minimum (°F)",
    "frost_free_days_min": "Frost Free Days, Minimum",
    "precipitation_min_in": "Precipitation, Minimum",
    "precipitation_max_in": "Precipitation, Maximum",
    "moisture_use": "Moisture Use",
    "drought_tolerance": "Drought Tolerance",
    "shade_tolerance": "Shade Tolerance",
    "ph_min": "pH, Minimum",
    "ph_max": "pH, Maximum",
    "salinity_tolerance": "Salinity Tolerance",
    "fire_tolerance": "Fire Tolerance",
    "fertility_requirement": "Fertility Requirement",
    "caCO3_tolerance": "CaCO3 Tolerance",
    "anaerobic_tolerance": "Anaerobic Tolerance",
    "cold_stratification_required": "Cold Stratification Required",
    "growth_rate": "Growth Rate",
    "height_mature_ft": "Height, Mature (feet)",
    "active_growth_period": "Active Growth Period",
    "bloom_period": "Bloom Period",
    "fruit_seed_period_begin": "Fruit/Seed Period Begin",
    "fruit_seed_period_end": "Fruit/Seed Period End",
    "flower_color": "Flower Color",
    "foliage_color": "Foliage Color",
    "lifespan": "Lifespan",
}


class Plant:
    """A single plant with joined catalog + profile + characteristics data."""

    def __init__(self, raw: Dict[str, Any]):
        self.id = raw.get("id")
        self.symbol = raw.get("symbol")
        self.scientific_name = _strip_html(raw.get("scientificName")) or raw.get("scientificName")
        self.common_name = raw.get("commonName")
        self.family = raw.get("familyName")
        self.image_count = raw.get("imageCount", 0)
        self.accepted_symbol = raw.get("acceptedSymbol")
        self._profile: Optional[Dict[str, Any]] = None
        self._characteristics: Optional[List[Dict[str, Any]]] = None
        self._char_map: Optional[Dict[str, str]] = None

    # ---- lazy loaders (with disk cache) ----

    def _cache_path(self, kind: str) -> str:
        return os.path.join(CACHE_DIR, kind, f"{self.symbol}.json")

    def _read_cache(self, kind: str):
        p = self._cache_path(kind)
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                return None
        return None

    def _write_cache(self, kind: str, data) -> None:
        os.makedirs(os.path.dirname(self._cache_path(kind)), exist_ok=True)
        try:
            with open(self._cache_path(kind), "w", encoding="utf-8") as f:
                json.dump(data, f)
        except OSError:
            pass

    def load_profile(self, client: USDAClient) -> None:
        if self._profile is not None:
            return
        cached = self._read_cache("profile")
        if cached is not None:
            self._profile = cached
            return
        self._profile = client.profile(self.symbol) or {}
        if self._profile:
            self._write_cache("profile", self._profile)

    def load_characteristics(self, client: USDAClient) -> None:
        if self._char_map is not None:
            return
        cached = self._read_cache("characteristics")
        if cached is not None:
            self._characteristics = cached
        else:
            self._characteristics = client.characteristics(self.id)
            if not isinstance(self._characteristics, list):
                self._characteristics = []
            self._write_cache("characteristics", self._characteristics)
        self._char_map = {
            c["PlantCharacteristicName"]: c["PlantCharacteristicValue"]
            for c in self._characteristics
        }

    # ---- derived accessors (all safe if not loaded) ----

    @property
    def native_status(self) -> Optional[List[str]]:
        p = self._profile or {}
        statuses = p.get("NativeStatuses") or []
        return [s.get("Type") for s in statuses if s.get("Status") == "N"]

    @property
    def is_native_to_usa(self) -> bool:
        return bool(self.native_status)

    @property
    def growth_habits(self) -> List[str]:
        return (self._profile or {}).get("GrowthHabits") or []

    @property
    def durations(self) -> List[str]:
        return (self._profile or {}).get("Durations") or []

    def char(self, name: str) -> Optional[str]:
        """Get a characteristic value by its USDA name."""
        return self._char_map.get(name) if self._char_map is not None else None

    def data_points(self, client: USDAClient) -> Dict[str, Any]:
        """Return the curated data-point dict used by the API."""
        if self._char_map is None:
            self.load_characteristics(client)
        dp: Dict[str, Any] = {}
        for key, usda_name in DATA_POINT_KEYS.items():
            dp[key] = self.char(usda_name)
        return dp

    def to_summary(self, client: Optional[USDAClient] = None, enrich: bool = False) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "id": self.id,
            "symbol": self.symbol,
            "common_name": self.common_name,
            "scientific_name": self.scientific_name,
            "family": self.family,
            "image_count": self.image_count,
        }
        if enrich and client is not None:
            self.load_profile(client)
        if self._profile is not None:
            out["native_status"] = self.native_status
            out["is_native"] = self.is_native_to_usa
            out["growth_habits"] = self.growth_habits
            out["durations"] = self.durations
        return out

    def to_detail(self, client: USDAClient) -> Dict[str, Any]:
        self.load_profile(client)
        self.load_characteristics(client)
        out = self.to_summary(client, enrich=True)
        out["native_status"] = self.native_status
        out["is_native"] = self.is_native_to_usa
        out["growth_habits"] = self.growth_habits
        out["durations"] = self.durations
        out["data_points"] = self.data_points(client)
        out["all_characteristics"] = {
            c["PlantCharacteristicName"]: c["PlantCharacteristicValue"]
            for c in (self._characteristics or [])
        }
        out["source"] = {
            "name": "USDA PLANTS Database",
            "url": "https://plants.usda.gov",
            "profile_url": f"https://plants.usda.gov/home/plantProfile?symbol={self.symbol}",
        }
        return out


class PlantEngine:
    """Loads the catalog, caches to disk, and provides search/filter/sort."""

    def __init__(self, client: USDAClient, locale: Dict[str, Any]):
        self.client = client
        self.locale = locale
        self.plants: List[Plant] = []
        self._by_symbol: Dict[str, Plant] = {}
        self._lock = threading.Lock()
        self._catalog_path = os.path.join(CACHE_DIR, "catalog.json")

    # ---- catalog loading + caching ----

    def load_catalog(self, refresh: bool = False) -> List[Plant]:
        with self._lock:
            if self.plants and not refresh:
                return self.plants
            os.makedirs(CACHE_DIR, exist_ok=True)
            raw = None
            if not refresh and os.path.exists(self._catalog_path):
                try:
                    with open(self._catalog_path, "r", encoding="utf-8") as f:
                        raw = json.load(f)
                except (json.JSONDecodeError, OSError):
                    raw = None
            if raw is None:
                raw = self.client.all_plants()
                if raw:
                    with open(self._catalog_path, "w", encoding="utf-8") as f:
                        json.dump(raw, f)
            self.plants = [Plant(r) for r in raw]
            self._by_symbol = {p.symbol: p for p in self.plants}
            return self.plants

    def by_symbol(self, symbol: str) -> Optional[Plant]:
        return self._by_symbol.get(symbol)

    # ---- search / filter / sort ----

    def _ensure_characteristics(self) -> None:
        """If any plant lacks cached characteristics, prefetch them (one-time)."""
        missing = [p for p in self.plants if p._char_map is None]
        if missing:
            print(f"Building characteristics cache for {len(missing)} plants (one-time)...")
            self.prefetch_all(workers=16)

    def query(
        self,
        q: Optional[str] = None,
        family: Optional[str] = None,
        growth_habit: Optional[str] = None,
        duration: Optional[str] = None,
        native: Optional[bool] = None,
        min_temperature_f: Optional[float] = None,
        moisture_use: Optional[str] = None,
        shade_tolerance: Optional[str] = None,
        sort_by: str = "common_name",
        sort_dir: str = "asc",
    ) -> List[Plant]:
        # Characteristic filters require the full characteristics cache.
        if min_temperature_f is not None or moisture_use or shade_tolerance:
            self._ensure_characteristics()

        results = list(self.plants)

        if q:
            needle = q.lower()
            results = [
                p for p in results
                if needle in (p.common_name or "").lower()
                or needle in (p.scientific_name or "").lower()
                or needle in (p.symbol or "").lower()
                or needle in (p.family or "").lower()
            ]
        if family:
            results = [p for p in results if (p.family or "").lower() == family.lower()]
        if growth_habit:
            gh = growth_habit.lower()
            # Need profile to know growth habit; fetch lazily.
            results = [
                p for p in results
                if any(gh in h.lower() for h in self._profile_for(p).get("GrowthHabits") or [])
            ]
        if duration:
            dur = duration.lower()
            results = [
                p for p in results
                if any(dur in d.lower() for d in self._profile_for(p).get("Durations") or [])
            ]
        if native is not None:
            results = [
                p for p in results
                if (bool(self._profile_for(p).get("NativeStatuses")) == native)
            ]

        # Characteristic-based filters need lazy characteristic load.
        if min_temperature_f is not None:
            results = [p for p in results if self._meets_min_temp(p, min_temperature_f)]
        if moisture_use:
            mu = moisture_use.lower()
            results = [p for p in results if (self._char_for(p, "Moisture Use") or "").lower() == mu]
        if shade_tolerance:
            st = shade_tolerance.lower()
            results = [p for p in results if (self._char_for(p, "Shade Tolerance") or "").lower() == st]

        # Sort
        reverse = (sort_dir == "desc")
        key = sort_by or "common_name"

        def sort_value(p: Plant) -> Any:
            if key == "scientific_name":
                return (p.scientific_name or "").lower()
            if key == "family":
                return (p.family or "").lower()
            if key == "symbol":
                return (p.symbol or "").lower()
            return (p.common_name or p.scientific_name or "").lower()

        results.sort(key=sort_value, reverse=reverse)
        return results

    # ---- lazy helpers for filter evaluation ----

    def _profile_for(self, p: Plant) -> Dict[str, Any]:
        if p._profile is None:
            p.load_profile(self.client)
        return p._profile or {}

    def _char_for(self, p: Plant, name: str) -> Optional[str]:
        if p._char_map is None:
            p.load_characteristics(self.client)
        return p.char(name)

    def _meets_min_temp(self, p: Plant, min_temp: float) -> bool:
        val = self._char_for(p, "Temperature, Minimum (°F)")
        if val is None:
            return False
        try:
            return float(val) <= min_temp
        except ValueError:
            return False

    # ---- facet generation (for the UI's filter dropdowns) ----

    def unique_families(self) -> List[str]:
        families = sorted({p.family for p in self.plants if p.family})
        return families

    def unique_growth_habits(self) -> List[str]:
        return sorted({h for h in self.client.growth_habits() if isinstance(h, str)})

    def unique_durations(self) -> List[str]:
        return sorted({d for d in self.client.durations() if isinstance(d, str)})

    # ---- bulk prefetch (download + cache all profiles & characteristics) ----

    def prefetch_all(self, workers: int = 16, progress: bool = True) -> None:
        """Download and cache every plant's profile + characteristics.

        This is a one-time operation (~2-4 min) that makes all filters
        (temperature, moisture, sunlight, native, growth habit, etc.) instant
        and fully offline-capable afterward.
        """
        if not self.plants:
            self.load_catalog()
        from concurrent.futures import ThreadPoolExecutor, as_completed

        todo = [p for p in self.plants if p._profile is None or p._char_map is None]
        if not todo:
            print("All data already cached.")
            return
        total = len(self.plants)
        done = 0

        def fetch(plant: Plant):
            plant.load_profile(self.client)
            plant.load_characteristics(self.client)
            return plant

        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = {ex.submit(fetch, p): p for p in self.plants}
            for fut in as_completed(futures):
                done += 1
                if progress and done % 100 == 0:
                    print(f"  prefetched {done}/{total} plants...")
        print(f"Prefetch complete: {total} plants cached.")
