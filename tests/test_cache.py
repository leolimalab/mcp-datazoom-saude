"""Tests for cache: FetchParams keys, Manifest persistence, list/clear."""

from __future__ import annotations

from mcp_datazoom_saude.cache import (
    FetchParams,
    clear_cache,
    list_cached,
    normalise_states,
    normalise_years,
    read_manifest,
    write_parquet_and_manifest,
)


def test_cache_key_deterministic():
    p1 = FetchParams("sim", "general", (2020,), ("AC",))
    p2 = FetchParams("sim", "general", (2020,), ("AC",))
    assert p1.cache_key() == p2.cache_key()
    assert len(p1.cache_key()) == 16


def test_cache_key_differs_by_year():
    p1 = FetchParams("sim", "general", (2020,), ("AC",))
    p2 = FetchParams("sim", "general", (2021,), ("AC",))
    assert p1.cache_key() != p2.cache_key()


def test_cache_key_differs_by_state():
    p1 = FetchParams("sim", "general", (2020,), ("AC",))
    p2 = FetchParams("sim", "general", (2020,), ("SP",))
    assert p1.cache_key() != p2.cache_key()


def test_cache_key_case_insensitive_state():
    p1 = FetchParams("sim", "general", (2020,), ("ac",))
    p2 = FetchParams("sim", "general", (2020,), ("AC",))
    assert p1.cache_key() == p2.cache_key()


def test_cache_key_unsorted_years_same():
    p1 = FetchParams("sim", "general", (2018, 2020), ("AC",))
    p2 = FetchParams("sim", "general", (2020, 2018), ("AC",))
    assert p1.cache_key() == p2.cache_key()


def test_normalise_states_all():
    assert normalise_states(None) == ("all",)
    assert normalise_states("all") == ("all",)


def test_normalise_states_list_uppercased():
    assert normalise_states(["rj", "sp"]) == ("RJ", "SP")


def test_normalise_years_int():
    assert normalise_years(2020) == (2020,)


def test_normalise_years_sorted_unique():
    assert normalise_years([2020, 2018, 2020]) == (2018, 2020)


def test_write_and_read_manifest(sample_table):
    params = FetchParams("sim", "general", (2020,), ("AC",))
    manifest = write_parquet_and_manifest(
        sample_table, params, elapsed_s=1.23, source="test"
    )
    assert manifest.rows == 5
    assert manifest.cols == 4
    assert manifest.cache_key == params.cache_key()
    assert len(manifest.schema) == 4
    assert len(manifest.head) == 5  # default head_rows

    # Sidecar JSON exists and is readable.
    cached = read_manifest(params.cache_key())
    assert cached is not None
    assert cached.rows == 5
    assert cached.system == "sim"


def test_list_cached_returns_entries(sample_table):
    params = FetchParams("sinasc", None, (2018,), ("AC",))
    write_parquet_and_manifest(sample_table, params, elapsed_s=0.5, source="t")
    items = list_cached()
    assert len(items) == 1
    assert items[0]["system"] == "sinasc"


def test_clear_cache_single_key(sample_table):
    params = FetchParams("sim", "general", (2020,), ("AC",))
    write_parquet_and_manifest(sample_table, params, elapsed_s=0.1, source="t")
    key = params.cache_key()
    result = clear_cache(key)
    assert result["removed_files"] >= 2
    assert read_manifest(key) is None


def test_clear_cache_all(sample_table):
    for yr in (2018, 2019, 2020):
        p = FetchParams("sim", "general", (yr,), ("AC",))
        write_parquet_and_manifest(sample_table, p, elapsed_s=0.1, source="t")
    result = clear_cache()
    assert result["removed_files"] >= 6  # 3 parquets + 3 sidecars
    assert list_cached() == []
