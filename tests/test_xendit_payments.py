import sqlite3
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as app_module
from app.routes import marketplace as marketplace_routes
from app.services import xendit_service


class SharedSQLiteConnection:
    def __init__(self, connection):
        self.connection = connection

    def cursor(self):
        return self.connection.cursor()

    def commit(self):
        self.connection.commit()

    def close(self):
        return None


def payment_database():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE marketplace (
            id INTEGER PRIMARY KEY,
            user_id INTEGER,
            username TEXT,
            commodity_id INTEGER,
            commodity_name TEXT,
            amount INTEGER,
            price REAL,
            unit TEXT,
            listing_date TEXT,
            expiry_date TEXT,
            description TEXT,
            location TEXT,
            main_image TEXT,
            listing_type TEXT,
            available_date TEXT,
            order_status TEXT,
            xendit_reference_id TEXT,
            xendit_session_id TEXT,
            xendit_checkout_url TEXT,
            payment_method TEXT,
            reserved_from_listing_id INTEGER,
            buyer_username TEXT,
            status TEXT,
            order_date TEXT,
            delivery_date TEXT,
            delivery_confirmed INTEGER,
            buyer_confirmed INTEGER,
            buyer_confirm_date TEXT,
            buyer_rating INTEGER,
            buyer_rating_date TEXT,
            delivery_province TEXT,
            delivery_city TEXT,
            delivery_barangay TEXT,
            delivery_street TEXT,
            delivery_landmark TEXT
        );
        CREATE TABLE xendit_payment_events (
            id INTEGER PRIMARY KEY,
            reference_id TEXT NOT NULL,
            order_ids TEXT NOT NULL DEFAULT '',
            event_name TEXT NOT NULL,
            result TEXT NOT NULL,
            session_id TEXT,
            amount TEXT,
            currency TEXT,
            received_at TEXT NOT NULL
        );
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            username TEXT,
            xendit_seller_account_id TEXT
        );
        CREATE TABLE xendit_seller_finance (
            user_id INTEGER PRIMARY KEY,
            shop_name TEXT NOT NULL,
            account_status TEXT NOT NULL,
            kyc_status TEXT NOT NULL,
            account_mode TEXT NOT NULL,
            payout_details_ciphertext TEXT NOT NULL,
            payout_last4 TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE xendit_marketplace_payment_groups (
            id INTEGER PRIMARY KEY,
            reference_id TEXT UNIQUE NOT NULL,
            batch_reference_id TEXT NOT NULL,
            seller_user_id INTEGER NOT NULL,
            seller_account_id TEXT NOT NULL,
            order_ids TEXT NOT NULL,
            amount_minor INTEGER NOT NULL,
            commission_rate TEXT NOT NULL,
            commission_amount_minor INTEGER NOT NULL,
            split_rule_id TEXT,
            payment_request_id TEXT UNIQUE,
            payment_id TEXT,
            checkout_url TEXT,
            payment_status TEXT NOT NULL,
            split_status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE xendit_marketplace_payouts (
            id INTEGER PRIMARY KEY,
            seller_user_id INTEGER NOT NULL,
            reference_id TEXT UNIQUE NOT NULL,
            payout_id TEXT UNIQUE,
            idempotency_key TEXT NOT NULL UNIQUE,
            amount_minor INTEGER NOT NULL,
            status TEXT NOT NULL,
            failure_code TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE app_settings (
            setting_key TEXT PRIMARY KEY,
            setting_value TEXT NOT NULL
        );
        CREATE TABLE cart (
            id INTEGER PRIMARY KEY,
            user_id INTEGER,
            listing_id INTEGER,
            quantity INTEGER,
            added_date TEXT
        );
        CREATE TABLE inventory (
            id INTEGER PRIMARY KEY,
            commodity_id INTEGER,
            quantity INTEGER,
            farmer TEXT,
            date_received TEXT,
            location TEXT,
            source TEXT
        );
        CREATE TABLE notifications (
            id INTEGER PRIMARY KEY,
            username TEXT,
            title TEXT,
            message TEXT,
            type TEXT,
            created_at TEXT,
            is_read INTEGER
        );
        """
    )
    return connection


def insert_pending_order(connection, **overrides):
    values = {
        "id": 10,
        "order_status": "awaiting_payment",
        "xendit_reference_id": "agri-test-reference",
        "xendit_session_id": "ps-test-session",
        "xendit_checkout_url": "https://dev.xen.to/test",
        "payment_method": "xendit",
        "reserved_from_listing_id": None,
        "amount": 2,
        "price": 15.0,
        "commodity_id": 3,
        "commodity_name": "Tomatoes",
        "buyer_username": "buyer",
        "username": "seller",
        "location": "Palo",
        "status": "sold",
        "order_date": "2026-11-20 10:00:00",
        "delivery_confirmed": 0,
        "buyer_confirmed": 0,
    }
    values.update(overrides)
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    connection.execute(
        f"INSERT INTO marketplace ({columns}) VALUES ({placeholders})",
        tuple(values.values()),
    )
    connection.commit()


def test_create_payment_session_uses_server_side_basic_auth(monkeypatch):
    response = Mock(
        status_code=201,
        json=Mock(return_value={
            "payment_session_id": "ps-test",
            "payment_link_url": "https://dev.xen.to/test",
        }),
    )
    post = Mock(return_value=response)
    monkeypatch.setattr(xendit_service.requests, "post", post)

    result = xendit_service.create_payment_session(
        "xnd_development_test-secret",
        {"reference_id": "agri-order"},
    )

    assert result["payment_session_id"] == "ps-test"
    assert post.call_args.kwargs["auth"] == ("xnd_development_test-secret", "")
    assert post.call_args.kwargs["timeout"] == 20
    assert post.call_args.kwargs["json"] == {"reference_id": "agri-order"}


def test_payment_session_errors_include_only_safe_validation_fields(monkeypatch):
    response = Mock(
        status_code=400,
        json=Mock(return_value={
            "error_code": "API_VALIDATION_ERROR",
            "message": "One or more fields are invalid.",
            "errors": [
                {
                    "field": "items[0].currency",
                    "message": "Unsupported currency",
                    "value": "sensitive-value",
                },
            ],
        }),
    )
    monkeypatch.setattr(xendit_service.requests, "post", Mock(return_value=response))

    with pytest.raises(xendit_service.XenditError) as raised:
        xendit_service.create_payment_session(
            "xnd_development_server-secret",
            {"reference_id": "agri-order"},
        )

    message = str(raised.value)
    assert "API_VALIDATION_ERROR" in message
    assert "items[0].currency" in message
    assert "sensitive-value" not in message
    assert "server-secret" not in message


def test_callback_token_verification_is_constant_time_and_rejects_missing_values():
    assert xendit_service.verify_callback_token("callback-token", "callback-token")
    assert not xendit_service.verify_callback_token("wrong-token", "callback-token")
    assert not xendit_service.verify_callback_token(None, "callback-token")


def test_create_payment_session_rejects_malformed_checkout_links(monkeypatch):
    response = Mock(
        status_code=201,
        json=Mock(return_value={
            "payment_session_id": "ps-test",
            "payment_link_url": {"unexpected": "object"},
        }),
    )
    monkeypatch.setattr(xendit_service.requests, "post", Mock(return_value=response))

    with pytest.raises(xendit_service.XenditError, match="valid hosted checkout link"):
        xendit_service.create_payment_session("xnd_development_test-secret", {})


def test_xendit_api_rejects_live_keys_before_network_call(monkeypatch):
    post = Mock()
    monkeypatch.setattr(xendit_service.requests, "post", post)

    with pytest.raises(xendit_service.XenditError, match="Test Mode keys"):
        xendit_service.create_seller_subaccount(
            "xnd_production_never-use",
            "Farm Shop",
            "seller@example.com",
            "PH",
        )

    post.assert_not_called()


def test_create_seller_subaccount_uses_test_mode_v3_payload(monkeypatch):
    post = Mock(return_value=Mock(
        status_code=201,
        json=Mock(return_value={"id": "test-business-id", "status": "LIVE"}),
    ))
    monkeypatch.setattr(xendit_service.requests, "post", post)

    result = xendit_service.create_seller_subaccount(
        "xnd_development_test-secret",
        "Farm Shop",
        "seller@example.com",
        "PH",
    )

    assert result["id"] == "test-business-id"
    assert post.call_args.args[0] == "https://api.xendit.co/v3/accounts"
    assert post.call_args.kwargs["json"] == {
        "name": "Farm Shop",
        "email": "seller@example.com",
        "identity": {
            "country_of_incorporation": "PH",
            "entity_type": "CORPORATION",
        },
    }


def test_payment_request_routes_to_seller_and_applies_split_rule(monkeypatch):
    post = Mock(return_value=Mock(
        status_code=201,
        json=Mock(return_value={
            "payment_request_id": "pr-sandbox",
            "actions": [{
                "type": "REDIRECT_CUSTOMER",
                "value": "https://checkout.xendit.co/sandbox",
            }],
        }),
    ))
    monkeypatch.setattr(xendit_service.requests, "post", post)

    result, checkout_url = xendit_service.create_payment_request(
        "xnd_development_test-secret",
        {"reference_id": "agri-reference", "type": "PAY"},
        "seller-business-id",
        "splitru-test",
    )

    assert result["payment_request_id"] == "pr-sandbox"
    assert checkout_url == "https://checkout.xendit.co/sandbox"
    assert post.call_args.kwargs["headers"] == {
        "api-version": "2024-11-11",
        "for-user-id": "seller-business-id",
        "with-split-rule": "splitru-test",
    }


def test_platform_payment_request_uses_master_account_without_split(monkeypatch):
    post = Mock(return_value=Mock(
        status_code=201,
        json=Mock(return_value={
            "payment_request_id": "pr-platform",
            "actions": [{
                "type": "REDIRECT_CUSTOMER",
                "value": "https://checkout.xendit.co/platform",
            }],
        }),
    ))
    monkeypatch.setattr(xendit_service.requests, "post", post)

    result, checkout_url = xendit_service.create_payment_request(
        "xnd_development_test-secret",
        {"reference_id": "agri-platform-reference", "type": "PAY"},
    )

    assert result["payment_request_id"] == "pr-platform"
    assert checkout_url == "https://checkout.xendit.co/platform"
    assert post.call_args.kwargs["headers"] == {"api-version": "2024-11-11"}


def test_platform_payment_request_status_and_cancel_use_master_account(monkeypatch):
    get = Mock(return_value=Mock(status_code=200, json=Mock(return_value={"status": "FAILED"})))
    post = Mock(return_value=Mock(status_code=200, json=Mock(return_value={"status": "CANCELLED"})))
    monkeypatch.setattr(xendit_service.requests, "get", get)
    monkeypatch.setattr(xendit_service.requests, "post", post)

    xendit_service.get_payment_request(
        "xnd_development_test-secret", "pr-platform", None
    )
    xendit_service.cancel_payment_request(
        "xnd_development_test-secret", "pr-platform", None
    )

    assert get.call_args.kwargs["headers"] == {"api-version": "2024-11-11"}
    assert post.call_args.kwargs["headers"] == {"api-version": "2024-11-11"}


def test_create_subaccount_payout_uses_idempotent_sandbox_headers(monkeypatch):
    post = Mock(return_value=Mock(
        status_code=200,
        json=Mock(return_value={"payout_id": "po-test", "status": "ACCEPTED"}),
    ))
    monkeypatch.setattr(xendit_service.requests, "post", post)

    result = xendit_service.create_subaccount_payout(
        "xnd_development_test-secret",
        "seller-business-id",
        {"reference_id": "payout-reference"},
        "stable-idempotency-key",
    )

    assert result["payout_id"] == "po-test"
    assert post.call_args.kwargs["headers"] == {
        "api-version": "2025-09-01",
        "idempotency-key": "stable-idempotency-key",
        "for-user-id": "seller-business-id",
    }


def test_completed_payment_updates_orders_and_inventory_once(monkeypatch):
    connection = payment_database()
    insert_pending_order(connection)
    connection.execute(
        """INSERT INTO inventory(commodity_id, quantity, farmer, date_received, location)
           VALUES (3, 5, 'seller', '2026-11-20', 'Palo')"""
    )
    connection.commit()
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )

    event_data = {
        "payment_session_id": "ps-test-session",
        "amount": 30,
        "currency": "PHP",
    }
    with app_module.app.app_context():
        assert marketplace_routes._process_xendit_payment_event(
            "payment_session.completed",
            "agri-test-reference",
            event_data,
        ) == "paid"
        assert marketplace_routes._process_xendit_payment_event(
            "payment_session.completed",
            "agri-test-reference",
            event_data,
        ) == "already_processed"

    order = connection.execute(
        "SELECT order_status FROM marketplace WHERE id = 10"
    ).fetchone()
    assert order["order_status"] == "to_pay"
    buyer_inventory = connection.execute(
        "SELECT quantity FROM inventory WHERE farmer = 'buyer'"
    ).fetchall()
    assert [row["quantity"] for row in buyer_inventory] == [2]
    seller_inventory = connection.execute(
        "SELECT quantity FROM inventory WHERE farmer = 'seller'"
    ).fetchone()
    assert seller_inventory["quantity"] == 3
    notification_count = connection.execute(
        "SELECT COUNT(*) FROM notifications"
    ).fetchone()[0]
    assert notification_count == 1


@pytest.mark.parametrize(
    ("event_name", "amount_field"),
    [
        ("payment.capture", "request_amount"),
        ("capture.succeeded", "captured_amount"),
    ],
)
def test_capture_webhook_confirms_order(monkeypatch, event_name, amount_field):
    connection = payment_database()
    insert_pending_order(connection)
    connection.commit()
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setitem(app_module.app.config, "XENDIT_WEBHOOK_TOKEN", "callback-token")
    app_module.app.config.update(TESTING=True)

    with app_module.app.test_client() as client:
        response = client.post(
            "/xendit/webhook",
            json={
                "event": event_name,
                "data": {
                    "status": "SUCCEEDED",
                    "currency": "PHP",
                    "reference_id": "agri-test-reference",
                    amount_field: 30,
                },
            },
            headers={"X-Callback-Token": "callback-token"},
        )

    assert response.status_code == 200
    assert response.get_json()["status"] == "paid"
    order = connection.execute(
        "SELECT order_status FROM marketplace WHERE id = 10"
    ).fetchone()
    assert order["order_status"] == "to_pay"
    event = connection.execute(
        "SELECT event_name, result, order_ids, session_id FROM xendit_payment_events"
    ).fetchone()
    assert tuple(event) == (event_name, "paid", "10", None)


@pytest.mark.parametrize("event_name", ["payment.capture", "capture.succeeded"])
def test_unsuccessful_capture_does_not_confirm_order(monkeypatch, event_name):
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: pytest.fail("unsuccessful capture must not access the database"),
    )

    with app_module.app.app_context():
        result = marketplace_routes._process_xendit_payment_event(
            event_name,
            "agri-test-reference",
            {"status": "FAILED"},
        )

    assert result == "not_succeeded"


def test_expired_payment_restores_listing_without_creating_inventory(monkeypatch):
    connection = payment_database()
    insert_pending_order(connection)
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )

    with app_module.app.app_context():
        result = marketplace_routes._process_xendit_payment_event(
            "payment_session.expired",
            "agri-test-reference",
            {"payment_session_id": "ps-test-session", "amount": 30, "currency": "PHP"},
        )

    assert result == "expired"
    listing = connection.execute(
        "SELECT status, order_status, buyer_username, xendit_checkout_url "
        "FROM marketplace WHERE id = 10"
    ).fetchone()
    assert tuple(listing) == ("available", "available", None, None)
    assert connection.execute("SELECT COUNT(*) FROM inventory").fetchone()[0] == 0


def test_expired_partial_payment_merges_reserved_quantity_into_source_listing(monkeypatch):
    connection = payment_database()
    connection.execute(
        """INSERT INTO marketplace(
               id, user_id, username, commodity_id, commodity_name, amount, price,
               unit, listing_type, status, order_status
           ) VALUES (3, 5, 'seller', 8, 'Ampalaya', 10, 90, 'kg',
                     'standard', 'available', 'available')"""
    )
    insert_pending_order(
        connection,
        id=10,
        amount=40,
        price=90,
        commodity_id=8,
        commodity_name="Ampalaya",
        xendit_reference_id="agri-test-reference",
        reserved_from_listing_id=3,
    )
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )

    with app_module.app.app_context():
        result = marketplace_routes._process_xendit_payment_event(
            "payment_session.expired",
            "agri-test-reference",
            {"payment_session_id": "ps-test-session", "amount": 3600, "currency": "PHP"},
        )

    assert result == "expired"
    listings = connection.execute(
        "SELECT id, amount, status FROM marketplace ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in listings] == [(3, 50, "available")]


def test_cod_checkout_places_order_without_calling_xendit(monkeypatch):
    connection = payment_database()
    connection.execute(
        "INSERT INTO users(id, username) VALUES (2, 'buyer')"
    )
    connection.execute(
        """INSERT INTO marketplace(
               id, user_id, username, commodity_id, commodity_name, amount, price,
               unit, listing_date, expiry_date, description, location, main_image,
               listing_type, available_date, order_status, payment_method, status
           ) VALUES (
               3, 1, 'seller', 8, 'Tomatoes', 5, 12.5, 'kg',
               '2026-11-20', NULL, 'Fresh', 'Palo', NULL,
               'standard', NULL, 'available', NULL, 'available'
           )"""
    )
    connection.execute(
        """INSERT INTO inventory(commodity_id, quantity, farmer, date_received, location)
           VALUES (8, 5, 'seller', '2026-11-20', 'Palo')"""
    )
    connection.execute(
        """INSERT INTO cart(id, user_id, listing_id, quantity, added_date)
           VALUES (16, 2, 3, 2, '2026-11-20')"""
    )
    connection.commit()
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setattr(
        marketplace_routes,
        "create_payment_session",
        lambda *_args, **_kwargs: pytest.fail("COD must not call Xendit"),
    )
    monkeypatch.setattr(
        app_module,
        "get_active_user_role",
        lambda username: "buyer" if username == "buyer" else None,
    )
    monkeypatch.setitem(app_module.app.config, "XENDIT_SECRET_KEY", "")
    app_module.app.config.update(TESTING=True)

    with app_module.app.test_client() as client:
        with client.session_transaction() as browser_session:
            browser_session["user"] = "buyer"
        response = client.post(
            "/marketplace/cart/checkout",
            json={
                "delivery_province": "Leyte",
                "delivery_city": "Palo",
                "delivery_barangay": "Pawing",
                "delivery_street": "12 Farm Road",
                "payment_method": "cod",
            },
        )

    assert response.status_code == 200
    assert response.get_json()["status"] == "success"
    order = connection.execute(
        """SELECT order_status, payment_method, buyer_username
           FROM marketplace WHERE buyer_username = 'buyer'"""
    ).fetchone()
    assert tuple(order) == ("to_pay", "cod", "buyer")
    assert connection.execute(
        "SELECT amount FROM marketplace WHERE id = 3"
    ).fetchone()["amount"] == 3
    assert connection.execute(
        "SELECT quantity FROM inventory WHERE farmer = 'buyer'"
    ).fetchone()["quantity"] == 2
    assert connection.execute(
        "SELECT quantity FROM inventory WHERE farmer = 'seller'"
    ).fetchone()["quantity"] == 3
    assert connection.execute("SELECT COUNT(*) FROM cart").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 1


@pytest.mark.parametrize(
    ("payment_route", "expected_method", "expected_split"),
    [
        ("seller_direct", "demo_seller", "DEMO_SELLER_CREDITED"),
        ("platform_demo", "demo_platform", "PLATFORM_HELD"),
    ],
)
def test_demo_checkout_simulates_selected_flow_without_calling_xendit(
    monkeypatch, payment_route, expected_method, expected_split
):
    connection = payment_database()
    connection.execute(
        "INSERT INTO users(id, username) VALUES (1, 'seller'), (2, 'buyer')"
    )
    connection.execute(
        """INSERT INTO marketplace(
               id, user_id, username, commodity_id, commodity_name, amount, price,
               unit, listing_date, expiry_date, description, location, main_image,
               listing_type, available_date, order_status, payment_method, status
           ) VALUES (
               3, 1, 'seller', 8, 'Tomatoes', 5, 12.5, 'kg',
               '2026-11-20', NULL, 'Fresh', 'Palo', NULL,
               'standard', NULL, 'available', NULL, 'available'
           )"""
    )
    connection.execute(
        """INSERT INTO cart(id, user_id, listing_id, quantity, added_date)
           VALUES (16, 2, 3, 2, '2026-11-20')"""
    )
    connection.executemany(
        "INSERT INTO app_settings(setting_key, setting_value) VALUES (?, ?)",
        [
            ("online_payments_enabled", "1"),
            ("marketplace_payment_route", payment_route),
        ],
    )
    connection.commit()
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setattr(
        app_module,
        "get_active_user_role",
        lambda username: "buyer" if username == "buyer" else None,
    )
    monkeypatch.setattr(
        marketplace_routes,
        "create_payment_request",
        lambda *_args, **_kwargs: pytest.fail("demo checkout must not call Xendit"),
    )
    monkeypatch.setitem(app_module.app.config, "PAYMENT_PROVIDER_MODE", "demo")
    app_module.app.config.update(TESTING=True)

    with app_module.app.test_client() as client:
        with client.session_transaction() as browser_session:
            browser_session["user"] = "buyer"
        response = client.post(
            "/marketplace/cart/checkout",
            json={
                "delivery_province": "Leyte",
                "delivery_city": "Palo",
                "delivery_barangay": "Pawing",
                "delivery_street": "12 Farm Road",
                "payment_method": "xendit",
            },
        )
        assert response.status_code == 200
        checkout_url = response.get_json()["redirect_url"]
        checkout_page = client.get(checkout_url)
        assert checkout_page.status_code == 200
        assert b"DEMO ONLY" in checkout_page.data
        completed = client.post(checkout_url, data={"action": "complete"})
        assert completed.status_code == 302

    order = connection.execute(
        """SELECT payment_method, order_status FROM marketplace
           WHERE buyer_username = 'buyer'"""
    ).fetchone()
    assert tuple(order) == (expected_method, "to_pay")
    buyer_inventory = connection.execute(
        "SELECT quantity FROM inventory WHERE farmer = 'buyer'"
    ).fetchone()
    assert buyer_inventory["quantity"] == 2
    assert connection.execute(
        "SELECT COUNT(*) FROM notifications WHERE username = 'seller'"
    ).fetchone()[0] == 1
    group = connection.execute(
        """SELECT payment_status, split_status, seller_account_id
           FROM xendit_marketplace_payment_groups"""
    ).fetchone()
    assert group["payment_status"] == "DEMO_SUCCEEDED"
    assert group["split_status"] == expected_split
    if expected_method == "demo_platform":
        assert group["seller_account_id"] == "demo-platform"
    else:
        assert group["seller_account_id"] == "demo-seller-1"


def test_checkout_rejects_online_payment_when_admin_has_disabled_it(monkeypatch):
    connection = payment_database()
    connection.execute(
        "INSERT INTO app_settings(setting_key, setting_value) "
        "VALUES ('online_payments_enabled', '0')"
    )
    connection.commit()
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setattr(
        marketplace_routes,
        "create_payment_session",
        lambda *_args, **_kwargs: pytest.fail("disabled online payment must not start Xendit"),
    )
    monkeypatch.setattr(
        app_module,
        "get_active_user_role",
        lambda username: "buyer" if username == "buyer" else None,
    )
    app_module.app.config.update(TESTING=True)

    with app_module.app.test_client() as client:
        with client.session_transaction() as browser_session:
            browser_session["user"] = "buyer"
        response = client.post(
            "/marketplace/cart/checkout",
            json={
                "delivery_province": "Leyte",
                "delivery_city": "Palo",
                "delivery_barangay": "Pawing",
                "delivery_street": "12 Farm Road",
                "payment_method": "xendit",
            },
        )

    assert response.status_code == 503
    assert response.get_json()["error"] == "This feature is currently not available."


@pytest.mark.parametrize(
    ("master_account_id", "stored_account_id"),
    [
        ("master-test-business", "master-test-business"),
        ("", "platform"),
    ],
)
def test_platform_route_works_with_or_without_master_account_id(
    monkeypatch, master_account_id, stored_account_id
):
    connection = payment_database()
    connection.execute(
        "INSERT INTO users(id, username) VALUES (1, 'seller'), (2, 'buyer')"
    )
    connection.execute(
        """INSERT INTO marketplace(
               id, user_id, username, commodity_id, commodity_name, amount, price,
               unit, listing_date, expiry_date, description, location, main_image,
               listing_type, available_date, order_status, payment_method, status
           ) VALUES (
               3, 1, 'seller', 8, 'Tomatoes', 5, 12.5, 'kg',
               '2026-11-20', NULL, 'Fresh', 'Palo', NULL,
               'standard', NULL, 'available', NULL, 'available'
           )"""
    )
    connection.execute(
        """INSERT INTO cart(id, user_id, listing_id, quantity, added_date)
           VALUES (16, 2, 3, 2, '2026-11-20')"""
    )
    connection.execute(
        "INSERT INTO app_settings(setting_key, setting_value) VALUES "
        "('online_payments_enabled', '1'), ('marketplace_payment_route', 'platform')"
    )
    connection.commit()
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setattr(
        app_module,
        "get_active_user_role",
        lambda username: "buyer" if username == "buyer" else None,
    )
    create_request = Mock(return_value=(
        {"payment_request_id": "pr-platform-test"},
        "https://checkout.xendit.co/platform-test",
    ))
    monkeypatch.setattr(marketplace_routes, "create_payment_request", create_request)
    monkeypatch.setitem(app_module.app.config, "PAYMENT_PROVIDER_MODE", "xendit")
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_SECRET_KEY", "xnd_development_test-secret"
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_MASTER_ACCOUNT_ID", master_account_id
    )
    app_module.app.config.update(TESTING=True)

    with app_module.app.test_client() as client:
        with client.session_transaction() as browser_session:
            browser_session["user"] = "buyer"
        response = client.post(
            "/marketplace/cart/checkout",
            json={
                "delivery_province": "Leyte",
                "delivery_city": "Palo",
                "delivery_barangay": "Pawing",
                "delivery_street": "12 Farm Road",
                "payment_method": "xendit",
            },
        )
        assert response.status_code == 200
        checkout_url = response.get_json()["redirect_url"]
        checkout_page = client.get(checkout_url)

    assert checkout_page.status_code == 200
    assert b"Pay Agri-Direct in Test Mode" in checkout_page.data
    create_request.assert_called_once()
    assert create_request.call_args.args[2:] == (None, None)
    group = connection.execute(
        """SELECT seller_account_id, payment_status,
                  split_status, commission_amount_minor, payment_request_id
           FROM xendit_marketplace_payment_groups"""
    ).fetchone()
    assert tuple(group) == (
        stored_account_id,
        "PENDING",
        "PLATFORM_PENDING_SETTLEMENT",
        0,
        "pr-platform-test",
    )
    order = connection.execute(
        """SELECT payment_method, order_status, xendit_checkout_url
           FROM marketplace WHERE buyer_username = 'buyer'"""
    ).fetchone()
    assert tuple(order) == (
        "xendit_platform",
        "awaiting_payment",
        "https://checkout.xendit.co/platform-test",
    )


def test_webhook_rejects_invalid_callback_token_without_database_access(monkeypatch):
    monkeypatch.setitem(app_module.app.config, "XENDIT_WEBHOOK_TOKEN", "expected-token")
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: pytest.fail("invalid webhook must not access the database"),
    )
    app_module.app.config.update(TESTING=True)

    with app_module.app.test_client() as client:
        response = client.post(
            "/xendit/webhook",
            json={"event": "payment_session.completed", "data": {}},
            headers={"X-Callback-Token": "wrong-token"},
        )

    assert response.status_code == 401


def insert_marketplace_payment_group(connection, **overrides):
    values = {
        "reference_id": "agri-test-reference",
        "batch_reference_id": "agri-test-batch",
        "seller_user_id": 4,
        "seller_account_id": "seller-business-id",
        "order_ids": "10",
        "amount_minor": 3000,
        "commission_rate": "10.00",
        "commission_amount_minor": 300,
        "split_rule_id": "splitru-test",
        "payment_request_id": "pr-test-request",
        "payment_id": None,
        "checkout_url": "https://checkout.xendit.co/test",
        "payment_status": "PENDING",
        "split_status": "PENDING",
        "created_at": "2026-11-20T10:00:00+00:00",
        "updated_at": "2026-11-20T10:00:00+00:00",
    }
    values.update(overrides)
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    connection.execute(
        f"INSERT INTO xendit_marketplace_payment_groups ({columns}) "
        f"VALUES ({placeholders})",
        tuple(values.values()),
    )
    connection.commit()


def test_payment_request_webhook_fulfills_once_and_checks_seller_account(monkeypatch):
    connection = payment_database()
    insert_pending_order(connection)
    insert_marketplace_payment_group(connection)
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    payload = {
        "reference_id": "agri-test-reference",
        "payment_request_id": "pr-test-request",
        "payment_id": "py-test",
        "business_id": "seller-business-id",
        "request_amount": 30,
        "currency": "PHP",
        "status": "SUCCEEDED",
    }

    with app_module.app.app_context():
        assert marketplace_routes._process_xendit_payment_request_event(
            "payment.capture", payload
        ) == "paid"
        assert marketplace_routes._process_xendit_payment_request_event(
            "payment.capture", payload
        ) == "already_processed"

    group = connection.execute(
        "SELECT payment_status, payment_id FROM xendit_marketplace_payment_groups"
    ).fetchone()
    assert tuple(group) == ("SUCCEEDED", "py-test")
    assert connection.execute(
        "SELECT order_status FROM marketplace WHERE id = 10"
    ).fetchone()["order_status"] == "to_pay"
    assert connection.execute(
        "SELECT quantity FROM inventory WHERE farmer = 'buyer'"
    ).fetchone()["quantity"] == 2
    assert connection.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 1


@pytest.mark.parametrize(
    ("master_account_id", "stored_account_id", "business_id", "expected_result"),
    [
        (
            "master-test-business",
            "master-test-business",
            "master-test-business",
            "paid",
        ),
        ("", "platform", "platform-business-from-key", "paid"),
        (
            "master-test-business",
            "master-test-business",
            "different-business",
            "request_mismatch",
        ),
    ],
)
def test_platform_payment_webhook_checks_platform_account_without_seller_credit(
    monkeypatch, master_account_id, stored_account_id, business_id, expected_result
):
    connection = payment_database()
    insert_pending_order(
        connection,
        xendit_reference_id="agri-platform-test-reference",
        xendit_session_id="pr-platform",
        payment_method="xendit_platform",
    )
    insert_marketplace_payment_group(
        connection,
        reference_id="agri-platform-test-reference",
        seller_account_id=stored_account_id,
        payment_request_id="pr-platform",
        payment_id=None,
        split_rule_id=None,
        commission_amount_minor=0,
        commission_rate="0.00",
        split_status="PLATFORM_PENDING_SETTLEMENT",
    )
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_MASTER_ACCOUNT_ID", master_account_id
    )
    monkeypatch.setitem(app_module.app.config, "XENDIT_CURRENCY", "PHP")
    payload = {
        "reference_id": "agri-platform-test-reference",
        "payment_request_id": "pr-platform",
        "payment_id": "py-platform",
        "business_id": business_id,
        "request_amount": 30,
        "currency": "PHP",
        "status": "SUCCEEDED",
    }

    with app_module.app.app_context():
        assert marketplace_routes._process_xendit_payment_request_event(
            "payment.capture", payload
        ) == expected_result

    group = connection.execute(
        "SELECT payment_status, split_status FROM xendit_marketplace_payment_groups"
    ).fetchone()
    expected_status = (
        "SUCCEEDED" if expected_result == "paid" else "PENDING"
    )
    assert tuple(group) == (expected_status, "PLATFORM_PENDING_SETTLEMENT")
    order = connection.execute(
        "SELECT order_status, payment_method FROM marketplace WHERE id = 10"
    ).fetchone()
    expected_order_status = "to_pay" if expected_result == "paid" else "awaiting_payment"
    assert tuple(order) == (expected_order_status, "xendit_platform")


def test_payment_request_webhook_rejects_seller_or_amount_mismatch(monkeypatch):
    connection = payment_database()
    insert_pending_order(connection)
    insert_marketplace_payment_group(connection)
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )

    with app_module.app.app_context():
        assert marketplace_routes._process_xendit_payment_request_event(
            "payment.capture",
            {
                "reference_id": "agri-test-reference",
                "payment_request_id": "pr-test-request",
                "business_id": "another-seller",
                "request_amount": 30,
                "currency": "PHP",
                "status": "SUCCEEDED",
            },
        ) == "request_mismatch"
        assert marketplace_routes._process_xendit_payment_request_event(
            "payment.capture",
            {
                "reference_id": "agri-test-reference",
                "payment_request_id": "pr-test-request",
                "business_id": "seller-business-id",
                "request_amount": 29,
                "currency": "PHP",
                "status": "SUCCEEDED",
            },
        ) == "amount_mismatch"

    assert connection.execute(
        "SELECT payment_status FROM xendit_marketplace_payment_groups"
    ).fetchone()["payment_status"] == "PENDING"
    assert connection.execute(
        "SELECT order_status FROM marketplace WHERE id = 10"
    ).fetchone()["order_status"] == "awaiting_payment"


def test_checkout_saves_seller_routed_payment_request_and_commission(monkeypatch):
    connection = payment_database()
    connection.execute(
        """INSERT INTO users(id, username, xendit_seller_account_id)
           VALUES (4, 'seller', 'seller-business-id')"""
    )
    connection.execute(
        """INSERT INTO xendit_seller_finance(
               user_id, shop_name, account_status, kyc_status, account_mode,
               payout_details_ciphertext, payout_last4, created_at, updated_at
           ) VALUES (4, 'Farm Shop', 'LIVE', 'TEST_MODE', 'test',
                     'encrypted', '1234', 'now', 'now')"""
    )
    connection.execute(
        """INSERT INTO app_settings(setting_key, setting_value)
           VALUES ('xendit_commission_percent', '5.00'),
                  ('xendit_split_rule_id', 'splitru-test')"""
    )
    connection.execute(
        """INSERT INTO marketplace(
               id, user_id, username, commodity_id, commodity_name, amount,
               price, unit, listing_date, expiry_date, description, location,
               main_image, listing_type, available_date, status, order_status
           ) VALUES (3, 4, 'seller', 9, 'Tomatoes', 3, 10, 'kg',
                     '2026-11-20', NULL, 'Fresh', 'Farm', NULL,
                     'standard', NULL, 'available', 'available')"""
    )
    connection.commit()
    monkeypatch.setattr(
        marketplace_routes,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_SECRET_KEY", "xnd_development_test-secret"
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_MASTER_ACCOUNT_ID", "master-business-id"
    )
    monkeypatch.setitem(app_module.app.config, "APP_BASE_URL", "https://agri.example")
    request_calls = []

    def create_request(_secret, payload, seller_account_id, split_rule_id):
        request_calls.append((payload, seller_account_id, split_rule_id))
        return {"payment_request_id": "pr-created"}, "https://checkout.xendit.co/test"

    monkeypatch.setattr(marketplace_routes, "create_payment_request", create_request)

    with app_module.app.test_request_context("/"):
        result, error = marketplace_routes._start_xendit_checkout(
            [{"listing_id": 3, "quantity": 3}],
            "buyer",
            8,
            {
                "delivery_province": "Leyte",
                "delivery_city": "Palo",
                "delivery_barangay": "Pawing",
                "delivery_street": "Farm Road",
                "delivery_landmark": None,
            },
        )

    assert error is None
    assert result["status"] == "success"
    payload, seller_account_id, split_rule_id = request_calls[0]
    assert payload["request_amount"] == 30
    assert payload["channel_code"] == "GCASH"
    assert seller_account_id == "seller-business-id"
    assert split_rule_id == "splitru-test"
    group = connection.execute(
        """SELECT amount_minor, commission_amount_minor, split_status,
                  payment_request_id
           FROM xendit_marketplace_payment_groups"""
    ).fetchone()
    assert tuple(group) == (3000, 150, "PENDING", "pr-created")
