"""Unit tests for input validation and SQL-injection pattern rejection."""

from __future__ import annotations

import unittest

from validators import (
    validate_facility_id,
    validate_iso_date,
    validate_medicine_input,
    validate_name,
    validate_number,
)


class TestValidators(unittest.TestCase):
    """Verify strict validation on names, numbers, dates, facilities, and SQLi inputs."""

    def test_invalid_and_too_long_names(self) -> None:
        val_empty, err_empty = validate_name("   ")
        self.assertIsNone(val_empty)
        self.assertIsNotNone(err_empty)

        val_long, err_long = validate_name("A" * 101)
        self.assertIsNone(val_long)
        self.assertIsNotNone(err_long)

        for bad in ["<script>alert(1)</script>", "ORS'; DROP TABLE medicines;--", 'Med "test"']:
            val_bad, err_bad = validate_name(bad)
            self.assertIsNone(val_bad)
            self.assertIsNotNone(err_bad)

    def test_negative_and_oversized_numbers(self) -> None:
        val_neg, err_neg = validate_number(-5, "Stock")
        val_huge, err_huge = validate_number(100001, "Stock")
        val_nan, err_nan = validate_number("nan", "Stock")
        self.assertIsNone(val_neg)
        self.assertIsNotNone(err_neg)
        self.assertIsNone(val_huge)
        self.assertIsNotNone(err_huge)
        self.assertIsNone(val_nan)
        self.assertIsNotNone(err_nan)

    def test_invalid_dates_and_facility(self) -> None:
        val_date, err_date = validate_iso_date("2026-02-30")
        self.assertIsNone(val_date)
        self.assertIsNotNone(err_date)

        val_fac, err_fac = validate_facility_id(99, {1, 2, 3})
        self.assertIsNone(val_fac)
        self.assertIsNotNone(err_fac)

    def test_valid_medicine_input(self) -> None:
        cleaned, err = validate_medicine_input(
            {
                "name": "Iron-Folic Acid (IFA)",
                "facility_id": "1",
                "stock": "100",
                "daily_use": "5",
                "expiry_date": "2027-05-01",
                "unit_price": "3.5",
                "lead_time": "3",
            },
            {1, 2, 3},
        )
        self.assertIsNone(err)
        self.assertIsNotNone(cleaned)
        assert cleaned is not None
        self.assertEqual(cleaned["name"], "Iron-Folic Acid (IFA)")
        self.assertEqual(cleaned["facility_id"], 1)


if __name__ == "__main__":
    unittest.main()
