"""Read-only Customer App API endpoints."""

from decimal import Decimal
from urllib.parse import quote
from flask import Blueprint, g, jsonify

from models import (
    Order,
    build_customer_ledger,
    get_or_create_settings,
    serialize_payments_with_balance,
    to_decimal,
)
from routes.auth import customer_required

customer_bp = Blueprint("customer_api", __name__)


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
            "orders": [o.to_dict(include_customer=False) for o in orders],
            "payments": payments,
            "ledger": ledger,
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
