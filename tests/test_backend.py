"""Tests for the PySUS backend wrapper (mocked — no network)."""

from __future__ import annotations

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from mcp_datazoom_saude.backend import fetch
from mcp_datazoom_saude.cache import FetchParams


def _make_fake_parquet(tmp_path, name="fake.parquet") -> str:
    tbl = pa.table({"CODMUN": ["120040", "120020"], "SEXO": ["1", "2"], "IDADE": ["28", "35"]})
    path = tmp_path / name
    pq.write_table(tbl, path)
    return str(path)


def test_fetch_returns_table_with_mocked_pysus(tmp_path, monkeypatch):
    """fetch() should union Parquet paths returned by a mocked PySUS function."""
    fake_parquet = _make_fake_parquet(tmp_path)

    def fake_fn(**kwargs):
        # Return list of paths (PySUS default mode).
        return [fake_parquet]

    # Patch the PySUS import inside backend._pysus_fn.
    monkeypatch.setattr("mcp_datazoom_saude.backend._pysus_fn", lambda system: fake_fn)

    params = FetchParams("sim", "general", (2020,), ("AC",))
    table, source, elapsed = fetch(params)
    assert table.num_rows == 2
    assert table.num_columns == 3
    assert "pysus:sim(general)" in source
    assert elapsed >= 0


def test_fetch_states_all_iterates_27(tmp_path, monkeypatch):
    """states='all' should call the PySUS function once per UF (27 calls)."""
    fake_parquet = _make_fake_parquet(tmp_path)

    calls: list[dict] = []

    def fake_fn(**kwargs):
        calls.append(kwargs)
        return [fake_parquet]

    monkeypatch.setattr(
        "mcp_datazoom_saude.backend._pysus_fn", lambda system: fake_fn
    )

    params = FetchParams("sim", "general", (2020,), ("all",))
    table, _source, _elapsed = fetch(params)
    assert len(calls) == 27
    # Each call has a single UF in state.
    states_seen = {c["state"] for c in calls}
    assert len(states_seen) == 27
    # The union has 27 * 2 = 54 rows.
    assert table.num_rows == 54


def test_fetch_empty_result_raises(tmp_path, monkeypatch):
    """fetch() should raise RuntimeError when PySUS returns no paths."""

    def fake_fn(**kwargs):
        return []

    monkeypatch.setattr(
        "mcp_datazoom_saude.backend._pysus_fn", lambda system: fake_fn
    )

    params = FetchParams("sim", "general", (2020,), ("AC",))
    with pytest.raises(RuntimeError, match="no files"):
        fetch(params)


def test_fetch_sih_passes_month(tmp_path, monkeypatch):
    """SIH requires month — fetch() must forward it to the PySUS function."""
    fake_parquet = _make_fake_parquet(tmp_path)

    captured: dict = {}

    def fake_fn(**kwargs):
        captured.update(kwargs)
        return [fake_parquet]

    monkeypatch.setattr(
        "mcp_datazoom_saude.backend._pysus_fn", lambda system: fake_fn
    )

    params = FetchParams(
        "sih", "reduced_aih", (2020,), ("AC",), months=(1,)
    )
    fetch(params)
    assert captured.get("month") == [1]
    assert captured.get("group") == "RD"


def test_fetch_unknown_system_raises():
    params = FetchParams("bogus", None, (2020,), ("AC",))
    with pytest.raises(KeyError):
        fetch(params)
