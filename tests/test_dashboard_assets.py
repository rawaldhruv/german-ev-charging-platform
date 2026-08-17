from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DashboardAssetTests(unittest.TestCase):
    def test_map_geometry_is_external_and_registered(self) -> None:
        data_dir = ROOT / "dashboard" / "data"
        manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
        geometry = json.loads((data_dir / manifest["geometry"]).read_text(encoding="utf-8"))
        app = (ROOT / "dashboard" / "dashboard.js").read_text(encoding="utf-8")

        self.assertEqual(geometry["type"], "FeatureCollection")
        self.assertEqual(len(geometry["features"]), 16)
        self.assertNotIn('const geo={"type":"FeatureCollection"', app)


if __name__ == "__main__":
    unittest.main()
