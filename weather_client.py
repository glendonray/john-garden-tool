"""Current weather + forecast client (zero dependencies, stdlib only).

Fetches current conditions and a short-range forecast for the configured garden
location from Open-Meteo (https://open-meteo.com) — a free, API-key-free weather
service. This powers the computed `planting_viability` data point, which scores
each plant against *current* weather rather than just historical climate norms.

The snapshot is cached in memory for a short TTL so repeated requests (e.g. the
web UI, the REST API, and the MCP server all asking at once) hit the network
only once. If the fetch fails (offline, timeout), the client returns whatever it
already cached — or None — so callers can gracefully omit the data point rather
than crash.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

API_URL = "https://api.open-meteo.com/v1/forecast"


class WeatherClient:
    """Fetch + lightly cache current/forecast weather for a lat/lon point."""

    def __init__(
        self,
        latitude: float,
        longitude: float,
        forecast_days: int = 10,
        ttl_seconds: int = 1800,
        timeout: int = 8,
    ):
        self.latitude = latitude
        self.longitude = longitude
        self.forecast_days = forecast_days
        self.ttl_seconds = ttl_seconds
        self.timeout = timeout
        self._cache: Optional[Dict[str, Any]] = None
        self._fetched_at: float = 0.0

    def snapshot(self, refresh: bool = False) -> Optional[Dict[str, Any]]:
        """Return a normalized weather snapshot (cached for `ttl_seconds`).

        Returns None if weather is unavailable and nothing is cached.
        """
        now = time.time()
        if not refresh and self._fetched_at and (now - self._fetched_at) < self.ttl_seconds:
            return self._cache

        raw = self._fetch()
        self._fetched_at = now  # negative-cache failures too (don't hammer on retry)
        if raw is None:
            # Keep serving a stale success-cache if we have one.
            return self._cache

        self._cache = self._normalize(raw)
        return self._cache

    # ---- fetching ----

    def _fetch(self) -> Optional[Dict[str, Any]]:
        params = {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "current": "temperature_2m,precipitation,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
            "forecast_days": self.forecast_days,
            "temperature_unit": "fahrenheit",
            "precipitation_unit": "inch",
            "timezone": "auto",
        }
        url = API_URL + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": "GardenTool/1.0 (personal, non-commercial use)",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 — any network error = "no weather"
            return None
        if not raw.strip():
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    # ---- normalization ----

    def _normalize(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        current = raw.get("current") or {}
        daily = raw.get("daily") or {}

        times = daily.get("time") or []
        tmin = daily.get("temperature_2m_min") or []
        tmax = daily.get("temperature_2m_max") or []
        precip = daily.get("precipitation_sum") or []

        mins = [v for v in tmin if v is not None]
        maxs = [v for v in tmax if v is not None]
        precip_vals = [v for v in precip if v is not None]

        # First forecast day (0 = today) whose overnight low dips to freezing.
        next_frost_days = None
        for i, v in enumerate(tmin):
            if v is not None and v <= 32.0:
                next_frost_days = i
                break

        return {
            "provider": "Open-Meteo",
            "latitude": raw.get("latitude"),
            "longitude": raw.get("longitude"),
            "timezone": raw.get("timezone"),
            "elevation_m": raw.get("elevation"),
            "fetched_at": time.time(),
            "current": {
                "time": current.get("time"),
                "temperature_f": current.get("temperature_2m"),
                "precipitation_in": current.get("precipitation"),
                "weather_code": current.get("weather_code"),
            },
            "forecast_days": len(times),
            "forecast_low_f": min(mins) if mins else None,
            "forecast_high_f": max(maxs) if maxs else None,
            "forecast_precipitation_in": sum(precip_vals) if precip_vals else None,
            "next_frost_days": next_frost_days,
            "daily": {
                "time": times,
                "temperature_min_f": tmin,
                "temperature_max_f": tmax,
                "precipitation_in": precip,
            },
        }
