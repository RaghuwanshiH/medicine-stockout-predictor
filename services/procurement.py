"""Feature 4: Intelligent Procurement Planning (lead-time & safety-stock ordering)."""

from __future__ import annotations

import math
from typing import Any

import config


def calculate_reorder_quantity(
    stock: float,
    daily_use: float,
    lead_time: int = config.DEFAULT_LEAD_TIME,
    safety_days: int = config.SAFETY_DAYS,
    pack_size: int = config.PACK_SIZE,
) -> int:
    """Compute Reorder Qty = Daily Use * Lead Time + Safety Stock - Stock, rounded to PACK_SIZE."""
    safe_daily = max(0.0, float(daily_use))
    safe_stock = max(0.0, float(stock))
    safe_lead = max(0, int(lead_time))
    safe_safety = max(0, int(safety_days))

    if safe_daily <= 0:
        return 0

    safety_stock = safe_daily * safe_safety
    raw_order = (safe_daily * safe_lead) + safety_stock - safe_stock
    if raw_order <= 0:
        return 0
    return int(math.ceil(raw_order / pack_size) * pack_size)


def determine_procurement_priority(days_left: float, is_expired: bool = False) -> str:
    """Assign High, Medium, or Low procurement priority based on Days Left."""
    if is_expired or days_left < config.RISK_RED_DAYS:
        return "High"
    if days_left <= config.RISK_YELLOW_DAYS:
        return "Medium"
    return "Low"


def generate_procurement_plan(
    enriched_items: list[dict[str, Any]],
    safety_days: int = config.SAFETY_DAYS,
    default_lead_time: int | None = None,
    pack_size: int = config.PACK_SIZE,
) -> dict[str, Any]:
    """Generate ordered procurement suggestions and total estimated cost."""
    plan_items: list[dict[str, Any]] = []
    total_cost = 0.0

    for item in enriched_items:
        lead_time = int(
            item.get("lead_time", default_lead_time if default_lead_time is not None else config.DEFAULT_LEAD_TIME)
        )
        effective_stock = 0.0 if item.get("is_expired") else float(item["stock"])
        suggested_qty = calculate_reorder_quantity(
            stock=effective_stock,
            daily_use=float(item["daily_use"]),
            lead_time=lead_time,
            safety_days=safety_days,
            pack_size=pack_size,
        )
        if suggested_qty <= 0:
            continue

        unit_price = max(0.0, float(item.get("unit_price", 0.0)))
        estimated_cost = round(suggested_qty * unit_price, 2)
        total_cost += estimated_cost
        priority = determine_procurement_priority(
            float(item["days_left"]), bool(item.get("is_expired"))
        )

        plan_items.append(
            {
                "medicine_id": int(item["id"]),
                "medicine_name": str(item["name"]),
                "facility_id": int(item["facility_id"]),
                "facility_name": str(item["facility_name"]),
                "current_stock": float(item["stock"]),
                "current_stock_display": str(item["stock_display"]),
                "daily_use": float(item["daily_use"]),
                "daily_use_display": str(item["daily_use_display"]),
                "days_left": float(item["days_left"]),
                "days_left_display": str(item["days_left_display"]),
                "lead_time": lead_time,
                "suggested_order_qty": suggested_qty,
                "unit_price": unit_price,
                "estimated_cost": estimated_cost,
                "priority": priority,
            }
        )

    priority_rank = {"High": 0, "Medium": 1, "Low": 2}
    plan_items.sort(
        key=lambda x: (
            priority_rank.get(x["priority"], 3),
            x["days_left"],
            -x["suggested_order_qty"],
            x["medicine_name"].lower(),
        )
    )

    return {
        "items": plan_items,
        "total_cost": round(total_cost, 2),
    }
