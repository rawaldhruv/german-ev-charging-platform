"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .config import DEFAULT_SOURCE_URL, PROJECT_ROOT, PipelineConfig
from .extract import download_source
from .load import load_postgres
from .pipeline import run_pipeline


def environment_float(name: str, default: float) -> float:
    """Read a numeric environment setting with a clear configuration error."""
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return float(value)
    except ValueError as exc:
        raise SystemExit(f"{name} must be a number, got {value!r}") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="German EV Charging Data Platform")
    subparsers = parser.add_subparsers(dest="command", required=True)
    download = subparsers.add_parser("download", help="Download the official monthly CSV")
    download.add_argument("--url", default=os.environ.get("EV_SOURCE_URL", DEFAULT_SOURCE_URL))
    download.add_argument("--destination", type=Path, required=True)
    run = subparsers.add_parser("run", help="Run extract, validate, transform and CSV load")
    run.add_argument("--source", type=Path, required=True)
    run.add_argument("--output", type=Path, default=PROJECT_ROOT / "data")
    run.add_argument("--run-id")
    run.add_argument("--source-url", default=os.environ.get("EV_SOURCE_URL", DEFAULT_SOURCE_URL))
    run.add_argument(
        "--hpc-threshold-kw",
        type=float,
        default=environment_float("EV_HPC_THRESHOLD_KW", 150.0),
    )
    run.add_argument(
        "--postgres",
        action="store_true",
        help="Also load DATABASE_URL into PostgreSQL",
    )
    serve = subparsers.add_parser("serve-dashboard", help="Serve the dashboard with the PostgreSQL API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--cache-ttl", type=float, default=30.0)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "download":
        print(download_source(args.url, args.destination))
        return 0
    if args.command == "serve-dashboard":
        dsn = os.environ.get("DASHBOARD_DATABASE_URL") or os.environ.get("DATABASE_URL")
        if not dsn:
            raise SystemExit("DASHBOARD_DATABASE_URL or DATABASE_URL is required to serve the live dashboard")
        from .dashboard_server import serve_dashboard

        serve_dashboard(
            dsn,
            PROJECT_ROOT / "dashboard",
            host=args.host,
            port=args.port,
            cache_ttl=args.cache_ttl,
        )
        return 0
    config = PipelineConfig(
        source_path=args.source,
        output_dir=args.output,
        source_url=args.source_url,
        hpc_threshold_kw=args.hpc_threshold_kw,
    )
    result = run_pipeline(config, args.run_id)
    if args.postgres:
        dsn = os.environ.get("DATABASE_URL")
        if not dsn:
            raise SystemExit("DATABASE_URL is required with --postgres")
        load_postgres(
            dsn,
            PROJECT_ROOT / "sql" / "01_schema.sql",
            result.tables,
            PROJECT_ROOT / "sql" / "02_views.sql",
        )
    print(json.dumps(result.reconciliation, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
