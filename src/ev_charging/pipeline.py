"""Pipeline orchestration."""

from __future__ import annotations

from datetime import UTC, datetime

from .config import PipelineConfig
from .extract import inspect_source, iter_source_rows
from .load import write_outputs
from .transform import TransformResult, transform_rows


def run_pipeline(config: PipelineConfig, run_id: str | None = None) -> TransformResult:
    run_id = run_id or datetime.now(UTC).strftime("run_%Y%m%dT%H%M%SZ")
    metadata = inspect_source(config.source_path)
    result = transform_rows(iter_source_rows(config.source_path, metadata), metadata, config, run_id)
    write_outputs(config.output_dir, result.tables, result.analytics, result.reconciliation)
    return result
