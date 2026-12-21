"""Tests for the climate data request endpoint's abuse protections."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app.main import app
from app.routers import requests as requests_router

VALID_PAYLOAD = {
    "full_name": "Test User",
    "email": "test.user@example.com",
    "organization": "Example Org",
    "purpose": "Research on rainfall trends",
    "geography": "Accra Metropolitan",
    "time_period": "2041-2060",
    "climate_variables": ["annual_precip"],
    "scenarios": ["rcp45"],
    "preferred_format": "CSV",
}


class RequestEndpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "requests.jsonl"
        env = mock.patch.dict(os.environ, {"CLIMATE_REQUESTS_PATH": str(self.path)})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.tmp.cleanup)
        send = mock.patch.object(requests_router, "send_data_request_confirmation")
        self.send = send.start()
        self.addCleanup(send.stop)
        requests_router._recent_by_client.clear()
        self.client = TestClient(app)

    def _saved(self):
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text("utf-8").splitlines()]

    def test_valid_request_is_saved_and_emailed(self):
        response = self.client.post("/api/requests", json=VALID_PAYLOAD)
        self.assertEqual(response.status_code, 200)
        saved = self._saved()
        self.assertEqual(len(saved), 1)
        self.assertNotIn("website", saved[0])
        self.send.assert_called_once()

    def test_honeypot_is_dropped_silently(self):
        response = self.client.post("/api/requests", json={**VALID_PAYLOAD, "website": "http://spam"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "received")
        self.assertEqual(self._saved(), [])
        self.send.assert_not_called()

    def test_rate_limit_returns_429_per_client(self):
        headers = {"X-Real-IP": "203.0.113.7"}
        for _ in range(requests_router.RATE_LIMIT_MAX):
            self.assertEqual(
                self.client.post("/api/requests", json=VALID_PAYLOAD, headers=headers).status_code, 200
            )
        blocked = self.client.post("/api/requests", json=VALID_PAYLOAD, headers=headers)
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(len(self._saved()), requests_router.RATE_LIMIT_MAX)
        other = self.client.post("/api/requests", json=VALID_PAYLOAD, headers={"X-Real-IP": "198.51.100.2"})
        self.assertEqual(other.status_code, 200)

    def test_window_expiry_allows_client_again(self):
        client = "192.0.2.1"
        for i in range(requests_router.RATE_LIMIT_MAX):
            self.assertTrue(requests_router._allow_request(client, now=1000.0 + i))
        self.assertFalse(requests_router._allow_request(client, now=1010.0))
        later = 1000.0 + requests_router.RATE_LIMIT_WINDOW_SECONDS + 10
        self.assertTrue(requests_router._allow_request(client, now=later))

    def test_client_key_prefers_proxy_headers(self):
        request = mock.Mock()
        request.headers = {"x-forwarded-for": "198.51.100.9, 10.0.0.1"}
        request.client.host = "127.0.0.1"
        self.assertEqual(requests_router._client_key(request), "198.51.100.9")
        request.headers = {"x-real-ip": "203.0.113.5", "x-forwarded-for": "1.1.1.1"}
        self.assertEqual(requests_router._client_key(request), "203.0.113.5")


if __name__ == "__main__":
    unittest.main()
