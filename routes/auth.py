"""Authentication routes and decorators for Customer App and Owner Console."""

from functools import wraps
from flask import Blueprint, g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from models import Customer, db, get_or_create_settings
from routes.utils import json_error, normalize_phone, normalize_pin

auth_bp = Blueprint("auth", __name__)


def customer_required(fn):
    """Protect read-only customer API endpoints."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        customer_id = session.get("customer_id")
        if not customer_id:
            return json_error("Please login to continue.", 401)
        customer = db.session.get(Customer, customer_id)
        if customer is None:
            session.pop("customer_id", None)
            return json_error("Session expired. Please login again.", 401)
        g.customer = customer
        return fn(*args, **kwargs)

    return wrapper


def owner_required(fn):
    """Protect owner console API endpoints."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if session.get("owner_authenticated") is not True:
            return json_error("Owner login required.", 401)
        return fn(*args, **kwargs)

    return wrapper


@auth_bp.get("/api/customer/me")
def customer_me():
    """Return current customer session status and public business info."""
    settings = get_or_create_settings()
    customer_id = session.get("customer_id")
    customer = db.session.get(Customer, customer_id) if customer_id else None
    if customer is None and customer_id:
        session.pop("customer_id", None)

    return jsonify(
        {
            "ok": True,
            "authenticated": customer is not None,
            "customer": customer.to_dict() if customer else None,
            "business": settings.to_public_dict(),
        }
    )


@auth_bp.post("/api/customer/signup")
def customer_signup():
    """Register a new customer with Full Name, 10-digit Phone, and 4-digit PIN."""
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    if len(name) < 2:
        return json_error("Please enter your full name (at least 2 characters).")

    phone, phone_err = normalize_phone(data.get("phone"))
    if phone_err:
        return json_error(phone_err)

    pin, pin_err = normalize_pin(data.get("pin"))
    if pin_err:
        return json_error(pin_err)

    existing = Customer.query.filter_by(phone=phone).first()
    if existing is not None:
        return json_error("This phone number is already registered. Please login instead.", 409)

    customer = Customer(
        name=name[:120],
        phone=phone,
        pin_hash=generate_password_hash(pin),
    )
    db.session.add(customer)
    db.session.commit()

    session.permanent = True
    session["customer_id"] = customer.id
    settings = get_or_create_settings()

    return (
        jsonify(
            {
                "ok": True,
                "customer": customer.to_dict(),
                "business": settings.to_public_dict(),
            }
        ),
        201,
    )


@auth_bp.post("/api/customer/login")
def customer_login():
    """Login a returning customer using 10-digit Phone + 4-digit PIN."""
    data = request.get_json(silent=True) or {}
    phone, phone_err = normalize_phone(data.get("phone"))
    if phone_err:
        return json_error(phone_err)

    pin, pin_err = normalize_pin(data.get("pin"))
    if pin_err:
        return json_error(pin_err)

    customer = Customer.query.filter_by(phone=phone).first()
    if customer is None or not check_password_hash(customer.pin_hash, pin):
        return json_error("Incorrect phone number or 4-digit PIN.", 401)

    session.permanent = True
    session["customer_id"] = customer.id
    settings = get_or_create_settings()

    return jsonify(
        {
            "ok": True,
            "customer": customer.to_dict(),
            "business": settings.to_public_dict(),
        }
    )


@auth_bp.post("/api/customer/logout")
def customer_logout():
    """Clear only the customer session cookie key."""
    session.pop("customer_id", None)
    return jsonify({"ok": True})


@auth_bp.get("/api/owner/me")
def owner_me():
    """Return owner session status and business settings."""
    settings = get_or_create_settings()
    authenticated = session.get("owner_authenticated") is True
    return jsonify(
        {
            "ok": True,
            "authenticated": authenticated,
            "business": settings.to_owner_dict() if authenticated else settings.to_public_dict(),
        }
    )


@auth_bp.post("/api/owner/login")
def owner_login():
    """Authenticate owner with username and PIN/password."""
    data = request.get_json(silent=True) or {}
    settings = get_or_create_settings()

    username = str(data.get("username") or settings.owner_username).strip()
    pin = str(data.get("pin") or data.get("password") or "").strip()

    if not pin:
        return json_error("Please enter your Owner PIN or password.")

    if username.lower() != settings.owner_username.lower():
        return json_error("Invalid owner username or PIN.", 401)

    if not check_password_hash(settings.owner_pin_hash, pin):
        return json_error("Invalid owner username or PIN.", 401)

    session.permanent = True
    session["owner_authenticated"] = True

    return jsonify(
        {
            "ok": True,
            "business": settings.to_owner_dict(),
        }
    )


@auth_bp.post("/api/owner/logout")
def owner_logout():
    """Clear only the owner authentication key."""
    session.pop("owner_authenticated", None)
    return jsonify({"ok": True})
