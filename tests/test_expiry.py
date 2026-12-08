"""Unit tests for Feature 2: Medicine Expiry Intelligence."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from services.expiry import assess_expiry, calculate_days_to_expiry, estimate_wastage_units


class TestExpiry(unittest.TestCase):
    """Verify expiry windows, 30-day boundary, and wastage estimation."""

    def setUp(self) -> None:
        self.today = date(2026, 12, 1)

    def test_expired_item(self) -> None:
        exp_date = (self.today - timedelta(days=5)).isoformat()
        info = assess_expiry(40.0, 5.0, exp_date, unit_price=10.0, today=self.today)
        self.assertTrue(info["is_expired"])
        self.assertFalse(info["is_expiring_soon"])
        self.assertEqual(info["expiry_badge"], "Already Expired")
        self.assertEqual(info["wastage_units"], 40.0)

    def test_expiring_within_30_days_and_boundary(self) -> None:
        exp_25 = (self.today + timedelta(days=25)).isoformat()
        exp_30 = (self.today + timedelta(days=30)).isoformat()
        exp_31 = (self.today + timedelta(days=31)).isoformat()

        info_25 = assess_expiry(100.0, 2.5, exp_25, unit_price=12.0, today=self.today)
        info_30 = assess_expiry(50.0, 2.0, exp_30, today=self.today)
        info_31 = assess_expiry(50.0, 2.0, exp_31, today=self.today)

        self.assertTrue(info_25["is_expiring_soon"])
        self.assertEqual(info_25["wastage_units"], 37.5)
        self.assertTrue(info_30["is_expiring_soon"])
        self.assertFalse(info_31["is_expiring_soon"])
        self.assertEqual(info_31["expiry_badge"], "Safe")

    def test_wastage_estimate_formula(self) -> None:
        self.assertEqual(estimate_wastage_units(100.0, 2.5, 25), 37.5)
        self.assertEqual(estimate_wastage_units(50.0, 5.0, 20), 0.0)
        self.assertEqual(calculate_days_to_expiry("invalid-date", today=self.today), None)


if __name__ == "__main__":
    unittest.main()
