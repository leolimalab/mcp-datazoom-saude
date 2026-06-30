# mcp-datazoom-saude

[![Status: Alpha](https://img.shields.io/badge/status-alpha-orange)](#)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)

**MCP server to query Brazilian public health data (DATASUS/SUS) from any MCP-compatible harness.**

Built on top of [PySUS](https://github.com/AlertaDengue/PySUS) (Python-native access to DATASUS), this server exposes SIM (mortality), SINASC (births), SIH (hospital admissions), CNES (hospital beds / facilities), SIA (outpatient procedures), PNI (vaccines), SINAN (disease notifications) and more as **MCP tools**, so agents in Claude Code, Codex, Opencode, Cursor and VS Code Copilot can fetch, query and aggregate Brazilian health microdata without leaving their harness.

> **Status:** Alpha — under active development (Fase 0/1). Not all systems exposed yet.

---

## Why

The [`datazoom.saude`](https://github.com/datazoompuc/datazoom.saude) R package is an excellent harmonization layer for DATASUS, but it requires R + a C parser on the host. This project pivots to a **pure-Python** stack via PySUS, which already converts `.dbc`/`.dbf` files to Parquet and provides a SQLite-backed local cache — making the MCP trivially distributable via `uvx` with zero non-Python dependencies.

## Design principles

1. **Never flood the LLM context.** `fetch_*` tools save Parquet to disk and return only a compact manifest (`cache_key`, `rows`, `cols`, `schema`, `head(5)`, `bytes`). All heavy inspection goes through DuckDB-backed `query_data`/`aggregate_data` tools that return capped JSON.
2. **Pure Python, no R.** Uses PySUS as the DATASUS backend.
3. **Cross-harness by default.** stdio transport works everywhere (Claude Code/Desktop, Codex, Opencode, Cursor, VS Code Copilot). HTTP/SSE is optional.
4. **Cache-first.** Every fetch is keyed by `(system, dataset, years, states, raw, keep_all, language)` and cached as Parquet + a JSON sidecar; re-requests are instant and offline.

## Installation

```bash
# From source (dev)
uv sync

# Run (dev)
uv run mcp-datazoom-saude
```

## Harness configuration

> **Not yet on PyPI.** The `uvx mcp-datazoom-saude` snippets below assume a
> published package and will fail until then. To run from this checkout, use the
> **local-dev** form instead — `uv run --directory <repo>` — provided as
> `configs/*.local.*`. Replace the path with your own repo location.
>
> **Claude Code** (fastest, already registered in this repo):
> ```bash
> claude mcp add datazoom-saude -- \
>   uv run --directory "/Users/leonardolima/Projetos/10. MCP-datazoom" mcp-datazoom-saude
> claude mcp list   # → datazoom-saude: ... ✔ Connected
> ```

### Opencode (`opencode.json`)
```json
{
  "mcp": {
    "datazoom-saude": {
      "type": "local",
      "command": ["uvx", "mcp-datazoom-saude"]
    }
  }
}
```

### Claude Desktop / Claude Code (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "datazoom-saude": {
      "command": "uvx",
      "args": ["mcp-datazoom-saude"]
    }
  }
}
```

### Codex (`codex.toml`)
```toml
[mcp_servers.datazoom-saude]
command = "uvx"
args = ["mcp-datazoom-saude"]
```

### Cursor (`.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "datazoom-saude": { "command": "uvx", "args": ["mcp-datazoom-saude"] }
  }
}
```

## Tools (planned)

| Tool | Description | Status |
|------|-------------|--------|
| `list_datasets` | Enumerate systems, subdatasets, periods, UF support | Fase 1 |
| `describe_dataset` | Columns, types, dictionary, sample, size estimate | Fase 2 |
| `list_states` | 27 UFs + `"all"` | Fase 1 |
| `fetch_health_data` | Download → Parquet + manifest (no microdata in context) | Fase 1 |
| `fetch_vaccines` | Manual-mode PNI ingest (`data_path`) | Fase 2 |
| `query_data` | SQL over cached Parquet (capped rows) | Fase 1 |
| `aggregate_data` | Group-by + metrics over cache | Fase 2 |
| `summarize_columns` | min/max/mean/unique/nulls | Fase 2 |
| `list_cached` / `clear_cache` | Cache management | Fase 2 |

## License

GPL-3.0-or-later (inherited from PySUS).
