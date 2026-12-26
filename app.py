"""Flask application entrypoint for the Dual-Mode Order Tracking & Payment Ledger PWA."""

from datetime import timedelta
from decimal import Decimal
import os
from pathlib import Path
from urllib.parse import quote

from flask import Flask, abort, jsonify, render_template, request, send_from_directory, session
from sqlalchemy import text

from models import (
    Customer,
    Order,
    build_customer_ledger,
    db,
    get_or_create_settings,
    money_float,
    serialize_payments_with_balance,
    to_decimal,
)
from routes.auth import auth_bp
from routes.customer_api import customer_bp
from routes.owner_api import owner_bp

try:
    from flask_compress import Compress
except ImportError:  # Fallback only if Flask-Compress is not installed in local dev
    Compress = None


def _resolve_database_uri(instance_path: str) -> tuple[str, dict]:
    """Resolve PostgreSQL DATABASE_URL (with postgres:// normalization) or SQLite fallback."""
    raw_url = os.environ.get("DATABASE_URL", "").strip()
    if raw_url:
        if raw_url.startswith("postgres://"):
            raw_url = "postgresql://" + raw_url[len("postgres://") :]
        return raw_url, {"pool_pre_ping": True, "pool_recycle": 300}

    Path(instance_path).mkdir(parents=True, exist_ok=True)
    sqlite_path = Path(instance_path) / "app.db"
    return f"sqlite:///{sqlite_path.as_posix()}", {"pool_pre_ping": True}


def _resolve_secret_key(instance_path: str) -> str:
    """Use SECRET_KEY env var or persist a local key so multi-worker sessions stay consistent."""
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        return env_key

    Path(instance_path).mkdir(parents=True, exist_ok=True)
    key_file = Path(instance_path) / ".secret_key"
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip()

    generated = os.urandom(32).hex()
    key_file.write_text(generated, encoding="utf-8")
    return generated


def create_app(test_config: dict | None = None) -> Flask:
    """Application factory configured for Gunicorn gthread + PostgreSQL/SQLite."""
    flask_app = Flask(__name__, static_folder="static", template_folder="templates")

    db_uri, engine_options = _resolve_database_uri(flask_app.instance_path)
    is_secure_cookie = (
        os.environ.get("COOKIE_SECURE", "").strip().lower() == "true"
        or bool(os.environ.get("RENDER"))
    )

    flask_app.config.update(
        SECRET_KEY=_resolve_secret_key(flask_app.instance_path),
        SQLALCHEMY_DATABASE_URI=db_uri,
        SQLALCHEMY_ENGINE_OPTIONS=engine_options,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=is_secure_cookie,
        COMPRESS_MIMETYPES=[
            "text/html",
            "text/css",
            "application/javascript",
            "application/json",
            "application/manifest+json",
            "image/svg+xml",
        ],
    )

    if test_config:
        flask_app.config.update(test_config)

    db.init_app(flask_app)
    if Compress is not None:
        Compress(flask_app)

    flask_app.register_blueprint(auth_bp)
    flask_app.register_blueprint(customer_bp)
    flask_app.register_blueprint(owner_bp)

    @flask_app.template_filter("inr")
    def _inr_filter(value):
        val = float(value or 0)
        if val.is_integer():
            return f"₹{int(val):,}"
        return f"₹{val:,.2f}"

    @flask_app.template_filter("fmt_date")
    def _fmt_date_filter(value):
        if not value:
            return ""
        if hasattr(value, "strftime"):
            return value.strftime("%d %b %Y")
        text = str(value)
        try:
            from datetime import datetime

            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return dt.strftime("%d %b %Y")
        except ValueError:
            return text

    @flask_app.after_request
    def _prevent_api_caching(response):
        """Ensure dynamic API and sensitive bill/statement responses are never cached."""
        from flask import request as req

        if (
            req.path.startswith("/api/")
            or req.path.startswith("/bill/")
            or req.path.startswith("/orders/")
            or req.path.startswith("/owner/customers/")
        ):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return response

    @flask_app.get("/")
    def landing_page():
        settings = get_or_create_settings()
        return render_template("index.html", business_name=settings.business_name)

    @flask_app.get("/customer-app")
    def customer_app_page():
        settings = get_or_create_settings()
        return render_template("customer.html", business_name=settings.business_name)

    @flask_app.get("/owner-app")
    def owner_app_page():
        settings = get_or_create_settings()
        return render_template("owner.html", business_name=settings.business_name)

    @flask_app.get("/bill/<int:order_id>")
    @flask_app.get("/orders/<int:order_id>/bill")
    def order_bill_page(order_id: int):
        role_hint = request.args.get("as", "").strip().lower()
        is_owner = session.get("owner_authenticated") is True
        customer_id = session.get("customer_id")

        if role_hint == "owner":
            if not is_owner:
                abort(401)
            viewer_role = "owner"
        elif role_hint == "customer":
            if not customer_id:
                abort(401)
            viewer_role = "customer"
        else:
            if is_owner:
                viewer_role = "owner"
            elif customer_id:
                viewer_role = "customer"
            else:
                abort(401)

        order = db.session.get(Order, order_id)
        if order is None:
            abort(404)

        if viewer_role == "customer" and order.customer_id != customer_id:
            abort(403)

        settings = get_or_create_settings()
        payments = serialize_payments_with_balance([order])
        # Show chronological payment history on the invoice (oldest first)
        payments_chronological = list(reversed(payments))
        due_decimal = to_decimal(order.due_amount)

        upi_link = ""
        if due_decimal > Decimal("0.00") and settings.upi_id:
            upi_link = (
                f"upi://pay?pa={quote(settings.upi_id)}"
                f"&pn={quote(settings.business_name)}"
                f"&am={due_decimal:.2f}"
                f"&cu=INR"
                f"&tn={quote(f'Bill {order.order_number}')}"
            )

        back_url = "/owner-app" if viewer_role == "owner" else "/customer-app"
        auto_download = request.args.get("download") == "1"

        return render_template(
            "bill.html",
            settings=settings,
            order=order,
            customer=order.customer,
            items=order.parsed_items(),
            order_date=order.effective_order_date(),
            payments=payments_chronological,
            total_amount=money_float(order.total_amount),
            paid_amount=money_float(order.paid_amount),
            due_amount=money_float(order.due_amount),
            upi_link=upi_link,
            back_url=back_url,
            auto_download=auto_download,
        )

    @flask_app.get("/owner/customers/<int:customer_id>/statement")
    def owner_customer_statement_page(customer_id: int):
        if session.get("owner_authenticated") is not True:
            abort(401)

        customer = db.session.get(Customer, customer_id)
        if customer is None:
            abort(404)

        settings = get_or_create_settings()
        orders = (
            Order.query.filter_by(customer_id=customer.id)
            .order_by(Order.created_at.desc(), Order.id.desc())
            .all()
        )
        summary, ledger = build_customer_ledger(orders)
        auto_download = request.args.get("download") == "1"

        return render_template(
            "statement.html",
            settings=settings,
            customer=customer,
            summary=summary,
            ledger=ledger,
            auto_download=auto_download,
        )

    @flask_app.get("/manifest.json")
    def pwa_manifest():
        settings = get_or_create_settings()
        manifest = {
            "name": f"{settings.business_name} - Order & Ledger",
            "short_name": settings.business_name[:18] or "Orders",
            "description": "Track orders, bills, and payment ledger",
            "start_url": "/customer-app",
            "scope": "/",
            "display": "standalone",
            "background_color": "#f8fafc",
            "theme_color": "#0f766e",
            "icons": [
                {
                    "src": "/static/icons/icon-192.png",
                    "sizes": "192x192",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
                {
                    "src": "/static/icons/icon-512.png",
                    "sizes": "512x512",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
                {
                    "src": "/static/icons/icon.svg",
                    "sizes": "any",
                    "type": "image/svg+xml",
                    "purpose": "any",
                },
            ],
        }
        response = jsonify(manifest)
        response.mimetype = "application/manifest+json"
        return response

    @flask_app.get("/sw.js")
    def service_worker():
        response = send_from_directory(flask_app.static_folder, "sw.js", mimetype="application/javascript")
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Service-Worker-Allowed"] = "/"
        return response

    @flask_app.get("/health")
    def health_check():
        return jsonify({"ok": True})

    with flask_app.app_context():
        db.create_all()
        _run_safe_migrations()
        get_or_create_settings()

    return flask_app


def _run_safe_migrations() -> None:
    """Safely add new order/customer columns and relax unique order_number index without dropping data."""
    dialect = db.engine.dialect.name
    order_columns = [
        ("category", "VARCHAR(64)", "''"),
        ("size_note", "VARCHAR(120)", "''"),
        ("quantity", "INTEGER", "1"),
        ("unit", "VARCHAR(16)", "'pcs'"),
        ("order_date", "DATE", "NULL"),
        ("items_json", "TEXT", "'[]'"),
    ]
    customer_columns = [
        ("aadhaar_last4", "VARCHAR(4)", "NULL"),
        ("aadhaar_hash", "VARCHAR(128)", "NULL"),
        ("aadhaar_status", "VARCHAR(24)", "'unverified'"),
        ("aadhaar_verified_at", "TIMESTAMP", "NULL"),
    ]

    with db.engine.begin() as conn:
        if dialect == "postgresql":
            for col_name, col_type, default_sql in order_columns:
                conn.execute(
                    text(
                        f"ALTER TABLE orders ADD COLUMN IF NOT EXISTS {col_name} {col_type} DEFAULT {default_sql}"
                    )
                )
            for col_name, col_type, default_sql in customer_columns:
                conn.execute(
                    text(
                        f"ALTER TABLE customers ADD COLUMN IF NOT EXISTS {col_name} {col_type} DEFAULT {default_sql}"
                    )
                )
            conn.execute(
                text(
                    "UPDATE customers SET aadhaar_status = 'unverified' WHERE aadhaar_status IS NULL"
                )
            )
            # Safely convert legacy VARCHAR order_date column to DATE if present
            col_type_row = conn.execute(
                text(
                    "SELECT data_type FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = 'orders' AND column_name = 'order_date'"
                )
            ).fetchone()
            if col_type_row and str(col_type_row[0]).lower() in ("character varying", "text", "varchar"):
                conn.execute(text("ALTER TABLE orders ALTER COLUMN order_date DROP DEFAULT"))
                conn.execute(
                    text(
                        "ALTER TABLE orders ALTER COLUMN order_date TYPE DATE "
                        "USING NULLIF(TRIM(order_date), '')::date"
                    )
                )

            conn.execute(text("ALTER TABLE orders ALTER COLUMN order_number TYPE VARCHAR(64)"))
            conn.execute(text("ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_order_number_key"))

            idx_rows = conn.execute(
                text(
                    "SELECT indexname, indexdef FROM pg_indexes "
                    "WHERE schemaname = current_schema() AND tablename = 'orders'"
                )
            ).fetchall()
            for idx_name, idx_def in idx_rows:
                if "UNIQUE INDEX" in (idx_def or "").upper() and "order_number" in (idx_def or "").lower():
                    conn.execute(text(f'DROP INDEX IF EXISTS "{idx_name}"'))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_orders_order_number ON orders (order_number)"))

        elif dialect == "sqlite":
            existing_cols = {
                row[1] for row in conn.execute(text("PRAGMA table_info(orders)")).fetchall()
            }
            for col_name, col_type, default_sql in order_columns:
                if col_name not in existing_cols:
                    conn.execute(
                        text(f"ALTER TABLE orders ADD COLUMN {col_name} {col_type} DEFAULT {default_sql}")
                    )

            existing_customer_cols = {
                row[1] for row in conn.execute(text("PRAGMA table_info(customers)")).fetchall()
            }
            for col_name, col_type, default_sql in customer_columns:
                if col_name not in existing_customer_cols:
                    conn.execute(
                        text(f"ALTER TABLE customers ADD COLUMN {col_name} {col_type} DEFAULT {default_sql}")
                    )
            conn.execute(
                text(
                    "UPDATE customers SET aadhaar_status = 'unverified' WHERE aadhaar_status IS NULL"
                )
            )

            idx_rows = conn.execute(text("PRAGMA index_list(orders)")).fetchall()
            for row in idx_rows:
                idx_name = row[1]
                is_unique = bool(row[2])
                origin = row[3] if len(row) > 3 else ""
                if is_unique and origin != "pk" and idx_name == "ix_orders_order_number":
                    conn.execute(text(f'DROP INDEX IF EXISTS "{idx_name}"'))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_orders_order_number ON orders (order_number)"))


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG") == "1")
