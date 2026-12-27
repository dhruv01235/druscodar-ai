"""Security audit 2026-12-27 fixes: logout revocation, atomic caps,
patch/share race, SSRF mapped IPv6, refund floor, password policy,
secret hard-fail, webhook idempotency."""
import os, sys, tempfile, threading, unittest
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "app.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
from dhruvcoder import agents, billing, credits, db, features, providers, security, sharing, workspace

db.init_db(force=True)
_n = [0]
def mkuser(plan="free"):
    _n[0] += 1
    email = f"audit{_n[0]}@test.in"
    uid = db.execute("INSERT INTO users(email,password_hash,plan) VALUES(?,?,?)",
                     (email, security.hash_password("password123"), plan))
    return {"id": uid, "email": email, "plan": plan, "is_admin": 0}

class AuditFixes(unittest.TestCase):
    def test_logout_revokes_token(self):
        u = mkuser()
        tok = security.new_session(u["id"], u)
        self.assertIsNotNone(security.user_for_token(tok))
        security.revoke_token(tok)
        self.assertIsNone(security.user_for_token(tok))
        # naya login (naya token_version) chalega
        row = db.one("SELECT * FROM users WHERE id=?", (u["id"],))
        tok2 = security.new_session(u["id"], row)
        self.assertIsNotNone(security.user_for_token(tok2))

    def test_claims_do_not_resurrect_or_grant_admin(self):
        u = mkuser()
        tok = security.new_session(u["id"], {**u, "plan": "team", "is_admin": 1})
        row = security.user_for_token(tok)
        self.assertEqual(row["plan"], "free")       # DB se, claims se nahi
        self.assertEqual(int(row["is_admin"]), 0)
        db.execute("DELETE FROM users WHERE id=?", (u["id"],))
        self.assertIsNone(security.user_for_token(tok))

    def test_password_policy_and_hash(self):
        self.assertFalse(security.password_ok("short1"))
        self.assertFalse(security.password_ok("onlyletters"))
        self.assertFalse(security.password_ok("password123"))  # aam kamzor password band
        self.assertTrue(security.password_ok("MajbootPass123"))
        h = security.hash_password("password123")
        self.assertIn("$600000$", h)
        self.assertTrue(security.verify_password("password123", h))
        # purana 200k format bhi chale
        import hashlib
        salt = bytes.fromhex("00" * 16)
        old = "pbkdf2$" + salt.hex() + "$" + hashlib.pbkdf2_hmac(
            "sha256", b"password123", salt, 200_000).hex()
        self.assertTrue(security.verify_password("password123", old))

    def test_daily_cap_atomic_parallel(self):
        u = mkuser()
        results = []
        def try_reserve():
            results.append(security.reserve_daily(u["id"], "agent_run", 5, 0))
        threads = [threading.Thread(target=try_reserve) for _ in range(20)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(sum(1 for r in results if r is not None), 5)

    def test_patch_parallel_approve_once(self):
        u = mkuser()
        workspace.write_file(u["id"], "main.py", "print(1)\n")
        pid = db.execute(
            "INSERT INTO patches(user_id,path,diff,new_content,base_hash) VALUES(?,?,?,?,?)",
            (u["id"], "main.py", "d", "print(2)\n",
             agents._base_hash("print(1)\n")))
        outcomes = []
        def approve():
            try:
                agents.apply_patch(u["id"], pid); outcomes.append("ok")
            except Exception:
                outcomes.append("err")
        threads = [threading.Thread(target=approve) for _ in range(8)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(outcomes.count("ok"), 1)
        self.assertEqual(workspace.read_file(u["id"], "main.py"), "print(2)\n")

    def test_share_cap_atomic(self):
        u = mkuser()
        workspace.write_file(u["id"], "index.html", "<h1>hi</h1>")
        old = sharing.SHARE_MAX_ACTIVE
        sharing.SHARE_MAX_ACTIVE = 3
        try:
            outcomes = []
            def create():
                try:
                    sharing.create_share(u, "index.html", "t"); outcomes.append("ok")
                except Exception:
                    outcomes.append("err")
            threads = [threading.Thread(target=create) for _ in range(10)]
            for t in threads: t.start()
            for t in threads: t.join()
            self.assertEqual(outcomes.count("ok"), 3)
        finally:
            sharing.SHARE_MAX_ACTIVE = old

    def test_ssrf_mapped_ipv6_blocked(self):
        for url in ("https://[::ffff:169.254.169.254]/v1",
                    "https://[::ffff:127.0.0.1]/v1",
                    "https://[::ffff:10.0.0.1]/v1",
                    "https://169.254.169.254/v1"):
            with self.assertRaises(ValueError, msg=url):
                providers.validate_base_url(url)
            with self.assertRaises(ValueError, msg=url):
                providers._guard_request_url(url)

    def test_refund_floor_no_bonus(self):
        u = mkuser("standard")
        credits.balance(u["id"], "standard")
        bal = credits.refund(u["id"], "standard", "pipeline")
        self.assertEqual(bal["credits_remaining"], bal["credits_total"])
        row = db.one("SELECT used_credits FROM credit_accounts WHERE user_id=?", (u["id"],))
        self.assertGreaterEqual(float(row["used_credits"]), 0)

    def test_webhook_activation_once_parallel(self):
        u = mkuser()
        pid = db.execute(
            "INSERT INTO payments(user_id,plan,amount_inr,status,razorpay_order_id)"
            " VALUES(?, 'standard',149,'created','order_audit1')", (u["id"],))
        outs = []
        def mark():
            outs.append(billing._mark_paid_and_activate("order_audit1", "pay1", "test"))
        threads = [threading.Thread(target=mark) for _ in range(6)]
        for t in threads: t.start()
        for t in threads: t.join()
        subs = db.query("SELECT id FROM subscriptions WHERE user_id=?", (u["id"],))
        self.assertEqual(len(subs), 1)

    def test_error_fix_quota_parallel_and_nonsense_free(self):
        u = mkuser()
        # bakwaas error: quota nahi katega
        r = features.fix_error(u, "asdfgh qwerty", "print(1)")
        self.assertEqual(r["used_today"], 0)
        outcomes = []
        def fix():
            try:
                features.fix_error(u, "NameError: name 'x' is not defined", "print(x)")
                outcomes.append("ok")
            except features.FeatureError as e:
                outcomes.append(e.code)
        threads = [threading.Thread(target=fix) for _ in range(15)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(outcomes.count("ok"), 10)  # free limit

    def test_storage_quota(self):
        u = mkuser()
        with self.assertRaises(ValueError):
            workspace.write_file(u["id"], "big.txt", "x" * 1_000_001)

    def test_secret_hard_fail_hosted(self):
        old_v, old_s = os.environ.get("VERCEL"), os.environ.get("DHRUVCODER_SECRET")
        os.environ["VERCEL"] = "1"; os.environ.pop("DHRUVCODER_SECRET", None)
        try:
            with self.assertRaises(RuntimeError):
                security._secret()
            with self.assertRaises(RuntimeError):
                providers._master_key()
        finally:
            if old_v is None: os.environ.pop("VERCEL", None)
            else: os.environ["VERCEL"] = old_v
            if old_s: os.environ["DHRUVCODER_SECRET"] = old_s

if __name__ == "__main__":
    unittest.main()
