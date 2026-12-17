"""USDA PLANTS Database client.

Wraps the official USDA PLANTS Services API (a U.S. federal government source)
with zero third-party dependencies, using only the Python standard library.

Source: USDA PLANTS Database - https://plants.usda.gov
API:    https://plantsservices.sc.egov.usda.gov/api/
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional


class USDAClient:
    """Thin HTTP client for the USDA PLANTS Services API."""

    # Canonical host for the USDA image library (plants.usda.gov 301s here).
    IMAGE_LIBRARY_URL = "https://plants.sc.egov.usda.gov/ImageLibrary"

    def __init__(
        self,
        base_url: str = "https://plantsservices.sc.egov.usda.gov/api/",
        image_library_url: Optional[str] = None,
        timeout: int = 25,
    ):
        self.base_url = base_url.rstrip("/") + "/"
        self.image_library_url = (image_library_url or self.IMAGE_LIBRARY_URL).rstrip("/")
        self.timeout = timeout
        self._headers = {
            "Accept": "application/json",
            "User-Agent": "GardenTool/1.0 (educational, personal use)",
        }

    def _url(self, endpoint: str) -> str:
        return self.base_url + endpoint.lstrip("/")

    def get(self, endpoint: str) -> Any:
        return self._request("GET", endpoint)

    def post(self, endpoint: str, body: Dict[str, Any]) -> Any:
        return self._request("POST", endpoint, body)

    def _request(self, method: str, endpoint: str, body: Optional[Dict[str, Any]] = None) -> Any:
        url = self._url(endpoint)
        data = None
        headers = dict(self._headers)
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            # Return empty on 404/405 rather than crash; caller can handle None.
            if e.code in (404, 405):
                return None
            raise
        if not raw.strip():
            return None
        return json.loads(raw)

    # ---- Convenience methods ----

    def search(self, text: str) -> List[Dict[str, Any]]:
        """Typeahead search returning symbol + plant metadata."""
        q = urllib.parse.quote(text)
        return self.get(f"PlantSearch?searchText={q}") or []

    def profile(self, symbol: str) -> Optional[Dict[str, Any]]:
        return self.get(f"PlantProfile?symbol={urllib.parse.quote(symbol)}")

    def characteristics(self, plant_id: int) -> List[Dict[str, Any]]:
        return self.get(f"PlantCharacteristics/{plant_id}") or []

    def plant_images(self, plant_id: int) -> List[Dict[str, Any]]:
        """Return the image gallery for a plant (by its numeric catalog id).

        Each record carries standard/thumbnail/large/original ImageLibrary paths
        plus attribution (photographer, institution, copyright, location, date).
        """
        return self.get(f"PlantImages?plantId={plant_id}") or []

    def image_url(self, path: Optional[str], size: Optional[str] = None) -> Optional[str]:
        """Resolve a USDA ImageLibrary path or filename to an absolute URL.

        Accepts either a full API path (e.g. '/ImageLibrary/standard/acsa3_002_svp.jpg',
        in which case 'size' is ignored) or a bare filename (e.g. 'acsa3_002_svp.jpg')
        plus an explicit size ('thumbnail', 'standard', 'large', or 'original').
        """
        if not path:
            return None
        path = str(path).strip()
        if path.startswith("http://") or path.startswith("https://"):
            return path
        path = path.lstrip("/")
        if path.startswith("ImageLibrary/"):
            path = path[len("ImageLibrary/"):]
        elif size:
            path = f"{size}/{path}"
        return f"{self.image_library_url}/{path}"

    def state_list(self) -> List[Dict[str, Any]]:
        data = self.get("StateSearch")
        return (data or {}).get("Locations", []) if isinstance(data, dict) else []

    def all_plants(self) -> List[Dict[str, Any]]:
        """Full plant catalog (id, symbol, names, family)."""
        return self.get("characteristicSearchResults") or []

    def filter_facets(self) -> List[Dict[str, Any]]:
        """Filter facets (Active Growth Period, Flower Color, etc.) with plantIds."""
        return self.get("characteristicSearchFilterResults") or []

    def growth_habits(self) -> List[str]:
        """Return growth habit names (Forb/herb, Shrub, Tree, etc.)."""
        data = self.get("GrowthHabitSearch")
        if isinstance(data, dict):
            return [g.get("PlantGrowthHabitName", "") for g in data.get("GrowthHabits", [])]
        return []

    def durations(self) -> List[str]:
        """Return duration names (Annual, Biennial, Perennial)."""
        data = self.get("DurationSearch")
        if isinstance(data, dict):
            return [d.get("PlantDurationName", "") for d in data.get("Durations", [])]
        return []

    def groups(self) -> List[Dict[str, Any]]:
        data = self.get("GroupSearch")
        if isinstance(data, dict):
            return data.get("Groups", data.get("Locations", []))
        return data or []
