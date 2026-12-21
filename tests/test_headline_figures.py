"""Tests for /api/climate/headlines, the home page's national figures."""

import unittest

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _mean(values):
    return sum(values) / len(values)


class HeadlineFigureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        response = client.get("/api/climate/headlines")
        assert response.status_code == 200, response.text
        cls.figures = response.json()

    def test_temperature_is_the_mean_district_change(self):
        rows = client.get("/api/climate/annual_mean_temp/compare?period=2080&scenario=rcp45&percentile=p50").json()["data"]
        self.assertAlmostEqual(self.figures["temperature_change"]["value"], _mean([r["change"] for r in rows]), places=2)

    def test_rainfall_is_the_mean_district_percent_change(self):
        rows = client.get("/api/climate/annual_precipitation/compare?period=2080&scenario=rcp45&percentile=p50").json()["data"]
        self.assertAlmostEqual(
            self.figures["rainfall_change_percent"]["value"], _mean([r["change_percent"] for r in rows]), places=2
        )

    def test_sea_level_spans_low_to_high_emissions(self):
        low = client.get("/api/climate/sea_level_rise?period=2080&scenario=ssp126&percentile=p50").json()["data"]
        high = client.get("/api/climate/sea_level_rise?period=2080&scenario=ssp585&percentile=p50").json()["data"]
        sea = self.figures["sea_level_rise"]
        self.assertAlmostEqual(sea["low"], min(r["value"] for r in low), places=2)
        self.assertAlmostEqual(sea["high"], max(r["value"] for r in high), places=2)
        self.assertEqual(sea["unit"], "m")
        self.assertLess(sea["low"], sea["high"])

    def test_route_is_not_taken_for_a_variable(self):
        self.assertNotIn("data", self.figures)


if __name__ == "__main__":
    unittest.main()
