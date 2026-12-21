"""Tests for /api/districts/{id}/summary, the district panel's single request."""

import unittest

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

DISTRICT = "GH-SAV-NORTH"
VARIABLE = "annual_mean_temp"
SCENARIO = "rcp45"


def _district_row(rows, key):
    return next(row[key] for row in rows if row["district_id"] == DISTRICT)


class DistrictSummaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        response = client.get(f"/api/districts/{DISTRICT}/summary?variable={VARIABLE}&scenario={SCENARIO}")
        assert response.status_code == 200, response.text
        cls.summary = response.json()
        cls.periods = {entry["period"]: entry for entry in cls.summary["periods"]}

    def test_covers_every_period_and_percentile(self):
        self.assertEqual(list(self.periods), ["baseline", "2030", "2050", "2080"])
        for entry in self.periods.values():
            for percentile in ("p10", "p50", "p90"):
                self.assertIsNotNone(entry[percentile])
            self.assertLessEqual(entry["p10"], entry["p50"])
            self.assertLessEqual(entry["p50"], entry["p90"])

    def test_baseline_matches_the_map_endpoint(self):
        for percentile in ("p10", "p50", "p90"):
            data = client.get(
                f"/api/climate/{VARIABLE}?period=baseline&scenario={SCENARIO}&percentile={percentile}"
            ).json()["data"]
            self.assertEqual(self.periods["baseline"][percentile], _district_row(data, "value"))

    def test_future_periods_match_the_compare_endpoint(self):
        for period in ("2030", "2050", "2080"):
            for percentile in ("p10", "p50", "p90"):
                data = client.get(
                    f"/api/climate/{VARIABLE}/compare?period={period}&scenario={SCENARIO}&percentile={percentile}"
                ).json()["data"]
                with self.subTest(period=period, percentile=percentile):
                    self.assertEqual(self.periods[period][percentile], _district_row(data, "future"))

    def test_grid_point_count_matches_the_district_climate_endpoint(self):
        detail = client.get(
            f"/api/districts/{DISTRICT}/climate?variable={VARIABLE}&period=2080&scenario={SCENARIO}&percentile=p50"
        ).json()
        self.assertEqual(self.periods["2080"]["grid_point_count"], detail["grid_point_count"])
        self.assertEqual(self.summary["grid_resolution_km"], detail["grid_resolution_km"])

    def test_sea_level_uses_ssp_scenarios(self):
        response = client.get("/api/districts/GH-GRE-ACCRA/summary?variable=sea_level_rise&scenario=ssp245")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["unit"], "m")

    def test_invalid_inputs(self):
        cases = {
            f"/api/districts/{DISTRICT}/summary?variable={VARIABLE}&scenario=ssp245": 400,
            f"/api/districts/{DISTRICT}/summary?variable={VARIABLE}&scenario=historical": 400,
            f"/api/districts/NOT-A-DISTRICT/summary?variable={VARIABLE}": 404,
            f"/api/districts/{DISTRICT}/summary?variable=not_a_variable": 404,
            f"/api/districts/{DISTRICT}/summary": 422,
        }
        for url, status in cases.items():
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code, status)


if __name__ == "__main__":
    unittest.main()
