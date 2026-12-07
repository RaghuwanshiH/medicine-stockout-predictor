from datetime import date, timedelta

import pytest

from app import create_app


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test_medistock.db"
    app = create_app(
        {
            "TESTING": True,
            "DATABASE": str(db_file),
            "SEED_DEFAULT_DATA": False,
        }
    )
    with app.test_client() as test_client:
        yield test_client


def test_dashboard_loads_and_calculates_days_left(client):
    """Test 1: Dashboard renders and Days Left = Stock / Daily Use is computed accurately."""
    future_expiry = (date.today() + timedelta(days=90)).isoformat()
    create_resp = client.post(
        "/api/medicines",
        json={
            "name": "Paracetamol 500mg",
            "stock": 100,
            "daily_use": 10,
            "expiry_date": future_expiry,
            "unit": "tablets",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.get_json()["medicine"]
    assert created["days_left"] == 10.0
    assert created["status"] == "yellow"  # < 14 days warning

    page_resp = client.get("/")
    assert page_resp.status_code == 200
    html = page_resp.get_data(as_text=True)
    assert "MediStock" in html
    assert "Paracetamol 500mg" in html


def test_auto_alert_triggered_when_days_left_under_seven(client):
    """Test 2: Medicines with Days Left < 7 trigger the Red stockout alert and Low Stock count."""
    future_expiry = (date.today() + timedelta(days=120)).isoformat()
    resp = client.post(
        "/api/medicines",
        json={
            "name": "ORS Packets",
            "stock": 12,
            "daily_use": 3,
            "expiry_date": future_expiry,
            "unit": "packets",
        },
    )
    assert resp.status_code == 201
    data = resp.get_json()
    med = data["medicine"]
    dashboard = data["dashboard"]

    assert med["days_left"] == 4.0
    assert med["is_stockout_alert"] is True
    assert med["status"] == "red"
    assert dashboard["summary"]["low_stock"] == 1
    assert len(dashboard["stockout_alerts"]) == 1
    assert dashboard["stockout_alerts"][0]["name"] == "ORS Packets"


def test_expiry_alert_within_30_days_and_search_bar(client):
    """Test 3: Expiry alert catches <= 30 days and search filters medicines by name."""
    soon_expiry = (date.today() + timedelta(days=15)).isoformat()
    safe_expiry = (date.today() + timedelta(days=180)).isoformat()

    client.post(
        "/api/medicines",
        json={
            "name": "Zinc Sulfate",
            "stock": 200,
            "daily_use": 5,
            "expiry_date": soon_expiry,
            "unit": "tablets",
        },
    )
    client.post(
        "/api/medicines",
        json={
            "name": "Metformin 500mg",
            "stock": 300,
            "daily_use": 10,
            "expiry_date": safe_expiry,
            "unit": "tablets",
        },
    )

    search_resp = client.get("/api/medicines?q=Zinc")
    assert search_resp.status_code == 200
    payload = search_resp.get_json()

    assert payload["summary"]["total_medicines"] == 2
    assert payload["summary"]["expiring_soon"] == 1
    assert len(payload["expiry_alerts"]) == 1
    assert payload["expiry_alerts"][0]["name"] == "Zinc Sulfate"
    assert len(payload["medicines"]) == 1
    assert payload["medicines"][0]["name"] == "Zinc Sulfate"
    assert payload["medicines"][0]["status"] == "yellow"
