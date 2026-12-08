"""Input validation and whitelisting helpers for MediStock."""

from __future__ import annotations

import math
import re
from datetime import date
from typing import Any

import config

SAFE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9\s\-\.\(\)\+\/,]+$")
SQLI_TOKENS = ("--", "/*", "*/", ";", "'", '"', "xp_", "union select", "drop table")


def _contains_unsafe_pattern(text: str) -> bool:
    """Detect SQL-injection-like tokens or HTML/script characters."""
    lowered = text.lower()
    if any(token in lowered for token in SQLI_TOKENS):
        return True
    return not bool(SAFE_NAME_PATTERN.match(text))


def validate_name(raw: Any, label: str = "Name") -> tuple[str | None, str | None]:
    """Validate a medicine or facility name (1-100 chars, safe character set)."""
    if raw is None:
        return None, f"{label} is required."
    cleaned = " ".join(str(raw).strip().split())
    if len(cleaned) < config.MIN_NAME_LENGTH:
        return None, f"{label} is required."
    if len(cleaned) > config.MAX_NAME_LENGTH:
        return None, f"{label} must be {config.MAX_NAME_LENGTH} characters or fewer."
    if _contains_unsafe_pattern(cleaned):
        return None, f"{label} contains unsupported or unsafe characters."
    return cleaned, None


def validate_number(
    raw: Any,
    label: str,
    min_val: float = config.MIN_QUANTITY,
    max_val: float = config.MAX_QUANTITY,
    strictly_positive: bool = False,
) -> tuple[float | None, str | None]:
    """Validate a finite numeric field within [min_val, max_val]."""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, f"{label} must be a valid number."
    if math.isnan(value) or math.isinf(value):
        return None, f"{label} must be a finite number."
    if strictly_positive and value <= 0:
        return None, f"{label} must be greater than zero."
    if value < min_val or value > max_val:
        return None, f"{label} must be between {int(min_val)} and {int(max_val)}."
    return round(value, 2), None


def validate_integer(
    raw: Any,
    label: str,
    min_val: int,
    max_val: int,
) -> tuple[int | None, str | None]:
    """Validate an integer field within [min_val, max_val]."""
    try:
        if isinstance(raw, bool):
            return None, f"{label} must be a whole number."
        parsed_float = float(str(raw).strip())
        if math.isnan(parsed_float) or math.isinf(parsed_float) or parsed_float != int(parsed_float):
            return None, f"{label} must be a whole number."
        value = int(parsed_float)
    except (TypeError, ValueError):
        return None, f"{label} must be a whole number."
    if value < min_val or value > max_val:
        return None, f"{label} must be between {min_val} and {max_val}."
    return value, None


def validate_iso_date(raw: Any, label: str = "Expiry date") -> tuple[str | None, str | None]:
    """Validate an ISO 8601 date string (YYYY-MM-DD)."""
    text = str(raw or "").strip()
    if not text or len(text) != 10:
        return None, f"{label} must use YYYY-MM-DD format."
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None, f"{label} is not a valid calendar date."
    return parsed.isoformat(), None


def validate_facility_id(
    raw: Any, valid_facility_ids: set[int]
) -> tuple[int | None, str | None]:
    """Validate that facility_id is an integer referencing an existing facility."""
    try:
        facility_id = int(str(raw).strip())
    except (TypeError, ValueError):
        return None, "Please select a valid facility."
    if facility_id not in valid_facility_ids:
        return None, "Selected facility does not exist."
    return facility_id, None


def validate_medicine_input(
    payload: dict[str, Any],
    valid_facility_ids: set[int],
    default_lead_time: int = config.DEFAULT_LEAD_TIME,
) -> tuple[dict[str, Any] | None, str | None]:
    """Validate all fields required to create or update a medicine record."""
    name, err = validate_name(payload.get("name"), label="Medicine name")
    if err or name is None:
        return None, err

    facility_id, err = validate_facility_id(payload.get("facility_id"), valid_facility_ids)
    if err or facility_id is None:
        return None, err

    stock, err = validate_number(
        payload.get("stock"), label="Stock", min_val=0.0, max_val=config.MAX_QUANTITY
    )
    if err or stock is None:
        return None, err

    daily_use, err = validate_number(
        payload.get("daily_use"), label="Daily use", min_val=0.0, max_val=config.MAX_QUANTITY
    )
    if err or daily_use is None:
        return None, err

    expiry_date, err = validate_iso_date(payload.get("expiry_date"), label="Expiry date")
    if err or expiry_date is None:
        return None, err

    raw_price = payload.get("unit_price", 10.0)
    if raw_price in ("", None):
        raw_price = 10.0
    unit_price, err = validate_number(
        raw_price, label="Unit price", min_val=0.0, max_val=config.MAX_PRICE
    )
    if err or unit_price is None:
        return None, err

    raw_lead = payload.get("lead_time", default_lead_time)
    if raw_lead in ("", None):
        raw_lead = default_lead_time
    lead_time, err = validate_integer(
        raw_lead, label="Lead time", min_val=config.MIN_LEAD_TIME, max_val=config.MAX_LEAD_TIME
    )
    if err or lead_time is None:
        return None, err

    return {
        "name": name,
        "facility_id": facility_id,
        "stock": stock,
        "daily_use": daily_use,
        "expiry_date": expiry_date,
        "unit_price": unit_price,
        "lead_time": lead_time,
    }, None


def validate_settings_input(payload: dict[str, Any]) -> tuple[dict[str, int] | None, str | None]:
    """Validate global clinic thresholds persisted in settings."""
    lead_time, err = validate_integer(
        payload.get("lead_time"),
        label="Lead time",
        min_val=config.MIN_LEAD_TIME,
        max_val=config.MAX_LEAD_TIME,
    )
    if err or lead_time is None:
        return None, err

    safety_days, err = validate_integer(
        payload.get("safety_days"),
        label="Safety days",
        min_val=config.MIN_SAFETY_DAYS,
        max_val=config.MAX_SAFETY_DAYS,
    )
    if err or safety_days is None:
        return None, err

    expiry_days, err = validate_integer(
        payload.get("expiry_alert_days"),
        label="Expiry alert days",
        min_val=config.MIN_EXPIRY_ALERT_DAYS,
        max_val=config.MAX_EXPIRY_ALERT_DAYS,
    )
    if err or expiry_days is None:
        return None, err

    return {
        "lead_time": lead_time,
        "safety_days": safety_days,
        "expiry_alert_days": expiry_days,
    }, None


def validate_sort_column(raw: str | None) -> str:
    """Whitelist sort keys to prevent unsafe dynamic sorting."""
    key = str(raw or "status").strip().lower()
    return config.ALLOWED_SORT_COLUMNS.get(key, "status")
