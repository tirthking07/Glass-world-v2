"""End-to-end tests for the Dual-Mode Order Tracking & Payment Ledger PWA."""

import os
from pathlib import Path
import tempfile
import unittest

from werkzeug.security import check_password_hash

from app import _resolve_database_uri, create_app
from models import Customer, Order, Payment, db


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

        # Partial payment of 1500
        pay_res = self.owner_client.post(
            f"/api/owner/orders/{order_id}/payments",
            json={"amount": 1500, "mode": "Cash", "date": "2026-12-18", "note": "Part payment"},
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


if __name__ == "__main__":
    unittest.main()
