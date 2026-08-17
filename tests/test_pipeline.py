import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ev_charging.config import PipelineConfig
from ev_charging.pipeline import run_pipeline

FIXTURE = Path(__file__).parent / "fixtures" / "mini_register.csv"


class PipelineTests(unittest.TestCase):
    def test_pipeline_writes_powerbi_analytics_and_report(self):
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            result = run_pipeline(PipelineConfig(FIXTURE, output), run_id="test_run")
            expected = [
                output / "powerbi" / "fact_charging_point.csv",
                output / "powerbi" / "fact_quality_issue.csv",
                output / "processed" / "bundesland_metrics.csv",
                output / "processed" / "monthly_growth.csv",
                output / "reports" / "reconciliation.json",
            ]
            self.assertTrue(all(path.exists() for path in expected))
            with expected[0].open(encoding="utf-8", newline="") as stream:
                self.assertEqual(sum(1 for _ in csv.DictReader(stream)), 3)
            report = json.loads(expected[-1].read_text(encoding="utf-8"))
            self.assertEqual(report["charging_point_reconciliation_delta"], 0)
            self.assertEqual(result.tables["pipeline_run"][0]["status"], "SUCCEEDED")

    def test_runtime_configuration_is_preserved_in_run_metadata(self):
        with TemporaryDirectory() as temporary:
            config = PipelineConfig(
                source_path=FIXTURE,
                output_dir=Path(temporary),
                source_url="https://example.test/charging.csv",
                hpc_threshold_kw=175.0,
            )

            result = run_pipeline(config, run_id="configured_run")
            pipeline_run = result.tables["pipeline_run"][0]

            self.assertEqual(pipeline_run["source_url"], config.source_url)
            self.assertEqual(result.reconciliation["hpc_threshold_kw_project_definition"], 175.0)


if __name__ == "__main__":
    unittest.main()
