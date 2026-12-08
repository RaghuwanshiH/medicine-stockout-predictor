"""Flask blueprint and route handlers for MediStock."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from typing import Any

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

import config
from db import fetch_facilities, fetch_inventory_rows, get_db, load_settings
from services.insights import generate_ai_recommendations
from services.predictions import compute_stockout_risk_chart, enrich_inventory
from services.procurement import generate_procurement_plan
from services.redistribution import (
    build_facility_overview,
    generate_redistribution_proposals,
    validate_transfer_feasibility,
)
from validators import (
    validate_facility_id,
    validate_integer,
    validate_medicine_input,
    validate_name,
    validate_number,
    validate_settings_input,
    validate_sort_column,
)

bp = Blueprint("main", __name__)

ALLOWED_REDIRECT_ENDPOINTS = {
    "dashboard": "main.dashboard",
    "inventory": "main.inventory",
    "predictions": "main.predictions",
    "redistribution": "main.redistribution",
    "procurement": "main.procurement",
    "reports": "main.reports",
    "settings": "main.settings",
}


def _safe_redirect(default_endpoint: str = "main.dashboard") -> Any:
    """Redirect only to whitelisted internal page endpoints (prevents open redirect)."""
    next_page = str(request.form.get("next_page", "")).strip().lower()
    target = ALLOWED_REDIRECT_ENDPOINTS.get(next_page, default_endpoint)
    return redirect(url_for(target))


def _fetch_transfers(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Fetch all transfer records joined with facility names in one query."""
    rows = conn.execute(
        """
        SELECT t.id, t.medicine_name, t.from_facility_id, t.to_facility_id,
               t.quantity, t.reason, t.distance_km, t.expiry_priority,
               t.status, t.created_at,
               ff.name AS from_facility_name,
               tf.name AS to_facility_name
        FROM transfers t
        JOIN facilities ff ON t.from_facility_id = ff.id
        JOIN facilities tf ON t.to_facility_id = tf.id
        ORDER BY
            CASE t.status WHEN 'Pending' THEN 0 WHEN 'Approved' THEN 1 ELSE 2 END,
            CASE t.expiry_priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END,
            t.distance_km ASC,
            t.id DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def _fetch_orders(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Fetch all procurement orders joined with facility names in one query."""
    rows = conn.execute(
        """
        SELECT o.id, o.medicine_name, o.facility_id, o.quantity, o.lead_time,
               o.status, o.created_at, f.name AS facility_name
        FROM orders o
        JOIN facilities f ON o.facility_id = f.id
        ORDER BY o.id DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def _load_platform_state(conn: sqlite3.Connection) -> dict[str, Any]:
    """Load DB data once and compute all 5 AI intelligence layers in pure functions."""
    settings = load_settings(conn)
    facilities = fetch_facilities(conn)
    raw_inventory = fetch_inventory_rows(conn)
    transfers = _fetch_transfers(conn)
    orders = _fetch_orders(conn)

    enriched = enrich_inventory(
        raw_inventory,
        today=date.today(),
        expiry_alert_days=settings["expiry_alert_days"],
    )
    risk_chart = compute_stockout_risk_chart(enriched)
    live_proposals = generate_redistribution_proposals(
        enriched,
        facilities=facilities,
        safety_days=settings["safety_days"],
    )
    procurement_plan = generate_procurement_plan(
        enriched,
        safety_days=settings["safety_days"],
        default_lead_time=settings["lead_time"],
    )
    pending_transfers = [t for t in transfers if t["status"] == "Pending"]
    ai_cards = generate_ai_recommendations(enriched, live_proposals, procurement_plan)
    facility_overview = build_facility_overview(
        enriched,
        facilities,
        pending_transfers if pending_transfers else live_proposals,
        safety_days=settings["safety_days"],
    )

    at_risk_items = [m for m in enriched if m["is_at_risk_7d"]]
    expiring_items = sorted(
        [m for m in enriched if m["is_expiring_soon"] or m["is_expired"]],
        key=lambda x: (
            0 if x["is_expired"] else 1,
            x["days_to_expiry"] if x["days_to_expiry"] is not None else 999999,
        ),
    )

    return {
        "settings": settings,
        "facilities": facilities,
        "items": enriched,
        "at_risk_items": at_risk_items,
        "expiring_items": expiring_items,
        "risk_chart": risk_chart,
        "transfers": transfers,
        "pending_transfers": pending_transfers,
        "live_proposals": live_proposals,
        "procurement_plan": procurement_plan,
        "orders": orders,
        "ai_cards": ai_cards,
        "facility_overview": facility_overview,
        "summary": {
            "total_medicines": len(enriched),
            "at_risk_7d": len(at_risk_items),
            "expiring_30d": len(expiring_items),
            "suggested_transfers": len(pending_transfers) or len(live_proposals),
        },
        "today_iso": date.today().isoformat(),
    }


def _filter_items(
    items: list[dict[str, Any]],
    query: str,
    status_filter: str,
    facility_filter: str,
    sort_col: str,
) -> list[dict[str, Any]]:
    """Filter and safely sort enriched medicine records."""
    q_clean = query.strip().lower()
    st_clean = status_filter.strip().upper()
    fac_clean = facility_filter.strip()

    filtered = items
    if q_clean:
        filtered = [
            m
            for m in filtered
            if q_clean in m["name"].lower() or q_clean in m["facility_name"].lower()
        ]
    if st_clean in {"RED", "YELLOW", "GREEN"}:
        filtered = [m for m in filtered if m["status_code"] == st_clean]
    if fac_clean.isdigit():
        fid = int(fac_clean)
        filtered = [m for m in filtered if int(m["facility_id"]) == fid]

    whitelisted = validate_sort_column(sort_col)
    if whitelisted == "name":
        filtered = sorted(filtered, key=lambda x: x["name"].lower())
    elif whitelisted == "stock":
        filtered = sorted(filtered, key=lambda x: x["stock"])
    elif whitelisted == "daily_use":
        filtered = sorted(filtered, key=lambda x: x["daily_use"], reverse=True)
    elif whitelisted == "days_left":
        filtered = sorted(filtered, key=lambda x: x["days_left"])
    elif whitelisted == "expiry_date":
        filtered = sorted(filtered, key=lambda x: x["expiry_date"])
    elif whitelisted == "facility_name":
        filtered = sorted(filtered, key=lambda x: x["facility_name"].lower())
    return filtered


def _sync_new_proposals(conn: sqlite3.Connection) -> None:
    """Persist newly discovered redistribution proposals that are not already tracked."""
    settings = load_settings(conn)
    facilities = fetch_facilities(conn)
    raw_inventory = fetch_inventory_rows(conn)
    enriched = enrich_inventory(
        raw_inventory,
        today=date.today(),
        expiry_alert_days=settings["expiry_alert_days"],
    )
    proposals = generate_redistribution_proposals(
        enriched,
        facilities=facilities,
        safety_days=settings["safety_days"],
    )
    existing_keys = {
        (
            str(r["medicine_name"]).lower(),
            int(r["from_facility_id"]),
            int(r["to_facility_id"]),
        )
        for r in conn.execute(
            "SELECT medicine_name, from_facility_id, to_facility_id FROM transfers WHERE status = 'Pending'"
        ).fetchall()
    }
    now_iso = datetime.now().isoformat(timespec="seconds")
    for prop in proposals:
        key = (
            prop["medicine_name"].lower(),
            int(prop["from_facility_id"]),
            int(prop["to_facility_id"]),
        )
        if key in existing_keys:
            continue
        conn.execute(
            """
            INSERT INTO transfers (
                medicine_name, from_facility_id, to_facility_id, quantity,
                reason, distance_km, expiry_priority, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending', ?)
            """,
            (
                prop["medicine_name"],
                prop["from_facility_id"],
                prop["to_facility_id"],
                prop["quantity"],
                prop["reason"],
                prop["distance_km"],
                prop["expiry_priority"],
                now_iso,
            ),
        )


@bp.route("/", methods=["GET"])
def dashboard():
    """Render the main MediStock dashboard with alerts, AI cards, and live table."""
    conn = get_db()
    state = _load_platform_state(conn)
    q = request.args.get("q", "")
    status_filter = request.args.get("status", "ALL")
    facility_filter = request.args.get("facility_id", "all")
    sort_col = request.args.get("sort", "status")
    filtered_items = _filter_items(state["items"], q, status_filter, facility_filter, sort_col)

    return render_template(
        "dashboard.html",
        active_page="dashboard",
        state=state,
        filtered_items=filtered_items,
        query=q,
        status_filter=status_filter.upper(),
        facility_filter=facility_filter,
    )


@bp.route("/inventory", methods=["GET"])
def inventory():
    """Render full inventory and expiry/FEFO management view."""
    conn = get_db()
    state = _load_platform_state(conn)
    q = request.args.get("q", "")
    status_filter = request.args.get("status", "ALL")
    facility_filter = request.args.get("facility_id", "all")
    sort_col = request.args.get("sort", "expiry_date")
    filtered_items = _filter_items(state["items"], q, status_filter, facility_filter, sort_col)

    return render_template(
        "inventory.html",
        active_page="inventory",
        state=state,
        filtered_items=filtered_items,
        query=q,
        status_filter=status_filter.upper(),
        facility_filter=facility_filter,
    )


@bp.route("/predictions", methods=["GET"])
def predictions():
    """Render Predictive Stockout Intelligence with projected stockout dates."""
    conn = get_db()
    state = _load_platform_state(conn)
    sorted_items = sorted(state["items"], key=lambda x: (x["days_left"], x["name"].lower()))
    return render_template(
        "predictions.html",
        active_page="predictions",
        state=state,
        prediction_items=sorted_items,
    )


@bp.route("/redistribution", methods=["GET"])
def redistribution():
    """Render Smart Resource Redistribution overview and approval queue."""
    conn = get_db()
    state = _load_platform_state(conn)
    return render_template(
        "redistribution.html",
        active_page="redistribution",
        state=state,
    )


@bp.route("/procurement", methods=["GET"])
def procurement():
    """Render Intelligent Procurement Planning and order history."""
    conn = get_db()
    state = _load_platform_state(conn)
    return render_template(
        "procurement.html",
        active_page="procurement",
        state=state,
    )


@bp.route("/reports", methods=["GET"])
def reports():
    """Render DB-backed impact analytics and pure-CSS performance charts."""
    conn = get_db()
    state = _load_platform_state(conn)

    approved_transfers = [t for t in state["transfers"] if t["status"] == "Approved"]
    transfers_completed = len(approved_transfers)
    orders_placed = len(state["orders"])

    price_by_name: dict[str, float] = {}
    for item in state["items"]:
        price_by_name.setdefault(item["name"].lower(), float(item["unit_price"]))

    wastage_saved_units = 0.0
    wastage_saved_rs = 0.0
    for tr in approved_transfers:
        if tr["expiry_priority"] == "High":
            qty = float(tr["quantity"])
            unit_price = price_by_name.get(str(tr["medicine_name"]).lower(), 10.0)
            wastage_saved_units += qty
            wastage_saved_rs += qty * unit_price

    # Potential wastage currently preventable if pending high-expiry transfers are approved
    potential_wastage_units = sum(
        float(item["wastage_units"]) for item in state["expiring_items"]
    )
    potential_wastage_rs = sum(
        float(item["wastage_value"]) for item in state["expiring_items"]
    )
    stockouts_prevented = transfers_completed + orders_placed

    max_metric = max(
        1,
        stockouts_prevented,
        transfers_completed,
        orders_placed,
        int(round(wastage_saved_units / 10.0)) if wastage_saved_units > 0 else 0,
    )

    def _bar_bucket(val: float) -> int:
        if val <= 0:
            return 0
        pct = round((val / max_metric) * 100.0)
        return max(5, min(100, int(round(pct / 5.0) * 5)))

    report_metrics = {
        "stockouts_prevented": stockouts_prevented,
        "wastage_saved_units": round(wastage_saved_units, 1),
        "wastage_saved_rs": round(wastage_saved_rs, 2),
        "potential_wastage_units": round(potential_wastage_units, 1),
        "potential_wastage_rs": round(potential_wastage_rs, 2),
        "transfers_completed": transfers_completed,
        "orders_placed": orders_placed,
        "chart_bars": [
            {
                "label": "Stockouts Prevented",
                "value": stockouts_prevented,
                "pct_bucket": _bar_bucket(stockouts_prevented),
                "tone": "green",
            },
            {
                "label": "Transfers Completed",
                "value": transfers_completed,
                "pct_bucket": _bar_bucket(transfers_completed),
                "tone": "blue",
            },
            {
                "label": "Orders Placed",
                "value": orders_placed,
                "pct_bucket": _bar_bucket(orders_placed),
                "tone": "yellow",
            },
        ],
    }

    return render_template(
        "reports.html",
        active_page="reports",
        state=state,
        report=report_metrics,
    )


@bp.route("/settings", methods=["GET"])
def settings():
    """Render clinic thresholds and facility configuration page."""
    conn = get_db()
    state = _load_platform_state(conn)
    return render_template(
        "settings.html",
        active_page="settings",
        state=state,
    )


@bp.route("/health", methods=["GET"])
def health():
    """Return lightweight JSON health probe for Render / uptime monitors."""
    return jsonify({"status": "ok"}), 200


@bp.route("/medicines/add", methods=["POST"])
def add_medicine():
    """Validate and insert a new medicine entry at a selected facility."""
    conn = get_db()
    settings_data = load_settings(conn)
    facilities = fetch_facilities(conn)
    valid_ids = {int(f["id"]) for f in facilities}

    payload = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    cleaned, err = validate_medicine_input(
        payload or {}, valid_ids, default_lead_time=settings_data["lead_time"]
    )
    if err or cleaned is None:
        if request.is_json:
            return jsonify({"error": err}), 400
        flash(err or "Invalid medicine input.", "error")
        state = _load_platform_state(conn)
        return (
            render_template(
                "dashboard.html",
                active_page="dashboard",
                state=state,
                filtered_items=state["items"],
                query="",
                status_filter="ALL",
                facility_filter="all",
                form_error=err,
            ),
            400,
        )

    conn.execute(
        """
        INSERT INTO medicines (
            name, facility_id, stock, daily_use, expiry_date, unit_price, lead_time
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            cleaned["name"],
            cleaned["facility_id"],
            cleaned["stock"],
            cleaned["daily_use"],
            cleaned["expiry_date"],
            cleaned["unit_price"],
            cleaned["lead_time"],
        ),
    )
    _sync_new_proposals(conn)
    conn.commit()

    if request.is_json:
        return jsonify({"status": "created", "medicine": cleaned}), 201

    flash(f"Added {cleaned['name']} successfully.", "success")
    return _safe_redirect("main.dashboard")


@bp.route("/medicines/<int:med_id>/use", methods=["POST"])
def record_daily_use(med_id: int):
    """Subtract one day's consumption from a medicine's stock (POST only)."""
    conn = get_db()
    row = conn.execute("SELECT id, name, stock, daily_use FROM medicines WHERE id = ?", (med_id,)).fetchone()
    if row is None:
        flash("Medicine record not found.", "error")
        return _safe_redirect("main.dashboard"), 404

    new_stock = round(max(0.0, float(row["stock"]) - float(row["daily_use"])), 2)
    conn.execute("UPDATE medicines SET stock = ? WHERE id = ?", (new_stock, med_id))
    _sync_new_proposals(conn)
    conn.commit()

    flash(f"Recorded 1 day of use for {row['name']}. Remaining stock: {new_stock:g}.", "success")
    return _safe_redirect("main.dashboard")


@bp.route("/medicines/<int:med_id>/restock", methods=["POST"])
def restock_medicine(med_id: int):
    """Add validated restock quantity to a medicine's stock (POST only)."""
    conn = get_db()
    row = conn.execute("SELECT id, name, stock FROM medicines WHERE id = ?", (med_id,)).fetchone()
    if row is None:
        flash("Medicine record not found.", "error")
        return _safe_redirect("main.dashboard"), 404

    amount, err = validate_number(
        request.form.get("amount"),
        label="Restock amount",
        min_val=1.0,
        max_val=config.MAX_QUANTITY,
        strictly_positive=True,
    )
    if err or amount is None:
        flash(err or "Invalid restock amount.", "error")
        return _safe_redirect("main.dashboard"), 400

    new_stock = round(min(config.MAX_QUANTITY, float(row["stock"]) + amount), 2)
    conn.execute("UPDATE medicines SET stock = ? WHERE id = ?", (new_stock, med_id))
    conn.commit()

    flash(f"Restocked {row['name']} by {amount:g} units (New stock: {new_stock:g}).", "success")
    return _safe_redirect("main.dashboard")


@bp.route("/medicines/<int:med_id>/delete", methods=["POST"])
def delete_medicine(med_id: int):
    """Remove a medicine record safely via parameterized DELETE (POST only)."""
    conn = get_db()
    row = conn.execute("SELECT id, name FROM medicines WHERE id = ?", (med_id,)).fetchone()
    if row is None:
        flash("Medicine record not found.", "error")
        return _safe_redirect("main.inventory"), 404

    conn.execute("DELETE FROM medicines WHERE id = ?", (med_id,))
    conn.commit()
    flash(f"Removed {row['name']} from inventory.", "success")
    return _safe_redirect("main.inventory")


@bp.route("/medicines/<int:med_id>/lead-time", methods=["POST"])
def update_medicine_lead_time(med_id: int):
    """Update lead time for an individual medicine batch (POST only)."""
    conn = get_db()
    row = conn.execute("SELECT id, name FROM medicines WHERE id = ?", (med_id,)).fetchone()
    if row is None:
        flash("Medicine record not found.", "error")
        return _safe_redirect("main.procurement"), 404

    lead_time, err = validate_integer(
        request.form.get("lead_time"),
        label="Lead time",
        min_val=config.MIN_LEAD_TIME,
        max_val=config.MAX_LEAD_TIME,
    )
    if err or lead_time is None:
        flash(err or "Invalid lead time.", "error")
        return _safe_redirect("main.procurement"), 400

    conn.execute("UPDATE medicines SET lead_time = ? WHERE id = ?", (lead_time, med_id))
    conn.commit()
    flash(f"Updated lead time for {row['name']} to {lead_time} day(s).", "success")
    return _safe_redirect("main.procurement")


@bp.route("/redistribution/<int:transfer_id>/approve", methods=["POST"])
def approve_transfer(transfer_id: int):
    """Approve a pending transfer and move stock atomically in one SQLite transaction."""
    conn = get_db()
    settings_data = load_settings(conn)

    try:
        conn.execute("BEGIN IMMEDIATE")
        transfer = conn.execute(
            "SELECT * FROM transfers WHERE id = ?",
            (transfer_id,),
        ).fetchone()
        if transfer is None:
            conn.rollback()
            flash("Transfer proposal not found.", "error")
            return _safe_redirect("main.redistribution"), 404

        if str(transfer["status"]) != "Pending":
            conn.rollback()
            flash(
                f"Transfer #{transfer_id} is already {transfer['status']} and cannot be approved again.",
                "error",
            )
            return _safe_redirect("main.redistribution"), 400

        donor = conn.execute(
            """
            SELECT * FROM medicines
            WHERE LOWER(name) = LOWER(?) AND facility_id = ?
            ORDER BY expiry_date ASC LIMIT 1
            """,
            (transfer["medicine_name"], transfer["from_facility_id"]),
        ).fetchone()
        if donor is None:
            conn.rollback()
            flash("Donor facility no longer holds this medicine.", "error")
            return _safe_redirect("main.redistribution"), 400

        donor_expired = False
        try:
            donor_expired = date.fromisoformat(str(donor["expiry_date"])) < date.today()
        except ValueError:
            donor_expired = False

        ok, msg = validate_transfer_feasibility(
            donor_stock=float(donor["stock"]),
            donor_daily_use=float(donor["daily_use"]),
            donor_lead_time=int(donor["lead_time"]),
            safety_days=settings_data["safety_days"],
            requested_quantity=float(transfer["quantity"]),
            donor_is_expired=donor_expired,
        )
        if not ok:
            conn.rollback()
            flash(msg, "error")
            return _safe_redirect("main.redistribution"), 400

        qty = float(transfer["quantity"])
        new_donor_stock = round(float(donor["stock"]) - qty, 2)
        conn.execute(
            "UPDATE medicines SET stock = ? WHERE id = ?",
            (new_donor_stock, donor["id"]),
        )

        recipient = conn.execute(
            """
            SELECT * FROM medicines
            WHERE LOWER(name) = LOWER(?) AND facility_id = ?
            LIMIT 1
            """,
            (transfer["medicine_name"], transfer["to_facility_id"]),
        ).fetchone()

        if recipient is not None:
            new_rec_stock = round(float(recipient["stock"]) + qty, 2)
            conn.execute(
                "UPDATE medicines SET stock = ? WHERE id = ?",
                (new_rec_stock, recipient["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO medicines (
                    name, facility_id, stock, daily_use, expiry_date, unit_price, lead_time
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    transfer["medicine_name"],
                    transfer["to_facility_id"],
                    qty,
                    float(donor["daily_use"]),
                    str(donor["expiry_date"]),
                    float(donor["unit_price"]),
                    int(donor["lead_time"]),
                ),
            )

        conn.execute(
            "UPDATE transfers SET status = 'Approved' WHERE id = ?",
            (transfer_id,),
        )
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        flash("Database error while approving transfer.", "error")
        return _safe_redirect("main.redistribution"), 500

    flash(
        f"Approved transfer of {transfer['quantity']:g} units of {transfer['medicine_name']}.",
        "success",
    )
    return _safe_redirect("main.redistribution")


@bp.route("/redistribution/<int:transfer_id>/reject", methods=["POST"])
def reject_transfer(transfer_id: int):
    """Reject a pending transfer proposal (POST only)."""
    conn = get_db()
    transfer = conn.execute("SELECT id, status, medicine_name FROM transfers WHERE id = ?", (transfer_id,)).fetchone()
    if transfer is None:
        flash("Transfer proposal not found.", "error")
        return _safe_redirect("main.redistribution"), 404
    if str(transfer["status"]) != "Pending":
        flash(f"Transfer #{transfer_id} is already {transfer['status']}.", "error")
        return _safe_redirect("main.redistribution"), 400

    conn.execute("UPDATE transfers SET status = 'Rejected' WHERE id = ?", (transfer_id,))
    conn.commit()
    flash(f"Rejected transfer proposal for {transfer['medicine_name']}.", "success")
    return _safe_redirect("main.redistribution")


@bp.route("/redistribution/refresh", methods=["POST"])
def refresh_transfers():
    """Re-scan inventory and add any newly discovered transfer proposals."""
    conn = get_db()
    _sync_new_proposals(conn)
    conn.commit()
    flash("Refreshed AI redistribution proposals from current stock levels.", "success")
    return _safe_redirect("main.redistribution")


@bp.route("/procurement/order", methods=["POST"])
def place_procurement_order():
    """Validate and record a procurement order in the orders table (POST only)."""
    conn = get_db()
    facilities = fetch_facilities(conn)
    valid_ids = {int(f["id"]) for f in facilities}

    med_name, err = validate_name(request.form.get("medicine_name"), label="Medicine name")
    if err or med_name is None:
        flash(err or "Invalid medicine name.", "error")
        return _safe_redirect("main.procurement"), 400

    facility_id, err = validate_facility_id(request.form.get("facility_id"), valid_ids)
    if err or facility_id is None:
        flash(err or "Invalid facility.", "error")
        return _safe_redirect("main.procurement"), 400

    quantity, err = validate_number(
        request.form.get("quantity"),
        label="Order quantity",
        min_val=1.0,
        max_val=config.MAX_QUANTITY,
        strictly_positive=True,
    )
    if err or quantity is None:
        flash(err or "Invalid order quantity.", "error")
        return _safe_redirect("main.procurement"), 400

    lead_time, err = validate_integer(
        request.form.get("lead_time"),
        label="Lead time",
        min_val=config.MIN_LEAD_TIME,
        max_val=config.MAX_LEAD_TIME,
    )
    if err or lead_time is None:
        flash(err or "Invalid lead time.", "error")
        return _safe_redirect("main.procurement"), 400

    now_iso = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        INSERT INTO orders (medicine_name, facility_id, quantity, lead_time, status, created_at)
        VALUES (?, ?, ?, ?, 'Ordered', ?)
        """,
        (med_name, facility_id, quantity, lead_time, now_iso),
    )
    conn.commit()
    flash(f"Placed order for {quantity:g} units of {med_name} (Lead Time: {lead_time} days).", "success")
    return _safe_redirect("main.procurement")


@bp.route("/settings/update", methods=["POST"])
def update_settings():
    """Validate and persist global clinic thresholds and facility names (POST only)."""
    conn = get_db()
    cleaned_settings, err = validate_settings_input(request.form.to_dict())
    if err or cleaned_settings is None:
        flash(err or "Invalid settings values.", "error")
        return _safe_redirect("main.settings"), 400

    facilities = fetch_facilities(conn)
    updated_facilities: list[tuple[str, str, float, int]] = []
    seen_names: set[str] = set()

    for fac in facilities:
        fid = int(fac["id"])
        raw_name = request.form.get(f"facility_name_{fid}", fac["name"])
        raw_district = request.form.get(f"facility_district_{fid}", fac["district"])
        raw_dist = request.form.get(f"facility_distance_{fid}", fac["distance_km"])

        fac_name, name_err = validate_name(raw_name, label=f"Facility {fid} name")
        if name_err or fac_name is None:
            flash(name_err or "Invalid facility name.", "error")
            return _safe_redirect("main.settings"), 400
        if fac_name.lower() in seen_names:
            flash("Facility names must be unique.", "error")
            return _safe_redirect("main.settings"), 400
        seen_names.add(fac_name.lower())

        fac_district, dist_err = validate_name(raw_district, label=f"Facility {fid} district")
        if dist_err or fac_district is None:
            flash(dist_err or "Invalid district name.", "error")
            return _safe_redirect("main.settings"), 400

        distance_km, km_err = validate_number(
            raw_dist, label=f"Facility {fid} distance", min_val=0.0, max_val=2000.0
        )
        if km_err or distance_km is None:
            flash(km_err or "Invalid facility distance.", "error")
            return _safe_redirect("main.settings"), 400

        updated_facilities.append((fac_name, fac_district, distance_km, fid))

    for key, val in cleaned_settings.items():
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, str(val)),
        )
    conn.executemany(
        "UPDATE facilities SET name = ?, district = ?, distance_km = ? WHERE id = ?",
        updated_facilities,
    )
    conn.commit()
    flash("Clinic settings and facility details saved successfully.", "success")
    return _safe_redirect("main.settings")
