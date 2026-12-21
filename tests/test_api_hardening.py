"""Regression tests for input validation and the district endpoints."""

import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.main import app
from app.routers import news as news_router
from app.services import real_climate

client = TestClient(app)

KNOWN_DISTRICT = "GH-AHA-ASUNA"


class InvalidInputReturns400Tests(unittest.TestCase):
    def test_bad_percentile_is_400_on_every_endpoint(self):
        urls = [
            "/api/climate/annual_mean_temp?period=2050&scenario=rcp45&percentile=p99",
            "/api/climate/annual_mean_temp/compare?period=2050&scenario=rcp45&percentile=p99",
            "/api/climate/annual_mean_temp/range?period=2050&scenario=rcp45&percentile=p99",
            f"/api/districts/{KNOWN_DISTRICT}/climate?variable=annual_mean_temp&percentile=p99",
        ]
        for url in urls:
            with self.subTest(url=url):
                response = client.get(url)
                self.assertEqual(response.status_code, 400)
                self.assertIn("Invalid percentile", response.json()["detail"])

    def test_range_answers_for_valid_input(self):
        response = client.get("/api/climate/annual_mean_temp/range?period=2050&scenario=rcp45")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertLessEqual(body["min"], body["mean"])
        self.assertLessEqual(body["mean"], body["max"])


class DistrictEndpointTests(unittest.TestCase):
    def test_all_districts_uses_simplified_geometry(self):
        response = client.get("/api/districts")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["features"]), 259)
        # The full-resolution file is ~26 MB; the simplified one is ~1 MB.
        self.assertLess(len(response.content), 3_000_000)

    def test_full_geometry_is_not_loaded_to_answer_requests(self):
        real_climate.load_districts_geojson.cache_clear()
        with mock.patch.object(real_climate, "load_districts_geojson", wraps=real_climate.load_districts_geojson) as full:
            client.get("/api/districts/list")
            client.get(f"/api/districts/{KNOWN_DISTRICT}")
            client.get("/api/districts/regions")
            full.assert_not_called()

    def test_regions_come_from_real_districts(self):
        regions = client.get("/api/districts/regions").json()
        self.assertEqual(sum(region["district_count"] for region in regions), 259)

    def test_unknown_district_is_404_not_invented_geometry(self):
        response = client.get("/api/districts/GH-GRE-ACCRA_FAKE")
        self.assertEqual(response.status_code, 404)

    def test_timeseries_ignores_unknown_district_ids(self):
        self.assertIsNone(real_climate._load_district_timeseries_file("../../../etc/passwd"))
        self.assertIsNotNone(real_climate._load_district_timeseries_file(KNOWN_DISTRICT))


class NewsForcedRefreshTests(unittest.TestCase):
    def _request(self, headers):
        request = mock.Mock()
        request.headers = headers
        return request

    def test_forced_refresh_needs_the_configured_token(self):
        with mock.patch.dict(os.environ, {"GMET_NEWS_REFRESH_TOKEN": "s3cret"}):
            self.assertFalse(news_router._may_force_refresh(self._request({})))
            self.assertFalse(news_router._may_force_refresh(self._request({"x-refresh-token": "wrong"})))
            self.assertTrue(news_router._may_force_refresh(self._request({"x-refresh-token": "s3cret"})))

    def test_forced_refresh_is_off_without_a_token(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GMET_NEWS_REFRESH_TOKEN", None)
            self.assertFalse(news_router._may_force_refresh(self._request({"x-refresh-token": ""})))


class CorsTests(unittest.TestCase):
    def test_credentials_are_not_allowed(self):
        response = client.get("/api/health", headers={"Origin": "https://atlas.meteo.gov.gh"})
        self.assertNotIn("access-control-allow-credentials", response.headers)


if __name__ == "__main__":
    unittest.main()
