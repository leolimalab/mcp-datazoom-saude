"""PySUS backend wrapper.

Translates MCP-level fetch requests (system + dataset + years + states + months)
into PySUS 2.x high-level function calls and returns a unified ``pyarrow.Table``.

PySUS functions return either:
  * a ``list[str]`` of local Parquet paths (default), or
  * a ``pandas.DataFrame`` (when ``as_dataframe=True``).

We always request the *list of paths* mode and read them ourselves with
pyarrow so we control schema union behaviour and keep memory bounded.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from .cache import FetchParams
from .metadata import DatasetSpec, SystemId, SystemSpec, get_dataset_spec, get_system

# Map datazoom.saude dataset ids -> PySUS ``group=`` codes where non-trivial.
# PySUS uses the DATASUS group acronyms (DO, DOEXT, DOINF, DOMAT, DOFET, ...).
_GROUP_MAP: dict[SystemId, dict[str, str | None]] = {
    SystemId.SIM: {
        "general": None,
        "fetal": "DOfet",
        "external_causes": "DOext",
        "infant": "DOinf",
        "maternal": "DOmat",
    },
    SystemId.SIH: {
        "reduced_aih": "RD",
        "professional_services": "SP",
        "rejected_aih": "RJ",
        "rejected_aih_error": "ER",
    },
    SystemId.CNES: {
        "lt": "LT",
    },
    SystemId.SIA: {
        "ambulatory_production": "PA",
        "medicines": "AM",
    },
}


def _resolve_group(system: SystemSpec, dataset: DatasetSpec) -> str | None:
    """Resolve the PySUS ``group`` parameter for a (system, dataset) pair."""
    table = _GROUP_MAP.get(system.id, {})
    return table.get(dataset.id, None)


def _pysus_fn(system: SystemSpec) -> Callable[..., Any]:
    import pysus

    fn = getattr(pysus, system.pysus_fn, None)
    if fn is None:
        raise RuntimeError(
            f"PySUS does not expose function '{system.pysus_fn}' "
            f"(required for system '{system.id.value}')."
        )
    return fn


def _read_parquet_paths(paths: list[str]) -> pa.Table:
    """Read a list of Parquet files into one Table (schema union)."""
    tables = [pq.read_table(p) for p in paths if p and p.endswith(".parquet")]
    if not tables:
        raise RuntimeError("PySUS returned no Parquet files for the request.")
    if len(tables) == 1:
        return tables[0]
    # Union schemas: pyarrow concat_tables promotes differing types when possible.
    return pa.concat_tables(tables, promote_options="default")


def fetch(params: FetchParams) -> tuple[pa.Table, str, float]:
    """Run a PySUS fetch and return ``(table, source_label, elapsed_seconds)``.

    Raises ``RuntimeError`` on PySUS-level failures or empty results.
    """
    system = get_system(params.system)
    dataset = get_dataset_spec(system, params.dataset)
    group = _resolve_group(system, dataset)
    fn = _pysus_fn(system)

    states = list(params.states)
    years = list(params.years)
    months = list(params.months) if params.months else None

    # PySUS expects a single state string (no "all"); if "all" was requested we
    # iterate over the 27 UFs and union the resulting tables. This mirrors the
    # datazoom.saude behaviour for states="all".
    if states == ["all"]:
        from .metadata import STATES

        state_list = list(STATES)
    else:
        state_list = states

    t0 = time.perf_counter()
    parquet_paths: list[str] = []

    for uf in state_list:
        kwargs: dict[str, Any] = {"state": uf, "year": years}
        if group is not None:
            kwargs["group"] = group
        if months is not None and system.requires_month:
            kwargs["month"] = months
        # Request list-of-paths (default) — never as_dataframe.
        result = fn(**kwargs)
        if isinstance(result, list):
            parquet_paths.extend(result)
        else:
            # PySUS returned a DataFrame unexpectedly; convert to Table directly.
            import pandas as pd

            if isinstance(result, pd.DataFrame):
                parquet_paths.append(_df_to_temp_parquet(result, params, uf))

    if not parquet_paths:
        raise RuntimeError(
            f"PySUS returned no files for {system.id.value}/{dataset.id} "
            f"years={years} states={states} months={months}. "
            "The dataset may not be available for the requested period/region."
        )

    table = _read_parquet_paths(parquet_paths)
    elapsed = time.perf_counter() - t0
    source = f"pysus:{system.pysus_fn}({dataset.id})"
    return table, source, elapsed


def _df_to_temp_parquet(df: Any, params: FetchParams, uf: str) -> str:
    """Emergency path: PySUS returned a DataFrame; persist it to a temp Parquet."""
    import tempfile

    table = pa.Table.from_pandas(df, preserve_index=False)
    fd, path = tempfile.mkstemp(
        prefix=f"{params.cache_key()}_{uf}_",
        suffix=".parquet",
        dir=str(params.parquet_path().parent),
    )
    import os

    os.close(fd)
    pq.write_table(table, path, compression="zstd")
    return path
