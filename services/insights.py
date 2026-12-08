"""Feature 5: AI Decision Intelligence (explainable rule-based recommendations)."""

from __future__ import annotations

from typing import Any

import config


def _confidence_from_usage(daily_use: float, stock: float) -> tuple[str, str]:
    """Derive explainable confidence level from consumption and stock signal completeness."""
    if daily_use > 0 and stock >= 0:
        return (
            "High",
            "High confidence: derived from recorded daily consumption rate and live facility stock balance.",
        )
    if stock > 0:
        return (
            "Medium",
            "Medium confidence: stock balance is recorded, while daily usage rate needs more clinic logs.",
        )
    return (
        "Low",
        "Low confidence: limited consumption history available for this facility.",
    )


def generate_ai_recommendations(
    enriched_items: list[dict[str, Any]],
    proposals: list[dict[str, Any]],
    procurement_plan: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build 3 explainable AI recommendation cards from live predictions, transfers, and orders."""
    cards: list[dict[str, Any]] = []

    # 1. Prevent Stockout Card
    at_risk_items = [
        item for item in enriched_items if item.get("is_at_risk_7d") and not item.get("is_expired")
    ]
    proposal_rank = {
        (p["medicine_name"].lower(), int(p["to_facility_id"])): idx
        for idx, p in enumerate(proposals)
    }
    proposal_targets = set(proposal_rank.keys())
    # Prioritize critical items tied to the highest-priority transfer intervention (saving expiry + stockout)
    at_risk_sorted = sorted(
        at_risk_items,
        key=lambda x: (
            proposal_rank.get((x["name"].lower(), int(x["facility_id"])), 9999),
            0 if float(x["days_left"]) > 0 else 1,
            float(x["days_left"]),
        ),
    )

    if at_risk_sorted:
        top_risk = at_risk_sorted[0]
        conf, conf_note = _confidence_from_usage(
            float(top_risk["daily_use"]), float(top_risk["stock"])
        )
        if top_risk["is_out_of_stock"]:
            headline = f"{top_risk['facility_name']} is out of {top_risk['name']} (0 days left)"
        else:
            headline = (
                f"{top_risk['facility_name']} will run out of {top_risk['name']} "
                f"in {top_risk['days_left_display']} days"
            )
        cards.append(
            {
                "category": "Prevent Stockout",
                "tone": "red",
                "headline": headline,
                "reason": (
                    f"Current stock is {top_risk['stock_display']} units with "
                    f"{top_risk['daily_use_display']} units/day consumption, below the "
                    f"{config.RISK_RED_DAYS}-day safety threshold."
                ),
                "impact": f"Prevents essential treatment interruption at {top_risk['facility_name']}.",
                "confidence": conf,
                "confidence_explanation": conf_note,
                "affected_facilities": [top_risk["facility_name"]],
                "button_label": "Take Action",
                "action_endpoint": "main.predictions",
            }
        )
    else:
        cards.append(
            {
                "category": "Prevent Stockout",
                "tone": "green",
                "headline": "All facilities have at least 7 days of stock",
                "reason": "No medicine is currently below the 7-day stockout threshold.",
                "impact": "Zero imminent stockout risk across tracked clinics.",
                "confidence": "High",
                "confidence_explanation": "High confidence: verified across all active clinic records.",
                "affected_facilities": ["All Facilities"],
                "button_label": "Take Action",
                "action_endpoint": "main.predictions",
            }
        )

    # 2. Redistribute Resources Card
    if proposals:
        top_prop = proposals[0]
        exp_days = top_prop.get("donor_days_to_expiry")
        exp_text = (
            f"Donor batch expires in {exp_days} days and would face wastage. "
            if top_prop["expiry_priority"] == "High" and exp_days is not None
            else ""
        )
        cards.append(
            {
                "category": "Redistribute Resources",
                "tone": "yellow",
                "headline": (
                    f"Transfer {top_prop['quantity']} units of {top_prop['medicine_name']} "
                    f"from {top_prop['from_facility_name']} to {top_prop['to_facility_name']}"
                ),
                "reason": (
                    f"{exp_text}{top_prop['from_facility_name']} holds surplus stock "
                    f"({top_prop['distance_km']:g} km away) while {top_prop['to_facility_name']} "
                    f"needs urgent replenishment."
                ),
                "impact": (
                    f"Extends supply at {top_prop['to_facility_name']} immediately and reduces "
                    f"expiry wastage at {top_prop['from_facility_name']}."
                ),
                "confidence": "High",
                "confidence_explanation": "High confidence: verified donor surplus after lead-time and 7-day safety buffer.",
                "affected_facilities": [
                    top_prop["from_facility_name"],
                    top_prop["to_facility_name"],
                ],
                "button_label": "View Plan",
                "action_endpoint": "main.redistribution",
            }
        )
    else:
        cards.append(
            {
                "category": "Redistribute Resources",
                "tone": "green",
                "headline": "No inter-facility transfers required right now",
                "reason": "Surplus thresholds and stockout triggers are currently balanced.",
                "impact": "No unnecessary clinic transport trips needed.",
                "confidence": "High",
                "confidence_explanation": "High confidence: evaluated surplus and distance constraints across all facilities.",
                "affected_facilities": ["All Facilities"],
                "button_label": "View Plan",
                "action_endpoint": "main.redistribution",
            }
        )

    # 3. Procurement Suggestion Card
    proc_items = procurement_plan.get("items", [])
    non_transfer_proc = [
        p
        for p in proc_items
        if (p["medicine_name"].lower(), int(p["facility_id"])) not in proposal_targets
    ]
    chosen_proc = (
        sorted(
            non_transfer_proc or proc_items,
            key=lambda x: (
                0 if x["priority"] == "High" else 1,
                -int(x["suggested_order_qty"]),
                float(x["days_left"]),
            ),
        )[0]
        if proc_items
        else None
    )

    if chosen_proc is not None:
        conf, conf_note = _confidence_from_usage(
            float(chosen_proc["daily_use"]), float(chosen_proc["current_stock"])
        )
        cards.append(
            {
                "category": "Procurement Suggestion",
                "tone": "blue",
                "headline": (
                    f"Order {chosen_proc['suggested_order_qty']} units of "
                    f"{chosen_proc['medicine_name']}, Lead Time {chosen_proc['lead_time']} days"
                ),
                "reason": (
                    f"{chosen_proc['facility_name']} has {chosen_proc['current_stock_display']} units "
                    f"against {chosen_proc['daily_use_display']}/day demand; pack-rounded to {config.PACK_SIZE} units."
                ),
                "impact": (
                    f"Restores full {chosen_proc['lead_time']}-day lead time plus "
                    f"{config.SAFETY_DAYS}-day safety buffer (Est. Rs {chosen_proc['estimated_cost']:,.0f})."
                ),
                "confidence": conf,
                "confidence_explanation": conf_note,
                "affected_facilities": [chosen_proc["facility_name"]],
                "button_label": "Review",
                "action_endpoint": "main.procurement",
            }
        )
    else:
        cards.append(
            {
                "category": "Procurement Suggestion",
                "tone": "green",
                "headline": "All safety stock buffers are currently covered",
                "reason": "Current stock exceeds lead-time plus 7-day safety requirements.",
                "impact": "No new supplier purchase orders needed today.",
                "confidence": "High",
                "confidence_explanation": "High confidence: verified against current lead-time and safety-day settings.",
                "affected_facilities": ["All Facilities"],
                "button_label": "Review",
                "action_endpoint": "main.procurement",
            }
        )

    return cards
