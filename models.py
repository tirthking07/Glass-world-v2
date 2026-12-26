"""Database models and helper utilities for the Order Tracking & Payment Ledger PWA."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import os

from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash

db = SQLAlchemy()
IST_TZ = timezone(timedelta(hours=5, minutes=30))

ORDER_STATUSES = ["Order Received", "In Progress", "Ready", "Delivered"]
AADHAAR_STATUSES = ("unverified", "pending_review", "verified")
PAYMENT_MODES = ["Cash", "UPI", "Bank"]
ORDER_CATEGORIES = [
    "Toughened (Tuff)",
    "Frosting / Acid",
    "Fluted / Reeding",
    "Grey / Tinted / Reflective",
    "Mirror",
    "JobWork",
    "Other",
]


def utcnow_naive() -> datetime:
    """Return current UTC time as a naive datetime for consistent DB storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def ist_today():
    """Return today's date in IST (Asia/Kolkata)."""
    return datetime.now(IST_TZ).date()


def to_decimal(value) -> Decimal:
    """Convert numeric input to a 2-decimal-place Decimal."""
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def money_float(value) -> float:
    """Convert numeric/Decimal column value to a 2-decimal float for JSON."""
    if value is None:
        return 0.0
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def iso_dt(dt: datetime | None) -> str | None:
    """Serialize a naive UTC datetime as an ISO-8601 string with Z suffix."""
    if dt is None:
        return None
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class AppSetting(db.Model):
    """Singleton-style business and owner configuration."""

    __tablename__ = "app_settings"

    id = db.Column(db.Integer, primary_key=True)
    business_name = db.Column(db.String(120), nullable=False, default="My Business")
    upi_id = db.Column(db.String(120), nullable=False, default="")
    phone = db.Column(db.String(20), nullable=False, default="")
    owner_username = db.Column(db.String(80), nullable=False, default="admin")
    owner_pin_hash = db.Column(db.String(255), nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    def to_public_dict(self) -> dict:
        """Return fields safe to expose to customers."""
        return {
            "business_name": self.business_name,
            "upi_id": self.upi_id,
            "phone": self.phone,
        }

    def to_owner_dict(self) -> dict:
        """Return full settings (excluding secret hash) for the owner console."""
        return {
            "business_name": self.business_name,
            "upi_id": self.upi_id,
            "phone": self.phone,
            "owner_username": self.owner_username,
            "updated_at": iso_dt(self.updated_at),
        }


class Customer(db.Model):
    """Customer account identified by 10-digit phone and 4-digit hashed PIN."""

    __tablename__ = "customers"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False, index=True)
    pin_hash = db.Column(db.String(255), nullable=False)
    aadhaar_last4 = db.Column(db.String(4), nullable=True)
    aadhaar_hash = db.Column(db.String(128), nullable=True)
    aadhaar_status = db.Column(db.String(24), nullable=False, default="unverified", server_default="unverified")
    aadhaar_verified_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive)

    orders = db.relationship("Order", back_populates="customer", lazy="selectin")
    payments = db.relationship("Payment", back_populates="customer", lazy="selectin")

    def to_dict(self) -> dict:
        """Serialize customer info without pin_hash, aadhaar_hash, or full IDs."""
        last4 = (self.aadhaar_last4 or "").strip()
        status = (self.aadhaar_status or "unverified").strip().lower()
        if status not in AADHAAR_STATUSES:
            status = "unverified"
        return {
            "id": self.id,
            "name": self.name,
            "phone": self.phone,
            "aadhaar_last4": last4,
            "aadhaar_masked": f"XXXX-XXXX-{last4}" if last4 else "",
            "aadhaar_status": status,
            "aadhaar_verified_at": iso_dt(self.aadhaar_verified_at),
            "created_at": iso_dt(self.created_at),
        }


class Order(db.Model):
    """Order tracked from receipt through delivery with real-time payment totals."""

    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(64), nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False, index=True)
    category = db.Column(db.String(64), nullable=True, default="")
    description = db.Column(db.Text, nullable=False)
    size_note = db.Column(db.String(120), nullable=True, default="")
    quantity = db.Column(db.Integer, nullable=False, default=1)
    unit = db.Column(db.String(16), nullable=False, default="pcs")
    order_date = db.Column(db.Date, nullable=True, default=ist_today)
    total_amount = db.Column(db.Numeric(12, 2), nullable=False)
    paid_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    due_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    status = db.Column(db.String(32), nullable=False, default="Order Received")
    expected_date = db.Column(db.String(20), nullable=True, default="")
    notes = db.Column(db.Text, nullable=True, default="")
    items_json = db.Column(db.Text, nullable=True, default="[]")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)

    customer = db.relationship("Customer", back_populates="orders")
    payments = db.relationship(
        "Payment",
        back_populates="order",
        order_by="Payment.created_at.asc(), Payment.id.asc()",
        cascade="all, delete-orphan",
    )

    def parsed_items(self) -> list[dict]:
        """Return normalized line items, falling back to single-item fields for legacy orders."""
        raw = self.items_json or "[]"
        try:
            loaded = json.loads(raw)
        except Exception:
            loaded = []

        if isinstance(loaded, list) and loaded:
            items = []
            for row in loaded:
                if not isinstance(row, dict):
                    continue
                qty = row.get("quantity", 1)
                try:
                    qty_int = max(1, int(qty))
                except (TypeError, ValueError):
                    qty_int = 1
                items.append(
                    {
                        "category": str(row.get("category") or self.category or "").strip(),
                        "detail": str(row.get("detail") or row.get("description") or "").strip(),
                        "size_note": str(row.get("size_note") or "").strip(),
                        "quantity": qty_int,
                        "unit": str(row.get("unit") or self.unit or "pcs").strip() or "pcs",
                    }
                )
            if items:
                return items

        return [
            {
                "category": (self.category or "").strip(),
                "detail": (self.description or "").strip(),
                "size_note": (self.size_note or "").strip(),
                "quantity": max(1, int(self.quantity or 1)),
                "unit": (self.unit or "pcs").strip() or "pcs",
            }
        ]

    def effective_order_date(self) -> str:
        """Return stored slip order_date or fallback to created_at YYYY-MM-DD."""
        if self.order_date is not None:
            if hasattr(self.order_date, "strftime"):
                return self.order_date.strftime("%Y-%m-%d")
            text = str(self.order_date).strip()
            if text:
                return text
        if self.created_at:
            return self.created_at.strftime("%Y-%m-%d")
        return ""

    def to_dict(self, include_customer: bool = False) -> dict:
        """Serialize order details for API responses."""
        items = self.parsed_items()
        data = {
            "id": self.id,
            "order_number": self.order_number,
            "customer_id": self.customer_id,
            "category": self.category or (items[0]["category"] if items else ""),
            "description": self.description,
            "size_note": self.size_note or "",
            "quantity": max(1, int(self.quantity or 1)),
            "unit": self.unit or "pcs",
            "order_date": self.effective_order_date(),
            "total_amount": money_float(self.total_amount),
            "paid_amount": money_float(self.paid_amount),
            "due_amount": money_float(self.due_amount),
            "status": self.status,
            "expected_date": self.expected_date or "",
            "notes": self.notes or "",
            "items": items,
            "created_at": iso_dt(self.created_at),
            "updated_at": iso_dt(self.updated_at),
        }
        if include_customer and self.customer is not None:
            data["customer_name"] = self.customer.name
            data["customer_phone"] = self.customer.phone
        return data


class Payment(db.Model):
    """Individual payment entry linked to an order and customer."""

    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), nullable=False, index=True)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    mode = db.Column(db.String(20), nullable=False, default="Cash")
    note = db.Column(db.String(255), nullable=True, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow_naive, index=True)

    order = db.relationship("Order", back_populates="payments")
    customer = db.relationship("Customer", back_populates="payments")

    def to_dict(self, balance_remaining: float | None = None) -> dict:
        """Serialize payment entry with optional order balance snapshot."""
        data = {
            "id": self.id,
            "order_id": self.order_id,
            "order_number": self.order.order_number if self.order else "",
            "customer_id": self.customer_id,
            "customer_name": self.customer.name if self.customer else "",
            "customer_phone": self.customer.phone if self.customer else "",
            "amount": money_float(self.amount),
            "mode": self.mode,
            "note": self.note or "",
            "created_at": iso_dt(self.created_at),
        }
        if balance_remaining is not None:
            data["balance_remaining"] = round(float(balance_remaining), 2)
        return data


def get_or_create_settings() -> AppSetting:
    """Return the singleton AppSetting row, seeding defaults from env vars if absent."""
    setting = db.session.get(AppSetting, 1)
    if setting is not None:
        return setting

    business_name = os.environ.get("BUSINESS_NAME", "Glass & Hardware Works").strip() or "Glass & Hardware Works"
    upi_id = os.environ.get("UPI_ID", "").strip()
    phone = os.environ.get("BUSINESS_PHONE", "").strip()
    owner_username = os.environ.get("OWNER_USERNAME", "admin").strip() or "admin"
    owner_pin = os.environ.get("OWNER_PIN", "1234").strip() or "1234"

    setting = AppSetting(
        id=1,
        business_name=business_name,
        upi_id=upi_id,
        phone=phone,
        owner_username=owner_username,
        owner_pin_hash=generate_password_hash(owner_pin),
    )
    db.session.add(setting)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        setting = db.session.get(AppSetting, 1)
        if setting is None:
            raise
    return setting


def generate_next_order_number() -> str:
    """Suggest the next sequential slip/order number based on existing entries."""
    max_plain = 0
    max_prefixed = 1000
    has_plain = False

    existing_numbers = db.session.query(Order.order_number).all()
    for (num_str,) in existing_numbers:
        text = str(num_str or "").strip()
        if text.isdigit():
            has_plain = True
            max_plain = max(max_plain, int(text))
        elif text.startswith("ORD-"):
            suffix = text[4:]
            if suffix.isdigit():
                max_prefixed = max(max_prefixed, int(suffix))

    if has_plain:
        return str(max_plain + 1)
    return f"ORD-{max_prefixed + 1}"


def serialize_payments_with_balance(orders: list[Order]) -> list[dict]:
    """Compute per-order running balance remaining for each payment, newest first."""
    enriched: list[tuple[datetime, int, dict]] = []
    for order in orders:
        running_due = to_decimal(order.total_amount)
        ordered_payments = sorted(order.payments, key=lambda p: (p.created_at, p.id))
        for payment in ordered_payments:
            running_due = max(Decimal("0.00"), running_due - to_decimal(payment.amount))
            payload = payment.to_dict(balance_remaining=float(running_due))
            enriched.append((payment.created_at, payment.id, payload))

    enriched.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in enriched]


def build_customer_ledger(orders: list[Order]) -> tuple[dict, list[dict]]:
    """Build a chronological debit/credit running ledger for a customer's orders."""
    events: list[tuple[datetime, int, int, dict]] = []

    total_billed = Decimal("0.00")
    total_paid = Decimal("0.00")
    pending_due = Decimal("0.00")

    for order in orders:
        order_total = to_decimal(order.total_amount)
        total_billed += order_total
        total_paid += to_decimal(order.paid_amount)
        pending_due += to_decimal(order.due_amount)

        events.append(
            (
                order.created_at,
                0,
                order.id,
                {
                    "entry_type": "Order Bill",
                    "direction": "debit",
                    "order_id": order.id,
                    "order_number": order.order_number,
                    "mode": "",
                    "description": order.description,
                    "note": order.notes or "",
                    "amount": float(order_total),
                    "created_at": iso_dt(order.created_at),
                },
            )
        )

        for payment in order.payments:
            pay_amt = to_decimal(payment.amount)
            events.append(
                (
                    payment.created_at,
                    1,
                    payment.id,
                    {
                        "entry_type": "Payment",
                        "direction": "credit",
                        "order_id": order.id,
                        "order_number": order.order_number,
                        "mode": payment.mode,
                        "description": "",
                        "note": payment.note or "",
                        "amount": float(pay_amt),
                        "created_at": iso_dt(payment.created_at),
                    },
                )
            )

    # Sort oldest first so running balance accrues accurately across orders and payments
    events.sort(key=lambda item: (item[0], item[1], item[2]))

    running = Decimal("0.00")
    ledger_asc: list[dict] = []
    for _, _, _, entry in events:
        amt = to_decimal(entry["amount"])
        if entry["direction"] == "debit":
            running += amt
        else:
            running -= amt
        entry["running_balance"] = float(running)
        ledger_asc.append(entry)

    ledger_asc.reverse()
    summary = {
        "total_billed": float(total_billed),
        "total_paid": float(total_paid),
        "pending_due": float(pending_due),
        "order_count": len(orders),
    }
    return summary, ledger_asc
