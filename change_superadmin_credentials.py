"""Interactively update the configured super-admin login.

Run from the project root with: python change_superadmin_credentials.py
"""

from getpass import getpass
import os
from pathlib import Path
import re
import sys

from dotenv import set_key
from werkzeug.security import check_password_hash, generate_password_hash


PROJECT_ROOT = Path(__file__).resolve().parent
DOTENV_PATH = PROJECT_ROOT / ".env"
# Capture this before importing the app, because app.config loads values from .env.
SUPERADMIN_USERNAME_FROM_PROCESS_ENV = os.environ.get("SUPERADMIN_USERNAME")
SUPERADMIN_USERNAME_WAS_EXPORTED = "SUPERADMIN_USERNAME" in os.environ

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models.database import get_db  # noqa: E402
from app.password_policy import password_policy_error  # noqa: E402


USERNAME_REFERENCES = {
    "harvest": ("farmer",),
    "inventory": ("farmer", "reviewed_by"),
    "marketplace": ("username", "buyer_username", "cancel_requested_by"),
    "profile_photo_challenges": ("username",),
    "messages": ("sender", "recipient"),
    "notifications": ("username",),
    "profile_reports": ("reporter_username", "reported_username", "reviewed_by"),
    "listing_photo_location_alerts": ("username", "reviewed_by"),
    "knowledge_posts": ("author",),
    "knowledge_likes": ("username",),
    "knowledge_comments": ("username",),
    "knowledge_replies": ("username",),
}


def _valid_username(username):
    return (
        3 <= len(username) <= 128
        and not any(character.isspace() for character in username)
    )


def _valid_email(email):
    return (
        len(email) <= 255
        and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) is not None
    )


def _restore_dotenv(original_contents):
    if original_contents is None:
        DOTENV_PATH.unlink(missing_ok=True)
    else:
        DOTENV_PATH.write_bytes(original_contents)


def _update_username_references(cursor, old_username, new_username):
    for table, columns in USERNAME_REFERENCES.items():
        available_columns = {
            row["name"]
            for row in cursor.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for column in columns:
            if column not in available_columns:
                continue
            if table == "knowledge_likes":
                # A target username may already have liked a post as an orphaned
                # old account. Keep one like rather than violating the unique key.
                cursor.execute(
                    "DELETE FROM knowledge_likes WHERE username=? AND EXISTS ("
                    "SELECT 1 FROM knowledge_likes AS existing "
                    "WHERE existing.post_id=knowledge_likes.post_id "
                    "AND existing.username=?)",
                    (old_username, new_username),
                )
            cursor.execute(
                f'UPDATE "{table}" SET "{column}"=? WHERE "{column}"=?',
                (new_username, old_username),
            )


def main():
    app = create_app()
    with app.app_context():
        current_username = app.config["SUPERADMIN_USERNAME"]
        connection = get_db()
        try:
            user = connection.cursor().execute(
                "SELECT id, username, email, password, role FROM users "
                "WHERE username=? AND role='admin'",
                (current_username,),
            ).fetchone()
        finally:
            connection.close()

        if not user:
            print(
                "The configured super-admin account was not found. "
                "Check SUPERADMIN_USERNAME in your environment or .env file."
            )
            return 1

        print(f"Updating credentials for configured super admin: {current_username}")
        current_password = getpass("Current password: ")
        if not check_password_hash(user["password"], current_password):
            print("Current password is incorrect. No changes were made.")
            return 1

        new_username = input(f"New username [{current_username}]: ").strip()
        new_username = new_username or current_username
        new_email = input(f"New email [{user['email'] or ''}]: ").strip().lower()
        new_email = new_email or (user["email"] or "").strip().lower()
        new_password = getpass("New password: ")
        confirm_password = getpass("Confirm new password: ")

        if not _valid_username(new_username):
            print("Username must be 3–128 characters and contain no spaces.")
            return 1
        if not _valid_email(new_email):
            print("Enter a valid email address (up to 255 characters).")
            return 1
        if new_password != confirm_password:
            print("The passwords do not match.")
            return 1
        password_error = password_policy_error(new_password)
        if password_error:
            print(password_error)
            return 1
        if (
            SUPERADMIN_USERNAME_WAS_EXPORTED
            and new_username != current_username
        ):
            print(
                "SUPERADMIN_USERNAME is set in the process environment. "
                "Change that deployment setting to the new username and run "
                "this command again; no changes were made."
            )
            return 1

        connection = get_db()
        cursor = connection.cursor()
        try:
            conflict = cursor.execute(
                "SELECT id FROM users WHERE id<>? AND "
                "(LOWER(username)=LOWER(?) OR LOWER(COALESCE(email,''))=LOWER(?))",
                (user["id"], new_username, new_email),
            ).fetchone()
            if conflict:
                print("That username or email is already in use. No changes were made.")
                return 1

            original_dotenv = DOTENV_PATH.read_bytes() if DOTENV_PATH.exists() else None
            set_key(str(DOTENV_PATH), "SUPERADMIN_USERNAME", new_username, quote_mode="always")
            os.environ["SUPERADMIN_USERNAME"] = new_username
            app.config["SUPERADMIN_USERNAME"] = new_username

            if new_username != current_username:
                _update_username_references(cursor, current_username, new_username)
            cursor.execute(
                "UPDATE users SET username=?, email=?, password=?, "
                "auth_version=auth_version+1 WHERE id=? AND role='admin'",
                (
                    new_username,
                    new_email,
                    generate_password_hash(new_password),
                    user["id"],
                ),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("The super-admin account changed during the update.")
            connection.commit()
        except Exception:
            db.session.rollback()
            if "original_dotenv" in locals():
                _restore_dotenv(original_dotenv)
            print("Credential update failed. No credential values were displayed.")
            return 1
        finally:
            connection.close()

        print("Super-admin username, email, and password updated successfully.")
        print("Sign in again using the new username or email and password.")
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        print("Cancelled. No changes were made.")
        raise SystemExit(130)
