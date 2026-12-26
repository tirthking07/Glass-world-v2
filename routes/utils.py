"""Shared validation and response helpers for API routes."""

import hashlib
import re
from flask import jsonify


def json_error(message: str, status: int = 400):
    """Return a consistent JSON error payload."""
    return jsonify({"ok": False, "error": message}), status


def normalize_phone(raw_phone: str | None) -> tuple[str | None, str | None]:
    """Normalize Indian 10-digit mobile numbers and validate format."""
    digits = re.sub(r"\D", "", str(raw_phone or ""))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]

    if len(digits) != 10:
        return None, "Please enter a valid 10-digit phone number."
    return digits, None


def normalize_pin(raw_pin: str | None, allow_empty: bool = False) -> tuple[str | None, str | None]:
    """Validate that a customer PIN is exactly 4 numeric digits."""
    pin = str(raw_pin or "").strip()
    if not pin and allow_empty:
        return "", None
    if len(pin) != 4 or not pin.isdigit():
        return None, "PIN must be exactly 4 digits (0-9)."
    return pin, None


def normalize_aadhaar_last4(raw_last4: str | None) -> tuple[str | None, str | None]:
    """Validate that Aadhaar reference contains exactly 4 ASCII digits."""
    raw = str(raw_last4 or "").strip()
    if not raw:
        return None, "Please enter the last 4 digits of your Aadhaar number."
    cleaned = re.sub(r"[\s-]", "", raw)
    if len(cleaned) == 12 and cleaned.isdigit():
        return None, "For your privacy, please enter only the last 4 digits here or switch to Full 12-Digit (Hashed) mode."
    if not re.fullmatch(r"[0-9]{4}", cleaned):
        return None, "Last 4 digits must be exactly 4 numeric digits (0-9)."
    return cleaned, None


def normalize_aadhaar_number(raw_number: str | None) -> tuple[str | None, str | None]:
    """Validate a 12-digit Aadhaar format without ever storing or echoing the raw number."""
    raw = str(raw_number or "").strip()
    if not raw:
        return None, "Please enter a valid 12-digit Aadhaar number."
    cleaned = re.sub(r"[\s-]", "", raw)
    if not re.fullmatch(r"[0-9]{12}", cleaned):
        return None, "Aadhaar number must be exactly 12 numeric digits."
    if cleaned[0] in ("0", "1"):
        return None, "Invalid Aadhaar number format. It cannot start with 0 or 1."
    if len(set(cleaned)) == 1:
        return None, "Invalid Aadhaar number. Repeated identical digits are not allowed."
    if cleaned in ("012345678901", "123456789012", "987654321098"):
        return None, "Invalid Aadhaar number. Sequential test numbers are not allowed."
    return cleaned, None


def hash_aadhaar(digits: str, secret_key: str) -> str:
    """Compute a salted SHA-256 hex digest of a 12-digit Aadhaar number."""
    salt = str(secret_key or "").encode("utf-8")
    payload = b"aadhaar-v1:" + salt + b":" + digits.encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
