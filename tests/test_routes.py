"""Integration tests for Flask routes, CSRF enforcement, headers, and atomic transactions."""

from __future__ import annotations

import os
import re
import tempfile
import unittest
from datetime import date, timedelta

from app import create_app
from security import reset_rate_limiter


class TestRoutes(unittest.TestCase):
    """Test all MediStock pages, CSRF enforcement, headers, and state-changing routes."""

    def setUp(self) -> None:
        reset_rate_limiter()
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_routes.db")
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": self.db_path,
                "SEED_DEFAULT_DATA": True,
                "RATE_LIMIT_MAX_POSTS": 200,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _get_csrf(self, path: str = "/") -> str:
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
        self.assertIsNotNone(match, "Expected CSRF token hidden input in HTML")
        assert match is not None
        return match.group(1)

    def test_all_pages_return_200_and_headline_outputs_appear(self) -> None:
        pages = [
            "/",
            "/inventory",
            "/predictions",
            "/redistribution",
            "/procurement",
            "/reports",
            "/settings",
            "/health",
        ]
        for page in pages:
            resp = self.client.get(page)
            self.assertEqual(resp.status_code, 200, f"Expected 200 for {page}")

        dash_html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Facility A will run out of Medicine X in 4 days", dash_html)
        self.assertIn("Transfer 50 units of Medicine X from Facility B to Facility A", dash_html)
        self.assertIn("Order 200 units of Medicine Y, Lead Time 3 days", dash_html)

    def test_404_and_security_headers(self) -> None:
        resp = self.client.get("/nonexistent-route")
        self.assertEqual(resp.status_code, 404)
        self.assertIn("Content-Security-Policy", resp.headers)
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(resp.headers.get("Referrer-Policy"), "no-referrer")

    def test_post_without_csrf_rejected(self) -> None:
        resp = self.client.post(
            "/medicines/add",
            data={
                "name": "Test Med",
                "facility_id": "1",
                "stock": "50",
                "daily_use": "5",
                "expiry_date": (date.today() + timedelta(days=60)).isoformat(),
            },
        )
        self.assertIn(resp.status_code, (400, 403))

    def test_add_restock_and_atomic_transfer_approval(self) -> None:
        token = self._get_csrf("/")
        add_resp = self.client.post(
            "/medicines/add",
            data={
                "csrf_token": token,
                "next_page": "dashboard",
                "name": "Ciprofloxacin",
                "facility_id": "1",
                "stock": "30",
                "daily_use": "5",
                "expiry_date": (date.today() + timedelta(days=90)).isoformat(),
                "unit_price": "12",
                "lead_time": "3",
            },
            follow_redirects=True,
        )
        self.assertEqual(add_resp.status_code, 200)
        self.assertIn("Ciprofloxacin", add_resp.get_data(as_text=True))

        # Restock Medicine #1 (Medicine X at Facility A)
        restock_resp = self.client.post(
            "/medicines/1/restock",
            data={"csrf_token": token, "next_page": "dashboard", "amount": "20"},
            follow_redirects=True,
        )
        self.assertEqual(restock_resp.status_code, 200)
        self.assertIn("Restocked Medicine X", restock_resp.get_data(as_text=True))

        # Approve Transfer #1 (Medicine X from Facility B to Facility A, 50 units)
        red_html = self.client.get("/redistribution").get_data(as_text=True)
        match = re.search(r'action="/redistribution/(\d+)/approve"', red_html)
        self.assertIsNotNone(match)
        assert match is not None
        transfer_id = match.group(1)

        approve_resp = self.client.post(
            f"/redistribution/{transfer_id}/approve",
            data={"csrf_token": token, "next_page": "redistribution"},
            follow_redirects=True,
        )
        self.assertEqual(approve_resp.status_code, 200)
        self.assertIn("Approved transfer", approve_resp.get_data(as_text=True))

        # Double-approval must be prevented
        double_resp = self.client.post(
            f"/redistribution/{transfer_id}/approve",
            data={"csrf_token": token, "next_page": "redistribution"},
        )
        self.assertEqual(double_resp.status_code, 400)

    def test_daily_use_order_settings_and_reports_flow(self) -> None:
        token = self._get_csrf("/")

        use_resp = self.client.post(
            "/medicines/1/use",
            data={"csrf_token": token, "next_page": "dashboard"},
            follow_redirects=True,
        )
        self.assertEqual(use_resp.status_code, 200)
        self.assertIn("Recorded 1 day of use", use_resp.get_data(as_text=True))

        order_resp = self.client.post(
            "/procurement/order",
            data={
                "csrf_token": token,
                "next_page": "procurement",
                "medicine_name": "Medicine Y",
                "facility_id": "2",
                "quantity": "200",
                "lead_time": "3",
            },
            follow_redirects=True,
        )
        self.assertEqual(order_resp.status_code, 200)
        self.assertIn("Placed order for 200 units of Medicine Y", order_resp.get_data(as_text=True))

        settings_resp = self.client.post(
            "/settings/update",
            data={
                "csrf_token": token,
                "next_page": "settings",
                "lead_time": "4",
                "safety_days": "7",
                "expiry_alert_days": "30",
                "facility_name_1": "Facility A",
                "facility_district_1": "North Block PHC",
                "facility_distance_1": "0",
                "facility_name_2": "Facility B",
                "facility_district_2": "Central Sub-Centre",
                "facility_distance_2": "18",
                "facility_name_3": "Facility C",
                "facility_district_3": "East Rural Clinic",
                "facility_distance_3": "32",
            },
            follow_redirects=True,
        )
        self.assertEqual(settings_resp.status_code, 200)
        self.assertIn("saved successfully", settings_resp.get_data(as_text=True))

        reports_html = self.client.get("/reports").get_data(as_text=True)
        self.assertIn("Orders Placed", reports_html)
        self.assertIn("Total Stockouts Prevented", reports_html)


if __name__ == "__main__":
    unittest.main()
