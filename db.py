"""SQLite database connection, schema management, indexes, and idempotent seeding."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from typing import Any

from flask import Flask, current_app, g

import config


def get_db() -> sqlite3.Connection:
    """Return a per-request SQLite connection with Row factory and WAL mode."""
    if "db" not in g:
        db_path = str(current_app.config["DATABASE"])
        conn = sqlite3.connect(db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        g.db = conn
    return g.db


def close_db(_exc: BaseException | None = None) -> None:
    """Close the per-request SQLite connection during application teardown."""
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def _create_schema(conn: sqlite3.Connection) -> None:
    """Create all MediStock tables and performance indexes if absent."""
    # Upgrade safely if an older single-table v1 medicines table exists without facility_id
    existing_cols = [
        row["name"] for row in conn.execute("PRAGMA table_info(medicines)").fetchall()
    ]
    if existing_cols and "facility_id" not in existing_cols:
        conn.execute("DROP TABLE medicines")

    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS facilities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            district TEXT NOT NULL,
            distance_km REAL NOT NULL DEFAULT 0 CHECK(distance_km >= 0)
        );

        CREATE TABLE IF NOT EXISTS medicines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            facility_id INTEGER NOT NULL,
            stock REAL NOT NULL CHECK(stock >= 0),
            daily_use REAL NOT NULL CHECK(daily_use >= 0),
            expiry_date TEXT NOT NULL,
            unit_price REAL NOT NULL DEFAULT 10.0 CHECK(unit_price >= 0),
            lead_time INTEGER NOT NULL DEFAULT 3 CHECK(lead_time >= 0),
            FOREIGN KEY (facility_id) REFERENCES facilities(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_name TEXT NOT NULL,
            from_facility_id INTEGER NOT NULL,
            to_facility_id INTEGER NOT NULL,
            quantity REAL NOT NULL CHECK(quantity > 0),
            reason TEXT NOT NULL,
            distance_km REAL NOT NULL CHECK(distance_km >= 0),
            expiry_priority TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            created_at TEXT NOT NULL,
            FOREIGN KEY (from_facility_id) REFERENCES facilities(id) ON DELETE CASCADE,
            FOREIGN KEY (to_facility_id) REFERENCES facilities(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_name TEXT NOT NULL,
            facility_id INTEGER NOT NULL,
            quantity REAL NOT NULL CHECK(quantity > 0),
            lead_time INTEGER NOT NULL CHECK(lead_time >= 0),
            status TEXT NOT NULL DEFAULT 'Ordered',
            created_at TEXT NOT NULL,
            FOREIGN KEY (facility_id) REFERENCES facilities(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_medicines_facility ON medicines(facility_id);
        CREATE INDEX IF NOT EXISTS idx_medicines_expiry ON medicines(expiry_date);
        CREATE INDEX IF NOT EXISTS idx_medicines_name ON medicines(name);
        CREATE INDEX IF NOT EXISTS idx_transfers_status ON transfers(status);
        CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
        """
    )
    conn.commit()


def seed_db(conn: sqlite3.Connection, today: date | None = None) -> None:
    """Seed facilities, settings, and demo clinic inventory only when database is empty."""
    today = today or date.today()
    now_iso = datetime.now().isoformat(timespec="seconds")

    # Seed settings idempotently
    default_settings = [
        ("lead_time", str(config.DEFAULT_LEAD_TIME)),
        ("safety_days", str(config.SAFETY_DAYS)),
        ("expiry_alert_days", str(config.EXPIRY_ALERT_DAYS)),
    ]
    conn.executemany(
        "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
        default_settings,
    )

    facility_count = conn.execute("SELECT COUNT(*) FROM facilities").fetchone()[0]
    medicine_count = conn.execute("SELECT COUNT(*) FROM medicines").fetchone()[0]

    if facility_count > 0 or medicine_count > 0:
        conn.commit()
        return

    facilities = [
        (1, "Facility A", "North Block PHC", 0.0),
        (2, "Facility B", "Central Sub-Centre", 18.0),
        (3, "Facility C", "East Rural Clinic", 32.0),
    ]
    conn.executemany(
        "INSERT INTO facilities (id, name, district, distance_km) VALUES (?, ?, ?, ?)",
        facilities,
    )

    def exp(days_offset: int) -> str:
        return (today + timedelta(days=days_offset)).isoformat()

    # Demo medicines tuned so formulas naturally produce headline outputs:
    # - Facility A runs out of Medicine X in 4 days (5 / 1.25 = 4)
    # - Facility B has 40 days of Medicine X (100 / 2.5 = 40), expires in 25 days (wastage risk)
    # - Proposal: Transfer 50 units of Medicine X from Facility B to Facility A
    # - Facility B Medicine Y: 20*3 + 20*7 - 10 = 190 -> rounded to PACK_SIZE 50 = 200 units
    demo_medicines: list[tuple[str, int, float, float, str, float, int]] = [
        # Medicine X
        ("Medicine X", 1, 5.0, 1.25, exp(120), 12.0, config.DEFAULT_LEAD_TIME),
        ("Medicine X", 2, 100.0, 2.5, exp(25), 12.0, config.DEFAULT_LEAD_TIME),
        ("Medicine X", 3, 20.0, 2.0, exp(120), 12.0, config.DEFAULT_LEAD_TIME),
        # Medicine Y
        ("Medicine Y", 1, 80.0, 10.0, exp(100), 8.0, config.DEFAULT_LEAD_TIME),
        ("Medicine Y", 2, 10.0, 20.0, exp(110), 8.0, config.DEFAULT_LEAD_TIME),
        ("Medicine Y", 3, 15.0, 10.0, exp(95), 8.0, config.DEFAULT_LEAD_TIME),
        # Medicine Z
        ("Medicine Z", 1, 20.0, 8.0, exp(105), 15.0, config.DEFAULT_LEAD_TIME),
        ("Medicine Z", 2, 15.0, 8.0, exp(115), 15.0, config.DEFAULT_LEAD_TIME),
        ("Medicine Z", 3, 120.0, 3.0, exp(130), 15.0, config.DEFAULT_LEAD_TIME),
        # Essential rural clinic medicines (ORS, Paracetamol, IFA, Amoxicillin, Vitamin A)
        ("ORS", 1, 0.0, 12.0, exp(150), 5.0, config.DEFAULT_LEAD_TIME),
        ("Paracetamol", 2, 180.0, 10.0, exp(180), 2.0, config.DEFAULT_LEAD_TIME),
        ("Iron-Folic Acid (IFA)", 3, 90.0, 4.0, exp(18), 3.0, config.DEFAULT_LEAD_TIME),
        ("Amoxicillin", 1, 40.0, 5.0, exp(-5), 10.0, config.DEFAULT_LEAD_TIME),
        ("Vitamin A", 3, 60.0, 0.0, exp(200), 25.0, config.DEFAULT_LEAD_TIME),
    ]

    conn.executemany(
        """
        INSERT INTO medicines (
            name, facility_id, stock, daily_use, expiry_date, unit_price, lead_time
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        demo_medicines,
    )

    # Seed initial pending transfer proposals using the pure redistribution engine
    from services.predictions import enrich_inventory
    from services.redistribution import generate_redistribution_proposals

    rows = conn.execute(
        """
        SELECT m.*, f.name AS facility_name, f.district, f.distance_km
        FROM medicines m
        JOIN facilities f ON m.facility_id = f.id
        """
    ).fetchall()
    enriched = enrich_inventory(rows, today=today)
    proposals = generate_redistribution_proposals(enriched, safety_days=config.SAFETY_DAYS)
    for prop in proposals:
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

    conn.commit()


def init_db(app: Flask, seed: bool = True) -> None:
    """Initialize database schema and optionally seed demo data."""
    with app.app_context():
        conn = get_db()
        _create_schema(conn)
        if seed:
            seed_db(conn)


def load_settings(conn: sqlite3.Connection) -> dict[str, int]:
    """Read persisted numeric configuration settings with safe defaults."""
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    raw = {str(r["key"]): str(r["value"]) for r in rows}

    def _int(key: str, default: int) -> int:
        try:
            return int(raw.get(key, default))
        except (TypeError, ValueError):
            return default

    return {
        "lead_time": _int("lead_time", config.DEFAULT_LEAD_TIME),
        "safety_days": _int("safety_days", config.SAFETY_DAYS),
        "expiry_alert_days": _int("expiry_alert_days", config.EXPIRY_ALERT_DAYS),
    }


def fetch_inventory_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Fetch all medicines joined with facilities in a single query."""
    return conn.execute(
        """
        SELECT m.id, m.name, m.facility_id, m.stock, m.daily_use, m.expiry_date,
               m.unit_price, m.lead_time,
               f.name AS facility_name, f.district AS facility_district,
               f.distance_km AS facility_distance_km
        FROM medicines m
        JOIN facilities f ON m.facility_id = f.id
        ORDER BY m.name ASC, f.id ASC
        """
    ).fetchall()


def fetch_facilities(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return all healthcare facilities ordered by ID."""
    rows = conn.execute(
        "SELECT id, name, district, distance_km FROM facilities ORDER BY id ASC"
    ).fetchall()
    return [dict(r) for r in rows]
