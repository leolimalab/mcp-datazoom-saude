"""Tests for analytics: DuckDB query/aggregate/summarize over Parquet."""

from __future__ import annotations

import pytest

from mcp_datazoom_saude.analytics import aggregate_data, query_data, summarize_columns


def test_query_data_select_all(sample_parquet):
    out = query_data(str(sample_parquet), "SELECT * FROM data")
    assert out["row_count"] == 5
    assert out["columns"] == ["CODMUN", "SEXO", "IDADE", "CAUSABAS"]
    assert out["truncated"] is False


def test_query_data_group_by(sample_parquet):
    out = query_data(
        str(sample_parquet),
        "SELECT CODMUN, COUNT(*) AS n FROM data GROUP BY CODMUN ORDER BY n DESC",
    )
    assert out["row_count"] == 3
    # 120040 and 120020 both have n=2 (tie); 120060 has n=1.
    by_mun = {r["CODMUN"]: r["n"] for r in out["rows"]}
    assert by_mun["120040"] == 2
    assert by_mun["120020"] == 2
    assert by_mun["120060"] == 1
    # The row with n=1 must be last.
    assert out["rows"][-1]["n"] == 1


def test_query_data_auto_limit(tmp_path):
    # Build a Parquet with 300 rows to trigger the cap (default 200).
    import pyarrow as pa
    import pyarrow.parquet as pq

    tbl = pa.table({"X": list(range(300))})
    path = tmp_path / "big.parquet"
    pq.write_table(tbl, path)
    out = query_data(str(path), "SELECT * FROM data")
    assert out["row_count"] == 200
    assert out["truncated"] is True


def test_query_data_explicit_limit_respected(sample_parquet):
    out = query_data(str(sample_parquet), "SELECT * FROM data LIMIT 2")
    assert out["row_count"] == 2
    assert out["truncated"] is False


def test_aggregate_data_default_count(sample_parquet):
    out = aggregate_data(str(sample_parquet), group_by=["CODMUN"])
    assert out["row_count"] == 3
    cols = out["columns"]
    assert "CODMUN" in cols and "count" in cols


def test_aggregate_data_custom_metrics(sample_parquet):
    out = aggregate_data(
        str(sample_parquet),
        group_by=["SEXO"],
        metrics=[{"name": "n", "expr": "COUNT(*)"}, {"name": "avg_age", "expr": "AVG(IDADE)"}],
    )
    assert out["row_count"] == 2
    rows_by_sex = {r["SEXO"]: r for r in out["rows"]}
    assert rows_by_sex["1"]["n"] == 3
    assert rows_by_sex["2"]["n"] == 2


def test_aggregate_data_empty_group_by_raises(sample_parquet):
    with pytest.raises(ValueError):
        aggregate_data(str(sample_parquet), group_by=[])


def test_summarize_columns_all(sample_parquet):
    out = summarize_columns(str(sample_parquet))
    assert set(out.keys()) == {"CODMUN", "SEXO", "IDADE", "CAUSABAS"}
    assert out["CODMUN"]["n"] == 5
    assert out["CODMUN"]["n_unique"] == 3
    # IDADE is inferred as numeric by DuckDB; min/max are ints.
    assert out["IDADE"]["min"] == 19
    assert out["IDADE"]["max"] == 67
    assert out["IDADE"]["numeric"] is True
    assert out["IDADE"]["avg"] is not None
    # CODMUN is a string code.
    assert out["CODMUN"]["numeric"] is False
    assert out["CODMUN"]["avg"] is None


def test_summarize_columns_subset(sample_parquet):
    out = summarize_columns(str(sample_parquet), columns=["SEXO"])
    assert list(out.keys()) == ["SEXO"]
    assert out["SEXO"]["n_unique"] == 2
