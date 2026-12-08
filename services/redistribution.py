"""Feature 3: Smart Resource Redistribution between rural healthcare facilities."""

from __future__ import annotations

import math
from typing import Any

import config


def get_facility_distance(
    from_facility_id: int,
    to_facility_id: int,
    facilities_by_id: dict[int, dict[str, Any]] | None = None,
) -> float:
    """Return pairwise road distance in km between two facilities."""
    if from_facility_id == to_facility_id:
        return 0.0
    pair = (int(from_facility_id), int(to_facility_id))
    if pair in config.DEFAULT_DISTANCE_MATRIX:
        return config.DEFAULT_DISTANCE_MATRIX[pair]
    if facilities_by_id:
        d1 = float(facilities_by_id.get(from_facility_id, {}).get("distance_km", 0.0))
        d2 = float(facilities_by_id.get(to_facility_id, {}).get("distance_km", 0.0))
        return round(abs(d1 - d2), 1)
    return 0.0


def calculate_surplus(
    stock: float,
    daily_use: float,
    lead_time: int = config.DEFAULT_LEAD_TIME,
    safety_days: int = config.SAFETY_DAYS,
) -> float:
    """Calculate transferable surplus: stock - daily_use * (lead_time + safety_days)."""
    required_buffer = max(0.0, float(daily_use)) * (max(0, int(lead_time)) + max(0, int(safety_days)))
    surplus = float(stock) - required_buffer
    return round(max(0.0, surplus), 2)


def determine_expiry_priority(days_to_expiry: int | None) -> str:
    """Classify donor expiry urgency as High, Medium, or Low."""
    if days_to_expiry is not None and days_to_expiry <= config.EXPIRY_ALERT_DAYS:
        return "High"
    if days_to_expiry is not None and days_to_expiry <= 90:
        return "Medium"
    return "Low"


def validate_transfer_feasibility(
    donor_stock: float,
    donor_daily_use: float,
    donor_lead_time: int,
    safety_days: int,
    requested_quantity: float,
    donor_is_expired: bool = False,
) -> tuple[bool, str]:
    """Enforce stock and surplus constraints before approving any transfer."""
    if donor_is_expired:
        return False, "Cannot transfer expired stock to another facility."
    if requested_quantity <= 0:
        return False, "Transfer quantity must be greater than zero."
    if requested_quantity > donor_stock:
        return False, "Transfer quantity exceeds donor facility stock."
    surplus = calculate_surplus(donor_stock, donor_daily_use, donor_lead_time, safety_days)
    if requested_quantity > surplus:
        return (
            False,
            f"Transfer quantity ({requested_quantity:g}) exceeds donor safe surplus ({surplus:g}).",
        )
    return True, "Valid transfer."


def generate_redistribution_proposals(
    enriched_items: list[dict[str, Any]],
    facilities: list[dict[str, Any]] | None = None,
    safety_days: int = config.SAFETY_DAYS,
    pack_size: int = config.PACK_SIZE,
) -> list[dict[str, Any]]:
    """Suggest stock transfers from surplus facilities to at-risk facilities."""
    facilities_by_id = {int(f["id"]): f for f in (facilities or [])}

    by_medicine: dict[str, list[dict[str, Any]]] = {}
    for item in enriched_items:
        key = str(item["name"]).strip().lower()
        by_medicine.setdefault(key, []).append(item)

    proposals: list[dict[str, Any]] = []

    for items in by_medicine.values():
        recipients = sorted(
            [
                x
                for x in items
                if (not x.get("is_expired")) and float(x["days_left"]) < config.RISK_RED_DAYS
            ],
            key=lambda x: (float(x["days_left"]), int(x["facility_id"])),
        )
        donors = [
            x
            for x in items
            if (not x.get("is_expired"))
            and float(x["days_left"]) > config.SURPLUS_DAYS
            and float(x["stock"]) > config.SURPLUS_MIN_STOCK
        ]
        if not recipients or not donors:
            continue

        # Track remaining donor surplus and stock across multiple recipients
        donor_state: dict[int, dict[str, float]] = {}
        for d in donors:
            surplus = calculate_surplus(
                float(d["stock"]),
                float(d["daily_use"]),
                int(d.get("lead_time", config.DEFAULT_LEAD_TIME)),
                safety_days,
            )
            donor_state[int(d["id"])] = {
                "surplus": surplus,
                "stock": float(d["stock"]),
            }

        for rec in recipients:
            ranked_donors = sorted(
                donors,
                key=lambda d: (
                    d["days_to_expiry"] if d.get("days_to_expiry") is not None else 999999,
                    get_facility_distance(
                        int(d["facility_id"]), int(rec["facility_id"]), facilities_by_id
                    ),
                    -donor_state[int(d["id"])]["surplus"],
                ),
            )

            for donor in ranked_donors:
                if int(donor["facility_id"]) == int(rec["facility_id"]):
                    continue
                d_state = donor_state[int(donor["id"])]
                rem_surplus = d_state["surplus"]
                rem_stock = d_state["stock"]
                if rem_surplus < 1.0 or rem_stock <= config.SURPLUS_MIN_STOCK:
                    continue

                raw_qty = 0.5 * rem_surplus
                rounded_qty = math.ceil(raw_qty / pack_size) * pack_size
                max_spare = min(rem_surplus, rem_stock)
                qty = int(min(rounded_qty, math.floor(max_spare)))
                if qty <= 0:
                    continue

                distance_km = get_facility_distance(
                    int(donor["facility_id"]), int(rec["facility_id"]), facilities_by_id
                )
                exp_days = donor.get("days_to_expiry")
                expiry_priority = determine_expiry_priority(exp_days)

                expiry_note = (
                    f" donor batch expires in {exp_days} days;"
                    if expiry_priority == "High" and exp_days is not None
                    else ""
                )
                reason = (
                    f"{rec['facility_name']} has {rec['days_left_display']} days left;"
                    f"{expiry_note} {donor['facility_name']} holds {donor['days_left_display']} days surplus."
                )

                proposals.append(
                    {
                        "medicine_name": str(rec["name"]),
                        "from_facility_id": int(donor["facility_id"]),
                        "from_facility_name": str(donor["facility_name"]),
                        "to_facility_id": int(rec["facility_id"]),
                        "to_facility_name": str(rec["facility_name"]),
                        "quantity": qty,
                        "reason": reason,
                        "distance_km": distance_km,
                        "expiry_priority": expiry_priority,
                        "donor_days_to_expiry": exp_days,
                        "recipient_days_left": float(rec["days_left"]),
                        "unit_price": float(donor.get("unit_price", 0.0)),
                    }
                )
                d_state["surplus"] = round(rem_surplus - qty, 2)
                d_state["stock"] = round(rem_stock - qty, 2)
                break

    priority_rank = {"High": 0, "Medium": 1, "Low": 2}
    proposals.sort(
        key=lambda p: (
            priority_rank.get(p["expiry_priority"], 3),
            p["distance_km"],
            p["recipient_days_left"],
        )
    )
    return proposals


def build_facility_overview(
    enriched_items: list[dict[str, Any]],
    facilities: list[dict[str, Any]],
    active_transfers: list[dict[str, Any]],
    safety_days: int = config.SAFETY_DAYS,
) -> list[dict[str, Any]]:
    """Summarize surplus, stockout risk, expiry alerts, and transfers per facility."""
    overview: list[dict[str, Any]] = []
    for fac in facilities:
        fid = int(fac["id"])
        fac_items = [item for item in enriched_items if int(item["facility_id"]) == fid]
        surplus_count = sum(
            1
            for item in fac_items
            if (not item.get("is_expired"))
            and float(item["days_left"]) > config.SURPLUS_DAYS
            and float(item["stock"]) > config.SURPLUS_MIN_STOCK
            and calculate_surplus(
                float(item["stock"]),
                float(item["daily_use"]),
                int(item.get("lead_time", config.DEFAULT_LEAD_TIME)),
                safety_days,
            )
            > 0
        )
        at_risk_count = sum(1 for item in fac_items if item.get("is_at_risk_7d"))
        expiring_count = sum(1 for item in fac_items if item.get("is_expiring_soon"))
        transfers_count = sum(
            1
            for tr in active_transfers
            if int(tr["from_facility_id"]) == fid or int(tr["to_facility_id"]) == fid
        )
        overview.append(
            {
                "id": fid,
                "name": str(fac["name"]),
                "district": str(fac.get("district", "")),
                "distance_km": float(fac.get("distance_km", 0.0)),
                "total_items": len(fac_items),
                "surplus_count": surplus_count,
                "at_risk_count": at_risk_count,
                "expiring_count": expiring_count,
                "suggested_transfers_count": transfers_count,
            }
        )
    return overview
