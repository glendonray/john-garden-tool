"""Garden Tool — Model Context Protocol (MCP) server.

Exposes the Garden Tool's plant catalog and growing-condition data to AI agents
over the Model Context Protocol, using only the Python standard library
(JSON-RPC 2.0 framed as newline-delimited JSON on stdio).

Run:  python3 mcp_server.py              # serve over stdio
      python3 mcp_server.py --prefetch   # download + cache all data first

Point any MCP-capable agent (Claude Desktop, Cursor, Codex, …) at this script.
See `mcp/README.md` for connection instructions and `AGENTS.md` for the
guidance context that tells agents how to answer "what should I plant" and
ongoing care/maintenance questions.

Protocol notes
--------------
* Transport: stdio, newline-delimited JSON-RPC 2.0 (one message per line).
* All human/log output goes to stderr; stdout is reserved for JSON-RPC.
* Data is the same source used by the REST API (USDA PLANTS Database), read
  from the on-disk cache so the server is fully offline after a prefetch.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional

from usda_client import USDAClient
from plant_engine import PlantEngine, DATA_POINT_KEYS, DATA_POINT_GUIDE

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    CONFIG = json.load(f)

LOCALE = CONFIG["locale"]

SERVER_NAME = "garden-tool"
SERVER_VERSION = "1.0.0"
PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOL_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]

# The garden's winter low, used to answer "will this survive here".
WINTER_LOW_F = LOCALE.get("usda_zone_min_temp_f", -15)
FROST_FREE_DAYS = LOCALE.get("growing_season_days", "~140-160")

INITIAL_INSTRUCTIONS = (
    "You are assisting with John's Garden Tool for {label} "
    "(USDA zone {zone}; winter low ~{low}°F; {ffd} frost-free days). "
    "Use search_plants to find what will grow here, get_plant for a specific "
    "plant's care data, garden_info for the property's climate/soil context, "
    "and list_data_points to learn what each data point means for planting and "
    "care. See AGENTS.md for full guidance on planting recommendations and "
    "ongoing care/maintenance answers."
).format(label=LOCALE.get("label", "the property"), zone=LOCALE.get("usda_zone", "5b/6a"),
         low=WINTER_LOW_F, ffd=FROST_FREE_DAYS)

client = USDAClient(
    CONFIG["usda_api"]["base_url"],
    image_library_url=CONFIG["usda_api"]["image_library_url"],
)
engine = PlantEngine(client, LOCALE, CONFIG.get("weather"))


def _log(msg: str) -> None:
    """Write a log line to stderr (never stdout — stdout is the MCP channel)."""
    print(f"[garden-tool-mcp] {msg}", file=sys.stderr)


def _write(obj: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


# --------------------------------------------------------------------------- #
# Tool implementations (each returns a plain Python object, serialized later)
# --------------------------------------------------------------------------- #

def tool_garden_info(_args: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "garden": LOCALE,
        "quick_facts": {
            "usda_zone": LOCALE.get("usda_zone"),
            "winter_low_f": WINTER_LOW_F,
            "growing_season_days": FROST_FREE_DAYS,
            "annual_precipitation_inches": LOCALE.get("annual_precipitation_inches"),
            "soil_notes": LOCALE.get("soil_notes"),
            "average_last_frost": LOCALE.get("average_last_frost"),
            "average_first_frost": LOCALE.get("average_first_frost"),
        },
        "current_weather": engine.get_weather(),
        "hint": (
            "To find plants that will survive the winter here, pass "
            f"min_temperature_f={WINTER_LOW_F} to search_plants. Each plant's "
            "'planting_viability' data point (see get_plant) scores how good a "
            "time it is to plant it RIGHT NOW based on current weather."
        ),
    }


def tool_search_plants(args: Dict[str, Any]) -> Dict[str, Any]:
    results = engine.query(
        q=args.get("q"),
        family=args.get("family"),
        growth_habit=args.get("growth_habit"),
        duration=args.get("duration"),
        native=args.get("native"),
        min_temperature_f=args.get("min_temperature_f"),
        moisture_use=args.get("moisture_use"),
        shade_tolerance=args.get("shade_tolerance"),
        sort_by=args.get("sort_by") or "common_name",
        sort_dir=args.get("sort_dir") or "asc",
    )
    total = len(results)
    limit = int(args.get("limit") or 20)
    limit = max(1, min(limit, 50))
    page = results[:limit]
    return {
        "query": {k: v for k, v in args.items() if v is not None},
        "total_matches": total,
        "returned": len(page),
        "truncated": total > len(page),
        "plants": [p.to_summary(client, enrich=True) for p in page],
        "hint": (
            "Each plant has a 'symbol'. Pass it to get_plant for the full "
            "growing-condition and care data. The 'is_native' field is the "
            "authoritative native flag."
        ),
    }


def tool_get_plant(args: Dict[str, Any]) -> Dict[str, Any]:
    symbol = str(args.get("symbol", "")).strip().upper()
    if not symbol:
        raise ValueError("A 'symbol' is required (e.g. 'ACSA3').")
    plant = engine.by_symbol(symbol)
    if plant is None:
        raise ValueError(f"Plant symbol '{symbol}' not found. Use search_plants to find symbols.")
    return plant.to_detail(client, viability=engine.viability_for(plant))


def tool_list_data_points(_args: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "description": (
            "Curated growing-condition data points available for every plant. "
            "Each entry explains the meaning, possible values, and how to use "
            "it for planting and ongoing care/maintenance guidance."
        ),
        "data_points": DATA_POINT_GUIDE,
        "note": (
            "Values may be missing (null) for some plants — the USDA database "
            "does not fill every field for every species. Never invent values; "
            "say so if a data point is unavailable."
        ),
    }


# --------------------------------------------------------------------------- #
# Tool catalog (name -> description, input schema, handler)
# --------------------------------------------------------------------------- #

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "garden_info",
        "description": (
            "Get the garden's location and climate context: USDA hardiness zone, "
            "last/first frost dates, growing-season length, annual precipitation, "
            "and soil notes. Call this first for any 'what should I plant' or "
            "care/maintenance question so answers are grounded in this property."
        ),
        "inputSchema": {"type": "object", "properties": {}},
        "handler": tool_garden_info,
    },
    {
        "name": "search_plants",
        "description": (
            "Search the ~2,186-plant USDA catalog and filter by growing "
            "conditions to answer 'what can I plant' questions. To find plants "
            f"that will survive this garden's winters, pass min_temperature_f={WINTER_LOW_F}. "
            "Use moisture_use and shade_tolerance for water/sun constraints and "
            "native=true for native species. Returns matching plant summaries "
            "(symbol, names, family, growth habit, duration, native status)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "q": {
                    "type": "string",
                    "description": "Free-text search across common name, scientific name, symbol, or family (e.g. 'maple', 'oak').",
                },
                "family": {"type": "string", "description": "Plant family, e.g. 'Aceraceae'."},
                "growth_habit": {
                    "type": "string",
                    "description": "Growth habit, e.g. 'Tree', 'Shrub', 'Forb/herb', 'Graminoid', 'Vine'.",
                },
                "duration": {
                    "type": "string",
                    "enum": ["Annual", "Biennial", "Perennial"],
                    "description": "Lifecycle length.",
                },
                "native": {
                    "type": "boolean",
                    "description": "Filter for plants with a native status in the USDA record.",
                },
                "min_temperature_f": {
                    "type": "number",
                    "description": (
                        "Return plants whose minimum surviving temperature is <= this value "
                        f"('F). Use {WINTER_LOW_F} for this garden (zone 5b/6a) to find winter-hardy plants."
                    ),
                },
                "moisture_use": {
                    "type": "string",
                    "enum": ["Low", "Medium", "High"],
                    "description": "How much water the plant needs.",
                },
                "shade_tolerance": {
                    "type": "string",
                    "enum": ["Intolerant", "Intermediate", "Tolerant"],
                    "description": "Sunlight needs: Intolerant = full sun, Tolerant = full shade OK.",
                },
                "sort_by": {
                    "type": "string",
                    "enum": ["common_name", "scientific_name", "family", "symbol"],
                    "default": "common_name",
                },
                "sort_dir": {"type": "string", "enum": ["asc", "desc"], "default": "asc"},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 20,
                    "description": "Max results to return (capped at 50).",
                },
            },
        },
        "handler": tool_search_plants,
    },
    {
        "name": "get_plant",
        "description": (
            "Get the full profile and growing-condition data points for one plant "
            "by its USDA symbol (e.g. 'ACSA3' for sugar maple). Returns moisture, "
            "sunlight, temperature, soil pH, fertility, growth rate, bloom period, "
            "seasonal care data, a computed 'planting_viability' score for RIGHT "
            "NOW (based on current weather), and an 'images' array (thumbnail/"
            "standard/large/original URLs with photographer attribution). Use the "
            "symbol from search_plants results."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol": {
                    "type": "string",
                    "description": "USDA plant symbol, e.g. 'ACSA3'. Case-insensitive.",
                },
            },
            "required": ["symbol"],
        },
        "handler": tool_get_plant,
    },
    {
        "name": "list_data_points",
        "description": (
            "List every growing-condition data point the tool tracks, with its "
            "meaning, possible values, and how to use it for planting and "
            "care/maintenance guidance. Use this to interpret get_plant results."
        ),
        "inputSchema": {"type": "object", "properties": {}},
        "handler": tool_list_data_points,
    },
]

_HANDLERS = {t["name"]: t["handler"] for t in TOOLS}
_TOOL_META = [{"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"]} for t in TOOLS]


def _call_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    handler = _HANDLERS.get(name)
    if handler is None:
        return {
            "content": [{"type": "text", "text": f"Error: unknown tool '{name}'."}],
            "isError": True,
        }
    try:
        result = handler(arguments or {})
        text = json.dumps(result, indent=2, ensure_ascii=False)
        return {"content": [{"type": "text", "text": text}], "isError": False}
    except Exception as e:  # noqa: BLE001 — surface tool errors to the agent
        return {
            "content": [{"type": "text", "text": f"Error: {e}"}],
            "isError": True,
        }


# --------------------------------------------------------------------------- #
# JSON-RPC message handling
# --------------------------------------------------------------------------- #

def _negotiate_version(client_version: Optional[str]) -> str:
    if client_version in SUPPORTED_PROTOCOL_VERSIONS:
        return client_version
    return PROTOCOL_VERSION


def handle_message(message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Handle one JSON-RPC message; return a response dict, or None for notifications."""
    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}

    # initialize is answered even though it looks like a request.
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": _negotiate_version(params.get("protocolVersion")),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": INITIAL_INSTRUCTIONS,
            },
        }

    # Notifications (no id) get no response.
    if "id" not in message or msg_id is None:
        return None

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": _TOOL_META}}

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        return {"jsonrpc": "2.0", "id": msg_id, "result": _call_tool(name, arguments)}

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve() -> None:
    _log(f"{SERVER_NAME} v{SERVER_VERSION} MCP server starting on stdio...")
    _log(f"Garden: {LOCALE.get('label')} | Zone {LOCALE.get('usda_zone')}")
    _log("Loading plant catalog from cache (first load may take ~15s)...")
    engine.load_catalog()
    _log(f"Catalog ready: {len(engine.plants)} plants.")

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            _log(f"Ignoring non-JSON line: {line[:80]}")
            continue
        try:
            response = handle_message(message)
        except Exception as e:  # noqa: BLE001
            _log(f"Error handling message: {e}")
            msg_id = message.get("id")
            if msg_id is not None:
                response = {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32603, "message": f"Internal error: {e}"},
                }
            else:
                response = None
        if response is not None:
            _write(response)

    _log("stdin closed; shutting down.")


def main() -> None:
    if "--prefetch" in sys.argv:
        _log("Prefetching all plant profiles + characteristics (one-time, ~2-4 min)...")
        engine.load_catalog()
        engine.prefetch_all()
        _log("Done! The MCP server will now answer instantly.")
        return
    serve()


if __name__ == "__main__":
    main()
