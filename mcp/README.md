# 🔌 Garden Tool — MCP Server

This folder documents how to connect the Garden Tool to AI agents via the
**Model Context Protocol (MCP)**. The server lives at the repo root as
`mcp_server.py` and requires **only Python 3** (no pip installs, no external
dependencies — it implements JSON-RPC 2.0 over stdio with the standard
library).

## What agents get

Four tools give an agent full visibility into the tool:

| Tool | What it returns |
|------|-----------------|
| `garden_info` | The property's location, USDA zone, frost dates, precipitation, soil, **plus the current weather snapshot** |
| `search_plants` | Search/filter the 2,186-plant catalog (hardiness, moisture, shade, native, …) |
| `get_plant` | One plant's full profile + all growing-condition/care data points, **including a live `planting_viability` score for right now** |
| `list_data_points` | A guide explaining each data point and how to use it for planting & care |

Agent guidance (how to answer "what should I plant" and care/maintenance
questions) is in [`../AGENTS.md`](../AGENTS.md), which agents should read.

## Quick start

```bash
# 1. (Recommended, once) pre-download & cache all plant data so answers are instant
python3 mcp_server.py --prefetch        # ~2–4 minutes, one-time

# 2. The server is now ready to be launched by an MCP client (see below)
```

> **Why prefetch?** Without it, the first query that uses a
> growing-condition filter (hardiness, moisture, shade) will trigger a one-time
> download of all plant characteristics (~2–4 min) before it can answer.
> Prefetching does that work up front. (The server logs progress to **stderr**,
> which is normal and does not affect the protocol.)

## Connect to Claude Desktop

Add the following to Claude Desktop's config file
(`claude_desktop_config.json` — in Claude Desktop go to
**Settings → Developer → Edit Config**):

```json
{
  "mcpServers": {
    "garden-tool": {
      "command": "python3",
      "args": ["/absolute/path/to/mcp_server.py"],
      "env": {}
    }
  }
}
```

Replace `/absolute/path/to/mcp_server.py` with the real path, then restart
Claude Desktop. The `garden-tool` server should appear with its four tools.

## Connect to Cursor / other agents

Any MCP client that can launch a stdio server works. Point it at:

```bash
python3 /absolute/path/to/mcp_server.py
```

Cursor: **Settings → MCP → Add new MCP server**, then enter the command above
(name: `garden-tool`). VS Code (via an MCP extension), Codex, and similar tools
use the same stdio pattern.

## Manual smoke test

You can drive the server by hand to confirm it works:

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"test","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"garden_info","arguments":{}}}' \
  '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"get_plant","arguments":{"symbol":"ACSA3"}}}' \
  | python3 mcp_server.py
```

Expected output: JSON-RPC responses (one per line) with `result` objects; the
`garden_info` call returns the Hillsdale County climate context and the
`get_plant` call returns sugar maple's data points.

## How it works

- **Transport:** stdio, newline-delimited JSON-RPC 2.0 (one message per line).
- **Protocol:** supports MCP protocol versions `2025-06-18`, `2025-03-26`,
  and `2024-11-05` (negotiated during `initialize`).
- **Logging:** all human-readable logs go to **stderr**; **stdout is reserved**
  for JSON-RPC so the protocol stream stays clean.
- **Data:** identical to the REST API (`app.py`) — USDA PLANTS Database, read
  from the shared `data/cache/` on-disk cache, so it's fully offline after a
  prefetch.
- **No new dependencies:** uses only `json`, `sys`, and the existing
  `usda_client.py` / `plant_engine.py` modules.

## Troubleshooting

- **First query is slow** → you skipped `--prefetch`; run
  `python3 mcp_server.py --prefetch` once.
- **Client says "no tools"** → make sure the client points at the correct
  absolute path and the server didn't crash on startup (check the client's
  server log / stderr).
- **Protocol errors** → ensure your client supports MCP; the server negotiates
  `2025-06-18`, `2025-03-26`, or `2024-11-05`.
- **Missing plant data** → many USDA records have `null` data points. That's
  expected; the agent is instructed (`AGENTS.md`) to say so rather than invent.
