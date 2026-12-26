"""Owner Console API endpoints for managing customers, orders, payments, and settings."""

from datetime import date, datetime
from decimal import Decimal
import json
from flask import Blueprint, jsonify, request
from werkzeug.security import generate_password_hash

from models import (
    ORDER_CATEGORIES,
    ORDER_STATUSES,
    PAYMENT_MODES,
    Customer,
    Order,
    Payment,
    build_customer_ledger,
    db,
    generate_next_order_number,
    get_or_create_settings,
    ist_today,
    serialize_payments_with_balance,
    to_decimal,
    utcnow_naive,
)
from routes.auth import owner_required
from routes.utils import json_error, normalize_phone, normalize_pin

owner_bp = Blueprint("owner_api", __name__)


def _parse_amount(raw_value, field_name: str, allow_zero: bool = False) -> tuple[Decimal | None, str | None]:
    """Parse and validate non-negative/positive monetary amounts."""
    if raw_value is None or str(raw_value).strip() == "":
        if allow_zero:
            return Decimal("0.00"), None
        return None, f"{field_name} is required."
    try:
        amount = to_decimal(raw_value)
    except Exception:
        return None, f"{field_name} must be a valid number."
    if allow_zero and amount < Decimal("0.00"):
        return None, f"{field_name} cannot be negative."
    if not allow_zero and amount <= Decimal("0.00"):
        return None, f"{field_name} must be greater than zero."
    return amount, None


def _parse_payment_datetime(raw_date: str | None) -> datetime:
    """Parse YYYY-MM-DD date string or return current UTC timestamp."""
    if not raw_date:
        return utcnow_naive()
    text = str(raw_date).strip()
    now = utcnow_naive()
    if text == now.strftime("%Y-%m-%d"):
        return now
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d")
        return parsed.replace(hour=12, minute=0, second=0)
    except ValueError:
        return now


def _recalculate_order_totals(order: Order) -> None:
    """Recompute order paid_amount and due_amount directly from payment records."""
    paid = sum((to_decimal(p.amount) for p in order.payments), Decimal("0.00"))
    total = to_decimal(order.total_amount)
    order.paid_amount = paid
    order.due_amount = max(Decimal("0.00"), total - paid)
    order.updated_at = utcnow_naive()


def _create_customer_record(name: str, phone: str, raw_pin: str | None) -> tuple[Customer | None, str | None, str | None]:
    """Create a new customer with optional 4-digit PIN (defaults to last 4 digits of phone)."""
    clean_name = name.strip()
    if len(clean_name) < 2:
        return None, None, "Customer name must be at least 2 characters."

    clean_phone, phone_err = normalize_phone(phone)
    if phone_err:
        return None, None, phone_err

    if Customer.query.filter_by(phone=clean_phone).first() is not None:
        return None, None, "A customer with this phone number already exists."

    pin, pin_err = normalize_pin(raw_pin, allow_empty=True)
    if pin_err:
        return None, None, pin_err

    assigned_pin = pin or clean_phone[-4:]
    customer = Customer(
        name=clean_name[:120],
        phone=clean_phone,
        pin_hash=generate_password_hash(assigned_pin),
    )
    db.session.add(customer)
    db.session.flush()
    return customer, assigned_pin, None


def _build_customer_summaries(customers: list[Customer]) -> list[dict]:
    """Serialize customers with aggregated billing totals."""
    result = []
    for c in customers:
        total_billed = sum((to_decimal(o.total_amount) for o in c.orders), Decimal("0.00"))
        total_paid = sum((to_decimal(o.paid_amount) for o in c.orders), Decimal("0.00"))
        pending_due = sum((to_decimal(o.due_amount) for o in c.orders), Decimal("0.00"))
        row = c.to_dict()
        row.update(
            {
                "order_count": len(c.orders),
                "total_billed": float(total_billed),
                "total_paid": float(total_paid),
                "pending_due": float(pending_due),
            }
        )
        result.append(row)
    return result


@owner_bp.get("/api/owner/dashboard")
@owner_required
def owner_dashboard():
    """Return owner summary cards, orders, customers, recent payments, and settings."""
    settings = get_or_create_settings()
    orders = Order.query.order_by(Order.created_at.desc(), Order.id.desc()).all()
    customers = Customer.query.order_by(Customer.name.asc(), Customer.id.desc()).all()

    active_orders = sum(1 for o in orders if o.status != "Delivered")
    ready_orders = sum(1 for o in orders if o.status == "Ready")
    total_collected = sum((to_decimal(o.paid_amount) for o in orders), Decimal("0.00"))
    total_pending_due = sum((to_decimal(o.due_amount) for o in orders), Decimal("0.00"))

    all_payments = serialize_payments_with_balance(orders)[:60]

    return jsonify(
        {
            "ok": True,
            "summary": {
                "active_orders": active_orders,
                "ready_orders": ready_orders,
                "total_collected": float(total_collected),
                "total_pending_due": float(total_pending_due),
                "total_orders": len(orders),
                "total_customers": len(customers),
            },
            "next_order_number": generate_next_order_number(),
            "categories": ORDER_CATEGORIES,
            "orders": [o.to_dict(include_customer=True) for o in orders],
            "customers": _build_customer_summaries(customers),
            "payments": all_payments,
            "settings": settings.to_owner_dict(),
        }
    )


@owner_bp.post("/api/owner/customers")
@owner_required
def owner_create_customer():
    """Add a new customer from the owner console."""
    data = request.get_json(silent=True) or {}
    customer, assigned_pin, err = _create_customer_record(
        str(data.get("name") or ""),
        str(data.get("phone") or ""),
        data.get("pin"),
    )
    if err:
        db.session.rollback()
        return json_error(err, 409 if "already exists" in err else 400)

    db.session.commit()
    payload = customer.to_dict()
    payload.update({"order_count": 0, "total_billed": 0.0, "total_paid": 0.0, "pending_due": 0.0})
    return jsonify({"ok": True, "customer": payload, "assigned_pin": assigned_pin}), 201


@owner_bp.post("/api/owner/customers/<int:customer_id>/reset-pin")
@owner_required
def owner_reset_customer_pin(customer_id: int):
    """Reset a customer's 4-digit PIN when they forget it."""
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        return json_error("Customer not found.", 404)

    data = request.get_json(silent=True) or {}
    pin, pin_err = normalize_pin(data.get("pin"))
    if pin_err:
        return json_error(pin_err)

    customer.pin_hash = generate_password_hash(pin)
    db.session.commit()
    return jsonify({"ok": True, "message": f"PIN updated for {customer.name}."})


@owner_bp.patch("/api/owner/customers/<int:customer_id>/aadhaar")
@owner_required
def owner_review_customer_aadhaar(customer_id: int):
    """Mark a customer's Aadhaar verification as Verified or Reject / Needs Re-check."""
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        return json_error("Customer not found.", 404)

    data = request.get_json(silent=True) or {}
    action = str(data.get("action") or data.get("status") or "").strip().lower()

    if action in ("verify", "verified"):
        if not (customer.aadhaar_last4 or customer.aadhaar_hash):
            return json_error("Customer has not submitted Aadhaar verification details yet.")
        customer.aadhaar_status = "verified"
        customer.aadhaar_verified_at = utcnow_naive()
        message = f"Aadhaar marked Verified for {customer.name}."
    elif action in ("reject", "unverified", "recheck", "needs_recheck"):
        customer.aadhaar_status = "unverified"
        customer.aadhaar_verified_at = None
        if data.get("clear") is True:
            customer.aadhaar_last4 = None
            customer.aadhaar_hash = None
        message = f"Aadhaar marked for re-check for {customer.name}."
    else:
        return json_error("Invalid action. Use 'verify' or 'reject'.")

    db.session.commit()
    return jsonify({"ok": True, "customer": customer.to_dict(), "message": message})


@owner_bp.get("/api/owner/customers/<int:customer_id>/ledger")
@owner_required
def owner_customer_ledger(customer_id: int):
    """Return a customer's full running debit/credit ledger for the owner console."""
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        return json_error("Customer not found.", 404)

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


def _parse_qty(raw_qty) -> tuple[int | None, str | None]:
    """Validate positive integer item quantity."""
    if raw_qty is None or str(raw_qty).strip() == "":
        return 1, None
    try:
        qty = int(raw_qty)
    except (TypeError, ValueError):
        return None, "Quantity must be a whole number."
    if qty < 1:
        return None, "Quantity must be at least 1."
    return qty, None


def _normalize_order_items(data: dict) -> tuple[list[dict] | None, str | None]:
    """Parse either multi-item array or legacy single-item order fields."""
    raw_items = data.get("items")
    if isinstance(raw_items, list) and len(raw_items) > 0:
        items = []
        for idx, row in enumerate(raw_items, start=1):
            if not isinstance(row, dict):
                continue
            detail = str(row.get("detail") or row.get("order_detail") or row.get("description") or "").strip()
            if not detail:
                return None, f"Item #{idx}: Glass / work detail is required."
            qty, qty_err = _parse_qty(row.get("quantity"))
            if qty_err:
                return None, f"Item #{idx}: {qty_err}"
            items.append(
                {
                    "category": str(row.get("category") or "Other").strip()[:64] or "Other",
                    "detail": detail,
                    "size_note": str(row.get("size_note") or "").strip()[:120],
                    "quantity": qty,
                    "unit": str(row.get("unit") or "pcs").strip()[:16] or "pcs",
                }
            )
        if not items:
            return None, "Please add at least one item."
        return items, None

    detail = str(data.get("order_detail") or data.get("description") or "").strip()
    if not detail:
        return None, "Item / work description is required."
    qty, qty_err = _parse_qty(data.get("quantity"))
    if qty_err:
        return None, qty_err
    return [
        {
            "category": str(data.get("category") or "Other").strip()[:64] or "Other",
            "detail": detail,
            "size_note": str(data.get("size_note") or "").strip()[:120],
            "quantity": qty,
            "unit": str(data.get("unit") or "pcs").strip()[:16] or "pcs",
        }
    ], None


@owner_bp.post("/api/owner/orders")
@owner_required
def owner_create_order():
    """Create an order (single or multi-item) for an existing or inline-created customer."""
    data = request.get_json(silent=True) or {}

    items, items_err = _normalize_order_items(data)
    if items_err:
        return json_error(items_err)

    total_amount, total_err = _parse_amount(data.get("total_amount"), "Total amount", allow_zero=False)
    if total_err:
        return json_error(total_err)

    advance_paid, adv_err = _parse_amount(data.get("advance_paid"), "Advance paid", allow_zero=True)
    if adv_err:
        return json_error(adv_err)

    if advance_paid > total_amount:
        return json_error("Advance paid cannot be greater than Total amount.")

    payment_mode = str(data.get("payment_mode") or "Cash").strip()
    if payment_mode not in PAYMENT_MODES:
        payment_mode = "Cash"

    custom_order_number = str(data.get("order_number") or "").strip()[:64]
    order_number = custom_order_number or generate_next_order_number()

    raw_order_date = str(data.get("order_date") or "").strip()[:20]
    if raw_order_date:
        try:
            parsed_order_date = date.fromisoformat(raw_order_date)
        except ValueError:
            return json_error("Order Placed Date must be in YYYY-MM-DD format.")
    else:
        parsed_order_date = ist_today()

    today_ist = ist_today()
    if parsed_order_date == today_ist:
        order_dt = utcnow_naive()
    else:
        order_dt = datetime(parsed_order_date.year, parsed_order_date.month, parsed_order_date.day, 12, 0, 0)

    expected_date = str(data.get("expected_date") or "").strip()[:20]
    notes = str(data.get("notes") or "").strip()

    assigned_pin = None
    new_cust_data = data.get("new_customer")
    if isinstance(new_cust_data, dict):
        customer, assigned_pin, cust_err = _create_customer_record(
            str(new_cust_data.get("name") or ""),
            str(new_cust_data.get("phone") or ""),
            new_cust_data.get("pin"),
        )
        if cust_err:
            db.session.rollback()
            return json_error(cust_err, 409 if "already exists" in cust_err else 400)
    else:
        customer_id = data.get("customer_id")
        if not customer_id:
            return json_error("Please select a customer or add a new customer.")
        customer = db.session.get(Customer, customer_id)
        if customer is None:
            return json_error("Selected customer not found.", 404)

    first_item = items[0]
    if len(items) == 1:
        summary_desc = first_item["detail"]
        summary_size = first_item["size_note"]
        summary_cat = first_item["category"]
        total_qty = first_item["quantity"]
    else:
        summary_desc = " + ".join(
            f"{it['detail']} ({it['quantity']} {it['unit']})" for it in items
        )
        summary_size = ""
        unique_cats = list(dict.fromkeys(it["category"] for it in items if it["category"]))
        summary_cat = unique_cats[0] if len(unique_cats) == 1 else "Multiple"
        total_qty = sum(it["quantity"] for it in items)

    order = Order(
        order_number=order_number,
        customer_id=customer.id,
        category=summary_cat,
        description=summary_desc,
        size_note=summary_size,
        quantity=total_qty,
        unit=first_item["unit"],
        order_date=parsed_order_date,
        total_amount=total_amount,
        paid_amount=advance_paid,
        due_amount=total_amount - advance_paid,
        status="Order Received",
        expected_date=expected_date,
        notes=notes,
        items_json=json.dumps(items),
        created_at=order_dt,
    )
    db.session.add(order)
    db.session.flush()

    if advance_paid > Decimal("0.00"):
        db.session.add(
            Payment(
                order_id=order.id,
                customer_id=customer.id,
                amount=advance_paid,
                mode=payment_mode,
                note="Advance payment",
                created_at=order_dt,
            )
        )

    db.session.commit()
    return (
        jsonify(
            {
                "ok": True,
                "order": order.to_dict(include_customer=True),
                "assigned_pin": assigned_pin,
            }
        ),
        201,
    )


@owner_bp.patch("/api/owner/orders/<int:order_id>/status")
@owner_required
def owner_update_order_status(order_id: int):
    """Update an order's workflow status."""
    order = db.session.get(Order, order_id)
    if order is None:
        return json_error("Order not found.", 404)

    data = request.get_json(silent=True) or {}
    new_status = str(data.get("status") or "").strip()
    if new_status not in ORDER_STATUSES:
        return json_error(f"Invalid status. Allowed: {', '.join(ORDER_STATUSES)}")

    order.status = new_status
    order.updated_at = utcnow_naive()
    db.session.commit()
    return jsonify({"ok": True, "order": order.to_dict(include_customer=True)})


@owner_bp.post("/api/owner/orders/<int:order_id>/payments")
@owner_required
def owner_record_payment(order_id: int):
    """Record a partial or full payment against an order and recalculate dues."""
    order = db.session.get(Order, order_id)
    if order is None:
        return json_error("Order not found.", 404)

    data = request.get_json(silent=True) or {}
    amount, amt_err = _parse_amount(data.get("amount"), "Payment amount", allow_zero=False)
    if amt_err:
        return json_error(amt_err)

    current_due = to_decimal(order.due_amount)
    if current_due <= Decimal("0.00"):
        return json_error("This order is already fully paid.")
    if amount > current_due:
        return json_error(f"Payment exceeds pending due of ₹{current_due:.2f}.")

    mode = str(data.get("mode") or "Cash").strip()
    if mode not in PAYMENT_MODES:
        return json_error(f"Invalid payment mode. Allowed: {', '.join(PAYMENT_MODES)}")

    note = str(data.get("note") or "").strip()[:255]
    payment_dt = _parse_payment_datetime(data.get("date"))

    payment = Payment(
        order_id=order.id,
        customer_id=order.customer_id,
        amount=amount,
        mode=mode,
        note=note,
        created_at=payment_dt,
    )
    db.session.add(payment)
    db.session.flush()
    _recalculate_order_totals(order)
    db.session.commit()

    return (
        jsonify(
            {
                "ok": True,
                "order": order.to_dict(include_customer=True),
                "payment": payment.to_dict(balance_remaining=float(order.due_amount)),
            }
        ),
        201,
    )


@owner_bp.put("/api/owner/settings")
@owner_required
def owner_update_settings():
    """Update business details, UPI ID, and optional owner credentials."""
    settings = get_or_create_settings()
    data = request.get_json(silent=True) or {}

    business_name = str(data.get("business_name") or "").strip()
    if not business_name:
        return json_error("Business name cannot be empty.")

    owner_username = str(data.get("owner_username") or settings.owner_username).strip()
    if len(owner_username) < 2:
        return json_error("Owner username must be at least 2 characters.")

    settings.business_name = business_name[:120]
    settings.phone = str(data.get("phone") or "").strip()[:20]
    settings.upi_id = str(data.get("upi_id") or "").strip()[:120]
    settings.owner_username = owner_username[:80]

    new_pin = str(data.get("new_owner_pin") or "").strip()
    if new_pin:
        if len(new_pin) < 4:
            return json_error("Owner PIN / password must be at least 4 characters.")
        settings.owner_pin_hash = generate_password_hash(new_pin)

    settings.updated_at = utcnow_naive()
    db.session.commit()

    return jsonify({"ok": True, "settings": settings.to_owner_dict()})
