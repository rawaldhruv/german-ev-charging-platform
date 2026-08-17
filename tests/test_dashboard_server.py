from __future__ import annotations

import unittest
from http import HTTPStatus

from ev_charging.dashboard_server import (
    DashboardDataService,
    DashboardRequestHandler,
    TTLCache,
)


class FakeRepository:
    def __init__(self) -> None:
        self.run_id = "run-1"
        self.revision = 1
        self.bootstrap_calls = 0
        self.city_calls = 0

    def version(self) -> dict[str, object]:
        return {
            "run_id": self.run_id,
            "revision": self.revision,
            "data_version": f"{self.run_id}:{self.revision}",
        }

    def bootstrap(self) -> dict[str, object]:
        self.bootstrap_calls += 1
        return {"version": self.version(), "states": [], "monthly": [], "operators": {}}

    def cities(self, state: str) -> dict[str, object]:
        self.city_calls += 1
        return {"version": self.version(), "cities": [[state]]}


class TTLCacheTests(unittest.TestCase):
    def test_zero_ttl_entries_expire_immediately(self) -> None:
        cache = TTLCache(0)
        cache.set("key", {"value": 1})
        self.assertIsNone(cache.get("key"))


class DashboardDataServiceTests(unittest.TestCase):
    def test_bootstrap_cache_is_partitioned_by_run_id(self) -> None:
        repository = FakeRepository()
        service = DashboardDataService(repository, cache_ttl=60)

        self.assertEqual(service.bootstrap()["version"]["run_id"], "run-1")
        self.assertEqual(service.bootstrap()["version"]["run_id"], "run-1")
        self.assertEqual(repository.bootstrap_calls, 1)

        repository.run_id = "run-2"
        self.assertEqual(service.bootstrap()["version"]["run_id"], "run-2")
        self.assertEqual(repository.bootstrap_calls, 2)

    def test_bootstrap_cache_refreshes_when_revision_changes(self) -> None:
        repository = FakeRepository()
        service = DashboardDataService(repository, cache_ttl=60)

        service.bootstrap()
        repository.revision += 1
        refreshed = service.bootstrap()

        self.assertEqual(refreshed["version"]["data_version"], "run-1:2")
        self.assertEqual(repository.bootstrap_calls, 2)

    def test_city_cache_is_scoped_to_run_and_state(self) -> None:
        repository = FakeRepository()
        service = DashboardDataService(repository, cache_ttl=60)

        service.cities("Berlin")
        service.cities("Berlin")
        service.cities("Bayern")
        self.assertEqual(repository.city_calls, 2)

        repository.run_id = "run-2"
        service.cities("Berlin")
        self.assertEqual(repository.city_calls, 3)


class DashboardRequestHandlerTests(unittest.TestCase):
    @staticmethod
    def request(path: str) -> tuple[dict[str, object], HTTPStatus]:
        handler = DashboardRequestHandler.__new__(DashboardRequestHandler)
        handler.path = path
        handler.service = DashboardDataService(FakeRepository(), cache_ttl=60)
        response: list[tuple[dict[str, object], HTTPStatus]] = []
        handler._send_json = lambda payload, status=HTTPStatus.OK: response.append((payload, status))
        handler.do_GET()
        return response[0]

    def test_city_endpoint_returns_compact_city_payload(self) -> None:
        payload, status = self.request("/api/dashboard/cities?state=Berlin")
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(payload["cities"], [["Berlin"]])

    def test_city_endpoint_rejects_unknown_state(self) -> None:
        payload, status = self.request("/api/dashboard/cities?state=Atlantis")
        self.assertEqual(status, HTTPStatus.BAD_REQUEST)
        self.assertIn("error", payload)


if __name__ == "__main__":
    unittest.main()
