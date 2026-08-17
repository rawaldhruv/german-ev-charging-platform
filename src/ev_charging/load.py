"""Load transformed data into CSV files or PostgreSQL."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_outputs(
    output_dir: Path,
    tables: dict[str, list[dict[str, Any]]],
    analytics: dict[str, list[dict[str, Any]]],
    reconciliation: dict[str, Any],
) -> None:
    powerbi_dir = output_dir / "powerbi"
    analytics_dir = output_dir / "processed"
    reports_dir = output_dir / "reports"
    for name, rows in tables.items():
        write_csv(powerbi_dir / f"{name}.csv", rows)
    for name, rows in analytics.items():
        write_csv(analytics_dir / f"{name}.csv", rows)
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "reconciliation.json").write_text(
        json.dumps(reconciliation, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def load_postgres(
    dsn: str,
    schema_sql: Path,
    tables: dict[str, list[dict[str, Any]]],
    views_sql: Path | None = None,
) -> None:
    """Atomically replace the PostgreSQL snapshot with psycopg COPY."""
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError("Install requirements.txt to enable PostgreSQL loading.") from exc

    order = ["pipeline_run", "dim_operator", "dim_location", "dim_connector", "dim_date", "fact_charging_point", "fact_quality_issue"]
    with psycopg.connect(dsn) as connection:
        with connection.cursor() as cursor:
            cursor.execute(schema_sql.read_text(encoding="utf-8"))
            cursor.execute(
                """
                TRUNCATE TABLE
                    ev_charging.fact_quality_issue,
                    ev_charging.fact_charging_point,
                    ev_charging.dim_date,
                    ev_charging.dim_connector,
                    ev_charging.dim_location,
                    ev_charging.dim_operator,
                    ev_charging.pipeline_run
                """
            )
            for table in order:
                rows = tables[table]
                if not rows:
                    continue
                columns = list(rows[0])
                quoted = ", ".join(f'"{column}"' for column in columns)
                with cursor.copy(f"COPY ev_charging.{table} ({quoted}) FROM STDIN") as copy:
                    for row in rows:
                        copy.write_row([row[column] if row[column] != "" else None for column in columns])
            if views_sql is not None:
                cursor.execute(views_sql.read_text(encoding="utf-8"))
        connection.commit()
