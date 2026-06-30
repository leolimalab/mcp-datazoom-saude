"""Analytics: SQL and aggregation over cached Parquet files via DuckDB.

All entry points return **capped** JSON-ready payloads to avoid flooding
the LLM context. ``max_query_rows`` is enforced at the DuckDB level via
``LIMIT`` when the user query doesn't already carry one.
"""

from __future__ import annotations

from typing import Any

import duckdb
import pyarrow as pa

from .config import settings


def _connect(parquet_path: str) -> duckdb.DuckDBPyConnection:
    """Open an in-memory DuckDB connection and register the Parquet as a view."""
    con = duckdb.connect(database=":memory:")
    # DuckDB does not accept prepared parameters inside CREATE VIEW ... read_parquet(?),
    # so we interpolate the path with single-quote escaping.
    escaped = parquet_path.replace("'", "''")
    con.execute(f"CREATE VIEW data AS SELECT * FROM read_parquet('{escaped}');")
    return con


def _enforce_limit(sql: str, cap: int) -> str:
    """Append ``LIMIT cap`` if the user SQL has no top-level LIMIT."""
    stripped = sql.strip().lower()
    if " limit " in stripped or stripped.endswith("limit"):
        return sql
    return f"{sql.rstrip(';')} LIMIT {cap}"


def query_data(parquet_path: str, sql: str) -> dict[str, Any]:
    """Run ``sql`` over the cached Parquet at ``parquet_path``.

    ``sql`` must be a SELECT (read-only). A LIMIT is appended if missing.
    Returns ``{columns, rows, truncated, row_count}``.
    """
    cap = settings.max_query_rows
    sql_limited = _enforce_limit(sql, cap)
    con = _connect(parquet_path)
    try:
        rel = con.sql(sql_limited)
        if rel is None:
            return {"columns": [], "rows": [], "truncated": False, "row_count": 0}
        table: pa.Table = rel.to_arrow_table()
        rows = table.to_pylist()
        truncated = len(rows) >= cap
        return {
            "columns": table.column_names,
            "rows": rows,
            "truncated": truncated,
            "row_count": len(rows),
            "limit_applied": cap,
        }
    finally:
        con.close()


def aggregate_data(
    parquet_path: str,
    group_by: list[str],
    metrics: list[dict[str, Any]] | None = None,
    where: str | None = None,
) -> dict[str, Any]:
    """Compute group-by aggregates over the cached Parquet.

    ``metrics`` is a list of ``{"name": str, "expr": str}`` where ``expr`` is a
    SQL expression (e.g. ``COUNT(*)``, ``AVG(valor)``, ``SUM(qtd)::INTEGER``).
    Defaults to ``[{"name": "count", "expr": "COUNT(*)"}]``.
    """
    if not group_by:
        raise ValueError("`group_by` must contain at least one column.")
    if metrics is None:
        metrics = [{"name": "count", "expr": "COUNT(*)"}]

    select = ", ".join(group_by)
    agg = ", ".join(f'{m["expr"]} AS "{m["name"]}"' for m in metrics)
    where_sql = f"WHERE {where}" if where else ""
    sql = (
        f"SELECT {select}, {agg} FROM data {where_sql} "
        f"GROUP BY {select} ORDER BY {select}"
    )
    return query_data(parquet_path, sql)


def summarize_columns(
    parquet_path: str,
    columns: list[str] | None = None,
) -> dict[str, Any]:
    """Per-column summary (min/max/mean/unique/nulls) over the cached Parquet."""
    con = _connect(parquet_path)
    try:
        if columns is None:
            cols_df = con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'data' ORDER BY ordinal_position"
            ).fetchall()
            columns = [r[0] for r in cols_df]

        # Discover numeric columns once so AVG is only applied where valid.
        numeric_cols: set[str] = set()
        type_rows = con.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_name = 'data'"
        ).fetchall()
        numeric_types = {
            "TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT",
            "FLOAT", "DOUBLE", "DECIMAL", "REAL",
        }
        for col_name, dtype in type_rows:
            if dtype.upper() in numeric_types:
                numeric_cols.add(col_name)

        out: dict[str, Any] = {}
        for col in columns:
            avg_expr = f'AVG("{col}")' if col in numeric_cols else "NULL"
            row = con.execute(
                "SELECT"
                "  COUNT(*) AS n,"
                f'  COUNT("{col}") AS non_null,'
                f'  COUNT(DISTINCT "{col}") AS n_unique,'
                f'  MIN("{col}") AS min,'
                f'  MAX("{col}") AS max,'
                f"  {avg_expr} AS avg"
                " FROM data"
            ).fetchone()
            if row is None:
                continue
            n, non_null, n_unique, mn, mx, avg = row
            out[col] = {
                "n": int(n) if n is not None else None,
                "non_null": int(non_null) if non_null is not None else None,
                "n_unique": int(n_unique) if n_unique is not None else None,
                "min": mn,
                "max": mx,
                "avg": avg,
                "numeric": col in numeric_cols,
            }
        return out
    finally:
        con.close()
