from __future__ import annotations

import os
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any

from flask import Flask, g, jsonify, redirect, render_template, request, url_for

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.environ.get("MEDISTOCK_DB", os.path.join(BASE_DIR, "medistock.db"))

STOCKOUT_ALERT_DAYS = 7
WARNING_STOCK_DAYS = 14
EXPIRY_ALERT_DAYS = 30


def format_number(value: float) -> str:
    """Format numeric quantities cleanly without trailing .0 when whole."""
    rounded = round(float(value), 1)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.1f}"


def calculate_days_left(stock: float, daily_use: float) -> float | None:
    """Calculate Days Left = Stock / Daily Use with zero-consumption safety."""
    if stock <= 0:
        return 0.0
    if daily_use <= 0:
        return None
    return round(stock / daily_use, 1)


def enrich_medicine(row: sqlite3.Row | dict[str, Any], today: date | None = None) -> dict[str, Any]:
    """Compute derived stockout, expiry, and status fields for a medicine."""
    today = today or date.today()
    stock = max(0.0, float(row["stock"]))
    daily_use = max(0.0, float(row["daily_use"]))
    expiry_str = str(row["expiry_date"] or "").strip()
    unit = str(row["unit"] or "units").strip() or "units"

    days_left = calculate_days_left(stock, daily_use)

    days_to_expiry: int | None = None
    if expiry_str:
        try:
            expiry_dt = date.fromisoformat(expiry_str)
            days_to_expiry = (expiry_dt - today).days
        except ValueError:
            days_to_expiry = None

    is_out_of_stock = stock <= 0
    is_expired = days_to_expiry is not None and days_to_expiry < 0
    is_expiring_soon = days_to_expiry is not None and days_to_expiry <= EXPIRY_ALERT_DAYS
    is_stockout_alert = days_left is not None and days_left < STOCKOUT_ALERT_DAYS

    if is_out_of_stock:
        status = "red"
        status_label = "Danger"
        status_reason = "Out of stock — reorder immediately"
    elif is_expired:
        status = "red"
        status_label = "Danger"
        status_reason = f"Expired {abs(days_to_expiry)} day(s) ago"
    elif is_stockout_alert:
        status = "red"
        status_label = "Danger"
        status_reason = f"Critical: {format_number(days_left)} days left (< 7 days)"
    elif (days_left is not None and days_left < WARNING_STOCK_DAYS) and is_expiring_soon:
        status = "yellow"
        status_label = "Warning"
        status_reason = (
            f"{format_number(days_left)}d stock left & expires in {days_to_expiry}d"
        )
    elif is_expiring_soon:
        status = "yellow"
        status_label = "Warning"
        status_reason = (
            "Expires today"
            if days_to_expiry == 0
            else f"Expires in {days_to_expiry} day(s)"
        )
    elif days_left is not None and days_left < WARNING_STOCK_DAYS:
        status = "yellow"
        status_label = "Warning"
        status_reason = f"Running low ({format_number(days_left)} days left)"
    else:
        status = "green"
        status_label = "Safe"
        status_reason = "Stock level healthy"

    return {
        "id": int(row["id"]),
        "name": str(row["name"]),
        "unit": unit,
        "stock": round(stock, 1),
        "stock_display": format_number(stock),
        "daily_use": round(daily_use, 1),
        "daily_use_display": format_number(daily_use),
        "days_left": days_left,
        "days_left_display": "No daily use" if days_left is None else format_number(days_left),
        "expiry_date": expiry_str,
        "days_to_expiry": days_to_expiry,
        "is_out_of_stock": is_out_of_stock,
        "is_expired": is_expired,
        "is_expiring_soon": is_expiring_soon,
        "is_stockout_alert": is_stockout_alert,
        "status": status,
        "status_label": status_label,
        "status_reason": status_reason,
        "updated_at": str(row["updated_at"]),
    }


def build_dashboard_payload(
    rows: list[sqlite3.Row],
    query: str = "",
    status_filter: str = "all",
    today: date | None = None,
) -> dict[str, Any]:
    """Build summary metrics, alerts, and filtered medicine list."""
    today = today or date.today()
    all_medicines = [enrich_medicine(r, today=today) for r in rows]

    status_priority = {"red": 0, "yellow": 1, "green": 2}
    all_medicines.sort(
        key=lambda m: (
            status_priority.get(m["status"], 3),
            m["days_left"] if m["days_left"] is not None else 999999,
            m["name"].lower(),
        )
    )

    total_medicines = len(all_medicines)
    out_of_stock = sum(1 for m in all_medicines if m["is_out_of_stock"])
    low_stock = sum(
        1 for m in all_medicines if (not m["is_out_of_stock"]) and m["is_stockout_alert"]
    )
    expiring_soon = sum(1 for m in all_medicines if m["is_expiring_soon"])

    stockout_alerts = sorted(
        [m for m in all_medicines if m["is_stockout_alert"]],
        key=lambda m: (m["days_left"] if m["days_left"] is not None else 999999, m["name"].lower()),
    )
    expiry_alerts = sorted(
        [m for m in all_medicines if m["is_expiring_soon"]],
        key=lambda m: (
            m["days_to_expiry"] if m["days_to_expiry"] is not None else 999999,
            m["name"].lower(),
        ),
    )

    q_clean = query.strip().lower()
    filter_clean = status_filter.strip().lower() or "all"

    filtered = all_medicines
    if q_clean:
        filtered = [
            m
            for m in filtered
            if q_clean in m["name"].lower()
            or q_clean in m["unit"].lower()
            or q_clean in m["status_label"].lower()
        ]

    if filter_clean in {"red", "yellow", "green"}:
        filtered = [m for m in filtered if m["status"] == filter_clean]
    elif filter_clean == "low_stock":
        filtered = [m for m in filtered if (not m["is_out_of_stock"]) and m["is_stockout_alert"]]
    elif filter_clean == "out_of_stock":
        filtered = [m for m in filtered if m["is_out_of_stock"]]
    elif filter_clean == "expiring_soon":
        filtered = [m for m in filtered if m["is_expiring_soon"]]

    return {
        "summary": {
            "total_medicines": total_medicines,
            "low_stock": low_stock,
            "out_of_stock": out_of_stock,
            "expiring_soon": expiring_soon,
        },
        "stockout_alerts": stockout_alerts,
        "expiry_alerts": expiry_alerts,
        "medicines": filtered,
        "total_matching": len(filtered),
    }


def _seed_sample_medicines(conn: sqlite3.Connection) -> None:
    """Populate realistic rural clinic sample data on first startup."""
    today = date.today()
    now_iso = datetime.now().isoformat(timespec="seconds")
    samples = [
        ("Paracetamol 500mg", 240, 15, (today + timedelta(days=180)).isoformat(), "tablets"),
        ("ORS Packets", 18, 4, (today + timedelta(days=120)).isoformat(), "packets"),
        ("Amoxicillin 250mg", 0, 6, (today + timedelta(days=90)).isoformat(), "capsules"),
        ("Iron + Folic Acid (IFA)", 90, 10, (today + timedelta(days=20)).isoformat(), "tablets"),
        ("Zinc Sulfate 20mg", 150, 5, (today + timedelta(days=12)).isoformat(), "tablets"),
        ("Metformin 500mg", 300, 10, (today + timedelta(days=240)).isoformat(), "tablets"),
    ]
    conn.executemany(
        """
        INSERT INTO medicines (name, stock, daily_use, expiry_date, unit, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [(n, s, d, e, u, now_iso) for (n, s, d, e, u) in samples],
    )
    conn.commit()


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create and configure the MediStock Flask application."""
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=DEFAULT_DB_PATH,
        SEED_DEFAULT_DATA=True,
    )
    if test_config:
        app.config.update(test_config)

    def get_db() -> sqlite3.Connection:
        if "db" not in g:
            db_path = app.config["DATABASE"]
            db_dir = os.path.dirname(os.path.abspath(db_path))
            if db_dir:
                os.makedirs(db_dir, exist_ok=True)
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            g.db = conn
        return g.db

    @app.teardown_appcontext
    def close_db(_exc: BaseException | None = None) -> None:
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    def init_db() -> None:
        conn = get_db()
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS medicines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                stock REAL NOT NULL CHECK(stock >= 0),
                daily_use REAL NOT NULL CHECK(daily_use >= 0),
                expiry_date TEXT NOT NULL,
                unit TEXT NOT NULL DEFAULT 'units',
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
        if app.config.get("SEED_DEFAULT_DATA", True):
            count = conn.execute("SELECT COUNT(*) FROM medicines").fetchone()[0]
            if count == 0:
                _seed_sample_medicines(conn)

    with app.app_context():
        init_db()

    def fetch_dashboard(query: str = "", status_filter: str = "all") -> dict[str, Any]:
        conn = get_db()
        rows = conn.execute("SELECT * FROM medicines").fetchall()
        return build_dashboard_payload(rows, query=query, status_filter=status_filter)

    def validate_medicine_payload(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        name = str(payload.get("name", "")).strip()
        if not name:
            return None, "Medicine name is required."

        try:
            stock = float(payload.get("stock", ""))
        except (TypeError, ValueError):
            return None, "Stock must be a valid non-negative number."
        if stock < 0:
            return None, "Stock cannot be negative."

        try:
            daily_use = float(payload.get("daily_use", ""))
        except (TypeError, ValueError):
            return None, "Daily use must be a valid non-negative number."
        if daily_use < 0:
            return None, "Daily use cannot be negative."

        expiry_date = str(payload.get("expiry_date", "")).strip()
        if not expiry_date:
            return None, "Expiry date is required."
        try:
            date.fromisoformat(expiry_date)
        except ValueError:
            return None, "Expiry date must use YYYY-MM-DD format."

        unit = str(payload.get("unit", "units")).strip() or "units"
        return {
            "name": name,
            "stock": stock,
            "daily_use": daily_use,
            "expiry_date": expiry_date,
            "unit": unit,
        }, None

    @app.route("/", methods=["GET"])
    def index():
        q = request.args.get("q", "")
        status_filter = request.args.get("status", "all")
        dashboard = fetch_dashboard(query=q, status_filter=status_filter)
        return render_template(
            "index.html",
            dashboard=dashboard,
            query=q,
            status_filter=status_filter,
            today_iso=date.today().isoformat(),
        )

    @app.route("/add", methods=["POST"])
    def add_medicine_form():
        cleaned, error = validate_medicine_payload(request.form)
        if error or cleaned is None:
            return redirect(url_for("index"))
        conn = get_db()
        conn.execute(
            """
            INSERT INTO medicines (name, stock, daily_use, expiry_date, unit, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                cleaned["name"],
                cleaned["stock"],
                cleaned["daily_use"],
                cleaned["expiry_date"],
                cleaned["unit"],
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
        return redirect(url_for("index"))

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"}), 200

    @app.route("/api/medicines", methods=["GET"])
    def list_medicines():
        q = request.args.get("q", "")
        status_filter = request.args.get("status", "all")
        return jsonify(fetch_dashboard(query=q, status_filter=status_filter)), 200

    @app.route("/api/medicines", methods=["POST"])
    def create_medicine():
        payload = request.get_json(silent=True)
        if payload is None:
            payload = request.form.to_dict()
        cleaned, error = validate_medicine_payload(payload)
        if error or cleaned is None:
            return jsonify({"error": error}), 400

        conn = get_db()
        now_iso = datetime.now().isoformat(timespec="seconds")
        cursor = conn.execute(
            """
            INSERT INTO medicines (name, stock, daily_use, expiry_date, unit, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                cleaned["name"],
                cleaned["stock"],
                cleaned["daily_use"],
                cleaned["expiry_date"],
                cleaned["unit"],
                now_iso,
            ),
        )
        conn.commit()
        new_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM medicines WHERE id = ?", (new_id,)).fetchone()
        return jsonify(
            {
                "medicine": enrich_medicine(row),
                "dashboard": fetch_dashboard(),
            }
        ), 201

    @app.route("/api/medicines/<int:med_id>/use", methods=["POST"])
    def record_daily_use(med_id: int):
        conn = get_db()
        row = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
        if row is None:
            return jsonify({"error": "Medicine not found."}), 404

        new_stock = max(0.0, float(row["stock"]) - float(row["daily_use"]))
        conn.execute(
            "UPDATE medicines SET stock = ?, updated_at = ? WHERE id = ?",
            (new_stock, datetime.now().isoformat(timespec="seconds"), med_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
        return jsonify({"medicine": enrich_medicine(updated), "dashboard": fetch_dashboard()}), 200

    @app.route("/api/medicines/<int:med_id>/restock", methods=["POST"])
    def restock_medicine(med_id: int):
        payload = request.get_json(silent=True) or {}
        try:
            amount = float(payload.get("amount", 0))
        except (TypeError, ValueError):
            return jsonify({"error": "Restock amount must be a positive number."}), 400
        if amount <= 0:
            return jsonify({"error": "Restock amount must be greater than zero."}), 400

        conn = get_db()
        row = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
        if row is None:
            return jsonify({"error": "Medicine not found."}), 404

        new_stock = float(row["stock"]) + amount
        conn.execute(
            "UPDATE medicines SET stock = ?, updated_at = ? WHERE id = ?",
            (new_stock, datetime.now().isoformat(timespec="seconds"), med_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
        return jsonify({"medicine": enrich_medicine(updated), "dashboard": fetch_dashboard()}), 200

    @app.route("/api/medicines/<int:med_id>", methods=["DELETE"])
    def delete_medicine(med_id: int):
        conn = get_db()
        row = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
        if row is None:
            return jsonify({"error": "Medicine not found."}), 404
        conn.execute("DELETE FROM medicines WHERE id = ?", (med_id,))
        conn.commit()
        return jsonify({"deleted_id": med_id, "dashboard": fetch_dashboard()}), 200

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
