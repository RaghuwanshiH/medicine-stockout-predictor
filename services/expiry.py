"""Feature 2: Medicine Expiry Intelligence (FEFO ranking, wastage estimation, action advice)."""

from __future__ import annotations

from datetime import date
from typing import Any

import config


def calculate_days_to_expiry(expiry_date_str: str, today: date | None = None) -> int | None:
    """Return calendar days until expiry (negative if already expired)."""
    today = today or date.today()
    cleaned = str(expiry_date_str or "").strip()
    if not cleaned:
        return None
    try:
        expiry_dt = date.fromisoformat(cleaned)
    except ValueError:
        return None
    return (expiry_dt - today).days


def estimate_wastage_units(
    stock: float,
    daily_use: float,
    days_to_expiry: int | None,
) -> float:
    """Estimate units likely to expire unused: max(0, stock - daily_use * days_to_expiry)."""
    safe_stock = max(0.0, float(stock))
    safe_daily = max(0.0, float(daily_use))
    if days_to_expiry is None or safe_stock <= 0:
        return 0.0
    if days_to_expiry <= 0:
        return round(safe_stock, 1)
    wastage = safe_stock - (safe_daily * days_to_expiry)
    return round(max(0.0, wastage), 1)


def assess_expiry(
    stock: float,
    daily_use: float,
    expiry_date_str: str,
    unit_price: float = 0.0,
    alert_days: int = config.EXPIRY_ALERT_DAYS,
    today: date | None = None,
) -> dict[str, Any]:
    """Evaluate expiry risk, wastage units, monetary loss, and recommended clinic action."""
    days_to_expiry = calculate_days_to_expiry(expiry_date_str, today=today)
    is_expired = days_to_expiry is not None and days_to_expiry < 0
    is_expiring_soon = days_to_expiry is not None and 0 <= days_to_expiry <= alert_days
    wastage_units = estimate_wastage_units(stock, daily_use, days_to_expiry)
    wastage_value = round(wastage_units * max(0.0, float(unit_price)), 2)

    if is_expired:
        badge = "Already Expired"
        action = "Discard safely"
    elif is_expiring_soon:
        badge = f"Expiring within {alert_days} days"
        action = "Transfer out surplus" if wastage_units > 0 else "Use first (FEFO)"
    else:
        badge = "Safe"
        action = "Normal FEFO rotation"

    return {
        "days_to_expiry": days_to_expiry,
        "is_expired": is_expired,
        "is_expiring_soon": is_expiring_soon,
        "wastage_units": wastage_units,
        "wastage_value": wastage_value,
        "expiry_badge": badge,
        "recommended_expiry_action": action,
    }


def apply_fefo_and_sort(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mark earliest non-expired positive-stock batch per medicine as FEFO 'Use First'."""
    earliest_by_name: dict[str, int] = {}
    for item in items:
        if item.get("is_expired") or float(item.get("stock", 0)) <= 0:
            continue
        days_exp = item.get("days_to_expiry")
        if days_exp is None:
            continue
        key = str(item.get("name", "")).strip().lower()
        current_best_id = earliest_by_name.get(key)
        if current_best_id is None:
            earliest_by_name[key] = int(item["id"])
        else:
            existing = next((x for x in items if int(x["id"]) == current_best_id), None)
            if existing is not None and days_exp < existing.get("days_to_expiry", 999999):
                earliest_by_name[key] = int(item["id"])

    use_first_ids = set(earliest_by_name.values())
    for item in items:
        item["is_use_first"] = int(item["id"]) in use_first_ids

    return sorted(
        items,
        key=lambda x: (
            0 if x.get("is_expired") else (1 if x.get("is_expiring_soon") else 2),
            x.get("days_to_expiry") if x.get("days_to_expiry") is not None else 999999,
            str(x.get("name", "")).lower(),
        ),
    )
