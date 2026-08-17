"""Static integrity checks for generated CSV exports."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path


def rows(path: Path):
    with path.open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def verify(data_dir: Path) -> dict[str, object]:
    powerbi = data_dir / "powerbi"
    processed = data_dir / "processed"
    operator_keys = {row["operator_key"] for row in rows(powerbi / "dim_operator.csv")}
    location_keys = {row["location_key"] for row in rows(powerbi / "dim_location.csv")}
    connector_keys = {row["connector_key"] for row in rows(powerbi / "dim_connector.csv")}
    date_keys = {row["date_key"] for row in rows(powerbi / "dim_date.csv")}

    fact_count = 0
    charging_point_keys: set[str] = set()
    natural_keys: set[str] = set()
    stations: set[str] = set()
    invalid_fks = 0
    for row in rows(powerbi / "fact_charging_point.csv"):
        fact_count += 1
        charging_point_keys.add(row["charging_point_key"])
        natural_keys.add(row["point_natural_key"])
        stations.add(row["station_id"])
        invalid_fks += int(row["operator_key"] not in operator_keys)
        invalid_fks += int(row["location_key"] not in location_keys)
        invalid_fks += int(row["connector_key"] not in connector_keys)
        invalid_fks += int(bool(row["commissioning_date_key"]) and row["commissioning_date_key"] not in date_keys)

    pipeline = next(rows(powerbi / "pipeline_run.csv"))
    quality_count = sum(1 for _ in rows(powerbi / "fact_quality_issue.csv"))
    bundesland_total = sum(int(row["charging_points"]) for row in rows(processed / "bundesland_metrics.csv"))
    station_summary_total = sum(int(row["declared_point_count"]) for row in rows(processed / "station_summary.csv"))

    checks = {
        "fact_matches_pipeline_run": fact_count == int(pipeline["charging_points_loaded"]),
        "quality_matches_pipeline_run": quality_count == int(pipeline["quality_issues_logged"]),
        "charging_point_key_unique": len(charging_point_keys) == fact_count,
        "point_natural_key_unique": len(natural_keys) == fact_count,
        "all_foreign_keys_resolve": invalid_fks == 0,
        "bundesland_metrics_reconcile": bundesland_total == fact_count,
        "station_summary_reconciles": station_summary_total == fact_count,
        "pipeline_reconciliation_delta_zero": int(pipeline["reconciliation_delta"]) == 0,
    }
    raw_sources = sorted((data_dir / "raw").glob("*.csv"))
    if raw_sources:
        digest = hashlib.sha256()
        with raw_sources[0].open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        checks["raw_source_sha256_matches"] = digest.hexdigest() == pipeline["source_sha256"]
    report = {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "counts": {
            "stations": len(stations),
            "charging_points": fact_count,
            "operators": len(operator_keys),
            "locations": len(location_keys),
            "connectors": len(connector_keys),
            "date_rows": len(date_keys),
            "quality_issues": quality_count,
            "invalid_foreign_keys": invalid_fks,
            "raw_source_files": len(raw_sources),
        },
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = verify(args.data_dir)
    text = json.dumps(report, indent=2) + "\n"
    print(text, end="")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
