"""Shared validation and response helpers for API routes."""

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
