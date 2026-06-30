"""Shared pytest fixtures.

Tests are designed to be network-free and deterministic. We build small
in-memory Parquet files and patch the PySUS backend so fetch/query paths
can be exercised without hitting DATASUS.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest


# Force cache into a per-test tmp dir BEFORE importing the package modules,
# so Settings/Paths resolve against the isolated location.
@pytest.fixture(autouse=True)
def _isolated_cache(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    monkeypatch.setenv("MCP_DZS_CACHE_DIR", str(cache))
    # Reload config so Settings picks up the env var.
    import importlib

    import mcp_datazoom_saude.config as cfg

    importlib.reload(cfg)
    import mcp_datazoom_saude.cache as cachemod

    importlib.reload(cachemod)
    import mcp_datazoom_saude.analytics as anmod

    importlib.reload(anmod)
    import mcp_datazoom_saude.server as srvmod

    importlib.reload(srvmod)
    yield
    # Cleanup is automatic via tmp_path.


@pytest.fixture()
def sample_parquet(tmp_path) -> Path:
    """A tiny Parquet file with deterministic data for analytics tests."""
    tbl = pa.table(
        {
            "CODMUN": ["120040", "120040", "120020", "120020", "120060"],
            "SEXO": ["1", "2", "1", "2", "1"],
            "IDADE": [28, 35, 42, 19, 67],
            "CAUSABAS": ["I500", "I500", "J00", "J00", "C50"],
        }
    )
    path = tmp_path / "sample.parquet"
    pq.write_table(tbl, path)
    return path


@pytest.fixture()
def sample_table() -> pa.Table:
    """An in-memory pyarrow Table matching the mortality-ish shape."""
    return pa.table(
        {
            "CODMUN": ["120040", "120040", "120020", "120020", "120060"],
            "SEXO": ["1", "2", "1", "2", "1"],
            "IDADE": ["28", "35", "42", "19", "67"],
            "CAUSABAS": ["I500", "I500", "J00", "J00", "C50"],
        }
    )
