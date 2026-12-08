"""Seller XenPlatform onboarding, sandbox earnings, payouts, and finance admin."""

import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps

from flask import (
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from ..models.database import get_db
from ..services.auth_service import get_active_user_role
from ..services.seller_finance_service import (
    decrypt_payout_details,
    encrypt_payout_details,
)
from ..services.xendit_service import (
    XenditError,
    create_seller_subaccount,
    create_subaccount_payout,
    create_split_rule,
    get_subaccount_balance,
    verify_callback_token,
)

_CENT = Decimal("0.01")
_MINOR_UNIT = Decimal("100")
_PAYOUT_RESERVED_STATUSES = (
    "SUBMITTING",
    "SUBMISSION_UNKNOWN",
    "ACCEPTED",
    "PENDING_COMPLIANCE_ASSESSMENT",
    "REQUESTED",
    "READY",
    "LOCKED",
    "ROUTING",
    "SUCCEEDED",
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _demo_payments_enabled():
    return current_app.config.get("PAYMENT_PROVIDER_MODE", "xendit") == "demo"


def _require_sandbox_key():
    key = current_app.config.get("XENDIT_SECRET_KEY", "")
    if not isinstance(key, str) or not key.startswith("xnd_development_"):
        raise XenditError(
            "Xendit Test Mode is not configured. Set a server-side "
            "xnd_development_ secret key."
        )
    return key


def _account_user(username):
    conn = get_db()
    try:
        return conn.cursor().execute(
            """SELECT id, username, email, first_name, last_name, role,
                      is_verified, xendit_seller_account_id
               FROM users WHERE username = ?""",
            (username,),
        ).fetchone()
    finally:
        conn.close()


def _seller_account_id(user_id):
    conn = get_db()
    try:
        row = conn.cursor().execute(
            "SELECT xendit_seller_account_id FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return row["xendit_seller_account_id"] if row else None
    finally:
        conn.close()


def _admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        username = session.get("user")
        if not username:
            return redirect("/login")
        role = get_active_user_role(username, get_db)
        if role is None:
            session.clear()
            return redirect("/login")
        if role != "admin":
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def _setting(cur, key, default=""):
    row = cur.execute(
        "SELECT setting_value FROM app_settings WHERE setting_key = ?",
        (key,),
    ).fetchone()
    return row["setting_value"] if row else default


def _save_setting(cur, key, value):
    cur.execute(
        "UPDATE app_settings SET setting_value = ? WHERE setting_key = ?",
        (str(value), key),
    )
    if cur.rowcount == 0:
        cur.execute(
            "INSERT INTO app_settings(setting_key, setting_value) VALUES (?, ?)",
            (key, str(value)),
        )


def _seller_totals(cur, seller_user_id):
    earned_row = cur.execute(
        """SELECT COALESCE(SUM(amount_minor - commission_amount_minor), 0) AS earned
           FROM xendit_marketplace_payment_groups
           WHERE seller_user_id = ?
             AND (
                 (payment_status = 'SUCCEEDED'
                  AND split_status IN ('COMPLETED', 'NOT_REQUIRED'))
                 OR (? = 1 AND payment_status = 'DEMO_SUCCEEDED'
                     AND split_status = 'DEMO_SELLER_CREDITED')
             )""",
        (seller_user_id, int(_demo_payments_enabled())),
    ).fetchone()
    reserved_row = cur.execute(
        """SELECT COALESCE(SUM(amount_minor), 0) AS reserved
           FROM xendit_marketplace_payouts
           WHERE seller_user_id = ? AND status IN (
               'SUBMITTING', 'SUBMISSION_UNKNOWN', 'ACCEPTED',
               'PENDING_COMPLIANCE_ASSESSMENT', 'REQUESTED', 'READY',
               'LOCKED', 'ROUTING', 'SUCCEEDED', 'DEMO_SUCCEEDED'
           )""",
        (seller_user_id,),
    ).fetchone()
    return int(earned_row["earned"] or 0), int(reserved_row["reserved"] or 0)


def seller_payment_onboarding():
    username = session.get("user")
    if not username:
        return redirect("/login")
    user = _account_user(username)
    if not user:
        session.clear()
        return redirect("/login")
    if not user["is_verified"]:
        flash("Verify your Agri-Direct email before setting up seller payments.", "warning")
        return redirect(url_for("profile"))
    if _demo_payments_enabled():
        return render_template(
            "seller_payment_onboarding.html",
            user=user,
            finance=None,
            demo_mode=True,
        )

    conn = get_db()
    try:
        finance = conn.cursor().execute(
            "SELECT shop_name, account_status, kyc_status, payout_last4 "
            "FROM xendit_seller_finance WHERE user_id = ?",
            (user["id"],),
        ).fetchone()
    finally:
        conn.close()

    if request.method == "POST":
        existing_profile = bool(finance and user["xendit_seller_account_id"])
        if (finance or user["xendit_seller_account_id"]) and not existing_profile:
            flash(
                "A XenPlatform account is already linked or being reconciled. "
                "Contact an administrator before changing its payout details.",
                "warning",
            )
            return redirect(url_for("seller_payment_onboarding"))

        shop_name = request.form.get("shop_name", "").strip()
        account_holder_name = request.form.get("account_holder_name", "").strip()
        gcash_number = re.sub(
            r"[\s-]", "", request.form.get("gcash_number", "").strip()
        )
        province = request.form.get("province", "").strip()
        city = request.form.get("city", "").strip()
        street = request.form.get("street", "").strip()
        postal_code = request.form.get("postal_code", "").strip()
        first_name = (user["first_name"] or "").strip()
        last_name = (user["last_name"] or "").strip()

        if not user["email"] or not first_name or not last_name:
            flash(
                "Add a verified email address and your first and last name to your profile first.",
                "danger",
            )
        elif not existing_profile and not 2 <= len(shop_name) <= 100:
            flash("Enter a shop name between 2 and 100 characters.", "danger")
        elif not 2 <= len(account_holder_name) <= 100:
            flash("Enter the name registered to the GCash wallet.", "danger")
        elif not (
            re.fullmatch(r"09\d{9}", gcash_number)
            or re.fullmatch(r"\+639\d{9}", gcash_number)
        ):
            flash(
                "Enter a Philippine GCash mobile number in 09XXXXXXXXX or +639XXXXXXXXX format.",
                "danger",
            )
        elif not all((province, city, street, postal_code)):
            flash("Enter the wallet recipient's street, city, province, and postal code.", "danger")
        else:
            local_gcash_number = (
                gcash_number
                if gcash_number.startswith("09")
                else f"0{gcash_number[3:]}"
            )
            international_gcash_number = (
                f"+63{local_gcash_number[1:]}"
            )
            try:
                secret_key = _require_sandbox_key()
                ciphertext = encrypt_payout_details(
                    {
                        "account_holder_name": account_holder_name,
                        "gcash_number": local_gcash_number,
                        "personal_mobile_number": international_gcash_number,
                        "street": street,
                        "city": city,
                        "province": province,
                        "postal_code": postal_code,
                    }
                )
            except (XenditError, RuntimeError) as error:
                flash(str(error), "danger")
            else:
                timestamp = _now()
                if existing_profile:
                    conn = get_db()
                    try:
                        conn.cursor().execute(
                            """UPDATE xendit_seller_finance
                               SET payout_details_ciphertext = ?, payout_last4 = ?,
                                   updated_at = ?
                               WHERE user_id = ?""",
                            (
                                ciphertext,
                                local_gcash_number[-4:],
                                timestamp,
                                user["id"],
                            ),
                        )
                        conn.commit()
                    finally:
                        conn.close()
                    flash("Sandbox GCash payout destination updated.", "success")
                    return redirect(url_for("seller_earnings"))

                conn = get_db()
                try:
                    conn.cursor().execute(
                        """INSERT INTO xendit_seller_finance(
                               user_id, shop_name, account_status, kyc_status,
                               account_mode, payout_details_ciphertext,
                               payout_last4, created_at, updated_at
                           ) VALUES (?, ?, 'CREATION_PENDING', 'TEST_MODE',
                                     'test', ?, ?, ?, ?)""",
                        (
                            user["id"],
                            shop_name,
                            ciphertext,
                            local_gcash_number[-4:],
                            timestamp,
                            timestamp,
                        ),
                    )
                    conn.commit()
                finally:
                    conn.close()

                try:
                    account = create_seller_subaccount(
                        secret_key,
                        shop_name,
                        user["email"],
                        current_app.config["XENDIT_COUNTRY"],
                    )
                    account_id = account.get("id")
                    account_status = account.get("status")
                    if not isinstance(account_id, str) or not account_id:
                        raise XenditError(
                            "Xendit did not return a seller Business ID.",
                            uncertain=True,
                        )
                except XenditError as error:
                    state = (
                        "CREATION_REQUIRES_RECONCILIATION"
                        if error.uncertain
                        else "CREATION_FAILED"
                    )
                    conn = get_db()
                    try:
                        conn.cursor().execute(
                            """UPDATE xendit_seller_finance
                               SET account_status = ?, updated_at = ?
                               WHERE user_id = ?""",
                            (state, _now(), user["id"]),
                        )
                        conn.commit()
                    finally:
                        conn.close()
                    current_app.logger.error(
                        "Xendit seller sub-account creation failed for user %s: %s",
                        user["id"],
                        error,
                    )
                    flash(
                        "Xendit could not confirm seller account creation. "
                        "Do not submit again; an administrator must reconcile the "
                        "Test Mode account in Xendit first.",
                        "danger",
                    )
                    return redirect(url_for("seller_payment_onboarding"))

                conn = get_db()
                try:
                    cur = conn.cursor()
                    cur.execute(
                        """UPDATE users SET xendit_seller_account_id = ?, role = 'seller'
                           WHERE id = ? AND xendit_seller_account_id IS NULL""",
                        (account_id, user["id"]),
                    )
                    if cur.rowcount != 1:
                        raise RuntimeError(
                            "Seller account linkage changed while Xendit was creating the account."
                        )
                    cur.execute(
                        """UPDATE xendit_seller_finance
                           SET account_status = ?, kyc_status = 'TEST_MODE',
                               updated_at = ? WHERE user_id = ?""",
                        (str(account_status or "LIVE"), _now(), user["id"]),
                    )
                    conn.commit()
                finally:
                    conn.close()
                flash(
                    "Sandbox seller account created. Test Mode accounts cannot receive "
                    "real money and their LIVE status does not mean they passed KYC.",
                    "success",
                )
                return redirect(url_for("seller_earnings"))

    return render_template(
        "seller_payment_onboarding.html",
        user=user,
        finance=finance,
        demo_mode=False,
    )


def seller_earnings():
    username = session.get("user")
    if not username:
        return redirect("/login")
    user = _account_user(username)
    if not user:
        session.clear()
        return redirect("/login")
    account_id = user["xendit_seller_account_id"]
    demo_mode = _demo_payments_enabled()
    if user["role"] not in {"seller", "user", "admin"}:
        abort(403)
    if not account_id and not demo_mode:
        return redirect(url_for("seller_payment_onboarding"))

    conn = get_db()
    try:
        finance = conn.cursor().execute(
            """SELECT shop_name, account_status, kyc_status, payout_last4
               FROM xendit_seller_finance WHERE user_id = ?""",
            (user["id"],),
        ).fetchone()
        groups = conn.cursor().execute(
            """SELECT reference_id, amount_minor, commission_amount_minor,
                      commission_rate, payment_status, split_status, created_at
               FROM xendit_marketplace_payment_groups
               WHERE seller_user_id = ? ORDER BY created_at DESC LIMIT 100""",
            (user["id"],),
        ).fetchall()
        payouts = conn.cursor().execute(
            """SELECT reference_id, payout_id, amount_minor, status, failure_code,
                      created_at, updated_at
               FROM xendit_marketplace_payouts
               WHERE seller_user_id = ? ORDER BY created_at DESC LIMIT 100""",
            (user["id"],),
        ).fetchall()
        earned_minor, reserved_minor = _seller_totals(conn.cursor(), user["id"])
    finally:
        conn.close()

    provider_balance_minor = earned_minor if demo_mode else None
    balance_error = None
    if not demo_mode:
        try:
            balance = get_subaccount_balance(
                _require_sandbox_key(),
                account_id,
                current_app.config["XENDIT_CURRENCY"],
            )
            provider_balance_minor = int(
                (Decimal(str(balance)) * _MINOR_UNIT).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
            )
        except (XenditError, InvalidOperation, ValueError) as error:
            balance_error = str(error)
            current_app.logger.warning(
                "Unable to retrieve sandbox balance for seller %s: %s",
                user["id"],
                error,
            )

    earnings_available = max(0, earned_minor - reserved_minor)
    cashout_available = (
        min(earnings_available, provider_balance_minor)
        if provider_balance_minor is not None
        else 0
    )
    return render_template(
        "seller_earnings.html",
        user=user,
        finance=finance,
        groups=groups,
        payouts=payouts,
        earned_minor=earned_minor,
        reserved_minor=reserved_minor,
        provider_balance_minor=provider_balance_minor,
        cashout_available_minor=cashout_available,
        balance_error=balance_error,
        demo_mode=demo_mode,
    )


def request_seller_payout():
    username = session.get("user")
    if not username:
        return redirect("/login")
    user = _account_user(username)
    if not user:
        return redirect(url_for("seller_payment_onboarding"))
    demo_mode = _demo_payments_enabled()
    if user["role"] not in {"seller", "user", "admin"}:
        abort(403)
    if not user["xendit_seller_account_id"] and not demo_mode:
        return redirect(url_for("seller_payment_onboarding"))

    try:
        amount = Decimal(request.form.get("amount", "").strip())
    except (InvalidOperation, AttributeError):
        flash("Enter a valid cash-out amount.", "danger")
        return redirect(url_for("seller_earnings"))
    if not amount.is_finite():
        flash("Enter a valid cash-out amount.", "danger")
        return redirect(url_for("seller_earnings"))
    rounded = amount.quantize(_CENT, rounding=ROUND_HALF_UP)
    if amount != rounded or rounded <= 0:
        flash("Cash-out amount must be greater than zero and have at most 2 decimals.", "danger")
        return redirect(url_for("seller_earnings"))
    amount_minor = int(rounded * _MINOR_UNIT)

    conn = get_db()
    try:
        finance = conn.cursor().execute(
            """SELECT payout_details_ciphertext FROM xendit_seller_finance
               WHERE user_id = ? AND account_mode = 'test'
                 AND account_status = 'LIVE'""",
            (user["id"],),
        ).fetchone()
        earned_minor, reserved_minor = _seller_totals(conn.cursor(), user["id"])
    finally:
        conn.close()
    if demo_mode:
        available_minor = max(0, earned_minor - reserved_minor)
        if amount_minor > available_minor:
            flash(
                "Cash-out exceeds the seller's available simulated earnings.",
                "danger",
            )
            return redirect(url_for("seller_earnings"))
        reference_id = f"demo-payout-{uuid.uuid4().hex}"
        timestamp = _now()
        conn = get_db()
        try:
            conn.cursor().execute(
                """INSERT INTO xendit_marketplace_payouts(
                       seller_user_id, reference_id, payout_id, idempotency_key,
                       amount_minor, status, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, 'DEMO_SUCCEEDED', ?, ?)""",
                (
                    user["id"],
                    reference_id,
                    reference_id,
                    str(uuid.uuid4()),
                    amount_minor,
                    timestamp,
                    timestamp,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        flash(
            "Demo payout recorded. No funds were transferred.",
            "success",
        )
        return redirect(url_for("seller_earnings"))
    if not finance or not finance["payout_details_ciphertext"]:
        flash(
            "Add a saved GCash payout destination before requesting a cash-out.",
            "warning",
        )
        return redirect(url_for("seller_payment_onboarding"))

    try:
        secret_key = _require_sandbox_key()
        details = decrypt_payout_details(finance["payout_details_ciphertext"])
        if not details.get("gcash_number") or not details.get("personal_mobile_number"):
            flash(
                "Update your saved payout destination to a GCash wallet before cashing out.",
                "warning",
            )
            return redirect(url_for("seller_payment_onboarding"))
        balance = get_subaccount_balance(
            secret_key,
            user["xendit_seller_account_id"],
            current_app.config["XENDIT_CURRENCY"],
        )
        provider_balance_minor = int(
            (Decimal(str(balance)) * _MINOR_UNIT).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
    except (XenditError, RuntimeError, InvalidOperation, ValueError) as error:
        current_app.logger.error(
            "Unable to prepare sandbox payout for seller %s: %s", user["id"], error
        )
        flash(f"Cash-out is unavailable: {error}", "danger")
        return redirect(url_for("seller_earnings"))

    available_minor = min(
        max(0, earned_minor - reserved_minor),
        provider_balance_minor,
    )
    if amount_minor > available_minor:
        flash(
            "Cash-out exceeds the seller's confirmed earnings or Xendit Test Mode balance.",
            "danger",
        )
        return redirect(url_for("seller_earnings"))

    reference_id = f"agri-payout-{uuid.uuid4().hex}"
    idempotency_key = str(uuid.uuid4())
    timestamp = _now()
    conn = get_db()
    try:
        conn.cursor().execute(
            """INSERT INTO xendit_marketplace_payouts(
                   seller_user_id, reference_id, payout_id, idempotency_key,
                   amount_minor, status, created_at, updated_at
               ) VALUES (?, ?, NULL, ?, ?, 'SUBMITTING', ?, ?)""",
            (
                user["id"],
                reference_id,
                idempotency_key,
                amount_minor,
                timestamp,
                timestamp,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    address = {
        "country": current_app.config["XENDIT_COUNTRY"],
        "province_state": details["province"],
        "city": details["city"],
        "street_line_1": details["street"],
        "postal_code": details["postal_code"],
    }
    payout_payload = {
        "reference_id": reference_id,
        "recipient": {
            "type": "INDIVIDUAL",
            "given_name": user["first_name"],
            "surname": user["last_name"],
            "relationship": "OWNSELF",
            "details": {
                "personal_mobile_number": details["personal_mobile_number"],
            },
            "account_details": {
                "currency": current_app.config["XENDIT_CURRENCY"],
                "account_country": current_app.config["XENDIT_COUNTRY"],
                "account_holder_name": details["account_holder_name"],
                "account_number": details["gcash_number"],
                "routing_type_1": "WALLET",
                "routing_value_1": "PH_GCASH",
            },
            "address": address,
        },
        "payout_details": {
            "source_currency": current_app.config["XENDIT_CURRENCY"],
            "source_amount": amount_minor,
            "destination_currency": current_app.config["XENDIT_CURRENCY"],
        },
        "source_of_fund": "BUSINESS_REVENUE",
        "purpose_code": "SELF",
        "description": "Agri-Direct sandbox seller payout",
    }
    try:
        result = create_subaccount_payout(
            secret_key,
            user["xendit_seller_account_id"],
            payout_payload,
            idempotency_key,
        )
        payout_id = result.get("payout_id")
        status = result.get("status")
        if not isinstance(payout_id, str) or not isinstance(status, str):
            raise XenditError(
                "Xendit returned an incomplete payout response.", uncertain=True
            )
    except XenditError as error:
        status = "SUBMISSION_UNKNOWN" if error.uncertain else "FAILED"
        conn = get_db()
        try:
            conn.cursor().execute(
                """UPDATE xendit_marketplace_payouts
                   SET status = ?, updated_at = ? WHERE reference_id = ?""",
                (status, _now(), reference_id),
            )
            conn.commit()
        finally:
            conn.close()
        current_app.logger.error(
            "Xendit payout submission %s for seller %s: %s",
            status,
            user["id"],
            error,
        )
        flash(
            "Xendit did not confirm the payout. "
            + (
                "The request is reserved for reconciliation; do not submit it again."
                if error.uncertain
                else "Check the payout details and try again."
            ),
            "danger",
        )
        return redirect(url_for("seller_earnings"))

    conn = get_db()
    try:
        conn.cursor().execute(
            """UPDATE xendit_marketplace_payouts
               SET payout_id = ?, status = ?, updated_at = ?
               WHERE reference_id = ?""",
            (payout_id, status, _now(), reference_id),
        )
        conn.commit()
    finally:
        conn.close()
    flash("Sandbox payout submitted to Xendit Test Mode.", "success")
    return redirect(url_for("seller_earnings"))


@_admin_required
def admin_marketplace_finance():
    conn = get_db()
    try:
        cur = conn.cursor()
        commission_percent = _setting(cur, "xendit_commission_percent", "0")
        sellers = cur.execute(
            """SELECT u.id, u.username, u.email, u.xendit_seller_account_id,
                      f.shop_name, f.account_status, f.kyc_status,
                      f.payout_last4,
                      CASE WHEN f.payout_details_ciphertext IS NOT NULL
                                     AND f.payout_details_ciphertext <> ''
                                     AND f.payout_last4 <> ''
                           THEN 1 ELSE 0 END AS has_payout_profile,
                      COALESCE(g.order_count, 0) AS order_count,
                      COALESCE(g.commission_minor, 0) AS commission_minor
               FROM users u
               LEFT JOIN xendit_seller_finance f ON f.user_id = u.id
               LEFT JOIN (
                   SELECT seller_user_id, COUNT(*) AS order_count,
                          SUM(CASE WHEN payment_status = 'SUCCEEDED'
                                        AND split_status = 'COMPLETED'
                                   OR (? = 1
                                       AND payment_status = 'DEMO_SUCCEEDED'
                                       AND split_status = 'DEMO_SELLER_CREDITED')
                                   THEN commission_amount_minor ELSE 0 END)
                              AS commission_minor
                   FROM xendit_marketplace_payment_groups
                   GROUP BY seller_user_id
               ) g ON g.seller_user_id = u.id
               WHERE u.xendit_seller_account_id IS NOT NULL
                  OR f.user_id IS NOT NULL
                  OR EXISTS (
                      SELECT 1 FROM xendit_marketplace_payment_groups demo_group
                      WHERE demo_group.seller_user_id = u.id
                        AND demo_group.payment_status = 'DEMO_SUCCEEDED'
                        AND demo_group.payment_id LIKE 'demo-payment-%'
                  )
                  OR EXISTS (
                      SELECT 1 FROM xendit_marketplace_payment_groups platform_group
                      WHERE platform_group.seller_user_id = u.id
                        AND platform_group.reference_id LIKE 'agri-platform-%'
                        AND platform_group.payment_status IN (
                            'PENDING', 'SUCCEEDED', 'REQUIRES_RECONCILIATION'
                        )
                  )
               ORDER BY u.username""",
            (int(_demo_payments_enabled()),),
        ).fetchall()
        orders = cur.execute(
            """SELECT g.reference_id, g.seller_user_id, u.username AS seller,
                      g.order_ids, g.amount_minor, g.commission_rate,
                      g.commission_amount_minor, g.payment_status, g.split_status,
                      g.created_at
               FROM xendit_marketplace_payment_groups g
               LEFT JOIN users u ON u.id = g.seller_user_id
               ORDER BY g.created_at DESC LIMIT 200"""
        ).fetchall()
        payouts = cur.execute(
            """SELECT p.reference_id, p.payout_id, p.amount_minor, p.status,
                      p.failure_code, p.created_at, u.username AS seller
               FROM xendit_marketplace_payouts p
               LEFT JOIN users u ON u.id = p.seller_user_id
               ORDER BY p.created_at DESC LIMIT 200"""
        ).fetchall()
        commission_total = cur.execute(
            """SELECT COALESCE(SUM(commission_amount_minor), 0) AS total
               FROM xendit_marketplace_payment_groups
               WHERE (payment_status = 'SUCCEEDED' AND split_status = 'COMPLETED')
                  OR (? = 1 AND payment_status = 'DEMO_SUCCEEDED'
                      AND split_status = 'DEMO_SELLER_CREDITED')""",
            (int(_demo_payments_enabled()),),
        ).fetchone()["total"] or 0
    finally:
        conn.close()
    return render_template(
        "admin_marketplace_finance.html",
        sellers=sellers,
        orders=orders,
        payouts=payouts,
        commission_percent=commission_percent,
        commission_total=int(commission_total),
        demo_mode=_demo_payments_enabled(),
        master_account_configured=bool(
            current_app.config.get("XENDIT_MASTER_ACCOUNT_ID")
        ),
        is_superadmin=(
            session.get("user")
            == current_app.config.get("SUPERADMIN_USERNAME")
        ),
    )


@_admin_required
def reconcile_seller_account():
    raw_user_id = request.form.get("seller_user_id", "").strip()
    resolution = request.form.get("resolution", "").strip()
    try:
        seller_user_id = int(raw_user_id)
    except ValueError:
        flash("Choose a valid seller account to reconcile.", "danger")
        return redirect(url_for("admin_marketplace_finance"))

    conn = get_db()
    try:
        cur = conn.cursor()
        seller = cur.execute(
            """SELECT u.username, u.xendit_seller_account_id,
                      f.account_status
               FROM users u
               JOIN xendit_seller_finance f ON f.user_id = u.id
               WHERE u.id = ?""",
            (seller_user_id,),
        ).fetchone()
        if (
            not seller
            or seller["xendit_seller_account_id"]
            or seller["account_status"] != "CREATION_REQUIRES_RECONCILIATION"
        ):
            flash(
                "This seller is no longer in a reconcilable account-creation state.",
                "warning",
            )
            return redirect(url_for("admin_marketplace_finance"))

        if resolution == "link":
            account_id = request.form.get("xendit_account_id", "").strip()
            if (
                not account_id
                or len(account_id) > 128
                or any(character.isspace() for character in account_id)
            ):
                flash("Enter a valid Xendit Business ID.", "danger")
                return redirect(url_for("admin_marketplace_finance"))
            if request.form.get("confirm_test_mode_link") != "yes":
                flash(
                    "Confirm that this Business ID belongs to the seller in Xendit Test Mode.",
                    "danger",
                )
                return redirect(url_for("admin_marketplace_finance"))

            existing_link = cur.execute(
                "SELECT username FROM users "
                "WHERE xendit_seller_account_id = ? AND id <> ?",
                (account_id, seller_user_id),
            ).fetchone()
            if existing_link:
                flash(
                    "That Xendit Business ID is already linked to another user.",
                    "danger",
                )
                return redirect(url_for("admin_marketplace_finance"))

            cur.execute(
                """UPDATE users
                   SET xendit_seller_account_id = ?, role = 'seller'
                   WHERE id = ? AND xendit_seller_account_id IS NULL""",
                (account_id, seller_user_id),
            )
            if cur.rowcount != 1:
                flash("The seller account changed; refresh and reconcile again.", "warning")
                return redirect(url_for("admin_marketplace_finance"))
            cur.execute(
                """UPDATE xendit_seller_finance
                   SET account_status = 'LIVE', kyc_status = 'TEST_MODE',
                       account_mode = 'test', updated_at = ?
                   WHERE user_id = ?""",
                (_now(), seller_user_id),
            )
            conn.commit()
            flash(
                f"Test Mode Business ID linked to seller {seller['username']}. "
                "LIVE is not KYC approval.",
                "success",
            )
        elif resolution == "not_created":
            if request.form.get("confirm_no_account") != "yes":
                flash(
                    "Confirm that you checked Xendit Test Mode and no account exists.",
                    "danger",
                )
                return redirect(url_for("admin_marketplace_finance"))

            activity = cur.execute(
                """SELECT 1 FROM xendit_marketplace_payment_groups
                   WHERE seller_user_id = ?
                   UNION ALL
                   SELECT 1 FROM xendit_marketplace_payouts
                   WHERE seller_user_id = ?
                   LIMIT 1""",
                (seller_user_id, seller_user_id),
            ).fetchone()
            if activity:
                flash(
                    "This seller has payment or payout activity; the pending account "
                    "cannot be cleared automatically.",
                    "danger",
                )
                return redirect(url_for("admin_marketplace_finance"))

            cur.execute(
                """DELETE FROM xendit_seller_finance
                   WHERE user_id = ?
                     AND account_status = 'CREATION_REQUIRES_RECONCILIATION'""",
                (seller_user_id,),
            )
            if cur.rowcount != 1:
                flash("The seller account changed; refresh and reconcile again.", "warning")
                return redirect(url_for("admin_marketplace_finance"))
            conn.commit()
            flash(
                f"No-account confirmation recorded for {seller['username']}. "
                "The seller can retry setup and must re-enter the payout details.",
                "success",
            )
        else:
            flash("Choose a valid reconciliation action.", "danger")
    finally:
        conn.close()
    return redirect(url_for("admin_marketplace_finance"))


@_admin_required
def reset_seller_payout_profile():
    if session.get("user") != current_app.config.get("SUPERADMIN_USERNAME"):
        abort(403)

    raw_user_id = request.form.get("seller_user_id", "").strip()
    try:
        seller_user_id = int(raw_user_id)
    except ValueError:
        flash("Choose a valid seller account.", "danger")
        return redirect(url_for("admin_marketplace_finance"))

    if request.form.get("confirm_reset") != "yes":
        flash("Confirm that you want to remove the saved payout destination.", "danger")
        return redirect(url_for("admin_marketplace_finance"))

    conn = get_db()
    try:
        cur = conn.cursor()
        seller = cur.execute(
            """SELECT u.username, u.xendit_seller_account_id,
                      f.payout_details_ciphertext, f.account_status
               FROM users u
               JOIN xendit_seller_finance f ON f.user_id = u.id
               WHERE u.id = ?""",
            (seller_user_id,),
        ).fetchone()
        if not seller:
            flash(
                "This seller has no saved payout destination to remove.",
                "warning",
            )
            return redirect(url_for("admin_marketplace_finance"))

        if not seller["xendit_seller_account_id"]:
            if seller["account_status"] != "CREATION_FAILED":
                flash(
                    "Only a failed setup with no linked provider account can be cleared.",
                    "warning",
                )
                return redirect(url_for("admin_marketplace_finance"))

            activity = cur.execute(
                """SELECT 1 FROM xendit_marketplace_payment_groups
                   WHERE seller_user_id = ?
                   UNION ALL
                   SELECT 1 FROM xendit_marketplace_payouts
                   WHERE seller_user_id = ?
                   LIMIT 1""",
                (seller_user_id, seller_user_id),
            ).fetchone()
            if activity:
                flash(
                    "This seller has payment or payout activity; the failed setup "
                    "cannot be cleared.",
                    "danger",
                )
                return redirect(url_for("admin_marketplace_finance"))

            cur.execute(
                """DELETE FROM xendit_seller_finance
                   WHERE user_id = ? AND account_status = 'CREATION_FAILED'""",
                (seller_user_id,),
            )
            if cur.rowcount != 1:
                flash("The seller's setup changed; refresh and try again.", "warning")
                return redirect(url_for("admin_marketplace_finance"))
            conn.commit()
            flash(
                f"Cleared the failed setup for {seller['username']}. "
                "The seller can start onboarding again.",
                "success",
            )
            return redirect(url_for("admin_marketplace_finance"))

        if not seller["payout_details_ciphertext"]:
            flash(
                "This seller has no saved payout destination to remove.",
                "warning",
            )
            return redirect(url_for("admin_marketplace_finance"))

        cur.execute(
            """UPDATE xendit_seller_finance
               SET payout_details_ciphertext = '', payout_last4 = '',
                   updated_at = ?
               WHERE user_id = ? AND payout_details_ciphertext <> ''""",
            (_now(), seller_user_id),
        )
        if cur.rowcount != 1:
            flash("The seller's payout destination changed; refresh and try again.", "warning")
            return redirect(url_for("admin_marketplace_finance"))
        conn.commit()
        flash(
            f"Removed the saved payout destination for {seller['username']}. "
            "The linked seller account and payment history were preserved; "
            "the seller can enter a new destination in payout settings.",
            "success",
        )
    finally:
        conn.close()
    return redirect(url_for("admin_marketplace_finance"))


@_admin_required
def update_marketplace_commission():
    raw_percent = request.form.get("commission_percent", "").strip()
    try:
        commission = Decimal(raw_percent)
    except (InvalidOperation, ValueError):
        flash("Enter a valid commission percentage.", "danger")
        return redirect(url_for("admin_marketplace_finance"))
    if not commission.is_finite():
        flash("Enter a valid commission percentage.", "danger")
        return redirect(url_for("admin_marketplace_finance"))
    commission = commission.quantize(_CENT, rounding=ROUND_HALF_UP)
    if commission < 0 or commission >= 100:
        flash("Commission must be between 0 and 99.99 percent.", "danger")
        return redirect(url_for("admin_marketplace_finance"))

    split_rule_id = None
    if commission > 0:
        master_account_id = current_app.config.get("XENDIT_MASTER_ACCOUNT_ID", "")
        if not master_account_id:
            flash("Set XENDIT_MASTER_ACCOUNT_ID before enabling a commission split.", "danger")
            return redirect(url_for("admin_marketplace_finance"))
        try:
            secret_key = _require_sandbox_key()
            split_rule = create_split_rule(
                secret_key,
                {
                    "name": f"Agri-Direct platform commission {commission}%",
                    "description": "Sandbox marketplace commission routed to the master account",
                    "routes": [
                        {
                            "percent_amount": float(commission),
                            "currency": current_app.config["XENDIT_CURRENCY"],
                            "destination_account_id": master_account_id,
                            "reference_id": "platform-commission",
                        }
                    ],
                },
            )
            split_rule_id = split_rule.get("id")
            if not isinstance(split_rule_id, str) or not split_rule_id:
                raise XenditError(
                    "Xendit did not return a split-rule ID.", uncertain=True
                )
        except XenditError as error:
            current_app.logger.error("Unable to create Xendit sandbox split rule: %s", error)
            flash(
                "Xendit could not confirm the commission split rule. "
                "The existing commission setting was not changed.",
                "danger",
            )
            return redirect(url_for("admin_marketplace_finance"))

    conn = get_db()
    try:
        cur = conn.cursor()
        _save_setting(cur, "xendit_commission_percent", f"{commission:.2f}")
        if split_rule_id:
            _save_setting(cur, "xendit_split_rule_id", split_rule_id)
        else:
            cur.execute(
                "DELETE FROM app_settings WHERE setting_key = 'xendit_split_rule_id'"
            )
        conn.commit()
    finally:
        conn.close()
    flash("Commission setting updated for future sandbox checkouts.", "success")
    return redirect(url_for("admin_marketplace_finance"))


def _webhook_error(token_name):
    expected = current_app.config.get(token_name, "")
    if not expected:
        current_app.logger.error("%s is not configured", token_name)
        return "Webhook is not configured", 503
    if not verify_callback_token(
        request.headers.get("x-callback-token"),
        expected,
    ):
        return "Invalid callback token", 401
    return None


def xendit_split_webhook():
    error = _webhook_error("XENDIT_SPLIT_WEBHOOK_TOKEN")
    if error:
        return {"error": error[0]}, error[1]
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or payload.get("event") != "split.payment":
        return {"error": "Invalid split webhook payload"}, 400
    data = payload.get("data")
    if not isinstance(data, dict):
        return {"error": "Invalid split webhook data"}, 400

    payment_reference_id = data.get("payment_reference_id")
    payment_id = data.get("payment_id")
    if not isinstance(payment_reference_id, str) and not isinstance(payment_id, str):
        return {"error": "Split webhook is missing its payment reference"}, 400
    conn = get_db()
    try:
        cur = conn.cursor()
        group = cur.execute(
            """SELECT reference_id, seller_account_id, split_rule_id,
                      commission_amount_minor, split_status
               FROM xendit_marketplace_payment_groups
               WHERE reference_id = ? OR payment_id = ? LIMIT 1""",
            (
                payment_reference_id if isinstance(payment_reference_id, str) else "",
                payment_id if isinstance(payment_id, str) else "",
            ),
        ).fetchone()
        if not group:
            return {"status": "ignored"}, 200
        expected_master_id = current_app.config.get("XENDIT_MASTER_ACCOUNT_ID", "")
        split_status = str(data.get("status", "")).upper()
        event_valid = (
            data.get("split_rule_id") == group["split_rule_id"]
            and data.get("source_account_id") == group["seller_account_id"]
            and data.get("destination_account_id") == expected_master_id
            and split_status in {"COMPLETED", "FAILED"}
        )
        if event_valid and split_status == "COMPLETED":
            try:
                actual_minor = int(
                    (
                        Decimal(str(data.get("amount")))
                        * _MINOR_UNIT
                    ).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
                )
            except (InvalidOperation, TypeError, ValueError):
                event_valid = False
            else:
                event_valid = actual_minor == int(group["commission_amount_minor"])
        final_status = split_status if event_valid else "RECONCILIATION_REQUIRED"
        if group["split_status"] not in {"COMPLETED", "FAILED"}:
            cur.execute(
                """UPDATE xendit_marketplace_payment_groups
                   SET split_status = ?, payment_id = COALESCE(payment_id, ?),
                       updated_at = ? WHERE reference_id = ?""",
                (
                    final_status,
                    payment_id if isinstance(payment_id, str) else None,
                    _now(),
                    group["reference_id"],
                ),
            )
            conn.commit()
    finally:
        conn.close()
    if not event_valid:
        current_app.logger.error(
            "Rejected mismatched Xendit split notification for %s",
            group["reference_id"],
        )
        return {"error": "Split notification did not match the stored order"}, 400
    return {"status": "processed"}, 200


def xendit_payout_webhook():
    error = _webhook_error("XENDIT_PAYOUT_WEBHOOK_TOKEN")
    if error:
        return {"error": error[0]}, error[1]
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return {"error": "Invalid payout webhook payload"}, 400
    event_name = payload.get("event")
    if event_name not in {
        "v3_payout.succeeded",
        "v3_payout.failed",
        "v3_payout.reversed",
        "v3_payout.rejected",
        "v3_payout.pending_compliance",
    }:
        return {"status": "ignored"}, 200
    data = payload.get("data")
    if not isinstance(data, dict):
        return {"error": "Invalid payout webhook data"}, 400
    reference_id = data.get("reference_id")
    payout_id = data.get("payout_id")
    if not isinstance(reference_id, str) and not isinstance(payout_id, str):
        return {"error": "Payout webhook is missing its payout reference"}, 400

    status_map = {
        "v3_payout.succeeded": "SUCCEEDED",
        "v3_payout.failed": "FAILED",
        "v3_payout.reversed": "REVERSED",
        "v3_payout.rejected": "REJECTED",
        "v3_payout.pending_compliance": "PENDING_COMPLIANCE_ASSESSMENT",
    }
    conn = get_db()
    try:
        cur = conn.cursor()
        payout = cur.execute(
            """SELECT p.reference_id, p.payout_id, p.status,
                      u.xendit_seller_account_id
               FROM xendit_marketplace_payouts p
               JOIN users u ON u.id = p.seller_user_id
               WHERE p.reference_id = ? OR p.payout_id = ? LIMIT 1""",
            (
                reference_id if isinstance(reference_id, str) else "",
                payout_id if isinstance(payout_id, str) else "",
            ),
        ).fetchone()
        if not payout:
            return {"status": "ignored"}, 200
        business_id = payload.get("business_id") or data.get("business_id")
        if business_id != payout["xendit_seller_account_id"]:
            return {"error": "Payout webhook account did not match"}, 400
        next_status = status_map[event_name]
        current_status = payout["status"]
        if (
            current_status
            in {"FAILED", "REJECTED", "REVERSED", "CANCELLED", "EXPIRED"}
            or (
                current_status == "SUCCEEDED"
                and next_status not in {"SUCCEEDED", "REVERSED"}
            )
        ) and current_status != next_status:
            return {"status": "stale_event_ignored"}, 200
        cur.execute(
            """UPDATE xendit_marketplace_payouts
               SET payout_id = COALESCE(payout_id, ?), status = ?,
                   failure_code = ?, updated_at = ?
               WHERE reference_id = ?""",
            (
                payout_id if isinstance(payout_id, str) else None,
                next_status,
                data.get("failure_code"),
                _now(),
                payout["reference_id"],
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {"status": "processed"}, 200


def xendit_account_verification_webhook():
    error = _webhook_error("XENDIT_ACCOUNT_WEBHOOK_TOKEN")
    if error:
        return {"error": error[0]}, error[1]
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or payload.get("event") != "account.verification":
        return {"error": "Invalid account verification webhook payload"}, 400
    master_account_id = current_app.config.get("XENDIT_MASTER_ACCOUNT_ID", "")
    if not master_account_id:
        return {"error": "XENDIT_MASTER_ACCOUNT_ID is not configured"}, 503
    if payload.get("business_id") != master_account_id:
        return {"error": "Account verification webhook account did not match"}, 400
    data = payload.get("data")
    kyc = data.get("kyc") if isinstance(data, dict) else None
    account_id = data.get("id") if isinstance(data, dict) else None
    status = kyc.get("status") if isinstance(kyc, dict) else None
    if not isinstance(account_id, str) or status not in {
        "VERIFICATION_IN_PROGRESS",
        "PASSED",
        "AWAITING_RESUBMISSION",
        "FAILED",
    }:
        return {"error": "Invalid account verification status"}, 400
    conn = get_db()
    try:
        cur = conn.cursor()
        cur.execute(
            """UPDATE xendit_seller_finance SET kyc_status = ?, updated_at = ?
               WHERE user_id = (
                   SELECT id FROM users WHERE xendit_seller_account_id = ?
               )""",
            (status, _now(), account_id),
        )
        matched = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return {"status": "processed" if matched else "ignored"}, 200


def register(application):
    application.add_url_rule(
        "/marketplace/seller/onboarding",
        endpoint="seller_payment_onboarding",
        view_func=seller_payment_onboarding,
        methods=["GET", "POST"],
    )
    application.add_url_rule(
        "/marketplace/seller/earnings",
        endpoint="seller_earnings",
        view_func=seller_earnings,
        methods=["GET"],
    )
    application.add_url_rule(
        "/marketplace/seller/payout",
        endpoint="request_seller_payout",
        view_func=request_seller_payout,
        methods=["POST"],
    )
    application.add_url_rule(
        "/admin/marketplace-finance",
        endpoint="admin_marketplace_finance",
        view_func=admin_marketplace_finance,
        methods=["GET"],
    )
    application.add_url_rule(
        "/admin/marketplace-finance/commission",
        endpoint="update_marketplace_commission",
        view_func=update_marketplace_commission,
        methods=["POST"],
    )
    application.add_url_rule(
        "/admin/marketplace-finance/reconcile",
        endpoint="reconcile_seller_account",
        view_func=reconcile_seller_account,
        methods=["POST"],
    )
    application.add_url_rule(
        "/admin/marketplace-finance/seller-payout-profile/reset",
        endpoint="reset_seller_payout_profile",
        view_func=reset_seller_payout_profile,
        methods=["POST"],
    )
    application.add_url_rule(
        "/xendit/split-webhook",
        endpoint="xendit_split_webhook",
        view_func=xendit_split_webhook,
        methods=["POST"],
    )
    application.add_url_rule(
        "/xendit/payout-webhook",
        endpoint="xendit_payout_webhook",
        view_func=xendit_payout_webhook,
        methods=["POST"],
    )
    application.add_url_rule(
        "/xendit/account-verification-webhook",
        endpoint="xendit_account_verification_webhook",
        view_func=xendit_account_verification_webhook,
        methods=["POST"],
    )


__all__ = [
    "admin_marketplace_finance",
    "register",
    "reset_seller_payout_profile",
    "request_seller_payout",
    "seller_earnings",
    "seller_payment_onboarding",
    "update_marketplace_commission",
    "xendit_account_verification_webhook",
    "xendit_payout_webhook",
    "xendit_split_webhook",
]
