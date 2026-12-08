"""Feature 1: Predictive Stockout Intelligence (Days Left, risk status, stockout projection)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable

import config
from services.expiry import apply_fefo_and_sort, assess_expiry


def format_number(value: float) -> str:
    """Format numeric values cleanly without trailing .0 for whole numbers."""
    rounded = round(float(value), 2)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{round(rounded, 1):.1f}"


def calculate_days_left(stock: float, daily_use: float) -> float:
    """Compute Days Left = Stock / Daily Use; 0 if out of stock, 999 if daily use is 0."""
    safe_stock = max(0.0, float(stock))
    safe_daily = max(0.0, float(daily_use))
    if safe_stock <= 0:
        return 0.0
    if safe_daily <= 0:
        return config.DAYS_LEFT_NO_USE
    return round(safe_stock / safe_daily, 1)


def classify_status(
    days_left: float,
    stock: float,
    days_to_expiry: int | None,
    expiry_alert_days: int = config.EXPIRY_ALERT_DAYS,
) -> tuple[str, str, str, str]:
    """Return (code, accessible_label, css_class, reason) for RED, YELLOW, or GREEN status."""
    if stock <= 0:
        return ("RED", "RED - Danger", "red", "Out of stock")
    if days_to_expiry is not None and days_to_expiry < 0:
        return ("RED", "RED - Danger", "red", f"Already expired ({abs(days_to_expiry)}d ago)")
    if days_left < config.RISK_RED_DAYS:
        return (
            "RED",
            "RED - Danger",
            "red",
            f"Runs out in {format_number(days_left)} days (< {config.RISK_RED_DAYS}d)",
        )

    expiring_soon = days_to_expiry is not None and days_to_expiry <= expiry_alert_days
    yellow_days = config.RISK_RED_DAYS <= days_left <= config.RISK_YELLOW_DAYS
    if expiring_soon and yellow_days:
        return (
            "YELLOW",
            "YELLOW - Warning",
            "yellow",
            f"{format_number(days_left)}d stock left & expires in {days_to_expiry}d",
        )
    if expiring_soon:
        return (
            "YELLOW",
            "YELLOW - Warning",
            "yellow",
            f"Expiring in {days_to_expiry} days",
        )
    if yellow_days:
        return (
            "YELLOW",
            "YELLOW - Warning",
            "yellow",
            f"Low buffer ({format_number(days_left)} days left)",
        )
    return ("GREEN", "GREEN - Safe", "green", "Stock healthy")


def project_stockout_date(
    days_left: float, stock: float, today: date | None = None
) -> str:
    """Return ISO date when stock is projected to reach zero."""
    ref = today or date.today()
    if stock <= 0:
        return ref.isoformat()
    if days_left >= config.DAYS_LEFT_NO_USE:
        return "No depletion (0 daily use)"
    return (ref + timedelta(days=int(round(days_left)))).isoformat()


def enrich_medicine_record(
    row: Any,
    today: date | None = None,
    expiry_alert_days: int = config.EXPIRY_ALERT_DAYS,
) -> dict[str, Any]:
    """Combine stockout prediction and expiry intelligence for one medicine row."""
    today = today or date.today()
    data = dict(row)
    stock = max(0.0, float(data.get("stock", 0.0)))
    daily_use = max(0.0, float(data.get("daily_use", 0.0)))
    unit_price = max(0.0, float(data.get("unit_price", 0.0)))
    lead_time = max(0, int(data.get("lead_time", config.DEFAULT_LEAD_TIME)))
    expiry_date = str(data.get("expiry_date", ""))

    days_left = calculate_days_left(stock, daily_use)
    expiry_info = assess_expiry(
        stock=stock,
        daily_use=daily_use,
        expiry_date_str=expiry_date,
        unit_price=unit_price,
        alert_days=expiry_alert_days,
        today=today,
    )
    status_code, status_label, status_css, status_reason = classify_status(
        days_left=days_left,
        stock=stock,
        days_to_expiry=expiry_info["days_to_expiry"],
        expiry_alert_days=expiry_alert_days,
    )

    return {
        "id": int(data["id"]),
        "name": str(data["name"]),
        "facility_id": int(data["facility_id"]),
        "facility_name": str(data.get("facility_name", f"Facility {data['facility_id']}")),
        "facility_district": str(data.get("facility_district", "")),
        "facility_distance_km": float(data.get("facility_distance_km", 0.0)),
        "stock": round(stock, 2),
        "stock_display": format_number(stock),
        "daily_use": round(daily_use, 2),
        "daily_use_display": format_number(daily_use),
        "unit_price": round(unit_price, 2),
        "lead_time": lead_time,
        "expiry_date": expiry_date,
        "days_left": days_left,
        "days_left_display": format_number(days_left),
        "projected_stockout_date": project_stockout_date(days_left, stock, today=today),
        "is_out_of_stock": stock <= 0,
        "is_at_risk_7d": stock <= 0 or days_left < config.RISK_RED_DAYS,
        "status_code": status_code,
        "status_label": status_label,
        "status_css": status_css,
        "status_reason": status_reason,
        **expiry_info,
    }


def enrich_inventory(
    rows: Iterable[Any],
    today: date | None = None,
    expiry_alert_days: int = config.EXPIRY_ALERT_DAYS,
) -> list[dict[str, Any]]:
    """Enrich all inventory rows and apply FEFO ranking in a single pass."""
    today = today or date.today()
    items = [
        enrich_medicine_record(row, today=today, expiry_alert_days=expiry_alert_days)
        for row in rows
    ]
    apply_fefo_and_sort(items)
    priority_order = {"RED": 0, "YELLOW": 1, "GREEN": 2}
    items.sort(
        key=lambda x: (
            priority_order.get(x["status_code"], 3),
            x["days_left"],
            x["name"].lower(),
            x["facility_id"],
        )
    )
    return items


def _bucket_percent(count: int, total: int) -> int:
    """Round percentage to nearest multiple of 5 for CSP-safe CSS width classes."""
    if total <= 0 or count <= 0:
        return 0
    pct = round((count / total) * 100.0)
    bucket = int(round(pct / 5.0) * 5)
    return max(5, min(100, bucket))


def compute_stockout_risk_chart(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build pure-CSS bar chart metrics for 4-day, 7-day, and 14-day stockout windows."""
    total = len(items)
    risk_4d = sum(1 for item in items if item["days_left"] <= 4.0)
    risk_7d = sum(1 for item in items if item["days_left"] < config.RISK_RED_DAYS)
    risk_14d = sum(1 for item in items if item["days_left"] <= config.RISK_YELLOW_DAYS)

    return [
        {
            "label": "Risk in 4 days",
            "count": risk_4d,
            "pct_bucket": _bucket_percent(risk_4d, total),
            "tone": "red",
        },
        {
            "label": "Risk in 7 days",
            "count": risk_7d,
            "pct_bucket": _bucket_percent(risk_7d, total),
            "tone": "orange",
        },
        {
            "label": "Risk in 14 days",
            "count": risk_14d,
            "pct_bucket": _bucket_percent(risk_14d, total),
            "tone": "yellow",
        },
    ]
