"""Integration tests for the MCP server tools (in-process, no network).

We patch the PySUS backend with a fake so fetch_health_data / query_cached_data
can be exercised end-to-end without hitting DATASUS.
"""

from __future__ import annotations

import pyarrow as pa
import pytest


@pytest.fixture()
def fake_fetch(monkeypatch, tmp_path):
    """Patch backend.fetch to return a deterministic table written to tmp Parquet."""
    def fake_fetch(params):
        tbl = pa.table(
            {
                "CODMUN": ["120040", "120040", "120020", "120020", "120060"],
                "SEXO": ["1", "2", "1", "2", "1"],
                "IDADE": ["28", "35", "42", "19", "67"],
                "CAUSABAS": ["I500", "I500", "J00", "J00", "C50"],
            }
        )
        return tbl, "test:fake", 0.123

    import mcp_datazoom_saude.server as srv

    monkeypatch.setattr(srv, "pysus_fetch", fake_fetch)


def test_list_datasets_tool():
    from mcp_datazoom_saude.server import list_datasets

    out = list_datasets()
    assert "mvp_systems" in out
    assert "sim" in out["mvp_systems"]
    assert len(out["systems"]) == 9


def test_list_states_tool():
    from mcp_datazoom_saude.server import list_states

    out = list_states()
    assert len(out["states"]) == 27
    assert out["all"] == "all"


def test_describe_dataset_tool():
    from mcp_datazoom_saude.server import describe_dataset

    out = describe_dataset(system="cnes", dataset="lt")
    assert out["dataset"]["id"] == "lt"
    assert out["dataset"]["groups"] == ["LT"]


def test_fetch_then_query_flow(fake_fetch):
    from mcp_datazoom_saude.server import (
        clear_cache,
        fetch_health_data,
        list_cached,
        query_cached_data,
    )

    # Fetch (uses fake backend).
    m = fetch_health_data(system="sim", years=2020, states="AC")
    assert m["cache_hit"] is False
    assert m["rows"] == 5
    assert m["cols"] == 4
    assert m["cache_key"]  # non-empty
    assert len(m["schema"]) == 4
    assert len(m["head"]) == 5

    # Second identical fetch should hit cache.
    m2 = fetch_health_data(system="sim", years=2020, states="AC")
    assert m2["cache_hit"] is True
    assert m2["cache_key"] == m["cache_key"]

    # Query the cached Parquet.
    q = query_cached_data(m["file_path"], "SELECT SEXO, COUNT(*) AS n FROM data GROUP BY SEXO")
    assert q["row_count"] == 2
    sexes = {r["SEXO"]: r["n"] for r in q["rows"]}
    assert sexes == {"1": 3, "2": 2}

    # list_cached shows one entry.
    lc = list_cached()
    assert len(lc["cached"]) == 1

    # clear_cache wipes it.
    clear_cache()
    assert len(list_cached()["cached"]) == 0


def test_fetch_requires_month_for_sih(fake_fetch):
    from mcp_datazoom_saude.server import fetch_health_data

    with pytest.raises(ValueError, match="months"):
        fetch_health_data(system="sih", years=2020, states="AC", dataset="reduced_aih")


def test_fetch_unknown_system_raises(fake_fetch):
    from mcp_datazoom_saude.server import fetch_health_data

    with pytest.raises(KeyError):
        fetch_health_data(system="bogus", years=2020, states="AC")
