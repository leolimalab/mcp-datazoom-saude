"""FastMCP server entry point: tools, resources, prompts.

Run with ``uv run mcp-datazoom-saude`` (stdio) — see ``pyproject.toml`` scripts.

This is the Fase 0 minimal server: ``list_datasets``, ``list_states``,
``fetch_health_data`` and ``query_data`` are defined end-to-end so the
Python↔PySUS↔Parquet↔DuckDB pipeline can be validated. Fase 1 will harden
parameter validation, restrict MVP systems and add per-harness config docs.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import __version__
from .analytics import query_data as _query_data
from .backend import fetch as pysus_fetch
from .cache import (
    FetchParams,
    normalise_states,
    normalise_years,
    read_manifest,
    write_parquet_and_manifest,
)
from .cache import (
    clear_cache as _clear_cache,
)
from .cache import (
    list_cached as _list_cached,
)
from .config import settings
from .metadata import (
    MVP_SYSTEMS,
    STATES,
    SYSTEMS,
    get_dataset_spec,
    get_system,
    serialise_system,
)

log = logging.getLogger("mcp_datazoom_saude")
logging.basicConfig(level=settings.log_level)

mcp = FastMCP(
    "datazoom-saude",
    instructions=(
        "MCP server to fetch and query Brazilian public health microdata "
        "(DATASUS/SUS) via PySUS. Always call list_datasets before fetching. "
        "fetch_health_data stores Parquet on disk and returns a compact manifest; "
        "use query_data with the returned file_path to inspect rows. "
        "Never assume microdata is in the manifest — it only carries schema + head."
    ),
)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@mcp.tool()
def list_datasets() -> dict[str, Any]:
    """List all DATASUS systems exposed by this MCP.

    Returns one entry per system with: id, labels (en/pt), description,
    supported period, whether ``state`` and ``month`` filters apply,
    and the subdatasets available. Use this before ``fetch_health_data``.
    """
    return {
        "version": __version__,
        "mvp_systems": [s.value for s in MVP_SYSTEMS],
        "systems": [serialise_system(spec) for spec in SYSTEMS.values()],
    }


@mcp.tool()
def list_states() -> dict[str, Any]:
    """List the 27 Brazilian federative unit codes accepted by fetch tools."""
    return {"states": list(STATES), "all": "all"}


@mcp.tool()
def describe_dataset(system: str, dataset: str | None = None) -> dict[str, Any]:
    """Describe one system and (optionally) one of its datasets in detail.

    Returns: system metadata, the list of datasets with their PySUS ``group``
    codes, accepted periods, and whether ``months`` is required. Use this to
    pick the right ``dataset`` id and ``months`` before calling
    ``fetch_health_data``.

    Parameters
    ----------
    system : str
        System id, e.g. ``"sim"``, ``"cnes"``.
    dataset : str | None
        If given, restricts the output to that dataset only.
    """
    sys_spec = get_system(system)
    if dataset is None:
        return serialise_system(sys_spec)
    ds_spec = get_dataset_spec(sys_spec, dataset)
    return {
        "system": sys_spec.id.value,
        "label_en": sys_spec.label_en,
        "label_pt": sys_spec.label_pt,
        "dataset": {
            "id": ds_spec.id,
            "label_en": ds_spec.label_en,
            "label_pt": ds_spec.label_pt,
            "description_en": ds_spec.description_en,
            "period": [ds_spec.period_start, ds_spec.period_end],
            "requires_month": ds_spec.requires_month,
            "supports_state": ds_spec.supports_state,
            "groups": ds_spec.groups,
        },
        "system_requires_month": sys_spec.requires_month,
        "system_supports_state": sys_spec.supports_state,
        "notes": sys_spec.notes,
    }


@mcp.tool()
def fetch_health_data(
    system: str,
    years: int | list[int],
    states: str | list[str] | None = None,
    dataset: str | None = None,
    months: int | list[int] | None = None,
    raw_data: bool = False,
    keep_all: bool = False,
    language: str = "eng",
) -> dict[str, Any]:
    """Fetch DATASUS microdata and cache it as Parquet.

    Returns a compact manifest (cache_key, file_path, rows, cols, schema,
    head preview, bytes). The microdata itself is **not** included — use
    ``query_data`` with ``file_path`` to inspect rows.

    Parameters
    ----------
    system : str
        System id, e.g. ``"sim"``, ``"sinasc"``, ``"cnes"``, ``"sih"``, ``"sia"``, ``"pni"``.
    years : int | list[int]
        Year(s) to fetch, e.g. ``2022`` or ``[2018, 2019, 2020]``.
    states : str | list[str] | None
        UF code(s) (``"SP"``, ``["RJ","SP"]``) or ``"all"`` for nationwide.
        Defaults to ``"all"``.
    dataset : str | None
        Subdataset id within the system (see ``list_datasets``).
        Defaults to the system's first dataset.
    months : int | list[int] | None
        Month(s) 1-12 — required by SIH/CNES/SIA/CIHA; ignored otherwise.
    raw_data : bool
        If True, returns raw DATASUS columns (no harmonisation). Default False.
    keep_all : bool
        If False (default) and harmonisation is available, aggregate by
        municipality. (Harmonisation lands in Fase 2; currently passthrough.)
    language : str
        ``"eng"`` (default) or ``"pt"`` — variable-name language for harmonised output.
    """
    sys_spec = get_system(system)
    ds_spec = get_dataset_spec(sys_spec, dataset)

    if sys_spec.requires_month and not months:
        raise ValueError(
            f"System '{sys_spec.id.value}' requires `months` (1-12). "
            "Provide a month or list of months."
        )

    params = FetchParams(
        system=sys_spec.id.value,
        dataset=ds_spec.id,
        years=normalise_years(years),
        states=normalise_states(states),
        months=(tuple(sorted({int(m) for m in (months if isinstance(months, list) else [months])}))
                if months else None),
        raw_data=raw_data,
        keep_all=keep_all,
        language=language,
    )

    # Cache hit?
    cached = read_manifest(params.cache_key())
    if cached is not None:
        log.info("cache hit %s for %s/%s", params.cache_key(), system, dataset)
        cached_dict = cached.to_dict()
        cached_dict["cache_hit"] = True
        return cached_dict

    table, source, elapsed = pysus_fetch(params)
    manifest = write_parquet_and_manifest(
        table, params, elapsed_s=elapsed, source=source
    )
    out = manifest.to_dict()
    out["cache_hit"] = False
    return out


@mcp.tool()
def query_cached_data(file_path: str, sql: str) -> dict[str, Any]:
    """Run a read-only SQL query over a cached Parquet file.

    Use the ``file_path`` returned by ``fetch_health_data``. The query runs
    via DuckDB with the cached Parquet registered as view ``data``; a LIMIT
    is appended if the query doesn't already carry one (default cap 200 rows).
    """
    return _query_data(file_path, sql)


@mcp.tool()
def list_cached() -> dict[str, Any]:
    """List all currently cached fetches (newest first)."""
    return {"cached": _list_cached()}


@mcp.tool()
def clear_cache(cache_key: str | None = None) -> dict[str, Any]:
    """Clear one cache entry (by cache_key) or the whole cache (if omitted)."""
    return _clear_cache(cache_key)


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------

@mcp.resource("datasus://systems")
def systems_resource() -> str:
    """Catalogue of all systems (JSON)."""
    return json.dumps(
        {"systems": [serialise_system(s) for s in SYSTEMS.values()]},
        ensure_ascii=False,
        indent=2,
    )


@mcp.resource("datasus://system/{system_id}/schema")
def system_schema_resource(system_id: str) -> str:
    """Static schema description for a system (datasets + periods)."""
    spec = get_system(system_id)
    return json.dumps(serialise_system(spec), ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

@mcp.prompt()
def epidemiological_profile(state: str, year: int) -> str:
    """Generate a prompt to build an epidemiological profile for a state/year."""
    return (
        f"Build an epidemiological profile for Brazilian state {state} in {year}.\n"
        "Steps:\n"
        "1. Call list_datasets to confirm coverage.\n"
        f"2. fetch_health_data(system='sim', years={year}, states='{state}') "
        "to get mortality data.\n"
        "3. query_cached_data with the returned file_path to aggregate deaths "
        "by cause and municipality.\n"
        "4. Summarise the top causes of death and most affected municipalities.\n"
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """Run the MCP server over stdio (default transport)."""
    mcp.run()


if __name__ == "__main__":
    main()
