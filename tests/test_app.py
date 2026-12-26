"""End-to-end tests for the Dual-Mode Order Tracking & Payment Ledger PWA."""

import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from werkzeug.security import check_password_hash

from app import _resolve_database_uri, create_app
from models import Customer, Order, Payment, db, ist_today
from routes.utils import hash_aadhaar


class LedgerAppTestCase(unittest.TestCase):
    """Verify auth separation, order lifecycle, payments, UPI links, and PWA endpoints."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmpdir.name) / "test.db"
        self.app = create_app(
            {
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path.as_posix()}",
                "SECRET_KEY": "test-secret-key",
                "SESSION_COOKIE_SECURE": False,
            }
        )
        self.owner_client = self.app.test_client()
        self.customer_client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmpdir.cleanup()

    def _login_owner(self, username="admin", pin="1234"):
        return self.owner_client.post(
            "/api/owner/login",
            json={"username": username, "pin": pin},
        )

    def test_pages_and_pwa_assets(self):
        for route in ["/", "/customer-app", "/owner-app", "/health", "/manifest.json", "/sw.js"]:
            with self.customer_client.get(route) as res:
                self.assertEqual(res.status_code, 200, f"Failed route {route}")

        with self.customer_client.get("/manifest.json") as res:
            manifest = res.get_json()
        self.assertEqual(manifest["start_url"], "/customer-app")
        self.assertEqual(manifest["display"], "standalone")

        with self.customer_client.get("/sw.js") as res:
            sw_text = res.get_data(as_text=True)
        self.assertIn('url.pathname.startsWith("/api/")', sw_text)

    def test_postgres_url_normalization(self):
        old_val = os.environ.get("DATABASE_URL")
        try:
            os.environ["DATABASE_URL"] = "postgres://user:pass@host:5432/dbname"
            uri, opts = _resolve_database_uri(self.tmpdir.name)
            self.assertTrue(uri.startswith("postgresql://"))
            self.assertTrue(opts.get("pool_pre_ping"))
        finally:
            if old_val is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = old_val

    def test_customer_signup_login_and_strict_isolation(self):
        # Unauthenticated checks
        self.assertEqual(self.customer_client.get("/api/customer/dashboard").status_code, 401)
        self.assertEqual(self.owner_client.get("/api/owner/dashboard").status_code, 401)

        # Invalid signup inputs
        res = self.customer_client.post(
            "/api/customer/signup",
            json={"name": "A", "phone": "123", "pin": "12"},
        )
        self.assertEqual(res.status_code, 400)

        # Valid signup with +91 formatting
        res = self.customer_client.post(
            "/api/customer/signup",
            json={"name": "Ramesh Kumar", "phone": "+91 98765 43210", "pin": "4321"},
        )
        self.assertEqual(res.status_code, 201)
        payload = res.get_json()
        self.assertEqual(payload["customer"]["phone"], "9876543210")

        # Verify PIN is hashed in DB
        with self.app.app_context():
            cust = Customer.query.filter_by(phone="9876543210").first()
            self.assertIsNotNone(cust)
            self.assertNotEqual(cust.pin_hash, "4321")
            self.assertTrue(check_password_hash(cust.pin_hash, "4321"))

        # Duplicate signup rejected
        dup = self.customer_client.post(
            "/api/customer/signup",
            json={"name": "Ramesh", "phone": "9876543210", "pin": "1111"},
        )
        self.assertEqual(dup.status_code, 409)

        # Empty customer dashboard works cleanly
        dash = self.customer_client.get("/api/customer/dashboard").get_json()
        self.assertEqual(dash["summary"]["total_bill"], 0.0)
        self.assertEqual(dash["summary"]["pending_due"], 0.0)
        self.assertEqual(dash["orders"], [])
        self.assertEqual(dash["payments"], [])

        # Customer cannot access owner APIs
        self.assertEqual(self.customer_client.get("/api/owner/dashboard").status_code, 401)
        self.assertEqual(
            self.customer_client.post("/api/owner/orders", json={}).status_code,
            401,
        )

        # Logout and wrong PIN
        self.customer_client.post("/api/customer/logout")
        self.assertEqual(
            self.customer_client.post(
                "/api/customer/login",
                json={"phone": "9876543210", "pin": "9999"},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.customer_client.post(
                "/api/customer/login",
                json={"phone": "9876543210", "pin": "4321"},
            ).status_code,
            200,
        )

    def test_full_owner_order_payment_upi_whatsapp_and_pin_reset_flow(self):
        # Owner wrong PIN rejected
        self.assertEqual(self._login_owner("admin", "0000").status_code, 401)
        self.assertEqual(self._login_owner("admin", "1234").status_code, 200)

        # Update settings with business name & UPI ID
        set_res = self.owner_client.put(
            "/api/owner/settings",
            json={
                "business_name": "Shree Glass Works",
                "phone": "9988776655",
                "upi_id": "shreeglass@okaxis",
                "owner_username": "admin",
                "new_owner_pin": "5678",
            },
        )
        self.assertEqual(set_res.status_code, 200)

        # Re-login with new owner PIN works
        self.owner_client.post("/api/owner/logout")
        self.assertEqual(self._login_owner("admin", "1234").status_code, 401)
        self.assertEqual(self._login_owner("admin", "5678").status_code, 200)

        # Create order with inline new customer (blank PIN -> last 4 digits = 7890)
        ord1_res = self.owner_client.post(
            "/api/owner/orders",
            json={
                "new_customer": {"name": "Suresh Patel", "phone": "9123457890", "pin": ""},
                "description": "12mm Toughened Glass 5x3 ft",
                "total_amount": 5000,
                "advance_paid": 2000,
                "payment_mode": "UPI",
                "expected_date": "2026-12-25",
                "notes": "Polish all 4 edges",
            },
        )
        self.assertEqual(ord1_res.status_code, 201)
        ord1_data = ord1_res.get_json()
        self.assertEqual(ord1_data["order"]["order_number"], "ORD-1001")
        self.assertEqual(ord1_data["order"]["paid_amount"], 2000.0)
        self.assertEqual(ord1_data["order"]["due_amount"], 3000.0)
        self.assertEqual(ord1_data["assigned_pin"], "7890")
        order_id = ord1_data["order"]["id"]
        customer_id = ord1_data["order"]["customer_id"]

        # Customer logs in using auto-assigned last-4-digit PIN
        cust_login = self.customer_client.post(
            "/api/customer/login",
            json={"phone": "9123457890", "pin": "7890"},
        )
        self.assertEqual(cust_login.status_code, 200)

        # Advance order status step-by-step
        for status in ["In Progress", "Ready"]:
            st_res = self.owner_client.patch(
                f"/api/owner/orders/{order_id}/status",
                json={"status": status},
            )
            self.assertEqual(st_res.status_code, 200)
            self.assertEqual(st_res.get_json()["order"]["status"], status)

        # Invalid status rejected
        self.assertEqual(
            self.owner_client.patch(
                f"/api/owner/orders/{order_id}/status",
                json={"status": "Cancelled"},
            ).status_code,
            400,
        )

        # Overpayment rejected
        self.assertEqual(
            self.owner_client.post(
                f"/api/owner/orders/{order_id}/payments",
                json={"amount": 3500, "mode": "Cash"},
            ).status_code,
            400,
        )

        # Partial payment of 1500 (same day / current timestamp)
        pay_res = self.owner_client.post(
            f"/api/owner/orders/{order_id}/payments",
            json={"amount": 1500, "mode": "Cash", "note": "Part payment"},
        )
        self.assertEqual(pay_res.status_code, 201)
        self.assertEqual(pay_res.get_json()["order"]["paid_amount"], 3500.0)
        self.assertEqual(pay_res.get_json()["order"]["due_amount"], 1500.0)

        # Customer dashboard shows updated order, running balances, and UPI deep link
        c_dash = self.customer_client.get("/api/customer/dashboard").get_json()
        self.assertEqual(c_dash["business"]["business_name"], "Shree Glass Works")
        self.assertEqual(c_dash["summary"]["total_bill"], 5000.0)
        self.assertEqual(c_dash["summary"]["total_paid"], 3500.0)
        self.assertEqual(c_dash["summary"]["pending_due"], 1500.0)
        self.assertIn("upi://pay?pa=shreeglass%40okaxis", c_dash["upi_link"])
        self.assertIn("am=1500.00", c_dash["upi_link"])
        self.assertEqual(len(c_dash["payments"]), 2)
        # Most recent payment has balance_remaining = 1500, earlier advance had 3000
        self.assertEqual(c_dash["payments"][0]["balance_remaining"], 1500.0)
        self.assertEqual(c_dash["payments"][1]["balance_remaining"], 3000.0)

        # Settle remaining due & mark Delivered
        self.owner_client.post(
            f"/api/owner/orders/{order_id}/payments",
            json={"amount": 1500, "mode": "Bank", "note": "Final settlement"},
        )
        self.owner_client.patch(
            f"/api/owner/orders/{order_id}/status",
            json={"status": "Delivered"},
        )

        o_dash = self.owner_client.get("/api/owner/dashboard").get_json()
        self.assertEqual(o_dash["summary"]["active_orders"], 0)
        self.assertEqual(o_dash["summary"]["ready_orders"], 0)
        self.assertEqual(o_dash["summary"]["total_collected"], 5000.0)
        self.assertEqual(o_dash["summary"]["total_pending_due"], 0.0)

        c_dash_paid = self.customer_client.get("/api/customer/dashboard").get_json()
        self.assertEqual(c_dash_paid["summary"]["pending_due"], 0.0)
        self.assertEqual(c_dash_paid["upi_link"], "")

        # Owner resets customer PIN
        reset_res = self.owner_client.post(
            f"/api/owner/customers/{customer_id}/reset-pin",
            json={"pin": "2468"},
        )
        self.assertEqual(reset_res.status_code, 200)
        self.customer_client.post("/api/customer/logout")
        self.assertEqual(
            self.customer_client.post(
                "/api/customer/login",
                json={"phone": "9123457890", "pin": "7890"},
            ).status_code,
            401,
        )
        self.assertEqual(
            self.customer_client.post(
                "/api/customer/login",
                json={"phone": "9123457890", "pin": "2468"},
            ).status_code,
            200,
        )

    def test_ledger_endpoints_bill_access_control_and_statement(self):
        self._login_owner("admin", "1234")
        self.owner_client.put(
            "/api/owner/settings",
            json={
                "business_name": "Metro Glass",
                "phone": "9876500001",
                "upi_id": "metroglass@upi",
                "owner_username": "admin",
            },
        )

        # Create Customer A with 2 orders and partial payments
        o1 = self.owner_client.post(
            "/api/owner/orders",
            json={
                "new_customer": {"name": "Amit Shah", "phone": "9811111111", "pin": "1111"},
                "description": "Mirror 4x3",
                "total_amount": 3000,
                "advance_paid": 1000,
                "payment_mode": "Cash",
            },
        ).get_json()["order"]

        o2 = self.owner_client.post(
            "/api/owner/orders",
            json={
                "customer_id": o1["customer_id"],
                "description": "Window Glass",
                "total_amount": 2000,
                "advance_paid": 0,
            },
        ).get_json()["order"]

        self.owner_client.post(
            f"/api/owner/orders/{o1['id']}/payments",
            json={"amount": 500, "mode": "UPI", "note": "Second installment"},
        )

        # Create Customer B with 1 order
        o_b = self.owner_client.post(
            "/api/owner/orders",
            json={
                "new_customer": {"name": "Bina Devi", "phone": "9822222222", "pin": "2222"},
                "description": "Door Glass",
                "total_amount": 4000,
                "advance_paid": 500,
            },
        ).get_json()["order"]

        # Owner checks Customer A's ledger via API
        owner_ledger_res = self.owner_client.get(f"/api/owner/customers/{o1['customer_id']}/ledger")
        self.assertEqual(owner_ledger_res.status_code, 200)
        owner_ledger_data = owner_ledger_res.get_json()
        self.assertEqual(owner_ledger_data["summary"]["total_billed"], 5000.0)
        self.assertEqual(owner_ledger_data["summary"]["total_paid"], 1500.0)
        self.assertEqual(owner_ledger_data["summary"]["pending_due"], 3500.0)
        # Events oldest->newest: +3000 (bal 3000), -1000 (bal 2000), +2000 (bal 4000), -500 (bal 3500)
        # Returned newest first:
        entries = owner_ledger_data["ledger"]
        self.assertEqual(len(entries), 4)
        self.assertEqual(entries[0]["entry_type"], "Payment")
        self.assertEqual(entries[0]["running_balance"], 3500.0)
        self.assertEqual(entries[-1]["entry_type"], "Order Bill")
        self.assertEqual(entries[-1]["running_balance"], 3000.0)

        # Unauthenticated bill & statement blocked
        anon = self.app.test_client()
        self.assertEqual(anon.get(f"/bill/{o1['id']}").status_code, 401)
        self.assertEqual(anon.get(f"/owner/customers/{o1['customer_id']}/statement").status_code, 401)

        # Customer A logs in & checks /api/customer/ledger
        self.customer_client.post(
            "/api/customer/login",
            json={"phone": "9811111111", "pin": "1111"},
        )
        cust_ledger = self.customer_client.get("/api/customer/ledger").get_json()
        self.assertEqual(cust_ledger["summary"]["pending_due"], 3500.0)
        self.assertEqual(len(cust_ledger["ledger"]), 4)

        # Customer A cannot access Customer B's bill (403) or owner statement (401)
        self.assertEqual(self.customer_client.get(f"/bill/{o_b['id']}").status_code, 403)
        self.assertEqual(
            self.customer_client.get(f"/owner/customers/{o1['customer_id']}/statement").status_code,
            401,
        )

        # Customer A CAN view their own bill (both /bill/<id> and /orders/<id>/bill)
        bill_res = self.customer_client.get(f"/bill/{o1['id']}")
        self.assertEqual(bill_res.status_code, 200)
        bill_html = bill_res.get_data(as_text=True)
        self.assertIn("Metro Glass", bill_html)
        self.assertIn(o1["order_number"], bill_html)
        self.assertIn("metroglass@upi", bill_html)
        self.assertIn("Second installment", bill_html)
        self.assertEqual(self.customer_client.get(f"/orders/{o2['id']}/bill").status_code, 200)

        # Owner can view any bill and any customer's statement
        self.assertEqual(self.owner_client.get(f"/bill/{o_b['id']}").status_code, 200)
        self.assertEqual(self.owner_client.get("/bill/99999").status_code, 404)
        stmt_res = self.owner_client.get(f"/owner/customers/{o1['customer_id']}/statement")
        self.assertEqual(stmt_res.status_code, 200)
        stmt_html = stmt_res.get_data(as_text=True)
        self.assertIn("Amit Shah", stmt_html)
        self.assertIn("Order Bill", stmt_html)
        self.assertIn("Payment", stmt_html)

    def test_custom_order_numbers_multi_item_order_date_and_bill_rendering(self):
        self._login_owner("admin", "1234")

        # Verify Owner Console HTML no longer contains delivery slot UI
        owner_html = self.owner_client.get("/owner-app").get_data(as_text=True)
        self.assertNotIn("oc-slot-chips", owner_html)
        self.assertNotIn("Delivery Time Slot", owner_html)
        self.assertIn("Order Placed Date", owner_html)

        # 1. Custom numeric slip #4416 with backdated order_date
        r1 = self.owner_client.post(
            "/api/owner/orders",
            json={
                "order_number": "4416",
                "order_date": "2026-12-20",
                "new_customer": {"name": "Kiran Bhai", "phone": "9833333333", "pin": "3333"},
                "items": [
                    {
                        "category": "Frosting / Acid",
                        "detail": "12mm Tuff frosting",
                        "size_note": "36 x 72 inch",
                        "quantity": 14,
                        "unit": "pcs",
                    }
                ],
                "total_amount": 8400,
                "advance_paid": 2400,
                "expected_date": "2026-12-26",
            },
        )
        self.assertEqual(r1.status_code, 201)
        o1 = r1.get_json()["order"]
        self.assertEqual(o1["order_number"], "4416")
        self.assertEqual(o1["order_date"], "2026-12-20")
        self.assertEqual(o1["category"], "Frosting / Acid")
        self.assertEqual(o1["quantity"], 14)
        self.assertNotIn("delivery_slot", o1)
        self.assertNotIn("delivery_time", o1)

        # Dashboard suggests next numeric slip 4417
        dash = self.owner_client.get("/api/owner/dashboard").get_json()
        self.assertEqual(dash["next_order_number"], "4417")

        # 2. Two separate orders sharing non-unique label "JobWork", defaulting order_date to IST today
        jw1 = self.owner_client.post(
            "/api/owner/orders",
            json={
                "order_number": "JobWork",
                "customer_id": o1["customer_id"],
                "items": [
                    {
                        "category": "Fluted / Reeding",
                        "detail": "5mm grey small fluted",
                        "size_note": "24 x 48 inch",
                        "quantity": 2,
                    },
                    {
                        "category": "Grey / Tinted / Reflective",
                        "detail": "5mm grey Ref",
                        "size_note": "18 x 36 inch",
                        "quantity": 2,
                    },
                ],
                "total_amount": 1800,
                "expected_date": "2026-12-27",
            },
        )
        self.assertEqual(jw1.status_code, 201)
        jw1_order = jw1.get_json()["order"]
        self.assertEqual(jw1_order["order_number"], "JobWork")
        self.assertEqual(jw1_order["order_date"], ist_today().strftime("%Y-%m-%d"))
        self.assertEqual(jw1_order["quantity"], 4)
        self.assertEqual(len(jw1_order["items"]), 2)

        jw2 = self.owner_client.post(
            "/api/owner/orders",
            json={
                "order_number": "JobWork",
                "order_date": "2027-01-05",
                "customer_id": o1["customer_id"],
                "items": [
                    {
                        "category": "JobWork",
                        "detail": "Edge polish 10mm",
                        "quantity": 6,
                    }
                ],
                "total_amount": 600,
            },
        )
        self.assertEqual(jw2.status_code, 201)
        self.assertEqual(jw2.get_json()["order"]["order_number"], "JobWork")
        self.assertEqual(jw2.get_json()["order"]["order_date"], "2027-01-05")

        # Bill renders multi-item categories, sizes, quantities, order_date, and delivery date without slots
        bill_html = self.owner_client.get(f"/bill/{jw1_order['id']}").get_data(as_text=True)
        self.assertIn("#JobWork", bill_html)
        self.assertIn("Fluted / Reeding", bill_html)
        self.assertIn("5mm grey small fluted", bill_html)
        self.assertIn("24 x 48 inch", bill_html)
        self.assertIn("5mm grey Ref", bill_html)
        self.assertIn("27 Dec 2026", bill_html)
        self.assertNotIn("સાંજે", bill_html)

    def test_safe_sqlite_migration_preserves_data_and_relaxes_unique_index(self):
        legacy_dir = tempfile.TemporaryDirectory()
        try:
            legacy_db = Path(legacy_dir.name) / "legacy.db"
            conn = sqlite3.connect(legacy_db)
            conn.executescript(
                """
                CREATE TABLE app_settings (
                    id INTEGER PRIMARY KEY,
                    business_name VARCHAR(120) NOT NULL,
                    upi_id VARCHAR(120) NOT NULL,
                    phone VARCHAR(20) NOT NULL,
                    owner_username VARCHAR(80) NOT NULL,
                    owner_pin_hash VARCHAR(255) NOT NULL,
                    updated_at DATETIME NOT NULL
                );
                CREATE TABLE customers (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(120) NOT NULL,
                    phone VARCHAR(20) NOT NULL UNIQUE,
                    pin_hash VARCHAR(255) NOT NULL,
                    created_at DATETIME NOT NULL
                );
                CREATE TABLE orders (
                    id INTEGER PRIMARY KEY,
                    order_number VARCHAR(32) NOT NULL,
                    customer_id INTEGER NOT NULL,
                    description TEXT NOT NULL,
                    total_amount NUMERIC(12, 2) NOT NULL,
                    paid_amount NUMERIC(12, 2) NOT NULL,
                    due_amount NUMERIC(12, 2) NOT NULL,
                    status VARCHAR(32) NOT NULL,
                    expected_date VARCHAR(20),
                    notes TEXT,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                );
                CREATE UNIQUE INDEX ix_orders_order_number ON orders (order_number);
                CREATE TABLE payments (
                    id INTEGER PRIMARY KEY,
                    order_id INTEGER NOT NULL,
                    customer_id INTEGER NOT NULL,
                    amount NUMERIC(12, 2) NOT NULL,
                    mode VARCHAR(20) NOT NULL,
                    note VARCHAR(255),
                    created_at DATETIME NOT NULL
                );
                INSERT INTO customers VALUES (1, 'Legacy User', '9800000000', 'hash', '2026-12-01 10:00:00');
                INSERT INTO orders VALUES (1, 'ORD-1001', 1, 'Legacy glass', 1000.00, 0.00, 1000.00, 'Order Received', '', '', '2026-12-01 10:00:00', '2026-12-01 10:00:00');
                """
            )
            conn.commit()
            conn.close()

            migrated_app = create_app(
                {
                    "TESTING": True,
                    "SQLALCHEMY_DATABASE_URI": f"sqlite:///{legacy_db.as_posix()}",
                    "SECRET_KEY": "test-secret-key",
                    "SESSION_COOKIE_SECURE": False,
                }
            )
            client = migrated_app.test_client()
            client.post("/api/owner/login", json={"username": "admin", "pin": "1234"})

            # Legacy row preserved and new fields defaulted cleanly
            dash = client.get("/api/owner/dashboard").get_json()
            self.assertEqual(len(dash["orders"]), 1)
            self.assertEqual(dash["orders"][0]["order_number"], "ORD-1001")
            self.assertEqual(dash["orders"][0]["description"], "Legacy glass")
            self.assertEqual(len(dash["customers"]), 1)
            self.assertEqual(dash["customers"][0]["name"], "Legacy User")
            self.assertEqual(dash["customers"][0]["aadhaar_status"], "unverified")
            self.assertEqual(dash["customers"][0]["aadhaar_last4"], "")
            self.assertEqual(dash["customers"][0]["aadhaar_masked"], "")
            self.assertNotIn("aadhaar_hash", dash["customers"][0])

            # Confirm new columns exist on customers table
            with migrated_app.app_context():
                cust_cols = {
                    row[1]
                    for row in db.session.execute(
                        db.text("PRAGMA table_info(customers)")
                    ).fetchall()
                }
                for expected_col in (
                    "aadhaar_last4",
                    "aadhaar_hash",
                    "aadhaar_status",
                    "aadhaar_verified_at",
                ):
                    self.assertIn(expected_col, cust_cols)

            # Can insert duplicate non-unique order_number after migration
            for _ in range(2):
                res = client.post(
                    "/api/owner/orders",
                    json={
                        "order_number": "JobWork",
                        "customer_id": 1,
                        "items": [{"category": "JobWork", "detail": "Hole drill", "quantity": 2}],
                        "total_amount": 300,
                    },
                )
                self.assertEqual(res.status_code, 201)

            with migrated_app.app_context():
                db.session.remove()
                db.engine.dispose()
        finally:
            legacy_dir.cleanup()

    def test_customer_order_and_payment_filters(self):
        self._login_owner("admin", "1234")

        # Verify Customer App HTML contains both filter chip groups
        cust_html = self.customer_client.get("/customer-app").get_data(as_text=True)
        for label in ("Placed", "Preparation", "Completed", "Delivered", "Pending / Unpaid"):
            self.assertIn(label, cust_html)
        self.assertIn("ca-status-filters", cust_html)
        self.assertIn("ca-payment-filters", cust_html)

        # Create customer with 4 orders covering all statuses and paid/unpaid states
        o_placed = self.owner_client.post(
            "/api/owner/orders",
            json={
                "new_customer": {"name": "Filter Tester", "phone": "9844444444", "pin": "4444"},
                "description": "Order 1",
                "total_amount": 1000,
                "advance_paid": 0,
            },
        ).get_json()["order"]
        cust_id = o_placed["customer_id"]

        o_prog = self.owner_client.post(
            "/api/owner/orders",
            json={
                "customer_id": cust_id,
                "description": "Order 2",
                "total_amount": 2000,
                "advance_paid": 2000,
            },
        ).get_json()["order"]
        self.owner_client.patch(f"/api/owner/orders/{o_prog['id']}/status", json={"status": "In Progress"})

        o_ready = self.owner_client.post(
            "/api/owner/orders",
            json={
                "customer_id": cust_id,
                "description": "Order 3",
                "total_amount": 1500,
                "advance_paid": 500,
            },
        ).get_json()["order"]
        self.owner_client.patch(f"/api/owner/orders/{o_ready['id']}/status", json={"status": "Ready"})

        o_deliv = self.owner_client.post(
            "/api/owner/orders",
            json={
                "customer_id": cust_id,
                "description": "Order 4",
                "total_amount": 3000,
                "advance_paid": 3000,
            },
        ).get_json()["order"]
        self.owner_client.patch(f"/api/owner/orders/{o_deliv['id']}/status", json={"status": "Delivered"})

        # Login customer
        self.customer_client.post("/api/customer/login", json={"phone": "9844444444", "pin": "4444"})

        # Unfiltered
        res_all = self.customer_client.get("/api/customer/orders").get_json()
        self.assertEqual(res_all["total_count"], 4)
        self.assertEqual(res_all["filtered_count"], 4)

        # Case-insensitive status filters mapping to app statuses
        placed_res = self.customer_client.get("/api/customer/orders?status=PLACED").get_json()
        self.assertEqual([o["id"] for o in placed_res["orders"]], [o_placed["id"]])

        prep_res = self.customer_client.get("/api/customer/orders?status=Preparation").get_json()
        self.assertEqual([o["id"] for o in prep_res["orders"]], [o_prog["id"]])

        comp_res = self.customer_client.get("/api/customer/orders?status=completed").get_json()
        self.assertEqual([o["id"] for o in comp_res["orders"]], [o_ready["id"]])

        deliv_res = self.customer_client.get("/api/customer/orders?status=delivered").get_json()
        self.assertEqual([o["id"] for o in deliv_res["orders"]], [o_deliv["id"]])

        # Payment status filters
        paid_res = self.customer_client.get("/api/customer/orders?payment_status=paid").get_json()
        self.assertEqual({o["id"] for o in paid_res["orders"]}, {o_prog["id"], o_deliv["id"]})

        pending_res = self.customer_client.get("/api/customer/orders?payment_status=pending").get_json()
        self.assertEqual({o["id"] for o in pending_res["orders"]}, {o_placed["id"], o_ready["id"]})

        unpaid_res = self.customer_client.get("/api/customer/orders?payment_status=unpaid").get_json()
        self.assertEqual({o["id"] for o in unpaid_res["orders"]}, {o_placed["id"], o_ready["id"]})

        # Combined filters (status + payment_status) on both endpoints
        combo_res = self.customer_client.get(
            "/api/customer/orders?status=completed&payment_status=pending"
        ).get_json()
        self.assertEqual([o["id"] for o in combo_res["orders"]], [o_ready["id"]])

        combo_empty = self.customer_client.get(
            "/api/customer/orders?status=delivered&payment_status=pending"
        ).get_json()
        self.assertEqual(combo_empty["orders"], [])
        self.assertEqual(combo_empty["total_count"], 4)
        self.assertEqual(combo_empty["filtered_count"], 0)

        # Dashboard query param filtering preserves full account summary
        dash_filtered = self.customer_client.get(
            "/api/customer/dashboard?status=placed&payment_status=pending"
        ).get_json()
        self.assertEqual(len(dash_filtered["orders"]), 1)
        self.assertEqual(dash_filtered["total_orders_count"], 4)
        self.assertEqual(dash_filtered["filtered_orders_count"], 1)
        self.assertEqual(dash_filtered["summary"]["total_billed"], 7500.0)
        self.assertEqual(dash_filtered["summary"]["pending_due"], 2000.0)

    def test_privacy_safe_aadhaar_verification_flow(self):
        # Verify HTML hooks exist in both apps
        cust_html = self.customer_client.get("/customer-app").get_data(as_text=True)
        self.assertIn("ca-aadhaar-modal", cust_html)
        self.assertIn("ca-aadhaar-consent", cust_html)
        owner_html = self.owner_client.get("/owner-app").get_data(as_text=True)
        self.assertIn("oc-ledger-aadhaar-panel", owner_html)
        self.assertIn("oc-aadhaar-verify-btn", owner_html)
        self.assertIn("oc-aadhaar-reject-btn", owner_html)

        # Auth checks
        self.assertEqual(self.customer_client.post("/api/customer/aadhaar", json={}).status_code, 401)

        # Signup customer & login owner
        signup = self.customer_client.post(
            "/api/customer/signup",
            json={"name": "Meera Joshi", "phone": "9855555555", "pin": "5555"},
        )
        self.assertEqual(signup.status_code, 201)
        cust_id = signup.get_json()["customer"]["id"]
        self._login_owner("admin", "1234")

        # Customer cannot call owner verification endpoint
        self.assertEqual(
            self.customer_client.patch(
                f"/api/owner/customers/{cust_id}/aadhaar",
                json={"action": "verify"},
            ).status_code,
            401,
        )

        # Owner cannot mark unsubmitted customer verified
        self.assertEqual(
            self.owner_client.patch(
                f"/api/owner/customers/{cust_id}/aadhaar",
                json={"action": "verify"},
            ).status_code,
            400,
        )

        # Missing consent rejected
        self.assertEqual(
            self.customer_client.post(
                "/api/customer/aadhaar",
                json={"mode": "last4", "aadhaar_last4": "4321", "consent": False},
            ).status_code,
            400,
        )

        # Invalid last4 values rejected (including accidental 12-digit paste)
        for bad_last4 in ("12", "abcd", "12345", "234567890123"):
            self.assertEqual(
                self.customer_client.post(
                    "/api/customer/aadhaar",
                    json={"mode": "last4", "aadhaar_last4": bad_last4, "consent": True},
                ).status_code,
                400,
                f"Expected rejection for last4={bad_last4}",
            )

        # Submit valid last 4 digits only
        res_last4 = self.customer_client.post(
            "/api/customer/aadhaar",
            json={"mode": "last4", "aadhaar_last4": "6789", "consent": True},
        )
        self.assertEqual(res_last4.status_code, 200)
        cust_payload = res_last4.get_json()["customer"]
        self.assertEqual(cust_payload["aadhaar_last4"], "6789")
        self.assertEqual(cust_payload["aadhaar_masked"], "XXXX-XXXX-6789")
        self.assertEqual(cust_payload["aadhaar_status"], "pending_review")
        self.assertIsNone(cust_payload["aadhaar_verified_at"])
        self.assertNotIn("aadhaar_hash", cust_payload)

        with self.app.app_context():
            db_cust = db.session.get(Customer, cust_id)
            self.assertIsNone(db_cust.aadhaar_hash)

        # Invalid 12-digit numbers rejected
        for bad_full in ("012345678901", "123456789012", "222222222222", "987654321098", "23456", "2345abcd0123"):
            self.assertEqual(
                self.customer_client.post(
                    "/api/customer/aadhaar",
                    json={"mode": "full", "aadhaar_number": bad_full, "consent": True},
                ).status_code,
                400,
                f"Expected rejection for full={bad_full}",
            )

        # Submit valid 12-digit number with spaces -> hashed with SECRET_KEY, never stored raw
        raw_number = "4567 8912 3456"
        clean_number = "456789123456"
        res_full = self.customer_client.post(
            "/api/customer/aadhaar",
            json={"mode": "full", "aadhaar_number": raw_number, "consent": True},
        )
        self.assertEqual(res_full.status_code, 200)
        full_text = res_full.get_data(as_text=True)
        self.assertNotIn(clean_number, full_text)
        self.assertNotIn("aadhaar_hash", full_text)
        self.assertEqual(res_full.get_json()["customer"]["aadhaar_masked"], "XXXX-XXXX-3456")

        with self.app.app_context():
            db_cust = db.session.get(Customer, cust_id)
            expected_hash = hash_aadhaar(clean_number, "test-secret-key")
            self.assertEqual(db_cust.aadhaar_hash, expected_hash)
            self.assertNotEqual(db_cust.aadhaar_hash, clean_number)
            self.assertEqual(db_cust.aadhaar_last4, "3456")
            self.assertEqual(db_cust.aadhaar_status, "pending_review")

        # Owner verifies customer & aadhaar_hash never appears in any owner/customer API response
        verify_res = self.owner_client.patch(
            f"/api/owner/customers/{cust_id}/aadhaar",
            json={"action": "verify"},
        )
        self.assertEqual(verify_res.status_code, 200)
        verify_data = verify_res.get_json()
        self.assertEqual(verify_data["customer"]["aadhaar_status"], "verified")
        self.assertIsNotNone(verify_data["customer"]["aadhaar_verified_at"])
        self.assertNotIn("aadhaar_hash", verify_res.get_data(as_text=True))
        self.assertNotIn(clean_number, verify_res.get_data(as_text=True))

        for endpoint_client, url in (
            (self.customer_client, "/api/customer/me"),
            (self.customer_client, "/api/customer/dashboard"),
            (self.owner_client, "/api/owner/dashboard"),
            (self.owner_client, f"/api/owner/customers/{cust_id}/ledger"),
        ):
            raw_body = endpoint_client.get(url).get_data(as_text=True)
            self.assertNotIn("aadhaar_hash", raw_body, f"aadhaar_hash leaked in {url}")
            self.assertNotIn(clean_number, raw_body, f"raw Aadhaar leaked in {url}")

        # Owner marks Reject / Needs Re-check
        reject_res = self.owner_client.patch(
            f"/api/owner/customers/{cust_id}/aadhaar",
            json={"action": "reject"},
        )
        self.assertEqual(reject_res.status_code, 200)
        reject_cust = reject_res.get_json()["customer"]
        self.assertEqual(reject_cust["aadhaar_status"], "unverified")
        self.assertIsNone(reject_cust["aadhaar_verified_at"])
        self.assertEqual(reject_cust["aadhaar_masked"], "XXXX-XXXX-3456")


if __name__ == "__main__":
    unittest.main()
