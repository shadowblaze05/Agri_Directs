import hmac
import json
from urllib.parse import urlparse

import requests


def _validation_diagnostics(result):
    if not isinstance(result, dict):
        return ""

    details = {}
    error_code = result.get("error_code")
    if isinstance(error_code, str):
        details["error_code"] = error_code[:100]

    message = result.get("message")
    if isinstance(message, str):
        details["message"] = message[:300]

    errors = result.get("errors")
    invalid_fields = []
    if isinstance(errors, list):
        for error in errors[:20]:
            if not isinstance(error, dict):
                continue
            field = next(
                (
                    error[key]
                    for key in ("field", "path", "parameter", "param")
                    if isinstance(error.get(key), str)
                ),
                None,
            )
            if field:
                invalid_fields.append(field[:200])
    elif isinstance(errors, dict):
        invalid_fields = [str(field)[:200] for field in list(errors)[:20]]

    if invalid_fields:
        details["invalid_fields"] = invalid_fields

    if not details:
        return ""
    return json.dumps(details, ensure_ascii=True, separators=(",", ":"))


class XenditError(RuntimeError):
    """Raised when Xendit cannot create a usable payment session."""

    def __init__(self, message, *, uncertain=False, response_status=None):
        super().__init__(message)
        self.uncertain = uncertain
        self.response_status = response_status


def _require_test_key(secret_key):
    if not isinstance(secret_key, str) or not secret_key.startswith("xnd_development_"):
        raise XenditError(
            "This integration only permits Xendit Test Mode keys "
            "(xnd_development_...)."
        )


def _request(secret_key, method, path, *, payload=None, headers=None, params=None):
    _require_test_key(secret_key)
    request_headers = dict(headers or {})
    try:
        response = getattr(requests, method.lower())(
            f"https://api.xendit.co{path}",
            auth=(secret_key, ""),
            headers=request_headers,
            params=params,
            json=payload,
            timeout=20,
        )
    except requests.RequestException as error:
        raise XenditError(
            "Could not reach Xendit.", uncertain=method.upper() != "GET"
        ) from error

    try:
        result = response.json()
    except ValueError as error:
        raise XenditError(
            "Xendit returned an unreadable response.",
            uncertain=method.upper() != "GET" and response.status_code < 400,
            response_status=response.status_code,
        ) from error

    if response.status_code not in {200, 201}:
        error_code = result.get("error_code") if isinstance(result, dict) else None
        detail = f" ({error_code})" if error_code else ""
        diagnostics = _validation_diagnostics(result)
        if diagnostics:
            detail = f"{detail} diagnostics={diagnostics}"
        raise XenditError(
            f"Xendit rejected the request with HTTP {response.status_code}{detail}.",
            response_status=response.status_code,
        )
    if not isinstance(result, dict):
        raise XenditError(
            "Xendit returned an invalid response.",
            uncertain=method.upper() != "GET",
            response_status=response.status_code,
        )
    return result


def create_payment_session(secret_key, payload):
    if not secret_key:
        raise XenditError("Xendit is not configured. Set XENDIT_SECRET_KEY.")
    _require_test_key(secret_key)

    try:
        response = requests.post(
            "https://api.xendit.co/sessions",
            auth=(secret_key, ""),
            json=payload,
            timeout=20,
        )
    except requests.RequestException as error:
        raise XenditError("Could not reach Xendit to create a payment session.") from error

    try:
        result = response.json()
    except ValueError as error:
        raise XenditError("Xendit returned an unreadable payment-session response.") from error

    if response.status_code not in {200, 201}:
        error_code = result.get("error_code") if isinstance(result, dict) else None
        detail = f" ({error_code})" if error_code else ""
        diagnostics = _validation_diagnostics(result)
        if diagnostics:
            detail = f"{detail} diagnostics={diagnostics}"
        raise XenditError(
            f"Xendit rejected the payment-session request with HTTP "
            f"{response.status_code}{detail}."
        )

    if not isinstance(result, dict):
        raise XenditError("Xendit returned an invalid payment-session response.")

    session_id = result.get("payment_session_id")
    checkout_url = result.get("payment_link_url")
    if (
        not isinstance(session_id, str)
        or not session_id
        or not isinstance(checkout_url, str)
    ):
        raise XenditError(
            "Xendit did not return a valid hosted checkout link.",
            uncertain=True,
        )

    parsed_url = urlparse(checkout_url)
    if parsed_url.scheme != "https" or not parsed_url.netloc:
        raise XenditError(
            "Xendit did not return a valid hosted checkout link.",
            uncertain=True,
        )

    return result


def create_seller_subaccount(secret_key, name, email, country):
    return _request(
        secret_key,
        "POST",
        "/v3/accounts",
        payload={
            "name": name,
            "email": email,
            "identity": {
                "country_of_incorporation": country,
                "entity_type": "CORPORATION",
            },
        },
    )


def create_split_rule(secret_key, payload):
    return _request(secret_key, "POST", "/split_rules", payload=payload)


def create_payment_request(
    secret_key, payload, seller_account_id=None, split_rule_id=None
):
    headers = {"api-version": "2024-11-11"}
    if seller_account_id:
        headers["for-user-id"] = seller_account_id
    if split_rule_id:
        headers["with-split-rule"] = split_rule_id
    result = _request(
        secret_key,
        "POST",
        "/v3/payment_requests",
        payload=payload,
        headers=headers,
    )
    request_id = result.get("payment_request_id")
    if not isinstance(request_id, str) or not request_id:
        raise XenditError(
            "Xendit did not return a payment request ID.", uncertain=True
        )

    action_url = None
    for action in result.get("actions", []):
        if (
            isinstance(action, dict)
            and action.get("type") == "REDIRECT_CUSTOMER"
            and isinstance(action.get("value"), str)
        ):
            parsed_url = urlparse(action["value"])
            if parsed_url.scheme == "https" and parsed_url.netloc:
                action_url = action["value"]
                break
    if not action_url:
        raise XenditError(
            "Xendit did not return a valid hosted payment action.",
            uncertain=True,
        )
    return result, action_url


def get_payment_request(secret_key, payment_request_id, seller_account_id=None):
    headers = {"api-version": "2024-11-11"}
    if seller_account_id:
        headers["for-user-id"] = seller_account_id
    return _request(
        secret_key,
        "GET",
        f"/v3/payment_requests/{payment_request_id}",
        headers=headers,
    )


def cancel_payment_request(secret_key, payment_request_id, seller_account_id=None):
    headers = {"api-version": "2024-11-11"}
    if seller_account_id:
        headers["for-user-id"] = seller_account_id
    return _request(
        secret_key,
        "POST",
        f"/v3/payment_requests/{payment_request_id}/cancel",
        headers=headers,
    )


def get_subaccount_balance(secret_key, seller_account_id, currency):
    result = _request(
        secret_key,
        "GET",
        "/balance",
        headers={"for-user-id": seller_account_id},
        params={"account_type": "CASH", "currency": currency},
    )
    balance = result.get("balance")
    if not isinstance(balance, (int, float)) or balance < 0:
        raise XenditError("Xendit returned an invalid sub-account balance.")
    return balance


def create_subaccount_payout(
    secret_key, seller_account_id, payload, idempotency_key
):
    return _request(
        secret_key,
        "POST",
        "/v3/payouts",
        payload=payload,
        headers={
            "api-version": "2025-09-01",
            "idempotency-key": idempotency_key,
            "for-user-id": seller_account_id,
        },
    )


def verify_callback_token(provided_token, expected_token):
    if not isinstance(provided_token, str) or not isinstance(expected_token, str):
        return False
    if not provided_token or not expected_token:
        return False
    return hmac.compare_digest(
        provided_token.encode("utf-8"),
        expected_token.encode("utf-8"),
    )
