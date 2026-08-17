import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SqlContractTests(unittest.TestCase):
    def test_required_tables_and_views_are_declared(self):
        schema = (ROOT / "sql" / "01_schema.sql").read_text(encoding="utf-8").lower()
        views = (ROOT / "sql" / "02_views.sql").read_text(encoding="utf-8").lower()
        for table in (
            "dim_operator",
            "dim_location",
            "dim_connector",
            "dim_date",
            "fact_charging_point",
            "fact_quality_issue",
            "pipeline_run",
        ):
            self.assertIn(f"ev_charging.{table}", schema)
        for view in ("v_bundesland_kpis", "v_operator_share", "v_city_coverage", "v_monthly_growth", "v_quality_summary"):
            self.assertIn(f"ev_charging.{view}", views)
        self.assertIn("dashboard_revision", schema)


if __name__ == "__main__":
    unittest.main()
