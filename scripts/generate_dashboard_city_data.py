"""Build the state-partitioned city data assets used by the dashboard."""

from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CITY_METRICS = ROOT / "data" / "processed" / "city_metrics.csv"
BUNDESLAND_METRICS = ROOT / "data" / "processed" / "bundesland_metrics.csv"
LOCATIONS = ROOT / "data" / "powerbi" / "dim_location.csv"
OPERATORS = ROOT / "data" / "powerbi" / "dim_operator.csv"
POINTS = ROOT / "data" / "powerbi" / "fact_charging_point.csv"
PIPELINE_RUN = ROOT / "data" / "powerbi" / "pipeline_run.csv"
DASHBOARD_DATA = ROOT / "dashboard" / "data"
STATE_DATA = DASHBOARD_DATA / "states"


def number(value: str, *, integer: bool = False) -> int | float:
    parsed = float(value or 0)
    return int(parsed) if integer else parsed


def slugify(value: str) -> str:
    """Return a deterministic, URL-safe filename stem for a Bundesland."""

    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", normalized.casefold()).strip("-")


def encoded_json(value: object) -> str:
    """Serialize compact JSON without allowing an HTML closing-tag sequence."""

    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def main() -> None:
    location_scope: dict[str, tuple[str, str]] = {}
    coordinates: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    with LOCATIONS.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            state, city = row["bundesland"], row["city"]
            location_scope[row["location_key"]] = (state, city)
            if state and city and row["latitude"] and row["longitude"]:
                coordinates[(state, city)].append((float(row["latitude"]), float(row["longitude"])))

    operator_names: dict[str, str] = {}
    with OPERATORS.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            operator_names[row["operator_key"]] = row["operator_name"]

    monthly: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    area_monthly: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    city_operators: dict[tuple[str, str], dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    area_operators: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    with POINTS.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            scope = location_scope.get(row["location_key"])
            if not scope or not all(scope):
                continue
            date_key = row["commissioning_date_key"]
            if len(date_key) >= 6:
                year_month = f"{date_key[:4]}-{date_key[4:6]}"
                monthly[scope][year_month] += 1
                area_monthly[scope[0]][year_month] += 1
                area_monthly["Germany"][year_month] += 1
            counts = city_operators[scope][row["operator_key"]]
            counts[0] += 1
            counts[1] += int(row["is_fast"] or 0)
            counts[2] += int(row["is_hpc"] or 0)
            for area in (scope[0], "Germany"):
                area_counts = area_operators[area][row["operator_key"]]
                area_counts[0] += 1
                area_counts[1] += int(row["is_fast"] or 0)
                area_counts[2] += int(row["is_hpc"] or 0)

    payload: list[list[object]] = []
    with CITY_METRICS.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            scope = (row["bundesland"], row["city"])
            coords = coordinates.get(scope, [])
            latitude = round(sum(lat for lat, _ in coords) / len(coords), 5) if coords else None
            longitude = round(sum(lon for _, lon in coords) / len(coords), 5) if coords else None

            running = 0
            history: list[list[object]] = []
            for year_month, new_points in sorted(monthly.get(scope, {}).items()):
                running += new_points
                history.append([year_month, new_points, running])

            leaders = sorted(
                city_operators.get(scope, {}).items(),
                key=lambda item: (-item[1][0], operator_names.get(item[0], "").casefold()),
            )[:7]
            operator_rows = [[operator_names.get(key, "Unknown"), *counts] for key, counts in leaders]

            payload.append(
                [
                    row["bundesland"],
                    row["city"],
                    number(row["stations"], integer=True),
                    number(row["charging_points"], integer=True),
                    number(row["fast_points"], integer=True),
                    number(row["hpc_points"], integer=True),
                    number(row["median_power_kw"]),
                    latitude,
                    longitude,
                    history,
                    operator_rows,
                ]
            )

    payload.sort(key=lambda item: (str(item[0]).casefold(), str(item[1]).casefold()))
    by_state: dict[str, list[list[object]]] = defaultdict(list)
    for city in payload:
        by_state[str(city[0])].append(city)

    STATE_DATA.mkdir(parents=True, exist_ok=True)
    state_files: dict[str, str] = {}
    for state, city_rows in sorted(by_state.items()):
        filename = f"{slugify(state)}.json"
        relative_path = f"states/{filename}"
        (STATE_DATA / filename).write_text(encoded_json(city_rows), encoding="utf-8")
        state_files[state] = relative_path

    states: list[dict[str, object]] = []
    with BUNDESLAND_METRICS.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            states.append(
                {
                    "bundesland": row["bundesland"],
                    "stations": number(row["stations"], integer=True),
                    "charging_points": number(row["charging_points"], integer=True),
                    "fast_points": number(row["fast_points"], integer=True),
                    "hpc_points": number(row["hpc_points"], integer=True),
                    "median_power_kw": number(row["median_power_kw"]),
                }
            )

    monthly_rows: list[dict[str, object]] = []
    for area, counts_by_month in sorted(area_monthly.items()):
        running = 0
        for year_month, new_points in sorted(counts_by_month.items()):
            running += new_points
            monthly_rows.append(
                {
                    "bundesland": area,
                    "year_month": year_month,
                    "new_points": new_points,
                    "cumulative": running,
                }
            )

    operator_groups: dict[str, list[dict[str, object]]] = {}
    for area, counts_by_operator in sorted(area_operators.items()):
        leaders = sorted(
            counts_by_operator.items(),
            key=lambda item: (-item[1][0], operator_names.get(item[0], "").casefold()),
        )[:8]
        operator_groups[area] = [
            {
                "name": operator_names.get(key, "Unknown"),
                "points": counts[0],
                "fast": counts[1],
                "hpc": counts[2],
            }
            for key, counts in leaders
        ]

    with PIPELINE_RUN.open(encoding="utf-8", newline="") as source:
        run = next(csv.DictReader(source))
    version = {
        "run_id": run["run_id"],
        "revision": 1,
        "data_version": f"{run['run_id']}:1",
        "source_update_date": run["source_update_date"],
        "source_sha256": run["source_sha256"],
        "stations": number(run["station_rows_read"], integer=True),
        "charging_points": number(run["charging_points_loaded"], integer=True),
    }
    bootstrap = {
        "version": version,
        "states": states,
        "monthly": monthly_rows,
        "operators": operator_groups,
    }
    (DASHBOARD_DATA / "bootstrap.json").write_text(encoded_json(bootstrap) + "\n", encoding="utf-8")

    manifest = {
        "schema_version": 1,
        "city_count": len(payload),
        "bootstrap": "bootstrap.json",
        "geometry": "germany-states.geojson",
        "states": state_files,
    }
    DASHBOARD_DATA.mkdir(parents=True, exist_ok=True)
    (DASHBOARD_DATA / "manifest.json").write_text(encoded_json(manifest) + "\n", encoding="utf-8")
    print(f"Generated {len(payload):,} cities across {len(state_files)} state files in {DASHBOARD_DATA}")


if __name__ == "__main__":
    main()
