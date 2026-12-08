import sqlite3
import sys
from pathlib import Path
from unittest.mock import Mock

from cryptography.fernet import Fernet
import pytest
from werkzeug.exceptions import Forbidden

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as app_module
from app.routes import seller_finance
from app.services import seller_finance_service


class SharedSQLiteConnection:
    def __init__(self, connection):
        self.connection = connection

    def cursor(self):
        return self.connection.cursor()

    def commit(self):
        self.connection.commit()

    def close(self):
        return None


def finance_database():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            username TEXT,
            email TEXT,
            first_name TEXT,
            last_name TEXT,
            role TEXT,
            is_verified INTEGER,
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
        """
    )
    return connection


def insert_payment_group(connection, **overrides):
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
        "payment_id": "py-test",
        "checkout_url": "https://checkout.xendit.co/test",
        "payment_status": "SUCCEEDED",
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


def add_reconciliation_seller(connection, account_status="CREATION_REQUIRES_RECONCILIATION"):
    connection.execute(
        """INSERT INTO users(
               id, username, email, first_name, last_name, role, is_verified,
               xendit_seller_account_id
           ) VALUES (4, 'test-seller', 'seller@example.test', 'Test', 'Seller',
                     'seller', 1, NULL)"""
    )
    connection.execute(
        """INSERT INTO xendit_seller_finance(
               user_id, shop_name, account_status, kyc_status, account_mode,
               payout_details_ciphertext, payout_last4, created_at, updated_at
           ) VALUES (4, 'Test Farm', ?, 'TEST_MODE', 'test', 'encrypted-payout',
                     '1234', '2026-01-01', '2026-01-01')""",
        (account_status,),
    )
    connection.commit()


def reconcile_request(monkeypatch, connection, form_data, role="admin"):
    monkeypatch.setattr(
        seller_finance,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setattr(
        seller_finance,
        "get_active_user_role",
        lambda _username, _connection_factory: role,
    )
    with app_module.app.test_request_context(
        "/admin/marketplace-finance/reconcile",
        method="POST",
        data=form_data,
    ):
        from flask import session

        session["user"] = "finance-admin"
        return seller_finance.reconcile_seller_account()


def reset_payout_profile_request(
    monkeypatch, connection, form_data, role="admin", username="finance-admin"
):
    monkeypatch.setitem(
        app_module.app.config, "SUPERADMIN_USERNAME", "finance-admin"
    )
    monkeypatch.setattr(
        seller_finance,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setattr(
        seller_finance,
        "get_active_user_role",
        lambda _username, _connection_factory: role,
    )
    with app_module.app.test_request_context(
        "/admin/marketplace-finance/seller-payout-profile/reset",
        method="POST",
        data=form_data,
    ):
        from flask import session

        session["user"] = username
        return seller_finance.reset_seller_payout_profile()


def test_admin_reconciliation_links_confirmed_test_mode_account(monkeypatch):
    connection = finance_database()
    add_reconciliation_seller(connection)

    response = reconcile_request(monkeypatch, connection, {
        "seller_user_id": "4",
        "resolution": "link",
        "xendit_account_id": "acct-confirmed-seller",
        "confirm_test_mode_link": "yes",
    })

    assert response.status_code == 302
    seller = connection.execute(
        "SELECT role, xendit_seller_account_id FROM users WHERE id=4"
    ).fetchone()
    finance = connection.execute(
        "SELECT account_status, kyc_status, account_mode, payout_details_ciphertext "
        "FROM xendit_seller_finance WHERE user_id=4"
    ).fetchone()
    assert seller["role"] == "seller"
    assert seller["xendit_seller_account_id"] == "acct-confirmed-seller"
    assert finance["account_status"] == "LIVE"
    assert finance["kyc_status"] == "TEST_MODE"
    assert finance["account_mode"] == "test"
    assert finance["payout_details_ciphertext"] == "encrypted-payout"


def test_admin_reconciliation_clears_only_after_no_account_confirmation(monkeypatch):
    connection = finance_database()
    add_reconciliation_seller(connection)

    response = reconcile_request(monkeypatch, connection, {
        "seller_user_id": "4",
        "resolution": "not_created",
    })
    assert response.status_code == 302
    assert connection.execute(
        "SELECT 1 FROM xendit_seller_finance WHERE user_id=4"
    ).fetchone() is not None

    response = reconcile_request(monkeypatch, connection, {
        "seller_user_id": "4",
        "resolution": "not_created",
        "confirm_no_account": "yes",
    })
    assert response.status_code == 302
    assert connection.execute(
        "SELECT 1 FROM xendit_seller_finance WHERE user_id=4"
    ).fetchone() is None


def test_admin_cannot_clear_reconciliation_with_existing_payout_activity(monkeypatch):
    connection = finance_database()
    add_reconciliation_seller(connection)
    connection.execute(
        """INSERT INTO xendit_marketplace_payouts(
               seller_user_id, reference_id, idempotency_key, amount_minor,
               status, created_at, updated_at
           ) VALUES (4, 'existing-payout', 'existing-key', 100, 'FAILED',
                     '2026-01-01', '2026-01-01')"""
    )
    connection.commit()

    reconcile_request(monkeypatch, connection, {
        "seller_user_id": "4",
        "resolution": "not_created",
        "confirm_no_account": "yes",
    })

    assert connection.execute(
        "SELECT 1 FROM xendit_seller_finance WHERE user_id=4"
    ).fetchone() is not None


def test_admin_resets_only_saved_payout_profile(monkeypatch):
    connection = finance_database()
    connection.execute(
        """INSERT INTO users(
               id, username, email, first_name, last_name, role, is_verified,
               xendit_seller_account_id
           ) VALUES (4, 'test-seller', 'seller@example.test', 'Test', 'Seller',
                     'seller', 1, 'seller-business-id')"""
    )
    connection.execute(
        """INSERT INTO xendit_seller_finance(
               user_id, shop_name, account_status, kyc_status, account_mode,
               payout_details_ciphertext, payout_last4, created_at, updated_at
           ) VALUES (4, 'Test Farm', 'LIVE', 'TEST_MODE', 'test',
                     'encrypted-payout', '1234', 'now', 'now')"""
    )
    insert_payment_group(connection)

    reset_payout_profile_request(
        monkeypatch, connection, {"seller_user_id": "4"}
    )
    assert connection.execute(
        "SELECT payout_details_ciphertext FROM xendit_seller_finance WHERE user_id=4"
    ).fetchone()["payout_details_ciphertext"] == "encrypted-payout"

    response = reset_payout_profile_request(
        monkeypatch,
        connection,
        {"seller_user_id": "4", "confirm_reset": "yes"},
    )

    assert response.status_code == 302
    seller = connection.execute(
        "SELECT xendit_seller_account_id FROM users WHERE id=4"
    ).fetchone()
    finance = connection.execute(
        """SELECT account_status, payout_details_ciphertext, payout_last4
           FROM xendit_seller_finance WHERE user_id=4"""
    ).fetchone()
    assert seller["xendit_seller_account_id"] == "seller-business-id"
    assert tuple(finance) == ("LIVE", "", "")
    assert connection.execute(
        "SELECT 1 FROM xendit_marketplace_payment_groups WHERE seller_user_id=4"
    ).fetchone() is not None


def test_regular_admin_cannot_reset_seller_payout_profile(monkeypatch):
    connection = finance_database()
    add_reconciliation_seller(connection, account_status="LIVE")
    connection.execute(
        "UPDATE users SET xendit_seller_account_id = 'seller-business-id' WHERE id = 4"
    )
    connection.commit()

    with pytest.raises(Forbidden):
        reset_payout_profile_request(
            monkeypatch,
            connection,
            {"seller_user_id": "4", "confirm_reset": "yes"},
            username="regular-admin",
        )

    assert connection.execute(
        "SELECT payout_details_ciphertext FROM xendit_seller_finance WHERE user_id=4"
    ).fetchone()["payout_details_ciphertext"] == "encrypted-payout"


def test_superadmin_can_clear_failed_unlinked_setup_for_retry(monkeypatch):
    connection = finance_database()
    add_reconciliation_seller(connection, account_status="CREATION_FAILED")

    response = reset_payout_profile_request(
        monkeypatch,
        connection,
        {"seller_user_id": "4", "confirm_reset": "yes"},
    )

    assert response.status_code == 302
    assert connection.execute(
        "SELECT 1 FROM xendit_seller_finance WHERE user_id=4"
    ).fetchone() is None
    assert connection.execute(
        "SELECT xendit_seller_account_id FROM users WHERE id=4"
    ).fetchone()["xendit_seller_account_id"] is None


def test_superadmin_cannot_clear_failed_setup_with_payment_activity(monkeypatch):
    connection = finance_database()
    add_reconciliation_seller(connection, account_status="CREATION_FAILED")
    insert_payment_group(connection)

    reset_payout_profile_request(
        monkeypatch,
        connection,
        {"seller_user_id": "4", "confirm_reset": "yes"},
    )

    assert connection.execute(
        "SELECT 1 FROM xendit_seller_finance WHERE user_id=4"
    ).fetchone() is not None


def test_admin_finance_page_offers_payout_profile_reset(monkeypatch):
    connection = finance_database()
    connection.execute(
        """INSERT INTO users(
               id, username, email, first_name, last_name, role, is_verified,
               xendit_seller_account_id
           ) VALUES (4, 'test-seller', 'seller@example.test', 'Test', 'Seller',
                     'seller', 1, 'seller-business-id')"""
    )
    connection.execute(
        """INSERT INTO xendit_seller_finance(
               user_id, shop_name, account_status, kyc_status, account_mode,
               payout_details_ciphertext, payout_last4, created_at, updated_at
           ) VALUES (4, 'Test Farm', 'LIVE', 'TEST_MODE', 'test',
                     'encrypted-payout', '1234', 'now', 'now')"""
    )
    connection.execute(
        """CREATE TABLE app_settings(
               setting_key TEXT PRIMARY KEY, setting_value TEXT NOT NULL
           )"""
    )
    connection.commit()
    monkeypatch.setattr(
        seller_finance,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setattr(
        seller_finance,
        "get_active_user_role",
        lambda _username, _connection_factory: "admin",
    )
    monkeypatch.setitem(
        app_module.app.config, "SUPERADMIN_USERNAME", "finance-admin"
    )

    with app_module.app.test_request_context("/admin/marketplace-finance"):
        from flask import session

        session["user"] = "finance-admin"
        page = seller_finance.admin_marketplace_finance()

    assert "Reset payout details" in page
    assert "Remove saved payout destination" in page

    connection.execute(
        "UPDATE users SET xendit_seller_account_id = NULL WHERE id=4"
    )
    connection.execute(
        """UPDATE xendit_seller_finance SET account_status = 'CREATION_FAILED'
           WHERE user_id=4"""
    )
    connection.commit()
    with app_module.app.test_request_context("/admin/marketplace-finance"):
        from flask import session

        session["user"] = "finance-admin"
        failed_setup_page = seller_finance.admin_marketplace_finance()

    assert "Clear failed setup" in failed_setup_page

    with app_module.app.test_request_context("/admin/marketplace-finance"):
        from flask import session

        session["user"] = "regular-admin"
        page = seller_finance.admin_marketplace_finance()

    assert "Reset payout details" not in page


def test_demo_payout_uses_seller_direct_credit_without_calling_provider(monkeypatch):
    connection = finance_database()
    connection.execute(
        """INSERT INTO users(
               id, username, email, first_name, last_name, role, is_verified,
               xendit_seller_account_id
           ) VALUES (4, 'test-seller', 'seller@example.test', 'Test', 'Seller',
                     'seller', 1, NULL)"""
    )
    insert_payment_group(
        connection,
        reference_id="demo-seller-order",
        seller_account_id="demo-seller-4",
        payment_request_id="demo-payment-seller",
        payment_id="demo-payment-seller",
        payment_status="DEMO_SUCCEEDED",
        split_status="DEMO_SELLER_CREDITED",
    )
    insert_payment_group(
        connection,
        reference_id="demo-platform-order",
        seller_account_id="demo-platform",
        payment_request_id="demo-payment-platform",
        payment_id="demo-payment-platform",
        amount_minor=9000,
        commission_amount_minor=0,
        payment_status="DEMO_SUCCEEDED",
        split_status="PLATFORM_HELD",
    )
    monkeypatch.setattr(
        seller_finance,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setitem(app_module.app.config, "PAYMENT_PROVIDER_MODE", "demo")
    monkeypatch.setattr(
        seller_finance,
        "create_subaccount_payout",
        lambda *_args, **_kwargs: pytest.fail("demo payout must not call provider"),
    )

    with app_module.app.test_request_context(
        "/seller/earnings/payout",
        method="POST",
        data={"amount": "10.00"},
    ):
        from flask import session

        session["user"] = "test-seller"
        response = seller_finance.request_seller_payout()

    assert response.status_code == 302
    payout = connection.execute(
        "SELECT amount_minor, status, payout_id FROM xendit_marketplace_payouts"
    ).fetchone()
    assert payout["amount_minor"] == 1000
    assert payout["status"] == "DEMO_SUCCEEDED"
    assert payout["payout_id"].startswith("demo-payout-")


def test_platform_test_mode_payment_is_not_seller_earnings(monkeypatch):
    connection = finance_database()
    insert_payment_group(
        connection,
        reference_id="platform-payment",
        seller_account_id="master-business-id",
        payment_request_id="platform-request",
        commission_rate="0.00",
        commission_amount_minor=0,
        split_rule_id=None,
        payment_status="SUCCEEDED",
        split_status="PLATFORM_PENDING_SETTLEMENT",
    )
    with app_module.app.app_context():
        earned, reserved = seller_finance._seller_totals(
            connection.cursor(), 4
        )

    assert earned == 0
    assert reserved == 0


def test_split_webhook_marks_commission_complete_only_when_values_match(monkeypatch):
    connection = finance_database()
    insert_payment_group(connection)
    monkeypatch.setattr(
        seller_finance,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_SPLIT_WEBHOOK_TOKEN", "split-token"
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_MASTER_ACCOUNT_ID", "master-business-id"
    )
    monkeypatch.setitem(app_module.app.config, "CSRF_ENFORCE_ORIGIN", True)
    monkeypatch.setitem(app_module.app.config, "CSRF_ENFORCE_IN_TESTS", True)
    app_module.app.config.update(TESTING=True)
    payload = {
        "event": "split.payment",
        "data": {
            "payment_reference_id": "agri-test-reference",
            "payment_id": "py-test",
            "split_rule_id": "splitru-test",
            "source_account_id": "seller-business-id",
            "destination_account_id": "master-business-id",
            "amount": 3,
            "status": "COMPLETED",
        },
    }

    with app_module.app.test_client() as client:
        response = client.post(
            "/xendit/split-webhook",
            json=payload,
            headers={"x-callback-token": "split-token"},
        )

    assert response.status_code == 200
    assert connection.execute(
        "SELECT split_status FROM xendit_marketplace_payment_groups"
    ).fetchone()["split_status"] == "COMPLETED"


def test_split_webhook_rejects_mismatched_commission_amount(monkeypatch):
    connection = finance_database()
    insert_payment_group(connection)
    monkeypatch.setattr(
        seller_finance,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_SPLIT_WEBHOOK_TOKEN", "split-token"
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_MASTER_ACCOUNT_ID", "master-business-id"
    )
    monkeypatch.setitem(app_module.app.config, "CSRF_ENFORCE_ORIGIN", True)
    monkeypatch.setitem(app_module.app.config, "CSRF_ENFORCE_IN_TESTS", True)
    app_module.app.config.update(TESTING=True)
    payload = {
        "event": "split.payment",
        "data": {
            "payment_reference_id": "agri-test-reference",
            "payment_id": "py-test",
            "split_rule_id": "splitru-test",
            "source_account_id": "seller-business-id",
            "destination_account_id": "master-business-id",
            "amount": 2,
            "status": "COMPLETED",
        },
    }

    with app_module.app.test_client() as client:
        response = client.post(
            "/xendit/split-webhook",
            json=payload,
            headers={"x-callback-token": "split-token"},
        )

    assert response.status_code == 400
    assert connection.execute(
        "SELECT split_status FROM xendit_marketplace_payment_groups"
    ).fetchone()["split_status"] == "RECONCILIATION_REQUIRED"


def test_seller_payout_sends_api_amount_in_minor_units(monkeypatch):
    connection = finance_database()
    connection.execute(
        """INSERT INTO users(
               id, username, email, first_name, last_name, role, is_verified,
               xendit_seller_account_id
           ) VALUES (4, 'seller', 'seller@example.test', 'Farmer', 'One',
                     'seller', 1, 'seller-business-id')"""
    )
    connection.execute(
        """INSERT INTO xendit_seller_finance(
               user_id, shop_name, account_status, kyc_status, account_mode,
               payout_details_ciphertext, payout_last4, created_at, updated_at
           ) VALUES (4, 'Farm Shop', 'LIVE', 'TEST_MODE', 'test',
                     'encrypted-payout', '1234', 'now', 'now')"""
    )
    insert_payment_group(
        connection,
        amount_minor=10000,
        commission_amount_minor=1000,
        split_status="COMPLETED",
    )
    monkeypatch.setattr(
        seller_finance,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setattr(
        seller_finance,
        "decrypt_payout_details",
        lambda _ciphertext: {
            "account_holder_name": "Farmer One",
            "gcash_number": "09171234567",
            "personal_mobile_number": "+639171234567",
            "street": "Farm Road",
            "city": "Palo",
            "province": "Leyte",
            "postal_code": "6501",
        },
    )
    monkeypatch.setattr(seller_finance, "get_subaccount_balance", Mock(return_value=90))
    payout_call = {}

    def create_payout(_key, _account, payload, idempotency_key):
        payout_call.update(
            payload=payload,
            idempotency_key=idempotency_key,
        )
        return {"payout_id": "po-sandbox", "status": "ACCEPTED"}

    monkeypatch.setattr(seller_finance, "create_subaccount_payout", create_payout)
    monkeypatch.setattr(
        app_module,
        "get_active_user_role",
        lambda username: "seller" if username == "seller" else None,
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_SECRET_KEY", "xnd_development_test-secret"
    )
    monkeypatch.setitem(app_module.app.config, "XENDIT_CURRENCY", "PHP")
    monkeypatch.setitem(app_module.app.config, "XENDIT_COUNTRY", "PH")
    app_module.app.config.update(TESTING=True)

    with app_module.app.test_client() as client:
        with client.session_transaction() as browser_session:
            browser_session["user"] = "seller"
        response = client.post(
            "/marketplace/seller/payout",
            data={"amount": "25.50"},
        )

    assert response.status_code == 302
    assert payout_call, response.location
    assert payout_call["payload"]["payout_details"]["source_amount"] == 2550
    recipient = payout_call["payload"]["recipient"]
    assert recipient["details"]["personal_mobile_number"] == "+639171234567"
    assert recipient["account_details"]["account_number"] == "09171234567"
    assert recipient["account_details"]["routing_type_1"] == "WALLET"
    assert recipient["account_details"]["routing_value_1"] == "PH_GCASH"
    assert payout_call["idempotency_key"]
    payout = connection.execute(
        "SELECT amount_minor, status, payout_id FROM xendit_marketplace_payouts"
    ).fetchone()
    assert tuple(payout) == (2550, "ACCEPTED", "po-sandbox")


def test_seller_payout_details_are_encrypted_at_rest(monkeypatch):
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setitem(
        app_module.app.config, "SELLER_PAYOUT_ENCRYPTION_KEY", key
    )
    details = {
        "account_holder_name": "Farmer One",
        "gcash_number": "09171234567",
        "personal_mobile_number": "+639171234567",
    }

    with app_module.app.app_context():
        ciphertext = seller_finance_service.encrypt_payout_details(details)
        assert "09171234567" not in ciphertext
        assert seller_finance_service.decrypt_payout_details(ciphertext) == details


def test_existing_seller_can_update_payout_destination_to_gcash(monkeypatch):
    connection = finance_database()
    connection.execute(
        """INSERT INTO users(
               id, username, email, first_name, last_name, role, is_verified,
               xendit_seller_account_id
           ) VALUES (4, 'seller', 'seller@example.test', 'Farmer', 'One',
                     'seller', 1, 'seller-business-id')"""
    )
    connection.execute(
        """INSERT INTO xendit_seller_finance(
               user_id, shop_name, account_status, kyc_status, account_mode,
               payout_details_ciphertext, payout_last4, created_at, updated_at
           ) VALUES (4, 'Farm Shop', 'LIVE', 'TEST_MODE', 'test',
                     'old-bank-details', '1234', 'now', 'now')"""
    )
    connection.commit()
    reset_response = reset_payout_profile_request(
        monkeypatch,
        connection,
        {"seller_user_id": "4", "confirm_reset": "yes"},
    )
    assert reset_response.status_code == 302
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setitem(
        app_module.app.config, "SELLER_PAYOUT_ENCRYPTION_KEY", key
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_SECRET_KEY", "xnd_development_test-secret"
    )
    monkeypatch.setattr(
        seller_finance,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setattr(
        app_module,
        "get_active_user_role",
        lambda username: "seller" if username == "seller" else None,
    )
    create_account = Mock()
    monkeypatch.setattr(seller_finance, "create_seller_subaccount", create_account)
    app_module.app.config.update(TESTING=True)

    with app_module.app.test_client() as client:
        with client.session_transaction() as browser_session:
            browser_session["user"] = "seller"
        empty_onboarding_page = client.get("/marketplace/seller/onboarding")
        response = client.post(
            "/marketplace/seller/onboarding",
            data={
                "account_holder_name": "Farmer One",
                "gcash_number": "09171234567",
                "street": "Farm Road",
                "city": "Palo",
                "province": "Leyte",
                "postal_code": "6501",
            },
        )
        onboarding_page = client.get("/marketplace/seller/onboarding")

    assert response.status_code == 302
    assert onboarding_page.status_code == 200
    assert b"Add sandbox GCash wallet" in empty_onboarding_page.data
    assert b"Update sandbox GCash wallet" in onboarding_page.data
    create_account.assert_not_called()
    saved = connection.execute(
        """SELECT payout_details_ciphertext, payout_last4
           FROM xendit_seller_finance WHERE user_id = 4"""
    ).fetchone()
    assert saved["payout_last4"] == "4567"
    with app_module.app.app_context():
        saved_details = seller_finance_service.decrypt_payout_details(
            saved["payout_details_ciphertext"]
        )
    assert saved_details == {
        "account_holder_name": "Farmer One",
        "gcash_number": "09171234567",
        "personal_mobile_number": "+639171234567",
        "street": "Farm Road",
        "city": "Palo",
        "province": "Leyte",
        "postal_code": "6501",
    }


def test_payout_webhook_updates_status_only_for_linked_seller(monkeypatch):
    connection = finance_database()
    connection.execute(
        """INSERT INTO users(
               id, username, email, first_name, last_name, role, is_verified,
               xendit_seller_account_id
           ) VALUES (4, 'seller', 'seller@example.test', 'Farmer', 'One',
                     'seller', 1, 'seller-business-id')"""
    )
    connection.execute(
        """INSERT INTO xendit_marketplace_payouts(
               seller_user_id, reference_id, payout_id, idempotency_key,
               amount_minor, status, created_at, updated_at
           ) VALUES (4, 'agri-payout-test', 'po-test', 'idempotency-test',
                     2550, 'ACCEPTED', 'now', 'now')"""
    )
    connection.commit()
    monkeypatch.setattr(
        seller_finance,
        "get_db",
        lambda: SharedSQLiteConnection(connection),
    )
    monkeypatch.setitem(
        app_module.app.config, "XENDIT_PAYOUT_WEBHOOK_TOKEN", "payout-token"
    )
    monkeypatch.setitem(app_module.app.config, "CSRF_ENFORCE_ORIGIN", True)
    monkeypatch.setitem(app_module.app.config, "CSRF_ENFORCE_IN_TESTS", True)
    app_module.app.config.update(TESTING=True)
    payload = {
        "event": "v3_payout.succeeded",
        "data": {
            "reference_id": "agri-payout-test",
            "payout_id": "po-test",
            "business_id": "seller-business-id",
        },
    }

    with app_module.app.test_client() as client:
        response = client.post(
            "/xendit/payout-webhook",
            json=payload,
            headers={"x-callback-token": "payout-token"},
        )
        stale = client.post(
            "/xendit/payout-webhook",
            json={
                **payload,
                "event": "v3_payout.failed",
                "data": {**payload["data"], "status": "FAILED"},
            },
            headers={"x-callback-token": "payout-token"},
        )

    assert response.status_code == 200
    assert stale.status_code == 200
    assert stale.get_json()["status"] == "stale_event_ignored"
    assert connection.execute(
        "SELECT status FROM xendit_marketplace_payouts"
    ).fetchone()["status"] == "SUCCEEDED"
