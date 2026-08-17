import unittest
from pathlib import Path

from ev_charging.extract import inspect_source, iter_source_rows

FIXTURE = Path(__file__).parent / "fixtures" / "mini_register.csv"


class ExtractTests(unittest.TestCase):
    def test_metadata_and_rows(self):
        metadata = inspect_source(FIXTURE)
        self.assertEqual(metadata.header_line, 11)
        self.assertEqual(metadata.update_date.isoformat(), "2026-07-28")
        self.assertEqual(metadata.columns[0], "Ladeeinrichtungs-ID")
        rows = list(iter_source_rows(FIXTURE, metadata))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["Betreiber"], "Example Stadtwerke")
        self.assertEqual(rows[0]["Steckertypen2"], "DC Fahrzeugkupplung Typ Combo 2 (CCS)")


if __name__ == "__main__":
    unittest.main()
