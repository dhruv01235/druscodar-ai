"""Founder-audit free fixes: password reset, email verify, refund,
bill, auto-renew, support, backup, data delete, analytics, pages.
Asal keys/email nahi — sab mock/test mode."""
import hashlib, hmac, json, os, sys, tempfile, threading, time, unittest, uuid
import urllib.error, urllib.request
from unittest import mock
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "f.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import account, billing, db, security
from dhruvcoder.server import Handler
from http.server import ThreadingHTTPServer
db.init_db()
srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
KEYS = {"RAZORPAY_KEY_ID": "rzp_test_123", "RAZORPAY_KEY_SECRET": "secret123",
        "RAZORPAY_WEBHOOK_SECRET": "whsecret"}


def call(path, method="GET", body=None, token=None, raw=False):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read()
            return r.status, data if raw else json.loads(data or b"{}")
    except urllib.error.HTTPError as e:
        data = e.read()
        return e.code, data if raw else json.loads(data or b"{}")


def register(pw="majboot12345"):
    db.execute("DELETE FROM rate_limits WHERE key LIKE 'reg-ip:%'")
    email = f"f-{uuid.uuid4().hex[:10]}@test.in"
    code, d = call("/api/auth/register", "POST",
                   {"email": email, "password": pw})
    assert code == 200, d
    return email, pw, d


def make_admin():
    email = f"adm-{uuid.uuid4().hex[:8]}@test.in"
    uid = db.execute("INSERT INTO users(email,password_hash,is_admin,email_verified)"
                     " VALUES(?,?,1,1)", (email, "x"))
    u = {"id": uid, "email": email, "plan": "free", "is_admin": 1}
    return uid, security.new_session(uid, u)


class ResetVerify(unittest.TestCase):
    def test_register_unverified_then_verify(self):
        email, pw, d = register()
        self.assertFalse(d["user"]["email_verified"])
        self.assertFalse(d["mail_configured"])  # test env mein email nahi
        uid = d["user"]["id"]
        token = account.make_token(uid, "verify")
        code, out = call("/api/auth/verify", "POST", {"token": token})
        self.assertEqual(code, 200)
        code, me = call("/api/me", token=d["token"])
        self.assertTrue(me["email_verified"])
        # token dobara nahi chalega
        code, _ = call("/api/auth/verify", "POST", {"token": token})
        self.assertEqual(code, 400)

    def test_forgot_generic_and_reset_flow(self):
        email, pw, d = register()
        code, out = call("/api/auth/forgot", "POST", {"email": email})
        self.assertEqual(code, 200)
        code2, out2 = call("/api/auth/forgot", "POST",
                           {"email": "koi-nahi-" + uuid.uuid4().hex[:6] + "@test.in"})
        self.assertEqual(code2, 200)
        self.assertEqual(out["note"], out2["note"])  # enumeration nahi
        token = account.make_token(d["user"]["id"], "reset")
        code, out = call("/api/auth/reset", "POST",
                         {"token": token, "password": "nayaPass123"})
        self.assertEqual(code, 200)
        # purana token/session band, naya password chalega
        code, _ = call("/api/me", token=d["token"])
        self.assertEqual(code, 401)
        code, login = call("/api/auth/login", "POST",
                           {"email": email, "password": "nayaPass123"})
        self.assertEqual(code, 200)
        # kamzor password reset par bhi nahi
        token2 = account.make_token(d["user"]["id"], "reset")
        code, _ = call("/api/auth/reset", "POST",
                       {"token": token2, "password": "chhota1"})
        self.assertEqual(code, 400)

    def test_admin_reset_link_and_verify(self):
        email, pw, d = register()
        _, atok = make_admin()
        code, out = call(f"/api/admin/users/{d['user']['id']}/reset-link",
                         "POST", {}, token=atok)
        self.assertEqual(code, 200)
        self.assertIn("?reset=", out["reset_link"])
        code, _ = call(f"/api/admin/users/{d['user']['id']}/verify",
                       "POST", {}, token=atok)
        self.assertEqual(code, 200)
        # bina admin ke nahi
        code, _ = call(f"/api/admin/users/{d['user']['id']}/reset-link",
                       "POST", {}, token=d["token"])
        self.assertEqual(code, 403)

    def test_change_password_and_logout_all(self):
        email, pw, d = register()
        code, out = call("/api/account/change-password", "POST",
                         {"old_password": pw, "new_password": "badlaPass99"},
                         token=d["token"])
        self.assertEqual(code, 200)
        code, _ = call("/api/me", token=d["token"])
        self.assertEqual(code, 401)


class RefundInvoice(unittest.TestCase):
    def paid_payment(self, plan="standard"):
        email, pw, d = register()
        uid = d["user"]["id"]
        billing.activate_plan(uid, plan, source="test")
        pid = db.execute(
            "INSERT INTO payments(user_id,plan,amount_inr,status,"
            "razorpay_order_id,razorpay_payment_id,invoice_no,paid_at)"
            " VALUES(?,?,149,'paid','order_x','pay_x','DC-2026-000001',?)",
            (uid, plan, time.time()))
        return uid, d["token"], pid

    def test_refund_no_keys_setup_message(self):
        uid, tok, pid = self.paid_payment()
        _, atok = make_admin()
        with mock.patch.dict(os.environ, {"RAZORPAY_KEY_ID": "",
                                          "RAZORPAY_KEY_SECRET": ""}):
            code, out = call(f"/api/admin/payments/{pid}/refund",
                             "POST", {}, token=atok)
        self.assertEqual(code, 400)
        self.assertIn("setup ho raha hai", out["error"])
        self.assertEqual(db.one("SELECT status FROM payments WHERE id=?",
                                (pid,))["status"], "paid")

    def test_refund_mock_downgrades(self):
        uid, tok, pid = self.paid_payment()
        _, atok = make_admin()
        with mock.patch.dict(os.environ, KEYS), \
             mock.patch.object(billing, "_razorpay_api",
                               lambda m, p, payload=None: {"id": "rfnd_1"}):
            code, out = call(f"/api/admin/payments/{pid}/refund",
                             "POST", {}, token=atok)
        self.assertEqual(code, 200, out)
        row = db.one("SELECT status,refund_id FROM payments WHERE id=?", (pid,))
        self.assertEqual(row["status"], "refunded")
        self.assertEqual(db.one("SELECT plan FROM users WHERE id=?",
                                (uid,))["plan"], "free")
        # dobara refund nahi
        with mock.patch.dict(os.environ, KEYS):
            code, _ = call(f"/api/admin/payments/{pid}/refund",
                           "POST", {}, token=atok)
        self.assertEqual(code, 400)

    def test_invoice_pdf_own_only(self):
        uid, tok, pid = self.paid_payment()
        code, data = call(f"/api/billing/invoice/{pid}", token=tok, raw=True)
        self.assertEqual(code, 200)
        self.assertTrue(data.startswith(b"%PDF"))
        _, _, other = register()
        code, _ = call(f"/api/billing/invoice/{pid}", token=other["token"])
        self.assertEqual(code, 404)
        code, inv = call("/api/billing/invoices", token=tok)
        self.assertEqual(inv["invoices"][0]["invoice_no"], "DC-2026-000001")


class Subscription(unittest.TestCase):
    def test_no_keys_setup_one_time_unaffected(self):
        email, pw, d = register()
        with mock.patch.dict(os.environ, {"RAZORPAY_KEY_ID": "",
                                          "RAZORPAY_KEY_SECRET": "",
                                          "DHRUVCODER_DEMO_BILLING": ""}):
            code, out = call("/api/billing/checkout", "POST",
                             {"plan": "standard", "auto_renew": True},
                             token=d["token"])
        self.assertEqual(out["mode"], "unpaid")
        self.assertIn("setup ho raha hai", out["note"])

    def test_subscribe_verify_cancel_mock(self):
        email, pw, d = register()
        uid = d["user"]["id"]
        def fake_api(method, path, payload=None):
            if path == "/v1/plans":
                return {"id": "plan_test1"}
            if path == "/v1/subscriptions":
                return {"id": "sub_test1"}
            if path.endswith("/cancel"):
                return {"id": "sub_test1", "status": "cancelled"}
            raise AssertionError(path)
        with mock.patch.dict(os.environ, KEYS), \
             mock.patch.object(billing, "_razorpay_api", fake_api):
            code, out = call("/api/billing/checkout", "POST",
                             {"plan": "standard", "auto_renew": True},
                             token=d["token"])
            self.assertEqual(out["mode"], "razorpay_subscription", out)
            sig = hmac.new(b"secret123", b"pay_sub1|sub_test1",
                           hashlib.sha256).hexdigest()
            code, v = call("/api/billing/verify", "POST",
                           {"razorpay_subscription_id": "sub_test1",
                            "razorpay_payment_id": "pay_sub1",
                            "razorpay_signature": sig}, token=d["token"])
            self.assertEqual(code, 200, v)
            self.assertEqual(db.one("SELECT plan FROM users WHERE id=?",
                                    (uid,))["plan"], "standard")
            code, st = call("/api/billing/subscription", token=d["token"])
            self.assertEqual(st["subscription"]["status"], "active")
            code, c = call("/api/billing/subscription/cancel", "POST", {},
                           token=d["token"])
            self.assertEqual(code, 200, c)


class SupportBackupData(unittest.TestCase):
    def test_ticket_and_admin(self):
        code, out = call("/api/support/ticket", "POST",
                         {"email": "grahak@test.in", "subject": "Madad",
                          "message": "Payment kata plan nahi mila"})
        self.assertEqual(code, 200, out)
        _, atok = make_admin()
        code, tk = call("/api/admin/tickets", token=atok)
        self.assertTrue(any(t["id"] == out["ticket_id"] for t in tk["tickets"]))
        code, _ = call(f"/api/admin/tickets/{out['ticket_id']}/status",
                       "POST", {"status": "answered"}, token=atok)
        self.assertEqual(code, 200)

    def test_backup_admin_only_no_keys(self):
        _, atok = make_admin()
        code, data = call("/api/admin/backup", token=atok, raw=True)
        self.assertEqual(code, 200)
        blob = json.loads(data)
        self.assertIn("users", blob["tables"])
        self.assertNotIn("api_key_enc", data.decode())
        self.assertNotIn("cloud_token_enc", data.decode())
        _, _, d = register()
        code, _ = call("/api/admin/backup", token=d["token"])
        self.assertEqual(code, 403)

    def test_export_and_delete(self):
        email, pw, d = register()
        code, data = call("/api/account/export", token=d["token"], raw=True)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(data)["email"], email)
        code, out = call("/api/account/delete", "POST",
                         {"password": pw, "confirm": "DELETE"},
                         token=d["token"])
        self.assertEqual(code, 200, out)
        code, _ = call("/api/me", token=d["token"])
        self.assertEqual(code, 401)
        code, _ = call("/api/auth/login", "POST",
                       {"email": email, "password": pw})
        self.assertEqual(code, 401)


class AnalyticsPages(unittest.TestCase):
    def test_track_and_analytics(self):
        code, _ = call("/api/track", "POST",
                       {"event": "pageview", "path": "/pricing"})
        self.assertEqual(code, 200)
        _, atok = make_admin()
        code, an = call("/api/admin/analytics", token=atok)
        self.assertEqual(code, 200)
        self.assertGreaterEqual(an["pageviews"], 1)
        self.assertIn("funnel", an)
        code, st = call("/api/admin/setup-status", token=atok)
        self.assertIn("email", st)

    def test_pages(self):
        for path in ("/terms", "/privacy", "/refund", "/support",
                     "/robots.txt", "/sitemap.xml"):
            code, data = call(path, raw=True)
            self.assertEqual(code, 200, path)
        code, data = call("/", raw=True)
        self.assertIn(b"/terms", data)
        self.assertIn(b"Password bhool gaye", data)
        self.assertIn(b"Mera Account", data)


if __name__ == "__main__":
    unittest.main()
