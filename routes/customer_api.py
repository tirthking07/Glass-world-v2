"""Customer App API endpoints (orders, filters, ledger, and privacy-safe Aadhaar verification)."""

from decimal import Decimal
from urllib.parse import quote
from flask import Blueprint, current_app, g, jsonify, request

from models import (
    Order,
    build_customer_ledger,
    db,
    get_or_create_settings,
    serialize_payments_with_balance,
    to_decimal,
)
from routes.auth import customer_required
from routes.utils import (
    hash_aadhaar,
    json_error,
    normalize_aadhaar_last4,
    normalize_aadhaar_number,
)

customer_bp = Blueprint("customer_api", __name__)

ORDER_STATUS_FILTER_GROUPS = {
    "placed": {"placed", "order received"},
    "order received": {"placed", "order received"},
    "preparation": {"preparation", "preparing", "in progress"},
    "in progress": {"preparation", "preparing", "in progress"},
    "completed": {"completed", "ready"},
    "ready": {"completed", "ready"},
    "delivered": {"delivered"},
}


def _filter_customer_orders(orders: list[Order], raw_status: str = "", raw_payment_status: str = "") -> list[Order]:
    """Filter orders case-insensitively by workflow status and payment status."""
    status_key = (raw_status or "").strip().lower()
    payment_key = (raw_payment_status or "").strip().lower()

    allowed_statuses = None
    if status_key and status_key != "all":
        allowed_statuses = ORDER_STATUS_FILTER_GROUPS.get(status_key, {status_key})

    filtered = []
    for order in orders:
        if allowed_statuses is not None:
            actual_status = (order.status or "").strip().lower()
            if actual_status not in allowed_statuses:
                continue

        if payment_key and payment_key != "all":
            is_paid = to_decimal(order.due_amount) <= Decimal("0.00")
            if payment_key == "paid" and not is_paid:
                continue
            if payment_key in ("pending", "unpaid", "pending / unpaid", "pending_unpaid", "due") and is_paid:
                continue

        filtered.append(order)
    return filtered


@customer_bp.get("/api/customer/dashboard")
@customer_required
def customer_dashboard():
    """Return read-only orders, 3-number payment summary, UPI deep link, and ledger."""
    customer = g.customer
    settings = get_or_create_settings()

    orders = (
        Order.query.filter_by(customer_id=customer.id)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .all()
    )

    summary, ledger = build_customer_ledger(orders)
    pending_due = to_decimal(summary["pending_due"])

    upi_link = ""
    if pending_due > Decimal("0.00") and settings.upi_id:
        upi_link = (
            f"upi://pay?pa={quote(settings.upi_id)}"
            f"&pn={quote(settings.business_name)}"
            f"&am={pending_due:.2f}"
            f"&cu=INR"
            f"&tn={quote(f'Payment - {customer.name}')}"
        )

    payments = serialize_payments_with_balance(orders)
    filtered_orders = _filter_customer_orders(
        orders,
        request.args.get("status", ""),
        request.args.get("payment_status", ""),
    )

    return jsonify(
        {
            "ok": True,
            "customer": customer.to_dict(),
            "business": settings.to_public_dict(),
            "summary": {
                "total_bill": summary["total_billed"],
                "total_billed": summary["total_billed"],
                "total_paid": summary["total_paid"],
                "pending_due": summary["pending_due"],
                "order_count": summary["order_count"],
            },
            "upi_link": upi_link,
            "orders": [o.to_dict(include_customer=False) for o in filtered_orders],
            "total_orders_count": len(orders),
            "filtered_orders_count": len(filtered_orders),
            "payments": payments,
            "ledger": ledger,
        }
    )


@customer_bp.get("/api/customer/orders")
@customer_required
def customer_orders():
    """Return customer's orders with optional case-insensitive status & payment filters."""
    customer = g.customer
    all_orders = (
        Order.query.filter_by(customer_id=customer.id)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .all()
    )
    filtered_orders = _filter_customer_orders(
        all_orders,
        request.args.get("status", ""),
        request.args.get("payment_status", ""),
    )
    return jsonify(
        {
            "ok": True,
            "orders": [o.to_dict(include_customer=False) for o in filtered_orders],
            "total_count": len(all_orders),
            "filtered_count": len(filtered_orders),
        }
    )


@customer_bp.post("/api/customer/aadhaar")
@customer_required
def customer_submit_aadhaar():
    """Save privacy-safe Aadhaar reference (last 4 digits or salted SHA-256 hash only)."""
    customer = g.customer
    data = request.get_json(silent=True) or {}

    if data.get("consent") is not True:
        return json_error("Please confirm your consent before submitting Aadhaar verification.")

    mode = str(data.get("mode") or "").strip().lower()
    raw_full = data.get("aadhaar_number")
    raw_last4 = data.get("aadhaar_last4")

    if not mode:
        mode = "full" if str(raw_full or "").strip() else "last4"

    if mode == "full":
        digits, err = normalize_aadhaar_number(raw_full)
        if err:
            return json_error(err)
        customer.aadhaar_last4 = digits[-4:]
        customer.aadhaar_hash = hash_aadhaar(digits, current_app.config.get("SECRET_KEY", ""))
    elif mode == "last4":
        last4, err = normalize_aadhaar_last4(raw_last4)
        if err:
            return json_error(err)
        customer.aadhaar_last4 = last4
        customer.aadhaar_hash = None
    else:
        return json_error("Invalid verification mode. Choose 'last4' or 'full'.")

    customer.aadhaar_status = "pending_review"
    customer.aadhaar_verified_at = None
    db.session.commit()

    return jsonify(
        {
            "ok": True,
            "customer": customer.to_dict(),
            "message": "Verification details submitted for owner review.",
        }
    )


@customer_bp.get("/api/customer/ledger")
@customer_required
def customer_ledger():
    """Return chronological running debit/credit ledger for the logged-in customer."""
    customer = g.customer
    settings = get_or_create_settings()
    orders = (
        Order.query.filter_by(customer_id=customer.id)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .all()
    )
    summary, ledger = build_customer_ledger(orders)

    return jsonify(
        {
            "ok": True,
            "customer": customer.to_dict(),
            "business": settings.to_public_dict(),
            "summary": summary,
            "ledger": ledger,
        }
    )
