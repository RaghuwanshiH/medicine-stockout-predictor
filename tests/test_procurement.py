"""Unit tests for Feature 4: Intelligent Procurement Planning."""

from __future__ import annotations

import unittest

from services.procurement import calculate_reorder_quantity, generate_procurement_plan


class TestProcurement(unittest.TestCase):
    """Verify reorder formula, non-negative floor, pack rounding, and demo output."""

    def test_demo_medicine_y_facility_b_orders_200(self) -> None:
        qty = calculate_reorder_quantity(
            stock=10.0, daily_use=20.0, lead_time=3, safety_days=7, pack_size=50
        )
        self.assertEqual(qty, 200)

    def test_never_negative_and_zero_daily_use(self) -> None:
        self.assertEqual(
            calculate_reorder_quantity(stock=500.0, daily_use=10.0, lead_time=3, safety_days=7),
            0,
        )
        self.assertEqual(
            calculate_reorder_quantity(stock=10.0, daily_use=0.0, lead_time=3, safety_days=7),
            0,
        )

    def test_lead_time_change_updates_pack_rounded_qty(self) -> None:
        qty_lt3 = calculate_reorder_quantity(stock=20.0, daily_use=5.0, lead_time=3, safety_days=7)
        qty_lt10 = calculate_reorder_quantity(stock=20.0, daily_use=5.0, lead_time=10, safety_days=7)
        self.assertEqual(qty_lt3, 50)   # 5*3 + 35 - 20 = 30 -> 50
        self.assertEqual(qty_lt10, 100)  # 5*10 + 35 - 20 = 65 -> 100

    def test_generate_procurement_plan_calculates_total_cost(self) -> None:
        plan = generate_procurement_plan(
            [
                {
                    "id": 1,
                    "name": "Medicine Y",
                    "facility_id": 2,
                    "facility_name": "Facility B",
                    "stock": 10.0,
                    "stock_display": "10",
                    "daily_use": 20.0,
                    "daily_use_display": "20",
                    "days_left": 0.5,
                    "days_left_display": "0.5",
                    "lead_time": 3,
                    "unit_price": 8.0,
                    "is_expired": False,
                }
            ]
        )
        self.assertEqual(plan["items"][0]["suggested_order_qty"], 200)
        self.assertEqual(plan["total_cost"], 1600.0)


if __name__ == "__main__":
    unittest.main()
