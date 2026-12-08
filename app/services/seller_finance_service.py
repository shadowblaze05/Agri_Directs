"""Helpers for seller payout data that must remain encrypted at rest."""

import json

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app


def _cipher():
    key = current_app.config.get("SELLER_PAYOUT_ENCRYPTION_KEY", "")
    if not key:
        raise RuntimeError(
            "Seller payouts are not configured. Set SELLER_PAYOUT_ENCRYPTION_KEY."
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as error:
        raise RuntimeError(
            "SELLER_PAYOUT_ENCRYPTION_KEY must be a valid Fernet key."
        ) from error


def encrypt_payout_details(details):
    serialized = json.dumps(details, separators=(",", ":"), sort_keys=True)
    return _cipher().encrypt(serialized.encode("utf-8")).decode("ascii")


def decrypt_payout_details(ciphertext):
    try:
        plaintext = _cipher().decrypt(ciphertext.encode("ascii"))
        result = json.loads(plaintext.decode("utf-8"))
    except (InvalidToken, UnicodeEncodeError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError("Stored seller payout details could not be decrypted.") from error
    if not isinstance(result, dict):
        raise RuntimeError("Stored seller payout details are invalid.")
    return result
