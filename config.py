"""Central configuration and domain constants for MediStock."""

from __future__ import annotations

import os
import secrets

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.environ.get("MEDISTOCK_DB", os.path.join(BASE_DIR, "medistock.db"))

# Challenge & prediction constants (no magic numbers in application logic)
DEFAULT_LEAD_TIME = 3
SAFETY_DAYS = 7
EXPIRY_ALERT_DAYS = 30
RISK_RED_DAYS = 7
RISK_YELLOW_DAYS = 14
PACK_SIZE = 50
SURPLUS_DAYS = 30
SURPLUS_MIN_STOCK = 50
DAYS_LEFT_NO_USE = 999.0

# Input validation bounds
MIN_NAME_LENGTH = 1
MAX_NAME_LENGTH = 100
MIN_QUANTITY = 0.0
MAX_QUANTITY = 100000.0
MIN_LEAD_TIME = 0
MAX_LEAD_TIME = 365
MIN_SAFETY_DAYS = 1
MAX_SAFETY_DAYS = 90
MIN_EXPIRY_ALERT_DAYS = 1
MAX_EXPIRY_ALERT_DAYS = 365
MAX_PRICE = 100000.0

# Security & HTTP limits
MAX_CONTENT_LENGTH = 1 * 1024 * 1024  # 1 MB request body cap
RATE_LIMIT_MAX_POSTS = 60
RATE_LIMIT_WINDOW_SECONDS = 60

# Pairwise clinic road distances (km) between default facilities (by facility ID)
DEFAULT_DISTANCE_MATRIX: dict[tuple[int, int], float] = {
    (1, 2): 18.0,
    (2, 1): 18.0,
    (1, 3): 32.0,
    (3, 1): 32.0,
    (2, 3): 25.0,
    (3, 2): 25.0,
}

# Allowed sort columns (whitelisted for safe ordering)
ALLOWED_SORT_COLUMNS = {
    "name": "name",
    "stock": "stock",
    "daily_use": "daily_use",
    "days_left": "days_left",
    "expiry_date": "expiry_date",
    "facility": "facility_name",
}


def get_secret_key() -> str:
    """Return SECRET_KEY from environment or generate an ephemeral random key."""
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        return env_key
    return secrets.token_hex(32)
