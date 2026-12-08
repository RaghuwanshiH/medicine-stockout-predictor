"""Unit tests for Feature 1: Predictive Stockout Intelligence."""

from __future__ import annotations

import unittest
from datetime import date

import config
from services.predictions import (
    calculate_days_left,
    classify_status,
    compute_stockout_risk_chart,
    project_stockout_date,
)


class TestPredictions(unittest.TestCase):
    """Verify Days Left math, boundary status thresholds, and projection dates."""

    def test_days_left_normal_case(self) -> None:
        self.assertEqual(calculate_days_left(100.0, 2.5), 40.0)
        self.assertEqual(calculate_days_left(5.0, 1.25), 4.0)

    def test_days_left_daily_use_zero_gives_999(self) -> None:
        self.assertEqual(calculate_days_left(60.0, 0.0), config.DAYS_LEFT_NO_USE)

    def test_days_left_stock_zero_gives_zero(self) -> None:
        self.assertEqual(calculate_days_left(0.0, 10.0), 0.0)
        self.assertEqual(calculate_days_left(0.0, 0.0), 0.0)

    def test_status_thresholds_and_expiry_yellow(self) -> None:
        code_69, _, _, _ = classify_status(6.9, 69.0, 90)
        code_7, _, _, _ = classify_status(7.0, 70.0, 90)
        code_14, _, _, _ = classify_status(14.0, 140.0, 90)
        code_141, _, _, _ = classify_status(14.1, 141.0, 90)
        code_exp_yellow, _, _, _ = classify_status(40.0, 100.0, 25)
        code_zero, _, _, _ = classify_status(0.0, 0.0, 90)

        self.assertEqual(code_69, "RED")
        self.assertEqual(code_7, "YELLOW")
        self.assertEqual(code_14, "YELLOW")
        self.assertEqual(code_141, "GREEN")
        self.assertEqual(code_exp_yellow, "YELLOW")
        self.assertEqual(code_zero, "RED")

    def test_project_stockout_date_and_chart(self) -> None:
        ref = date(2026, 12, 1)
        self.assertEqual(project_stockout_date(4.0, 5.0, today=ref), "2026-12-05")
        self.assertEqual(
            project_stockout_date(config.DAYS_LEFT_NO_USE, 50.0, today=ref),
            "No depletion (0 daily use)",
        )
        chart = compute_stockout_risk_chart(
            [{"days_left": 4.0}, {"days_left": 6.5}, {"days_left": 10.0}, {"days_left": 20.0}]
        )
        self.assertEqual([c["count"] for c in chart], [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
