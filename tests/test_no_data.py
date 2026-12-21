"""Without its data files the API says so (503); it never invents numbers or shapes."""

import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

NO_CLIMATE = {
    "app.routers.climate.has_real_climate_data": False,
    "app.routers.climate.build_real_climate_response": None,
    "app.routers.climate.build_real_climate_comparison": None,
    "app.routers.climate.build_real_climate_timeseries": None,
    "app.routers.districts.build_real_district_climate": None,
}
NO_DISTRICTS = {
    "app.routers.districts.get_real_district_feature_collection": None,
    "app.routers.districts.get_real_map_district_feature_collection": None,
    "app.routers.districts.get_real_district_list": None,
    "app.routers.districts.get_real_regions": None,
    "app.routers.districts.get_real_district": None,
}


class NoDataTests(unittest.TestCase):
    def setUp(self):
        for target, value in {**NO_CLIMATE, **NO_DISTRICTS}.items():
            patch = mock.patch(target, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_climate_endpoints_answer_503(self):
        for url in (
            "/api/climate/annual_mean_temp?period=2050&scenario=rcp45",
            "/api/climate/annual_mean_temp/compare?period=2050&scenario=rcp45",
            "/api/climate/annual_mean_temp/range?period=2050&scenario=rcp45",
            "/api/climate/annual_mean_temp/timeseries?district_id=GH-SAV-NORTH&scenario=rcp45",
        ):
            with self.subTest(url=url):
                response = client.get(url)
                self.assertEqual(response.status_code, 503, response.text)
                self.assertIn("not loaded", response.json()["detail"])

    def test_district_endpoints_answer_503(self):
        for url in (
            "/api/districts",
            "/api/districts/map",
            "/api/districts/list",
            "/api/districts/regions",
            "/api/districts/GH-SAV-NORTH",
            "/api/districts/GH-SAV-NORTH/climate",
        ):
            with self.subTest(url=url):
                response = client.get(url)
                self.assertEqual(response.status_code, 503, response.text)

    def test_mock_data_module_is_gone(self):
        with self.assertRaises(ModuleNotFoundError):
            __import__("app.data.mock_data")


if __name__ == "__main__":
    unittest.main()
