import sqlite3

import app as app_module
import pytest
from app.routes import home as home_routes
from app.services.market_intelligence.data_sources import transaction_data


def _sample_market_analysis():
    return {
        "summary": {"active_crops": 2},
        "price_monitoring": [],
        "recommendations": [{"crop": "Rice", "score": 0.8}],
        "risk_alerts": [
            {
                "crop": "Tomato",
                "severity": "high",
                "message": "Tomato supply is above the usual range.",
            }
        ],
    }


def _inventory_connection():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        CREATE TABLE users (username TEXT PRIMARY KEY, role TEXT, is_active INTEGER);
        INSERT INTO users VALUES
            ('farmer', 'user', 1), ('admin', 'admin', 1);
        CREATE TABLE commodities (id INTEGER PRIMARY KEY, commodity_name TEXT);
        CREATE TABLE commodity_pricing (
            commodity_id INTEGER PRIMARY KEY, pricing_mode TEXT, reference_price REAL,
            price_range REAL, minimum_price REAL, maximum_price REAL,
            price_unit TEXT
        );
        CREATE TABLE inventory (
            commodity_id INTEGER,
            quantity INTEGER,
            farmer TEXT,
            date_received TEXT,
            location TEXT,
            source TEXT
        );
        INSERT INTO commodities VALUES (1, 'Rice');
        INSERT INTO inventory VALUES
            (1, 25, 'farmer-one', '2026-10-01', 'North', 'harvest'),
            (1, 40, 'farmer-two', '2026-10-02', 'South', 'harvest'),
            (1, 100, 'buyer-one', '2026-10-03', 'South', 'purchase'),
            (1, 80, 'farmer-three', '2026-10-04', 'West', 'trade'),
            (1, 10, 'legacy-farmer', '2026-09-30', 'East', NULL);
    """)
    connection.execute(
        "INSERT INTO commodity_pricing VALUES (1, 'range', 32.5, 4.5, NULL, NULL, 'kg')"
    )
    return connection


def test_market_brief_inventory_query_aggregates_harvests_across_farmers(monkeypatch):
    monkeypatch.setattr(home_routes, "get_db", _inventory_connection)

    records = home_routes._market_records_from_db()

    assert {record["quantity"] for record in records} == {25, 40, 10}
    assert {record["location"] for record in records} == {"North", "South", "East"}
    assert sum(record["quantity"] for record in records) == 75
    assert {record["reference_price"] for record in records} == {32.5}


def test_market_intelligence_loader_aggregates_harvests_across_farmers(monkeypatch):
    monkeypatch.setattr(transaction_data, "get_db", _inventory_connection)

    records = transaction_data.load_transaction_records()

    assert {record["quantity"] for record in records} == {25.0, 40.0, 10.0}
    assert {record["location"] for record in records} == {"North", "South", "East"}
    assert sum(record["quantity"] for record in records) == 75
    assert {record["reference_price"] for record in records} == {32.5}


@pytest.mark.parametrize(
    ("endpoint", "expected_response_key"),
    [("/api/market-insights", "summary"), ("/api/forecast", "forecast")],
)
def test_market_intelligence_apis_use_the_shared_harvest_dataset(
    monkeypatch, endpoint, expected_response_key
):
    analyzed_records = []

    def analyze(records):
        analyzed_records.extend(records)
        return {"summary": {"total_quantity": 75}, "forecast": []}

    monkeypatch.setattr(home_routes, "get_db", _inventory_connection)
    monkeypatch.setattr(home_routes, "analyze_market_intelligence", analyze)
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "user")

    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "farmer"
            user_session["role"] = "user"

        response = client.get(endpoint)

    assert response.status_code == 200
    assert expected_response_key in response.get_json()
    assert sum(record["quantity"] for record in analyzed_records) == 75
    assert {record["location"] for record in analyzed_records} == {
        "North",
        "South",
        "East",
    }


def test_dashboard_shows_purchase_inventory_instead_of_zero(monkeypatch):
    monkeypatch.setattr(home_routes, "get_db", _inventory_connection)
    monkeypatch.setattr(home_routes, "update_analytics", lambda: None)
    monkeypatch.setattr(
        home_routes, "_market_analysis_context", _sample_market_analysis
    )
    monkeypatch.setattr(home_routes, "get_active_user_role", lambda *_args: "user")
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "user")

    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "buyer-one"
            user_session["role"] = "user"

        response = client.get("/dashboard")

    assert response.status_code == 200
    assert b"Total Inventory" in response.data
    assert b'<h3 id="total-quantity">100</h3>' in response.data
    assert b"buyer-one" in response.data
    assert b"Update inventory" in response.data
    assert b'href="/inventory"' in response.data
    assert b'id="inventory-page-next"' in response.data


def test_dashboard_stats_include_purchase_inventory(monkeypatch):
    monkeypatch.setattr(home_routes, "get_db", _inventory_connection)
    monkeypatch.setattr(home_routes, "get_active_user_role", lambda *_args: "user")
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "user")

    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "buyer-one"
            user_session["role"] = "user"

        response = client.get("/api/stats")

    assert response.status_code == 200
    stats = response.get_json()
    assert stats["total_quantity"] == 100
    assert stats["top_commodity"] == "Rice"
    assert stats["commodities_count"] == 1
    assert stats["location_count"] == 1


def test_commodity_types_page_includes_the_users_purchase_inventory(monkeypatch):
    monkeypatch.setattr(home_routes, "get_db", _inventory_connection)
    monkeypatch.setattr(home_routes, "get_active_user_role", lambda *_args: "user")
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "user")

    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "buyer-one"
            user_session["role"] = "user"

        response = client.get("/crop-types")

    assert response.status_code == 200
    assert b"Rice" in response.data
    assert b"100 kg" in response.data


class _DashboardCursor:
    def execute(self, query, params=()):
        self.rows = []
        self.row = (
            {"active_listings": 0, "crop_count": 0}
            if "COUNT(*) AS active_listings" in query
            else {"total": 0}
            if "COALESCE(SUM(quantity), 0) AS total" in query
            else None
        )
        return self

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.row


class _DashboardConnection:
    def __init__(self):
        self._cursor = _DashboardCursor()

    def cursor(self):
        return self._cursor

    def close(self):
        pass


def test_market_intelligence_page_is_admin_only(monkeypatch):
    monkeypatch.setattr(
        home_routes, "_market_analysis_context", _sample_market_analysis
    )
    monkeypatch.setattr(
        home_routes, "get_active_user_role", lambda *_args: "user"
    )
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "user")
    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "farmer"
            user_session["role"] = "user"

        response = client.get("/market-intelligence")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/home")


def test_market_brief_remains_visible_on_dashboard_for_regular_users(monkeypatch):
    monkeypatch.setattr(home_routes, "get_db", _DashboardConnection)
    monkeypatch.setattr(home_routes, "update_analytics", lambda: None)
    monkeypatch.setattr(
        home_routes, "get_active_user_role", lambda *_args: "user"
    )
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "user")
    monkeypatch.setattr(
        home_routes, "_market_analysis_context", _sample_market_analysis
    )
    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "farmer"
            user_session["role"] = "user"

        response = client.get("/dashboard")

    assert response.status_code == 200
    assert b"Your Market Brief" in response.data
    assert b"Tomato supply is above the usual range" in response.data
    assert b"View market insights" not in response.data


def test_dashboard_displays_the_market_brief(monkeypatch):
    monkeypatch.setattr(home_routes, "get_db", _DashboardConnection)
    monkeypatch.setattr(home_routes, "update_analytics", lambda: None)
    monkeypatch.setattr(
        home_routes, "get_active_user_role", lambda *_args: "user"
    )
    monkeypatch.setattr(
        home_routes, "_market_analysis_context", _sample_market_analysis
    )
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "user")
    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "farmer"
            user_session["role"] = "user"

        response = client.get("/dashboard")

    assert response.status_code == 200
    assert b"Your Market Brief" in response.data
    assert b"Rice currently ranks as a promising option" in response.data


def test_signed_in_home_displays_the_market_brief(monkeypatch):
    monkeypatch.setattr(home_routes, "get_db", _DashboardConnection)
    monkeypatch.setattr(home_routes, "_latest_updates", lambda limit=3: [])
    monkeypatch.setattr(
        home_routes, "_market_analysis_context", _sample_market_analysis
    )
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "user")
    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "farmer"
            user_session["role"] = "user"

        response = client.get("/home")

    assert response.status_code == 200
    assert b"Market Brief" in response.data
    assert b"Rice currently ranks as a promising option" in response.data
    assert b"Tomato supply is above the usual range" in response.data


def test_signed_in_home_displays_verified_marketplace_listing_photo(monkeypatch):
    listing = {
        "id": 17,
        "commodity_name": "Tomatoes",
        "amount": 25,
        "price": 58.5,
        "unit": "kg",
        "location": "Sariaya, Quezon",
        "main_image": "tomatoes.jpg",
        "thumbnail_verified": 1,
        "seller_name": "farmer",
    }

    class FeaturedCursor:
        def execute(self, query, params=()):
            if "SELECT m.id" in query:
                self.rows = [listing]
                self.row = None
            elif "COUNT(DISTINCT m.commodity_name)" in query:
                self.rows = None
                self.row = {"active_listings": 1, "crop_count": 1}
            else:
                self.rows = None
                self.row = {"active_listings": 1}
            return self

        def fetchall(self):
            return self.rows

        def fetchone(self):
            return self.row

    class FeaturedConnection:
        def __init__(self):
            self._cursor = FeaturedCursor()

        def cursor(self):
            return self._cursor

        def close(self):
            pass

    monkeypatch.setattr(home_routes, "get_db", FeaturedConnection)
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "user")
    monkeypatch.setattr(home_routes, "_latest_updates", lambda limit=3: [])
    monkeypatch.setattr(home_routes, "_market_analysis_context", _sample_market_analysis)

    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "farmer"
            user_session["role"] = "user"

        response = client.get("/home")

    assert response.status_code == 200
    assert b"uploads/marketplace/tomatoes.jpg" in response.data
    assert b"alt=\"Tomatoes listed by farmer\"" in response.data


def test_market_charts_remain_admin_only(monkeypatch):
    monkeypatch.setattr(
        home_routes, "_market_analysis_context", _sample_market_analysis
    )
    monkeypatch.setattr(
        home_routes, "get_active_user_role", lambda *_args: "user"
    )
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "user")
    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "farmer"
            user_session["role"] = "user"

        response = client.get("/market-intelligence/price-monitoring")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/home")


def test_admin_market_summary_keeps_the_detailed_chart(monkeypatch):
    monkeypatch.setattr(
        home_routes, "_market_analysis_context", _sample_market_analysis
    )
    monkeypatch.setattr(app_module, "get_active_user_role", lambda *_args: "admin")
    with app_module.app.test_client() as client:
        with client.session_transaction() as user_session:
            user_session["user"] = "admin"
            user_session["role"] = "admin"

        response = client.get("/market-intelligence")

    assert response.status_code == 200
    assert b"summaryPriceChart" in response.data
