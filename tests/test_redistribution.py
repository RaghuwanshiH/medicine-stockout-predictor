"""Unit tests for Feature 3: Smart Resource Redistribution."""

from __future__ import annotations

import unittest

from services.redistribution import (
    calculate_surplus,
    generate_redistribution_proposals,
    validate_transfer_feasibility,
)


class TestRedistribution(unittest.TestCase):
    """Verify demo redistribution, surplus constraints, and donor ranking."""

    def setUp(self) -> None:
        self.facilities = [
            {"id": 1, "name": "Facility A", "district": "North", "distance_km": 0.0},
            {"id": 2, "name": "Facility B", "district": "Central", "distance_km": 18.0},
            {"id": 3, "name": "Facility C", "district": "East", "distance_km": 32.0},
        ]

    def test_demo_case_medicine_x_b_to_a_50_units(self) -> None:
        items = [
            {
                "id": 1,
                "name": "Medicine X",
                "facility_id": 1,
                "facility_name": "Facility A",
                "stock": 5.0,
                "daily_use": 1.25,
                "days_left": 4.0,
                "days_left_display": "4",
                "days_to_expiry": 120,
                "is_expired": False,
                "lead_time": 3,
                "unit_price": 12.0,
            },
            {
                "id": 2,
                "name": "Medicine X",
                "facility_id": 2,
                "facility_name": "Facility B",
                "stock": 100.0,
                "daily_use": 2.5,
                "days_left": 40.0,
                "days_left_display": "40",
                "days_to_expiry": 25,
                "is_expired": False,
                "lead_time": 3,
                "unit_price": 12.0,
            },
        ]
        proposals = generate_redistribution_proposals(items, self.facilities, safety_days=7)
        self.assertEqual(len(proposals), 1)
        p = proposals[0]
        self.assertEqual(p["from_facility_name"], "Facility B")
        self.assertEqual(p["to_facility_name"], "Facility A")
        self.assertEqual(p["quantity"], 50)
        self.assertEqual(p["distance_km"], 18.0)
        self.assertEqual(p["expiry_priority"], "High")

    def test_cannot_exceed_surplus_constraint(self) -> None:
        surplus = calculate_surplus(stock=100.0, daily_use=2.5, lead_time=3, safety_days=7)
        self.assertEqual(surplus, 75.0)
        ok_valid, _ = validate_transfer_feasibility(100.0, 2.5, 3, 7, 50.0)
        ok_excess, _ = validate_transfer_feasibility(100.0, 2.5, 3, 7, 80.0)
        self.assertTrue(ok_valid)
        self.assertFalse(ok_excess)

    def test_no_donor_and_donor_under_50_rejected(self) -> None:
        items_low_donor = [
            {
                "id": 1,
                "name": "Medicine Q",
                "facility_id": 1,
                "facility_name": "Facility A",
                "stock": 2.0,
                "daily_use": 1.0,
                "days_left": 2.0,
                "days_left_display": "2",
                "days_to_expiry": 90,
                "is_expired": False,
                "lead_time": 3,
            },
            {
                "id": 2,
                "name": "Medicine Q",
                "facility_id": 2,
                "facility_name": "Facility B",
                "stock": 45.0,
                "daily_use": 1.0,
                "days_left": 45.0,
                "days_left_display": "45",
                "days_to_expiry": 90,
                "is_expired": False,
                "lead_time": 3,
            },
        ]
        self.assertEqual(generate_redistribution_proposals(items_low_donor, self.facilities), [])

    def test_prefers_earliest_expiry_then_shortest_distance(self) -> None:
        items = [
            {
                "id": 1,
                "name": "ORS",
                "facility_id": 1,
                "facility_name": "Facility A",
                "stock": 0.0,
                "daily_use": 5.0,
                "days_left": 0.0,
                "days_left_display": "0",
                "days_to_expiry": 90,
                "is_expired": False,
                "lead_time": 3,
            },
            {
                "id": 2,
                "name": "ORS",
                "facility_id": 2,
                "facility_name": "Facility B",
                "stock": 200.0,
                "daily_use": 2.0,
                "days_left": 100.0,
                "days_left_display": "100",
                "days_to_expiry": 150,
                "is_expired": False,
                "lead_time": 3,
            },
            {
                "id": 3,
                "name": "ORS",
                "facility_id": 3,
                "facility_name": "Facility C",
                "stock": 200.0,
                "daily_use": 2.0,
                "days_left": 100.0,
                "days_left_display": "100",
                "days_to_expiry": 20,
                "is_expired": False,
                "lead_time": 3,
            },
        ]
        proposals = generate_redistribution_proposals(items, self.facilities)
        self.assertEqual(proposals[0]["from_facility_name"], "Facility C")

        # When expiry is tied, prefer shorter distance (Facility B 18 km over Facility C 32 km)
        items[2]["days_to_expiry"] = 150
        proposals_tie = generate_redistribution_proposals(items, self.facilities)
        self.assertEqual(proposals_tie[0]["from_facility_name"], "Facility B")


if __name__ == "__main__":
    unittest.main()
