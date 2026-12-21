import csv
import gzip
import tempfile
import unittest
from pathlib import Path


from scripts.compact_climate_values import compact, format_value

COLUMNS = ["district_id", "district_name", "region", "value", "grid_point_count",
           "unit", "variable", "year", "scenario", "percentile"]
KEY = ("district_id", "variable", "year", "scenario", "percentile")


class CompactClimateValuesTests(unittest.TestCase):
    def test_averages_repeated_historical_rows_and_rounds(self):
        rows = [
            ["D1", "One", "R", "25.35403633117676", "81.0", "°C", "t", "1950", "historical", "p50"],
            ["D1", "One", "R", "25.476049423217773", "81.0", "°C", "t", "2030", "rcp45", "p50"],
            ["D1", "One", "R", "25.44", "81.0", "°C", "t", "1950", "historical", "p50"],
            ["D1", "One", "R", "25.50", "81.0", "°C", "t", "1950", "historical", "p50"],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "yearly.csv.gz"
            with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle, lineterminator="\n")
                writer.writerow(COLUMNS)
                writer.writerows(rows)

            read, written = compact(path, KEY)

            with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                self.assertEqual(reader.fieldnames, COLUMNS)
                out = list(reader)

        self.assertEqual((read, written), (4, 2))
        self.assertEqual([row["year"] for row in out], ["1950", "2030"])
        self.assertEqual(out[0]["value"], "25.431")  # mean of the three runs
        self.assertEqual(out[1]["value"], "25.476")
        self.assertEqual(out[0]["district_name"], "One")

    def test_format_value_trims_zeros(self):
        self.assertEqual(format_value(12.5), "12.5")
        self.assertEqual(format_value(3.0), "3")
        self.assertEqual(format_value(-0.0001), "0")


if __name__ == "__main__":
    unittest.main()
