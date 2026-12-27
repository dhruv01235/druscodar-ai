"""Razorpay checkout (order -> signature verify -> activate), webhook,
30-din expiry, admin panel. Asal keys nahi — sab mock/test mode."""
import hashlib, hmac, json, os, sys, tempfile, threading, time, unittest, uuid
import urllib.error, urllib.request
from unittest import mock
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "pay.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import billing, credits, db, security
from dhruvcoder.server import Handler
from http.server import ThreadingHTTPServer
db.init_db()
srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

def call(path, method="GET", body=None, token=None, headers=None, raw=None):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", method=method,
        data=raw if raw is not None else
             (json.dumps(body).encode() if body is not None else None),
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if token else {}),
                 **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)

def make_user(plan="free", admin=0):
    email = f"pay-{uuid.uuid4().hex[:10]}@test.in"
    uid = db.execute("INSERT INTO users(email,password_hash,plan,is_admin)"
                     " VALUES(?,?,?,?)", (email, "x", plan, admin))
    u = {"id": uid, "email": email, "plan": plan, "is_admin": admin}
    u["token"] = security.new_session(uid, u)
    return u

KEYS = {"RAZORPAY_KEY_ID": "rzp_test_123", "RAZORPAY_KEY_SECRET": "secret123",
        "RAZORPAY_WEBHOOK_SECRET": "whsecret"}

class Checkout(unittest.TestCase):
    def test_no_keys_no_activation(self):
        u = make_user()
        with mock.patch.dict(os.environ, {"RAZORPAY_KEY_ID": "",
                                          "RAZORPAY_KEY_SECRET": "",
                                          "DHRUVCODER_DEMO_BILLING": ""}):
            d = billing.checkout(u["id"], "standard")
        self.assertEqual(d["mode"], "unpaid")
        self.assertIn("setup ho raha hai", d["note"])
        self.assertEqual(db.one("SELECT plan FROM users WHERE id=?",
                                (u["id"],))["plan"], "free")

    def test_order_verify_activate(self):
        u = make_user()
        with mock.patch.dict(os.environ, KEYS), \
             mock.patch.object(billing, "_razorpay_order",
                               lambda uid, plan, amt: {"id": "order_abc"}):
            d = billing.checkout(u["id"], "standard")
            self.assertEqual(d["mode"], "razorpay")
            self.assertEqual(d["amount_inr"], 149)
            # Galat signature = activate nahi
            with self.assertRaises(ValueError):
                billing.verify_payment(u["id"], "order_abc", "pay_1", "galat")
            sig = hmac.new(b"secret123", b"order_abc|pay_1",
                           hashlib.sha256).hexdigest()
            out = billing.verify_payment(u["id"], "order_abc", "pay_1", sig)
        self.assertEqual(out["plan"], "standard")
        self.assertEqual(out["credits"]["credits_remaining"], 100)
        row = db.one("SELECT plan,plan_expires_at FROM users WHERE id=?", (u["id"],))
        self.assertEqual(row["plan"], "standard")
        self.assertGreater(row["plan_expires_at"], time.time() + 29 * 86400)

    def test_webhook_activates_and_idempotent(self):
        u = make_user()
        with mock.patch.dict(os.environ, KEYS), \
             mock.patch.object(billing, "_razorpay_order",
                               lambda uid, plan, amt: {"id": "order_wh"}):
            billing.checkout(u["id"], "pro")
            body = json.dumps({"event": "payment.captured", "payload":
                {"payment": {"entity": {"id": "pay_wh",
                                        "order_id": "order_wh"}}}}).encode()
            sig = hmac.new(b"whsecret", body, hashlib.sha256).hexdigest()
            code, d = call("/api/billing/webhook", "POST", raw=body,
                           headers={"X-Razorpay-Signature": sig})
            self.assertEqual(code, 200); self.assertTrue(d["activated"])
            # Dobara webhook = no-op, credits dobara reset nahi
            credits.charge(u["id"], "pro", "pipeline")
            code, d = call("/api/billing/webhook", "POST", raw=body,
                           headers={"X-Razorpay-Signature": sig})
            self.assertEqual(code, 200)
            self.assertEqual(credits.balance(u["id"], "pro")["credits_remaining"], 299)
            # Galat signature reject
            code, d = call("/api/billing/webhook", "POST", raw=body,
                           headers={"X-Razorpay-Signature": "galat"})
            self.assertEqual(code, 400)

    def test_expiry_back_to_free(self):
        u = make_user()
        billing.activate_plan(u["id"], "standard", source="test")
        db.execute("UPDATE users SET plan_expires_at=? WHERE id=?",
                   (time.time() - 10, u["id"]))
        code, d = call("/api/me", token=u["token"])
        self.assertEqual(d["plan"], "free")
        self.assertEqual(d["expired_plan"], "standard")
        # Model Setup wapas khul gaya
        code, d = call("/api/setup/current", token=u["token"])
        self.assertFalse(d["locked"])

class Admin(unittest.TestCase):
    def test_admin_only_and_actions(self):
        admin = make_user(admin=1); user = make_user("standard")
        credits.balance(user["id"], "standard")
        code, d = call("/api/admin/users", token=user["token"])
        self.assertEqual(code, 403)
        code, d = call("/api/admin/users", token=admin["token"])
        self.assertEqual(code, 200)
        mine = [x for x in d["users"] if x["id"] == user["id"]][0]
        self.assertEqual(mine["credits_remaining"], 100)
        # Plan haath se badlo
        code, d = call(f"/api/admin/users/{user['id']}/plan", "POST",
                       {"plan": "pro", "days": 30}, admin["token"])
        self.assertEqual(code, 200)
        self.assertEqual(db.one("SELECT plan FROM users WHERE id=?",
                                (user["id"],))["plan"], "pro")
        # Credits jodo-ghatao
        code, d = call(f"/api/admin/users/{user['id']}/credits", "POST",
                       {"delta": 10}, admin["token"])
        self.assertEqual(d["credits"]["credits_remaining"], 310)
        code, d = call(f"/api/admin/users/{user['id']}/credits", "POST",
                       {"delta": -20}, admin["token"])
        self.assertEqual(d["credits"]["credits_remaining"], 290)
        # Audit log mein admin actions
        acts = [r["action"] for r in db.query(
            "SELECT action FROM audit_log WHERE user_id=?", (admin["id"],))]
        self.assertIn("admin_set_plan", acts)
        self.assertIn("admin_credits", acts)
        # Metrics + payments
        code, d = call("/api/admin/metrics", token=admin["token"])
        self.assertEqual(code, 200); self.assertIn("revenue_inr", d)
        code, d = call("/api/admin/payments", token=admin["token"])
        self.assertEqual(code, 200); self.assertIn("payments", d)

if __name__ == "__main__":
    unittest.main()
