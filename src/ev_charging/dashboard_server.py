"""Serve the static dashboard and a read-only PostgreSQL data API."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .config import VALID_BUNDESLAENDER


@dataclass
class CacheEntry:
    expires_at: float
    payload: dict[str, Any]


class TTLCache:
    """Small thread-safe response cache for expensive aggregate queries."""

    def __init__(self, ttl_seconds: float) -> None:
        self.ttl_seconds = ttl_seconds
        self._entries: dict[str, CacheEntry] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> dict[str, Any] | None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or entry.expires_at <= now:
                self._entries.pop(key, None)
                return None
            return entry.payload

    def set(self, key: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self._entries[key] = CacheEntry(
                expires_at=time.monotonic() + self.ttl_seconds,
                payload=payload,
            )


class DashboardRepository:
    """Parameterized, read-only dashboard queries against the latest run."""

    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def _connect(self):
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError("PostgreSQL support is not installed; install requirements.txt.") from exc
        return psycopg.connect(self.dsn, row_factory=dict_row)

    @staticmethod
    def _latest_run(cursor) -> dict[str, Any]:
        cursor.execute(
            """
            SELECT run_id, source_update_date, source_sha256,
                   station_rows_read, charging_points_loaded, dashboard_revision
            FROM ev_charging.pipeline_run
            WHERE status LIKE 'SUCCEEDED%'
            ORDER BY source_update_date DESC NULLS LAST, run_id DESC
            LIMIT 1
            """
        )
        row = cursor.fetchone()
        if row is None:
            raise RuntimeError("No successful pipeline run is available in PostgreSQL.")
        return dict(row)

    @staticmethod
    def _version_payload(run: dict[str, Any]) -> dict[str, Any]:
        source_date = run["source_update_date"]
        revision = int(run.get("dashboard_revision") or 1)
        return {
            "run_id": run["run_id"],
            "revision": revision,
            "data_version": f"{run['run_id']}:{revision}",
            "source_update_date": source_date.isoformat() if source_date else None,
            "source_sha256": run["source_sha256"],
            "stations": int(run["station_rows_read"]),
            "charging_points": int(run["charging_points_loaded"]),
        }

    def version(self) -> dict[str, Any]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            return self._version_payload(self._latest_run(cursor))

    def bootstrap(self) -> dict[str, Any]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            run = self._latest_run(cursor)
            run_id = run["run_id"]
            cursor.execute(
                """
                SELECT l.bundesland,
                       COUNT(DISTINCT f.station_id) AS stations,
                       COUNT(*) AS charging_points,
                       COALESCE(SUM(f.is_fast), 0) AS fast_points,
                       COALESCE(SUM(f.is_hpc), 0) AS hpc_points,
                       PERCENTILE_CONT(0.5) WITHIN GROUP
                           (ORDER BY f.point_nominal_power_kw) AS median_power_kw
                FROM ev_charging.fact_charging_point f
                JOIN ev_charging.dim_location l USING (location_key)
                WHERE f.run_id = %s
                GROUP BY l.bundesland
                ORDER BY l.bundesland
                """,
                (run_id,),
            )
            states = [
                {
                    "bundesland": row["bundesland"],
                    "stations": int(row["stations"]),
                    "charging_points": int(row["charging_points"]),
                    "fast_points": int(row["fast_points"]),
                    "hpc_points": int(row["hpc_points"]),
                    "median_power_kw": float(row["median_power_kw"] or 0),
                }
                for row in cursor.fetchall()
            ]

            cursor.execute(
                """
                WITH monthly AS (
                    SELECT l.bundesland, d.year_month, COUNT(*) AS new_points
                    FROM ev_charging.fact_charging_point f
                    JOIN ev_charging.dim_location l USING (location_key)
                    JOIN ev_charging.dim_date d
                      ON d.date_key = f.commissioning_date_key
                    WHERE f.run_id = %s
                    GROUP BY l.bundesland, d.year_month
                    UNION ALL
                    SELECT 'Germany', d.year_month, COUNT(*) AS new_points
                    FROM ev_charging.fact_charging_point f
                    JOIN ev_charging.dim_date d
                      ON d.date_key = f.commissioning_date_key
                    WHERE f.run_id = %s
                    GROUP BY d.year_month
                )
                SELECT bundesland, year_month, new_points,
                       SUM(new_points) OVER (
                           PARTITION BY bundesland ORDER BY year_month
                       ) AS cumulative
                FROM monthly
                ORDER BY bundesland, year_month
                """,
                (run_id, run_id),
            )
            monthly = [
                {
                    "bundesland": row["bundesland"],
                    "year_month": row["year_month"],
                    "new_points": int(row["new_points"]),
                    "cumulative": int(row["cumulative"]),
                }
                for row in cursor.fetchall()
            ]

            cursor.execute(
                """
                WITH operator_counts AS (
                    SELECT l.bundesland, o.operator_name,
                           COUNT(*) AS points,
                           COALESCE(SUM(f.is_fast), 0) AS fast,
                           COALESCE(SUM(f.is_hpc), 0) AS hpc
                    FROM ev_charging.fact_charging_point f
                    JOIN ev_charging.dim_location l USING (location_key)
                    JOIN ev_charging.dim_operator o USING (operator_key)
                    WHERE f.run_id = %s
                    GROUP BY l.bundesland, o.operator_name
                    UNION ALL
                    SELECT 'Germany', o.operator_name,
                           COUNT(*) AS points,
                           COALESCE(SUM(f.is_fast), 0) AS fast,
                           COALESCE(SUM(f.is_hpc), 0) AS hpc
                    FROM ev_charging.fact_charging_point f
                    JOIN ev_charging.dim_operator o USING (operator_key)
                    WHERE f.run_id = %s
                    GROUP BY o.operator_name
                ), ranked AS (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY bundesland
                        ORDER BY points DESC, operator_name
                    ) AS rank
                    FROM operator_counts
                )
                SELECT bundesland, operator_name, points, fast, hpc
                FROM ranked
                WHERE rank <= 8
                ORDER BY bundesland, rank
                """,
                (run_id, run_id),
            )
            operators: dict[str, list[dict[str, Any]]] = {}
            for row in cursor.fetchall():
                operators.setdefault(row["bundesland"], []).append(
                    {
                        "name": row["operator_name"],
                        "points": int(row["points"]),
                        "fast": int(row["fast"]),
                        "hpc": int(row["hpc"]),
                    }
                )

        return {
            "version": self._version_payload(run),
            "states": states,
            "monthly": monthly,
            "operators": operators,
        }

    def cities(self, state: str) -> dict[str, Any]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            run = self._latest_run(cursor)
            run_id = run["run_id"]
            cursor.execute(
                """
                WITH metrics AS (
                    SELECT l.city,
                           COUNT(DISTINCT f.station_id) AS stations,
                           COUNT(*) AS charging_points,
                           COALESCE(SUM(f.is_fast), 0) AS fast_points,
                           COALESCE(SUM(f.is_hpc), 0) AS hpc_points,
                           PERCENTILE_CONT(0.5) WITHIN GROUP
                               (ORDER BY f.point_nominal_power_kw) AS median_power_kw
                    FROM ev_charging.fact_charging_point f
                    JOIN ev_charging.dim_location l USING (location_key)
                    WHERE f.run_id = %s AND l.bundesland = %s
                      AND NULLIF(BTRIM(l.city), '') IS NOT NULL
                    GROUP BY l.city
                ), coordinates AS (
                    SELECT city, AVG(latitude) AS latitude, AVG(longitude) AS longitude
                    FROM ev_charging.dim_location
                    WHERE bundesland = %s AND NULLIF(BTRIM(city), '') IS NOT NULL
                    GROUP BY city
                )
                SELECT m.*, c.latitude, c.longitude
                FROM metrics m
                LEFT JOIN coordinates c USING (city)
                ORDER BY m.city
                """,
                (run_id, state, state),
            )
            city_rows = {row["city"]: dict(row) for row in cursor.fetchall()}

            cursor.execute(
                """
                WITH monthly AS (
                    SELECT l.city, d.year_month, COUNT(*) AS new_points
                    FROM ev_charging.fact_charging_point f
                    JOIN ev_charging.dim_location l USING (location_key)
                    JOIN ev_charging.dim_date d
                      ON d.date_key = f.commissioning_date_key
                    WHERE f.run_id = %s AND l.bundesland = %s
                      AND NULLIF(BTRIM(l.city), '') IS NOT NULL
                    GROUP BY l.city, d.year_month
                )
                SELECT city, year_month, new_points,
                       SUM(new_points) OVER (
                           PARTITION BY city ORDER BY year_month
                       ) AS cumulative
                FROM monthly
                ORDER BY city, year_month
                """,
                (run_id, state),
            )
            history: dict[str, list[list[Any]]] = {}
            for row in cursor.fetchall():
                history.setdefault(row["city"], []).append([row["year_month"], int(row["new_points"]), int(row["cumulative"])])

            cursor.execute(
                """
                WITH counts AS (
                    SELECT l.city, o.operator_name,
                           COUNT(*) AS points,
                           COALESCE(SUM(f.is_fast), 0) AS fast,
                           COALESCE(SUM(f.is_hpc), 0) AS hpc
                    FROM ev_charging.fact_charging_point f
                    JOIN ev_charging.dim_location l USING (location_key)
                    JOIN ev_charging.dim_operator o USING (operator_key)
                    WHERE f.run_id = %s AND l.bundesland = %s
                      AND NULLIF(BTRIM(l.city), '') IS NOT NULL
                    GROUP BY l.city, o.operator_name
                ), ranked AS (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY city ORDER BY points DESC, operator_name
                    ) AS rank
                    FROM counts
                )
                SELECT city, operator_name, points, fast, hpc
                FROM ranked
                WHERE rank <= 7
                ORDER BY city, rank
                """,
                (run_id, state),
            )
            operators: dict[str, list[list[Any]]] = {}
            for row in cursor.fetchall():
                operators.setdefault(row["city"], []).append(
                    [
                        row["operator_name"],
                        int(row["points"]),
                        int(row["fast"]),
                        int(row["hpc"]),
                    ]
                )

        cities = []
        for city, row in city_rows.items():
            cities.append(
                [
                    state,
                    city,
                    int(row["stations"]),
                    int(row["charging_points"]),
                    int(row["fast_points"]),
                    int(row["hpc_points"]),
                    float(row["median_power_kw"] or 0),
                    float(row["latitude"]) if row["latitude"] is not None else None,
                    float(row["longitude"]) if row["longitude"] is not None else None,
                    history.get(city, []),
                    operators.get(city, []),
                ]
            )
        return {"version": self._version_payload(run), "cities": cities}


class DashboardDataService:
    def __init__(self, repository: DashboardRepository, cache_ttl: float) -> None:
        self.repository = repository
        self.cache = TTLCache(cache_ttl)

    def version(self) -> dict[str, Any]:
        return self.repository.version()

    def bootstrap(self) -> dict[str, Any]:
        version = self.version()
        key = f"bootstrap:{version.get('data_version', version['run_id'])}"
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        payload = self.repository.bootstrap()
        self.cache.set(key, payload)
        return payload

    def cities(self, state: str) -> dict[str, Any]:
        version = self.version()
        key = f"cities:{version.get('data_version', version['run_id'])}:{state}"
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        payload = self.repository.cities(state)
        self.cache.set(key, payload)
        return payload


class DashboardRequestHandler(SimpleHTTPRequestHandler):
    service: DashboardDataService

    def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        etag = '"' + hashlib.sha256(body).hexdigest() + '"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(HTTPStatus.NOT_MODIFIED)
            self.send_header("ETag", etag)
            self.end_headers()
            return
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, max-age=15, must-revalidate")
        self.send_header("ETag", etag)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if not parsed.path.startswith("/api/"):
            super().do_GET()
            return
        try:
            if parsed.path == "/api/health":
                self._send_json({"status": "ok", "version": self.service.version()})
                return
            if parsed.path == "/api/dashboard/version":
                self._send_json(self.service.version())
                return
            if parsed.path == "/api/dashboard/bootstrap":
                self._send_json(self.service.bootstrap())
                return
            if parsed.path == "/api/dashboard/cities":
                state = parse_qs(parsed.query).get("state", [""])[0]
                if state not in VALID_BUNDESLAENDER:
                    self._send_json(
                        {"error": "A valid Bundesland is required."},
                        HTTPStatus.BAD_REQUEST,
                    )
                    return
                self._send_json(self.service.cities(state))
                return
            self._send_json({"error": "Not found."}, HTTPStatus.NOT_FOUND)
        except Exception as exc:  # noqa: BLE001 - API boundary hides database details
            self.log_error("Dashboard API error: %s", exc)
            self._send_json(
                {"error": "Dashboard data is temporarily unavailable."},
                HTTPStatus.SERVICE_UNAVAILABLE,
            )


def serve_dashboard(
    dsn: str,
    dashboard_dir: Path,
    host: str = "127.0.0.1",
    port: int = 8000,
    cache_ttl: float = 30.0,
) -> None:
    """Start the threaded static site and database API server."""

    repository = DashboardRepository(dsn)
    service = DashboardDataService(repository, cache_ttl)
    DashboardRequestHandler.service = service
    handler = partial(DashboardRequestHandler, directory=str(dashboard_dir))
    server = ThreadingHTTPServer((host, port), handler)
    print(f"Charge Atlas running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
