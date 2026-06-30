"""Configuration: paths, env vars, runtime limits.

All settings are environment-overridable so the same package works
across Claude Code, Codex, Opencode, Cursor and VS Code Copilot without
per-harness edits.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings, overridable via environment variables.

    Env prefix: ``MCP_DZS_`` (e.g. ``MCP_DZS_CACHE_DIR``).
    """

    model_config = SettingsConfigDict(
        env_prefix="MCP_DZS_",
        env_file=".env",
        extra="ignore",
    )

    # --- Cache -------------------------------------------------------------
    cache_dir: Path = Field(
        default_factory=lambda: Path.home() / ".cache" / "mcp-datazoom-saude",
        description="Directory where fetched Parquet files and sidecar JSON are stored.",
    )

    # --- Query limits (anti context-flood) --------------------------------
    max_query_rows: int = Field(
        default=200,
        ge=1,
        le=100_000,
        description="Hard cap on rows returned by query_data / aggregate_data.",
    )
    head_rows: int = Field(
        default=5,
        ge=0,
        le=100,
        description="Rows of preview returned in fetch manifests.",
    )

    # --- Network -----------------------------------------------------------
    fetch_timeout_s: int = Field(
        default=600,
        ge=10,
        description="Per-fetch timeout in seconds (DATASUS can be slow).",
    )
    fetch_retries: int = Field(
        default=3,
        ge=0,
        le=10,
        description="Retries on transient DATASUS errors (exponential backoff).",
    )

    # --- Logging -----------------------------------------------------------
    log_level: str = Field(default="INFO", description="Python logging level.")


settings = Settings()


class Paths(BaseModel):
    """Resolved filesystem paths derived from ``Settings``."""

    cache_dir: Path
    parquet_dir: Path
    sidecar_dir: Path
    pysus_cache: Path

    @classmethod
    def from_settings(cls, s: Settings) -> Paths:
        cache = s.cache_dir
        return cls(
            cache_dir=cache,
            parquet_dir=cache / "parquet",
            sidecar_dir=cache / "sidecar",
            pysus_cache=cache / "pysus",
        )

    def ensure(self) -> None:
        for p in (self.cache_dir, self.parquet_dir, self.sidecar_dir, self.pysus_cache):
            p.mkdir(parents=True, exist_ok=True)


paths = Paths.from_settings(settings)
paths.ensure()

# Tell PySUS to keep its own cache inside ours (optional; PySUS honours
# PYSUS_CACHEPATH). Set only if the user hasn't overridden it.
if "PYSUS_CACHEPATH" not in os.environ:
    os.environ["PYSUS_CACHEPATH"] = str(paths.pysus_cache)
