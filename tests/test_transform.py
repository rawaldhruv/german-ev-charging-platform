import unittest
from pathlib import Path

from ev_charging.config import PipelineConfig
from ev_charging.extract import inspect_source, iter_source_rows
from ev_charging.transform import connector_current_type, transform_rows
from ev_charging.utils import parse_power_profile

FIXTURE = Path(__file__).parent / "fixtures" / "mini_register.csv"


class TransformTests(unittest.TestCase):
    def test_connector_classification(self):
        self.assertEqual(connector_current_type("AC Typ 2 Steckdose"), "AC")
        self.assertEqual(connector_current_type("DC Fahrzeugkupplung Typ Combo 2 (CCS)"), "DC")
        self.assertEqual(connector_current_type("AC Typ 2 Steckdose; DC CHAdeMO"), "AC/DC")
        self.assertEqual(connector_current_type("Mystery"), "Unknown")
        self.assertEqual(parse_power_profile("22; 150; 3,7"), [22.0, 150.0, 3.7])

    def test_star_schema_and_reconciliation(self):
        metadata = inspect_source(FIXTURE)
        config = PipelineConfig(source_path=FIXTURE, output_dir=Path("unused"))
        result = transform_rows(iter_source_rows(FIXTURE, metadata), metadata, config, "test_run")
        self.assertEqual(result.reconciliation["source_station_rows"], 2)
        self.assertEqual(result.reconciliation["declared_charging_points"], 3)
        self.assertEqual(result.reconciliation["exploded_fact_charging_points"], 3)
        self.assertEqual(result.reconciliation["charging_point_reconciliation_delta"], 0)
        self.assertEqual(len(result.tables["dim_operator"]), 2)
        for dimension, natural_key_field in (
            ("dim_operator", "operator_natural_key"),
            ("dim_location", "location_natural_key"),
            ("dim_connector", "connector_natural_key"),
        ):
            keys = [row[natural_key_field] for row in result.tables[dimension]]
            self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(sum(row["is_fast"] for row in result.tables["fact_charging_point"]), 1)
        rules = {row["rule_code"] for row in result.tables["fact_quality_issue"]}
        self.assertTrue(
            {
                "MISSING_OPERATOR",
                "MALFORMED_POSTAL_CODE",
                "OUTSIDE_GERMANY_BBOX",
                "INVALID_STATION_POWER",
                "INVALID_COMMISSIONING_DATE",
                "INVALID_BUNDESLAND",
                "UNKNOWN_CONNECTOR",
                "INVALID_POINT_POWER",
                "DUPLICATE_EVSE_ID",
            }.issubset(rules)
        )


if __name__ == "__main__":
    unittest.main()
