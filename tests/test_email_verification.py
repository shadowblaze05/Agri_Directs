import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

import app as app_module
from app.extensions import db
from app.models.database import init_db
from app.routes import auth as auth_routes
from app.services import email_delivery_service
from app.services.email_verification_service import purge_expired_pending_accounts


def test_email_verification_state_survives_tab_session(tmp_path, monkeypatch):
    application = app_module.create_app({
        "APP_ENV": "testing",
        "TESTING": True,
        "SECRET_KEY": "tab-email-verification-test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'tab-verification.sqlite').as_posix()}",
        "MAIL_SUPPRESS_SEND": False,
        "MAILJET_API_KEY": "",
        "MAILJET_API_SECRET": "",
        "MAIL_DEFAULT_SENDER": "noreply@example.test",
        "AGRI_DIRECT_OFFICIAL_EMAIL": "official@example.test",
    })
    with application.app_context():
        init_db()

    outbox = []
    monkeypatch.setattr(email_delivery_service.mail, "send", outbox.append)
    monkeypatch.setattr(auth_routes.secrets, "randbelow", lambda _limit: 12345)
    headers = {"X-Agri-Tab-ID": "agri-tab-emailverification"}

    with application.test_client() as client:
        registration = client.post("/register", headers=headers, data={
            "username": "tabverifyfarmer",
            "first_name": "Tab",
            "last_name": "Farmer",
            "email": "tabverifyfarmer@example.test",
            "password": "TabVerifyFarmer7",
            "confirm_password": "TabVerifyFarmer7",
            "role": "seller",
        })
        assert registration.status_code == 302

        verification_page = client.get("/verify-email", headers=headers)
        assert verification_page.status_code == 200

        verified = client.post("/verify-email", headers=headers, data={"code": "012345"})
        assert verified.status_code == 302
        assert verified.headers["Location"].endswith("/login")

    with application.app_context():
        assert db.session.execute(text(
            "SELECT is_verified FROM users WHERE username='tabverifyfarmer'"
        )).scalar_one() in (True, 1)


def test_registration_requires_email_code_before_login(tmp_path, monkeypatch):
    application = app_module.create_app({
        "APP_ENV": "testing",
        "TESTING": True,
        "SECRET_KEY": "email-verification-test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'verification.sqlite').as_posix()}",
        "MAIL_SUPPRESS_SEND": False,
        "MAILJET_API_KEY": "",
        "MAILJET_API_SECRET": "",
        "MAIL_DEFAULT_SENDER": "noreply@example.test",
        "AGRI_DIRECT_OFFICIAL_EMAIL": "official@example.test",
        "INITIAL_ADMIN_USERNAME": "verification-admin",
        "INITIAL_ADMIN_PASSWORD": "Verify!GardenBloom9",
    })
    with application.app_context():
        init_db()

    outbox = []
    monkeypatch.setattr(email_delivery_service.mail, "send", outbox.append)
    monkeypatch.setattr(auth_routes.secrets, "randbelow", lambda _limit: 12345)

    with application.test_client() as client:
        weak_response = client.post("/register", data={
            "username": "weakfarmer",
            "first_name": "Weak",
            "last_name": "Farmer",
            "email": "weakfarmer@example.test",
            "password": "121212",
            "confirm_password": "121212",
        })
        assert weak_response.status_code == 200
        assert b"at least 8 characters" in weak_response.data
        missing_number_response = client.post("/register", data={
            "username": "missingnumber",
            "first_name": "Repeated",
            "last_name": "Numbers",
            "email": "missingnumber@example.test",
            "password": "FarmerName",
            "confirm_password": "FarmerName",
        })
        assert missing_number_response.status_code == 200
        assert b"at least one number" in missing_number_response.data
        with application.app_context():
            assert db.session.execute(text(
                "SELECT COUNT(*) FROM users "
                "WHERE username IN ('weakfarmer', 'missingnumber')"
            )).scalar_one() == 0

        response = client.post("/register", data={
            "username": "verifyfarmer",
            "first_name": "Verify",
            "last_name": "Farmer",
            "email": "verifyfarmer@example.test",
            "password": "VerifyFarmer7",
            "confirm_password": "VerifyFarmer7",
            "role": "seller",
        })
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/verify-email")
        assert client.get("/verify-email").status_code == 200
        with client.session_transaction() as user_session:
            assert user_session.get("email_verification_email") == "verifyfarmer@example.test"
            assert "user" not in user_session

        assert len(outbox) == 1
        code = re.search(r"verification code is: (\d{6})", outbox[0].body).group(1)
        assert code == "012345"

        with application.app_context():
            record = db.session.execute(text(
                "SELECT id, role, is_verified, is_active FROM users WHERE username='verifyfarmer'"
            )).one()
            token = db.session.execute(text(
                "SELECT token, attempt_count, used_at FROM password_reset_tokens "
                "WHERE user_id=:user_id AND purpose='email_verification'"
            ), {"user_id": record.id}).one()
            assert record.is_verified in (False, 0)
            assert record.is_active in (False, 0)
            assert record.role == "seller"
            assert token.token == auth_routes._email_verification_digest(code, record.id)
            assert token.attempt_count == 0
            assert token.used_at is None

        with application.test_client() as admin_client:
            admin_client.post("/login", data={
                "username": "verification-admin",
                "password": "Verify!GardenBloom9",
            })
            admin_response = admin_client.get("/admin/users")
            assert admin_response.status_code == 200
            assert b"1 pending verification" in admin_response.data
            assert b"Pending verification" in admin_response.data
            assert b"Code expires" in admin_response.data

        response = client.post("/verify-email", data={"code": "000000"})
        assert response.status_code == 200
        with application.app_context():
            attempts = db.session.execute(text(
                "SELECT attempt_count FROM password_reset_tokens "
                "WHERE purpose='email_verification'"
            )).scalar_one()
            assert attempts == 1

        response = client.post("/verify-email", data={"code": code})
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/login")
        assert len(outbox) == 1
        assert outbox[0].recipients == ["verifyfarmer@example.test"]
        assert all(
            message.subject != "Agri-Direct account successfully registered"
            for message in outbox
        )
        login_page = client.get("/login")
        assert b"alert-success" in login_page.data
        assert b"fa-check-circle" in login_page.data
        assert b"Email verified. You can now log in." in login_page.data
        with application.app_context():
            assert db.session.execute(text(
                "SELECT is_verified FROM users WHERE username='verifyfarmer'"
            )).scalar_one() in (True, 1)
            assert db.session.execute(text(
                "SELECT is_active FROM users WHERE username='verifyfarmer'"
            )).scalar_one() in (True, 1)
            assert db.session.execute(text(
                "SELECT used_at FROM password_reset_tokens WHERE purpose='email_verification'"
            )).scalar_one() is not None

        response = client.post("/login", data={
            "username": "verifyfarmer",
            "password": "VerifyFarmer7",
        })
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/home")


def test_registration_persists_selected_buyer_or_seller_role(tmp_path):
    application = app_module.create_app({
        "APP_ENV": "testing",
        "TESTING": True,
        "SECRET_KEY": "role-registration-test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'role-registration.sqlite').as_posix()}",
        "MAIL_SUPPRESS_SEND": True,
    })
    with application.app_context():
        init_db()

    with application.test_client() as client:
        for username, role in (("buyer_signup", "buyer"), ("seller_signup", "seller")):
            response = client.post("/register", data={
                "username": username,
                "first_name": username,
                "last_name": "User",
                "email": f"{username}@example.test",
                "password": "AgriRole7!",
                "confirm_password": "AgriRole7!",
                "role": role,
            })
            assert response.status_code == 302
            assert response.headers["Location"].endswith("/verify-email")

        invalid_role = client.post("/register", data={
            "username": "invalid_role",
            "first_name": "Invalid",
            "last_name": "Role",
            "email": "invalid_role@example.test",
            "password": "AgriRole7!",
            "confirm_password": "AgriRole7!",
            "role": "admin",
        })
        assert invalid_role.status_code == 200

    with application.app_context():
        roles = db.session.execute(text(
            "SELECT username, role FROM users "
            "WHERE username IN ('buyer_signup', 'seller_signup') "
            "ORDER BY username"
        )).all()
        assert [(row.username, row.role) for row in roles] == [
            ("buyer_signup", "buyer"),
            ("seller_signup", "seller"),
        ]
        assert db.session.execute(text(
            "SELECT COUNT(*) FROM users WHERE username='invalid_role'"
        )).scalar_one() == 0


def test_registering_again_resends_code_for_existing_pending_account(tmp_path, monkeypatch):
    application = app_module.create_app({
        "APP_ENV": "testing",
        "TESTING": True,
        "SECRET_KEY": "email-verification-test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'pending-retry.sqlite').as_posix()}",
        "MAIL_SUPPRESS_SEND": False,
        "MAILJET_API_KEY": "",
        "MAILJET_API_SECRET": "",
        "MAIL_DEFAULT_SENDER": "noreply@example.test",
    })
    with application.app_context():
        init_db()

    outbox = []
    codes = iter((12345, 67890))
    monkeypatch.setattr(email_delivery_service.mail, "send", outbox.append)
    monkeypatch.setattr(auth_routes.secrets, "randbelow", lambda _limit: next(codes))
    registration = {
        "username": "pendingretry",
        "first_name": "Pending",
        "last_name": "Retry",
        "email": "pendingretry@example.test",
        "password": "River!Harvest7Moon",
        "confirm_password": "River!Harvest7Moon",
    }

    with application.test_client() as client:
        first = client.post("/register", data=registration)
        second = client.post("/register", data=registration)
        assert first.headers["Location"].endswith("/verify-email")
        assert second.headers["Location"].endswith("/verify-email")
        assert len(outbox) == 2

    with application.app_context():
        user = db.session.execute(text(
            "SELECT id, is_verified, is_active FROM users WHERE username='pendingretry'"
        )).one()
        token = db.session.execute(text(
            "SELECT token FROM password_reset_tokens WHERE user_id=:user_id "
            "AND purpose='email_verification' AND used_at IS NULL"
        ), {"user_id": user.id}).one()
        assert user.is_verified in (False, 0)
        assert user.is_active in (False, 0)
        assert token.token == auth_routes._email_verification_digest("067890", user.id)


def test_expired_unverified_registration_is_retained(tmp_path):
    application = app_module.create_app({
        "APP_ENV": "testing",
        "TESTING": True,
        "SECRET_KEY": "email-verification-test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'expired-verification.sqlite').as_posix()}",
    })
    with application.app_context():
        init_db()
        auth_routes._ensure_password_reset_table()
        connection = auth_routes.get_db()
        cur = connection.cursor()
        cur.execute(
            "INSERT INTO users(username, email, password, role, is_verified, is_active) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("expiredfarmer", "expired@example.test", "unused", "user", False, False),
        )
        user_id = cur.execute(
            "SELECT id FROM users WHERE username=?", ("expiredfarmer",)
        ).fetchone()["id"]
        now = datetime.now(timezone.utc)
        cur.execute(
            "INSERT INTO password_reset_tokens(user_id, token, expires_at, created_at, "
            "attempt_count, purpose) VALUES (?, ?, ?, ?, 0, 'email_verification')",
            (user_id, "expired-verification-digest",
             (now - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S"),
             (now - timedelta(minutes=11)).strftime("%Y-%m-%d %H:%M:%S")),
        )
        connection.commit()
        connection.close()

        assert purge_expired_pending_accounts() == 0
        connection = auth_routes.get_db()
        assert connection.cursor().execute(
            "SELECT id FROM users WHERE id=?", (user_id,)
        ).fetchone() is not None
        assert connection.cursor().execute(
            "SELECT id FROM password_reset_tokens WHERE user_id=?", (user_id,)
        ).fetchone() is not None
        connection.close()
