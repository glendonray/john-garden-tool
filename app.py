"""Zero-dependency HTTP server exposing:
  1. A JSON REST API for plant data points (temperature, moisture, sunlight, etc.)
  2. A static web UI for searching, filtering, sorting, and learning.

Run:  python3 app.py
Open: http://127.0.0.1:8000

Uses only the Python standard library (http.server + urllib).
"""

from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from usda_client import USDAClient
from plant_engine import PlantEngine

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
WEB_DIR = os.path.join(HERE, "web")

# Load config
with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    CONFIG = json.load(f)

HOST = CONFIG["server"]["host"]
PORT = int(CONFIG["server"]["port"])

client = USDAClient(
    CONFIG["usda_api"]["base_url"],
    image_library_url=CONFIG["usda_api"]["image_library_url"],
)
engine = PlantEngine(client, CONFIG["locale"], CONFIG.get("weather"))

# Warm the catalog at startup (loads/caches the 2186-plant catalog).
print("Loading USDA plant catalog (first run may take ~15s while it caches)...")
engine.load_catalog()
print(f"Catalog ready: {len(engine.plants)} plants.")


def _json(obj, status=200):
    body = json.dumps(obj).encode("utf-8")
    return status, body, "application/json; charset=utf-8"


def _plant_summaries(plants, client):
    return [p.to_summary(client, enrich=True) for p in plants]


class Handler(BaseHTTPRequestHandler):
    server_version = "GardenTool/1.0"

    # Suppress default logging noise
    def log_message(self, fmt, *args):
        pass

    # ---- routing ----

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            if path == "/api/health":
                status, body, ctype = _json({"status": "ok", "plants": len(engine.plants)})
            elif path == "/api/locale":
                status, body, ctype = _json(CONFIG["locale"])
            elif path == "/api/plants":
                status, body, ctype = self._handle_plants(qs)
            elif path == "/api/plants/search":
                status, body, ctype = self._handle_search(qs)
            elif path.startswith("/api/plants/"):
                symbol = path.rsplit("/", 1)[-1]
                status, body, ctype = self._handle_plant_detail(symbol)
            elif path == "/api/facets":
                status, body, ctype = self._handle_facets()
            elif path == "/api/reference/datapoints":
                status, body, ctype = self._handle_datapoint_reference()
            elif path == "/api/weather":
                status, body, ctype = self._handle_weather()
            else:
                status, body, ctype = self._handle_static(path)
        except Exception as e:  # noqa: BLE001
            status, body, ctype = _json({"error": str(e)}, 500)

        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b"{}"
            payload = json.loads(raw.decode("utf-8") or "{}")
            if path == "/api/plants/search":
                status, body, ctype = self._handle_search(qs, payload)
            else:
                status, body, ctype = _json({"error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001
            status, body, ctype = _json({"error": str(e)}, 500)

        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ---- API handlers ----

    def _handle_plants(self, qs):
        plants = engine.query(
            q=qs.get("q", [None])[0],
            family=qs.get("family", [None])[0],
            growth_habit=qs.get("growth_habit", [None])[0],
            duration=qs.get("duration", [None])[0],
            native=_parse_bool(qs.get("native", [None])[0]),
            min_temperature_f=_parse_float(qs.get("min_temperature_f", [None])[0]),
            moisture_use=qs.get("moisture_use", [None])[0],
            shade_tolerance=qs.get("shade_tolerance", [None])[0],
            sort_by=qs.get("sort_by", ["common_name"])[0],
            sort_dir=qs.get("sort_dir", ["asc"])[0],
            include_viability=True,
        )
        limit = _parse_int(qs.get("limit", [None])[0])
        if limit and limit > 0:
            plants = plants[:limit]
        return _json(_plant_summaries(plants, client))

    def _handle_search(self, qs, payload=None):
        # Merge query string and JSON body params.
        params = dict(qs)
        if payload:
            for k, v in payload.items():
                if v is not None:
                    params[k] = [v] if not isinstance(v, list) else v

        def g(k, default=None):
            vals = params.get(k, [default])
            return vals[0] if vals else default

        plants = engine.query(
            q=g("q"),
            family=g("family"),
            growth_habit=g("growth_habit"),
            duration=g("duration"),
            native=_parse_bool(g("native")),
            min_temperature_f=_parse_float(g("min_temperature_f")),
            moisture_use=g("moisture_use"),
            shade_tolerance=g("shade_tolerance"),
            sort_by=g("sort_by", "common_name"),
            sort_dir=g("sort_dir", "asc"),
            include_viability=True,
        )
        total = len(plants)
        limit = _parse_int(g("limit"))
        offset = _parse_int(g("offset")) or 0
        page = plants[offset : offset + limit] if limit and limit > 0 else plants[offset:]
        return _json({
            "total": total,
            "offset": offset,
            "count": len(page),
            "results": _plant_summaries(page, client),
        })

    def _handle_plant_detail(self, symbol):
        p = engine.by_symbol(symbol)
        if p is None:
            return _json({"error": f"plant symbol '{symbol}' not found"}, 404)
        return _json(p.to_detail(client, viability=engine.viability_for(p)))

    def _handle_facets(self):
        return _json({
            "families": engine.unique_families(),
            "growth_habits": engine.unique_growth_habits(),
            "durations": engine.unique_durations(),
            "moisture_use": ["Low", "Medium", "High"],
            "shade_tolerance": ["Low", "Medium", "High"],
            "sort_fields": ["common_name", "scientific_name", "family", "symbol", "planting_viability"],
        })

    def _handle_weather(self):
        weather = engine.get_weather()
        if weather is None:
            return _json({"error": "weather unavailable (offline or provider error)"}, 503)
        return _json(weather)

    def _handle_datapoint_reference(self):
        from plant_engine import DATA_POINT_KEYS, DATA_POINT_GUIDE
        return _json({
            "description": "Curated growing-condition data points available for every plant.",
            "data_points": {
                k: v for k, v in DATA_POINT_KEYS.items()
            },
            "computed_data_points": ["planting_viability"],
            "guide": DATA_POINT_GUIDE,
            "example": "/api/plants/ACSA3 -> .data_points",
        })

    # ---- static file serving ----

    def _handle_static(self, path):
        if path == "/" or path == "":
            path = "/index.html"
        # Prevent path traversal
        safe = os.path.normpath(path.lstrip("/"))
        full = os.path.join(WEB_DIR, safe)
        if not full.startswith(WEB_DIR) or not os.path.exists(full) or os.path.isdir(full):
            return 404, b"404 Not Found", "text/plain"
        ext = os.path.splitext(full)[1].lower()
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".png": "image/png",
            ".svg": "image/svg+xml",
            ".ico": "image/x-icon",
        }.get(ext, "application/octet-stream")
        with open(full, "rb") as fh:
            return 200, fh.read(), ctype


def _parse_bool(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    return v.lower() in ("true", "1", "yes", "y")


def _parse_int(v):
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _parse_float(v):
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def main():
    if "--prefetch" in sys.argv:
        print("Prefetching all plant profiles + characteristics (one-time, ~2-4 min)...")
        engine.load_catalog()
        engine.prefetch_all()
        print("Done! You can now run 'python3 app.py' and all filters will be instant.")
        return

    server = ThreadingHTTPServer((HOST, PORT), Handler)
    locale = CONFIG["locale"]
    print("=" * 64)
    print("  🌱  Garden Tool  —  a secret santa gift 🌱")
    print("=" * 64)
    print(f"  Location: {locale['label']}")
    print(f"  USDA Zone: {locale['usda_zone']}  |  {locale['state']}")
    print()
    print(f"  Web UI:   http://{HOST}:{PORT}")
    print(f"  API:      http://{HOST}:{PORT}/api/plants")
    print(f"  Health:   http://{HOST}:{PORT}/api/health")
    print()
    print("  Press Ctrl+C to stop.")
    print("=" * 64)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down. Happy gardening!")
        server.server_close()


if __name__ == "__main__":
    main()
