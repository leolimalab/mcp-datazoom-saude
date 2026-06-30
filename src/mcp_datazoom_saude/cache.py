"""Cache: deterministic keys, Parquet persistence, JSON sidecar manifests.

A fetch with parameters ``(system, dataset, years, states, raw, keep_all, language)``
maps to a stable ``cache_key`` (sha1 of the canonical JSON of those params).
On disk we store:

* ``parquet/<cache_key>.parquet``  — the data, in Apache Parquet
* ``sidecar/<cache_key>.json``     — manifest: params, schema, nrow/ncol,
                                     head preview, bytes, fetched_at, source

Re-requests with identical params return the cached manifest instantly
and skip the (slow) DATASUS download.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from .config import paths, settings
from .metadata import STATE_ALL


@dataclass(frozen=True)
class FetchParams:
    """Canonical description of a fetch request — used as cache key input."""

    system: str
    dataset: str | None
    years: tuple[int, ...]
    states: tuple[str, ...]
    months: tuple[int, ...] | None = None
    raw_data: bool = False
    keep_all: bool = False
    language: str = "eng"

    def cache_key(self) -> str:
        payload = {
            "system": self.system.lower(),
            "dataset": self.dataset,
            "years": sorted(self.years),
            "states": sorted(s.upper() for s in self.states),
            "months": sorted(self.months) if self.months else None,
            "raw_data": self.raw_data,
            "keep_all": self.keep_all,
            "language": self.language.lower(),
        }
        canon = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha1(canon.encode("utf-8")).hexdigest()[:16]

    def parquet_path(self) -> Path:
        return paths.parquet_dir / f"{self.cache_key()}.parquet"

    def sidecar_path(self) -> Path:
        return paths.sidecar_dir / f"{self.cache_key()}.json"


@dataclass
class Manifest:
    """Metadata returned to the LLM after a fetch (never the microdata)."""

    cache_key: str
    system: str
    dataset: str | None
    years: list[int]
    states: list[str]
    months: list[int] | None
    raw_data: bool
    keep_all: bool
    language: str
    file_path: str
    rows: int
    cols: int
    bytes: int
    schema: list[dict[str, Any]]
    head: list[dict[str, Any]]
    fetched_at: float
    elapsed_s: float
    source: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)


def _arrow_schema_to_json(schema: pa.Schema) -> list[dict[str, Any]]:
    return [
        {"name": f.name, "type": str(f.type), "nullable": f.nullable}
        for f in schema
    ]


def _rows_to_json(table: pa.Table, n: int) -> list[dict[str, Any]]:
    if n <= 0:
        return []
    head = table.slice(0, n).to_pylist()
    return head


def write_parquet_and_manifest(
    table: pa.Table,
    params: FetchParams,
    *,
    elapsed_s: float,
    source: str,
) -> Manifest:
    """Persist ``table`` as Parquet and write the sidecar manifest."""
    pq_path = params.parquet_path()
    sidecar_path = params.sidecar_path()
    pq_path.parent.mkdir(parents=True, exist_ok=True)
    sidecar_path.parent.mkdir(parents=True, exist_ok=True)

    pq.write_table(table, pq_path, compression="zstd")
    size = pq_path.stat().st_size

    manifest = Manifest(
        cache_key=params.cache_key(),
        system=params.system,
        dataset=params.dataset,
        years=sorted(params.years),
        states=sorted(params.states),
        months=sorted(params.months) if params.months else None,
        raw_data=params.raw_data,
        keep_all=params.keep_all,
        language=params.language,
        file_path=str(pq_path),
        rows=table.num_rows,
        cols=table.num_columns,
        bytes=size,
        schema=_arrow_schema_to_json(table.schema),
        head=_rows_to_json(table, settings.head_rows),
        fetched_at=time.time(),
        elapsed_s=round(elapsed_s, 3),
        source=source,
    )
    sidecar_path.write_text(manifest.to_json(), encoding="utf-8")
    return manifest


def read_manifest(cache_key: str) -> Manifest | None:
    """Return the manifest for ``cache_key`` or ``None`` if not cached."""
    sidecar = paths.sidecar_dir / f"{cache_key}.json"
    if not sidecar.exists():
        return None
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    return Manifest(**data)


def list_cached() -> list[dict[str, Any]]:
    """List all cached manifests (newest first)."""
    out: list[dict[str, Any]] = []
    for sidecar in paths.sidecar_dir.glob("*.json"):
        try:
            m = json.loads(sidecar.read_text(encoding="utf-8"))
            out.append(m)
        except (OSError, json.JSONDecodeError):
            continue
    out.sort(key=lambda m: m.get("fetched_at", 0), reverse=True)
    return out


def clear_cache(cache_key: str | None = None) -> dict[str, Any]:
    """Clear one cache entry (``cache_key``) or the whole cache (``None``)."""
    if cache_key:
        removed = 0
        for p in (paths.parquet_dir / f"{cache_key}.parquet",
                  paths.sidecar_dir / f"{cache_key}.json"):
            if p.exists():
                p.unlink()
                removed += 1
        return {"cache_key": cache_key, "removed_files": removed}
    removed = 0
    for d in (paths.parquet_dir, paths.sidecar_dir):
        for p in d.glob("*"):
            if p.is_file():
                p.unlink()
                removed += 1
    return {"cache_key": None, "removed_files": removed}


def normalise_states(states: str | list[str] | None) -> tuple[str, ...]:
    """Normalise the ``states`` argument into a tuple of UF codes or ``("all",)``."""
    if states is None or states == STATE_ALL:
        return (STATE_ALL,)
    if isinstance(states, str):
        states = [states]
    return tuple(s.upper() for s in states)


def normalise_years(years: int | list[int]) -> tuple[int, ...]:
    if isinstance(years, int):
        return (years,)
    return tuple(sorted(set(int(y) for y in years)))
