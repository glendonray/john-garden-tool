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
import sys
import threading
from html import unescape
from typing import Any, Dict, List, Optional

from usda_client import USDAClient
from weather_client import WeatherClient
from viability import compute_planting_viability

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


# Machine-readable guide for each data point: what it means, its possible
# values, and how an agent should use it for planting vs. ongoing care advice.
# Consumed by the MCP server (list_data_points) and the REST reference endpoint.
DATA_POINT_GUIDE = {
    "temperature_min_f": {
        "usda_name": "Temperature, Minimum (°F)",
        "meaning": "Coldest winter temperature the plant can survive.",
        "values": "degrees Fahrenheit (lower = hardier)",
        "planting_use": "Compare to this garden's winter low of -15°F (zone 5b/6a). A plant survives here if its value <= -15.",
        "care_use": "Winter hardiness — no special winter protection is needed if the value is <= -15°F.",
    },
    "frost_free_days_min": {
        "usda_name": "Frost Free Days, Minimum",
        "meaning": "Minimum frost-free days the plant needs to grow/mature.",
        "values": "days",
        "planting_use": "Compare to Hillsdale County's ~140-160 frost-free days per year.",
        "care_use": "Season length — plants needing more frost-free days may need to be started indoors early.",
    },
    "precipitation_min_in": {
        "usda_name": "Precipitation, Minimum",
        "meaning": "Low end of the annual precipitation range the plant prefers.",
        "values": "inches/year",
        "planting_use": "Compare to this garden's ~34 inches of annual precipitation.",
        "care_use": "If the garden is drier than this, plan supplemental watering.",
    },
    "precipitation_max_in": {
        "usda_name": "Precipitation, Maximum",
        "meaning": "High end of the annual precipitation range the plant prefers.",
        "values": "inches/year",
        "planting_use": "Compare to this garden's ~34 inches of annual precipitation.",
        "care_use": "If the garden is wetter than this, ensure good drainage.",
    },
    "moisture_use": {
        "usda_name": "Moisture Use",
        "meaning": "How much water the plant needs.",
        "values": "Low / Medium / High",
        "planting_use": "Match to the site's wetness and the owner's willingness to water.",
        "care_use": "Watering schedule: Low = water sparingly once established; Medium = regular water; High = keep soil consistently moist.",
    },
    "drought_tolerance": {
        "usda_name": "Drought Tolerance",
        "meaning": "How well the plant withstands dry spells.",
        "values": "None / Low / Medium / High",
        "planting_use": "Prefer High for low-maintenance or dry sites.",
        "care_use": "Higher = more forgiving if a watering is missed; lower = keep on a watering schedule.",
    },
    "shade_tolerance": {
        "usda_name": "Shade Tolerance",
        "meaning": "How much shade the plant can handle.",
        "values": "Intolerant / Intermediate / Tolerant",
        "planting_use": "Intolerant = full sun; Intermediate = part shade; Tolerant = full shade is OK.",
        "care_use": "Sun placement — put full-sun (Intolerant) plants where they get 6+ hours of sun.",
    },
    "ph_min": {
        "usda_name": "pH, Minimum",
        "meaning": "Lowest soil pH the plant tolerates.",
        "values": "pH units (7 = neutral, below = acidic)",
        "planting_use": "Match to the site's soil pH; this garden is mostly loam/clay loam.",
        "care_use": "If soil is more acidic than this, raise pH with lime.",
    },
    "ph_max": {
        "usda_name": "pH, Maximum",
        "meaning": "Highest soil pH the plant tolerates.",
        "values": "pH units (7 = neutral, above = alkaline)",
        "planting_use": "Match to the site's soil pH.",
        "care_use": "If soil is more alkaline than this, lower pH with sulfur or compost.",
    },
    "salinity_tolerance": {
        "usda_name": "Salinity Tolerance",
        "meaning": "Tolerance of salty soil (e.g., near roads or ice-melt runoff).",
        "values": "None / Low / Medium / High",
        "planting_use": "Prefer tolerant plants near driveways/roads.",
        "care_use": "Avoid salt-sensitive plants near de-icing salt.",
    },
    "fire_tolerance": {
        "usda_name": "Fire Tolerance",
        "meaning": "Tolerance of fire; rarely relevant for a home garden.",
        "values": "None / Low / Medium / High",
        "planting_use": "Not usually needed for home planting decisions.",
        "care_use": "Not usually needed for routine care.",
    },
    "fertility_requirement": {
        "usda_name": "Fertility Requirement",
        "meaning": "How nutrient-rich the soil should be.",
        "values": "Low / Medium / High",
        "planting_use": "Low = poor soil is fine; High = amend with compost/fertilizer.",
        "care_use": "Fertilizing: High = feed annually with compost or balanced fertilizer; Low = little/no feeding needed.",
    },
    "caCO3_tolerance": {
        "usda_name": "CaCO3 Tolerance",
        "meaning": "Tolerance of calcium carbonate (lime/alkaline) soils.",
        "values": "None / Low / Medium / High",
        "planting_use": "Relevant if the soil is known to be alkaline.",
        "care_use": "Low tolerance = avoid liming near this plant.",
    },
    "anaerobic_tolerance": {
        "usda_name": "Anaerobic Tolerance",
        "meaning": "Tolerance of waterlogged / poorly drained soil.",
        "values": "None / Low / Medium / High",
        "planting_use": "High = OK for wet spots; Low = needs well-drained soil.",
        "care_use": "Drainage — for Low-tolerance plants, amend soil or use raised beds in wet areas.",
    },
    "cold_stratification_required": {
        "usda_name": "Cold Stratification Required",
        "meaning": "Whether seeds need a cold, moist period to germinate.",
        "values": "Yes / No",
        "planting_use": "If Yes, sow outdoors in fall or cold-stratify before spring sowing.",
        "care_use": "Seed starting — chill seeds in a moist medium in the fridge for the required period before sowing.",
    },
    "growth_rate": {
        "usda_name": "Growth Rate",
        "meaning": "How fast the plant grows.",
        "values": "Slow / Moderate / Rapid",
        "planting_use": "Rapid = quick cover/privacy; Slow = patient establishment.",
        "care_use": "Pruning/expectations — Rapid growers may need more frequent pruning; Slow growers need patience.",
    },
    "height_mature_ft": {
        "usda_name": "Height, Mature (feet)",
        "meaning": "Mature height.",
        "values": "feet",
        "planting_use": "Use for spacing and placement (don't plant tall species under power lines or in front of windows).",
        "care_use": "Spacing/pruning — plan space for the mature size to avoid over-pruning later.",
    },
    "active_growth_period": {
        "usda_name": "Active Growth Period",
        "meaning": "Season(s) when the plant actively grows.",
        "values": "Spring / Summer / Fall (or combinations)",
        "planting_use": "Informational — tells you when it will put on growth.",
        "care_use": "Seasonal timing — fertilize and prune during the active growth period.",
    },
    "bloom_period": {
        "usda_name": "Bloom Period",
        "meaning": "Season(s) when the plant flowers.",
        "values": "e.g., Spring, Summer, Fall",
        "planting_use": "Plan for season-long color by mixing bloom periods.",
        "care_use": "Deadhead after bloom to encourage rebloom; prune right after flowering for spring bloomers.",
    },
    "fruit_seed_period_begin": {
        "usda_name": "Fruit/Seed Period Begin",
        "meaning": "When fruit/seed production begins.",
        "values": "e.g., Spring, Summer, Fall",
        "planting_use": "Informational.",
        "care_use": "Harvest/seed-collection timing — begin checking for ripe fruit or seed.",
    },
    "fruit_seed_period_end": {
        "usda_name": "Fruit/Seed Period End",
        "meaning": "When fruit/seed production ends.",
        "values": "e.g., Summer, Fall",
        "planting_use": "Informational.",
        "care_use": "Cleanup/seed-saving timing — collect seed and clean up spent fruit by this time.",
    },
    "flower_color": {
        "usda_name": "Flower Color",
        "meaning": "Flower color (appearance).",
        "values": "color name(s)",
        "planting_use": "Use for aesthetic/design decisions.",
        "care_use": "Not directly care-related.",
    },
    "foliage_color": {
        "usda_name": "Foliage Color",
        "meaning": "Foliage color (appearance).",
        "values": "color name(s)",
        "planting_use": "Use for aesthetic/design decisions.",
        "care_use": "Not directly care-related.",
    },
    "lifespan": {
        "usda_name": "Lifespan",
        "meaning": "Typical plant lifespan.",
        "values": "Short / Moderate / Long",
        "planting_use": "Short = plan to reseed/replace; Long = long-term planting.",
        "care_use": "Long-term planning — know whether to treat it as a permanent or replaceable planting.",
    },
    "planting_viability": {
        "usda_name": None,
        "meaning": (
            "A computed 0-100 score for how viable it is to plant this plant "
            "RIGHT NOW, based on current weather and this plant's growing "
            "conditions. Computed live (not stored in the USDA database)."
        ),
        "values": (
            "An object: score (0-100), label (Not recommended / Poor / Fair / "
            "Good / Excellent), reasons (list of strings), weather (the weather "
            "snapshot used), and a note. Null when weather is unavailable."
        ),
        "planting_use": (
            "Use the score and label to rank 'what can I plant right now'. "
            "It weighs the season (deep winter = 0), near-term frost risk vs the "
            "plant's cold tolerance, and — for annuals/biennials — whether enough "
            "frost-free days remain before the average first frost to mature."
        ),
        "care_use": (
            "Read the 'reasons' list for specific, actionable guidance (e.g. "
            "'frost would damage it — wait for warmer weather', or 'may not mature "
            "in time — start indoors or choose a faster-maturing variety')."
        ),
    },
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
        self._images: Optional[List[Dict[str, Any]]] = None
        self._viability: Optional[Dict[str, Any]] = None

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

    def load_images(self, client: USDAClient) -> None:
        if self._images is not None:
            return
        cached = self._read_cache("images")
        if cached is not None:
            self._images = cached
            return
        self._images = client.plant_images(self.id) or []
        if not isinstance(self._images, list):
            self._images = []
        self._write_cache("images", self._images)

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

    def profile_image_url(self, client: USDAClient) -> Optional[str]:
        """Absolute URL for the plant's standard-size profile photo (if any)."""
        filename = (self._profile or {}).get("ProfileImageFilename")
        return client.image_url(filename, size="standard") if filename else None

    def images(self, client: USDAClient) -> List[Dict[str, Any]]:
        """Normalized image gallery with absolute URLs + attribution."""
        if self._images is None:
            self.load_images(client)
        out: List[Dict[str, Any]] = []
        for img in self._images or []:
            out.append({
                "image_id": img.get("ImageID"),
                "title": img.get("Title"),
                "photographer": img.get("CommonName"),
                "copyright": bool(img.get("Copyright")),
                "institution": img.get("InstitutionName"),
                "provided_by": img.get("ProvidedBy"),
                "location": img.get("ImageLocation"),
                "date": img.get("ImageCreationDate"),
                "url": client.image_url(img.get("StandardSizeImageLibraryPath")),
                "thumbnail_url": client.image_url(img.get("ThumbnailSizeImageLibraryPath")),
                "large_url": client.image_url(img.get("LargeSizeImageLibraryPath")),
                "original_url": client.image_url(img.get("OriginalSizeImageLibraryPath")),
            })
        return out

    def char(self, name: str) -> Optional[str]:
        """Get a characteristic value by its USDA name."""
        return self._char_map.get(name) if self._char_map is not None else None

    def data_points(self, client: USDAClient, viability: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Return the curated data-point dict used by the API.

        `viability` is the optional computed `planting_viability` object (from
        `PlantEngine.viability_for`). It is omitted when None (e.g. offline).
        """
        if self._char_map is None:
            self.load_characteristics(client)
        dp: Dict[str, Any] = {}
        for key, usda_name in DATA_POINT_KEYS.items():
            dp[key] = self.char(usda_name)
        if viability is not None:
            dp["planting_viability"] = viability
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
            if client is not None:
                out["profile_image_url"] = self.profile_image_url(client)
        if self._viability is not None:
            out["planting_viability"] = self._viability
        return out

    def to_detail(self, client: USDAClient, viability: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.load_profile(client)
        self.load_characteristics(client)
        out = self.to_summary(client, enrich=True)
        out["native_status"] = self.native_status
        out["is_native"] = self.is_native_to_usa
        out["growth_habits"] = self.growth_habits
        out["durations"] = self.durations
        out["profile_image_url"] = self.profile_image_url(client)
        out["images"] = self.images(client)
        out["data_points"] = self.data_points(client, viability=viability)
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

    def __init__(self, client: USDAClient, locale: Dict[str, Any], weather_config: Optional[Dict[str, Any]] = None):
        self.client = client
        self.locale = locale
        self.plants: List[Plant] = []
        self._by_symbol: Dict[str, Plant] = {}
        self._lock = threading.Lock()
        self._catalog_path = os.path.join(CACHE_DIR, "catalog.json")
        weather_config = weather_config or {}
        self.weather = WeatherClient(
            latitude=float(locale.get("latitude") or 0),
            longitude=float(locale.get("longitude") or 0),
            forecast_days=int(weather_config.get("forecast_days", 10)),
            ttl_seconds=int(weather_config.get("cache_ttl_seconds", 1800)),
            timeout=int(weather_config.get("timeout", 8)),
        )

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

    # ---- current weather + planting viability ----

    def get_weather(self) -> Optional[Dict[str, Any]]:
        """Current weather snapshot (cached; None when offline/unavailable)."""
        return self.weather.snapshot()

    def viability_for(self, plant: Plant) -> Optional[Dict[str, Any]]:
        """Compute the `planting_viability` data point for one plant.

        Returns None when current weather is unavailable, so the data point is
        honestly absent rather than invented.
        """
        weather = self.get_weather()
        if weather is None:
            return None
        if plant._char_map is None:
            plant.load_characteristics(self.client)
        if plant._profile is None:
            plant.load_profile(self.client)
        return compute_planting_viability(
            plant.data_points(self.client),
            plant.durations,
            weather,
            self.locale,
        )

    # ---- search / filter / sort ----

    def _ensure_characteristics(self) -> None:
        """If any plant lacks cached characteristics, prefetch them (one-time)."""
        missing = [p for p in self.plants if p._char_map is None]
        if missing:
            print(f"Building characteristics cache for {len(missing)} plants (one-time)...", file=sys.stderr)
            self.prefetch_conditions(workers=16)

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
        include_viability: bool = False,
    ) -> List[Plant]:
        # Characteristic filters require the full characteristics cache.
        if min_temperature_f is not None or moisture_use or shade_tolerance:
            self._ensure_characteristics()
        # Viability inclusion needs characteristics + profiles too.
        if include_viability or sort_by == "planting_viability":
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

        if include_viability or sort_by == "planting_viability":
            self._compute_viability(results)

        # Sort
        reverse = (sort_dir == "desc")
        key = sort_by or "common_name"

        if key == "planting_viability":
            # Most viable first when descending; plants without a score sort last.
            def sort_value(p: Plant) -> Any:
                v = p._viability
                score = v.get("score") if isinstance(v, dict) else None
                if score is None:
                    return -1 if reverse else 101
                return score

            results.sort(key=sort_value, reverse=reverse)
            return results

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

    def _compute_viability(self, plants: List[Plant]) -> None:
        """Compute + attach `planting_viability` to each plant (best-effort).

        Weather is fetched once (cached). If weather is unavailable, each
        plant's `_viability` remains None so summaries omit the data point.
        """
        weather = self.get_weather()
        if weather is None:
            return
        for p in plants:
            if p._char_map is None:
                p.load_characteristics(self.client)
            if p._profile is None:
                p.load_profile(self.client)
            p._viability = compute_planting_viability(
                p.data_points(self.client),
                p.durations,
                weather,
                self.locale,
            )

    # ---- facet generation (for the UI's filter dropdowns) ----

    def unique_families(self) -> List[str]:
        families = sorted({p.family for p in self.plants if p.family})
        return families

    def unique_growth_habits(self) -> List[str]:
        return sorted({h for h in self.client.growth_habits() if isinstance(h, str)})

    def unique_durations(self) -> List[str]:
        return sorted({d for d in self.client.durations() if isinstance(d, str)})

    # ---- bulk prefetch (download + cache all profiles & characteristics) ----

    def prefetch_conditions(self, workers: int = 16, progress: bool = True) -> None:
        """Download/cache every plant's profile + characteristics (no images).

        This is the lightweight prefetch used by growing-condition filters and
        the planting-viability sort — it avoids the (slow) image-gallery
        download that `prefetch_all` performs.
        """
        if not self.plants:
            self.load_catalog()
        from concurrent.futures import ThreadPoolExecutor, as_completed

        todo = [p for p in self.plants if p._profile is None or p._char_map is None]
        if not todo:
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
                    print(f"  prefetched {done}/{total} plants...", file=sys.stderr)
        print(f"Prefetch complete: {total} plants cached (profiles + characteristics).", file=sys.stderr)

    def prefetch_all(self, workers: int = 16, progress: bool = True) -> None:
        """Download and cache every plant's profile + characteristics.

        This is a one-time operation (~2-4 min) that makes all filters
        (temperature, moisture, sunlight, native, growth habit, etc.) instant
        and fully offline-capable afterward.
        """
        if not self.plants:
            self.load_catalog()
        from concurrent.futures import ThreadPoolExecutor, as_completed

        todo = [p for p in self.plants if p._profile is None or p._char_map is None or p._images is None]
        if not todo:
            print("All data already cached.", file=sys.stderr)
            return
        total = len(self.plants)
        done = 0

        def fetch(plant: Plant):
            plant.load_profile(self.client)
            plant.load_characteristics(self.client)
            plant.load_images(self.client)
            return plant

        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = {ex.submit(fetch, p): p for p in self.plants}
            for fut in as_completed(futures):
                done += 1
                if progress and done % 100 == 0:
                    print(f"  prefetched {done}/{total} plants...", file=sys.stderr)
        print(f"Prefetch complete: {total} plants cached.", file=sys.stderr)
