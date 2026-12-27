"""Credit plan: humari API key wale (Standard/Pro/Team) credits par,
apni-key wale (Pro/Team BYO) saste aur bina credit ke.
Katauti atomic, roz cap, 30-din renew, fail par refund, key na ho to
saaf message (chup-chaap demo nahi)."""
import os, pathlib, sys, tempfile, time, unittest, uuid
from unittest import mock
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "cr.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "static/index.html").read_text()
JS = (ROOT / "static/app.js").read_text()
CSS = (ROOT / "static/style.css").read_text()
from dhruvcoder import agents, billing, credits, db, features, providers
db.init_db()

def make_user(plan="free"):
    email = f"cr-{uuid.uuid4().hex[:10]}@test.in"
    uid = db.execute("INSERT INTO users(email,password_hash,plan) VALUES(?,?,?)",
                     (email, "x", plan))
    return {"id": uid, "email": email, "plan": plan, "is_admin": 0}

CODE = "```python\nprint('namaste')\nfor i in range(3):\n    print(i)\n```"

def fake_complete(settings, prompt, timeout=60):
    # Coder ko asal code, baaki agents ko chhota text. Key kabhi nahi dikhti.
    assert settings["api_key"]
    if "coder agent" in prompt:
        return CODE
    return "theek hai, chhota jawab"

class PlanShape(unittest.TestCase):
    def test_prices_affordable_and_profitable(self):
        self.assertEqual(billing.PLANS["standard"]["price_inr"], 149)
        self.assertEqual(billing.PLANS["pro"]["price_inr"], 399)
        self.assertEqual(billing.PLANS["team"]["price_inr"], 1199)
        # Apni-key wale humari-key walon se saste
        self.assertLess(billing.PLANS["pro_byo"]["price_inr"],
                        billing.PLANS["pro"]["price_inr"])
        self.assertLess(billing.PLANS["team_byo"]["price_inr"],
                        billing.PLANS["team"]["price_inr"])
        # Worst-case kharcha Rs.1.10/credit par bhi har plan munafe mein
        for plan in credits.PAID_PLANS:
            p = billing.PLANS[plan]
            self.assertGreater(p["price_inr"], p["credits_per_month"] * 1.10, plan)

    def test_api_line_on_every_plan(self):
        for plan, p in billing.PLANS.items():
            self.assertTrue(p.get("api_line"), plan)
            if p["api_key_included"]:
                self.assertIn("API hum denge", p["api_line"])
            else:
                self.assertIn("apni API key", p["api_line"])

    def test_pricing_ui_badge_and_details(self):
        self.assertIn("apibadge", JS); self.assertIn(".apibadge", CSS)
        self.assertIn("plancard${ours?' ours':''}", JS)
        self.assertIn("p.api_line", JS)
        self.assertIn("creditbalance", HTML)
        self.assertIn("renderCredits", JS)

class CreditMath(unittest.TestCase):
    def test_charge_and_balance(self):
        u = make_user("standard")
        bal = credits.charge(u["id"], "standard", "pipeline")
        self.assertEqual(bal["credits_remaining"], 99)
        bal = credits.charge(u["id"], "standard", "quiz")
        self.assertEqual(bal["credits_remaining"], 98.75)
        bal = credits.refund(u["id"], "standard", "quiz")
        self.assertEqual(bal["credits_remaining"], 99)

    def test_day_cap(self):
        u = make_user("standard")
        for _ in range(15):
            credits.charge(u["id"], "standard", "pipeline")
        with self.assertRaises(credits.CreditError) as cm:
            credits.charge(u["id"], "standard", "pipeline")
        self.assertEqual(cm.exception.extra["reason"], "day_limit")
        self.assertIn("apni API key", cm.exception.msg)

    def test_month_limit_and_renew(self):
        u = make_user("standard")
        credits.balance(u["id"], "standard")
        db.execute("UPDATE credit_accounts SET used_credits=99.75,used_today=0"
                   " WHERE user_id=?", (u["id"],))
        with self.assertRaises(credits.CreditError) as cm:
            credits.charge(u["id"], "standard", "pipeline")
        self.assertEqual(cm.exception.extra["reason"], "month_limit")
        self.assertIn("renews_on", cm.exception.extra["credits"])
        # Period khatm -> naye credits, bache hue aage nahi judte
        db.execute("UPDATE credit_accounts SET period_end=? WHERE user_id=?",
                   (time.time() - 10, u["id"]))
        bal = credits.balance(u["id"], "standard")
        self.assertEqual(bal["credits_remaining"], 100)

    def test_free_and_byo_no_credit_account(self):
        for plan in ("free", "pro_byo", "team_byo"):
            u = make_user(plan)
            self.assertIsNone(credits.balance(u["id"], plan))
            self.assertIsNone(credits.charge(u["id"], plan, "pipeline"))

class PipelineCredits(unittest.TestCase):
    def test_paid_hosted_pipeline_charges_one(self):
        u = make_user("standard")
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key", "QWEN_API_KEY": "test-key"}), \
             mock.patch.object(providers, "complete_with", fake_complete):
            r = agents.orchestrate(u["id"], "greeting program banao",
                                   "main.py", "python", plan="standard")
        self.assertTrue(r["patch"])
        self.assertEqual(r["credits"]["credits_remaining"], 99)
        # Hybrid: coder DeepSeek, baaki Qwen
        provs = {s["agent"]: s["provider"] for s in r["steps"]}
        self.assertIn("deepseek", provs["coder"])
        self.assertIn("qwen", provs["planner"])

    def test_paid_no_key_no_demo_clear_message(self):
        u = make_user("pro")
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "", "QWEN_API_KEY": ""}):
            with self.assertRaises(credits.CreditError) as cm:
                agents.orchestrate(u["id"], "kuch banao", "main.py",
                                   "python", plan="pro")
        self.assertEqual(cm.exception.code, 503)
        self.assertIn("setup ho rahi hai", cm.exception.msg)

    def test_paid_plan_ignores_saved_own_key(self):
        u = make_user("pro")
        db.execute("INSERT INTO model_settings(user_id,provider,model,base_url,api_key_enc)"
                   " VALUES(?,?,?,?,?)",
                   (u["id"], "gemini", "gemini-2.5-flash",
                    "https://generativelanguage.googleapis.com",
                    providers.encrypt_secret("meri-apni-key")))
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key", "QWEN_API_KEY": "test-key"}), \
             mock.patch.object(providers, "complete_with", fake_complete):
            r = agents.orchestrate(u["id"], "greeting banao", "main.py",
                                   "python", plan="pro")
        self.assertTrue(r["patch"])
        # Humari-key plan: purani saved key ignore, credit kata, model humara
        self.assertEqual(r["credits"]["credits_remaining"], 299)

    def test_byo_without_key_message_and_with_key_no_credit(self):
        u = make_user("pro_byo")
        with self.assertRaises(credits.CreditError) as cm:
            agents.orchestrate(u["id"], "kuch banao", "main.py",
                               "python", plan="pro_byo")
        self.assertIn("apni-key wala", cm.exception.msg)
        db.execute("INSERT INTO model_settings(user_id,provider,model,base_url,api_key_enc)"
                   " VALUES(?,?,?,?,?)",
                   (u["id"], "gemini", "gemini-2.5-flash",
                    "https://generativelanguage.googleapis.com",
                    providers.encrypt_secret("meri-apni-key")))
        with mock.patch.object(providers, "complete_with", fake_complete):
            r = agents.orchestrate(u["id"], "greeting banao", "main.py",
                                   "python", plan="pro_byo",
                                   runs_per_day=500)
        self.assertTrue(r["patch"])
        self.assertIsNone(r["credits"])

    def test_free_demo_no_credit(self):
        u = make_user("free")
        r = agents.orchestrate(u["id"], "ek browser game banana hai",
                               "main.py", "python", plan="free",
                               runs_per_day=20)
        self.assertTrue(r["patch"])
        self.assertIsNone(r["credits"])

class FeatureCredits(unittest.TestCase):
    CODE = ("def jodo(a, b):\n    return a + b\n\n"
            "numbers = [1, 2, 3]\nfor n in numbers:\n    print(jodo(n, 10))\n")

    def test_quiz_and_error_fix_quarter_credit(self):
        u = make_user("standard")
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key", "QWEN_API_KEY": "test-key"}), \
             mock.patch.object(providers, "complete_with",
                               lambda *a, **k: "kahani wala jawab"):
            q = features.start_quiz(u, code=self.CODE, path="main.py")
            self.assertEqual(q["limit"], 12); self.assertGreaterEqual(q["total"], 5)
            # Model jawab kaam ka nahi -> scan quiz + credit wapas
            self.assertEqual(q["credits"]["credits_remaining"], 100)
            e = features.fix_error(u, "NameError: name 'x' is not defined",
                                   code="print(x)\n", path="main.py")
            # Rule se pehchana error: model laga hi nahi, credit nahi katega
            self.assertEqual(e["credits"]["credits_remaining"], 100)

    def test_byo_features_no_credit(self):
        u = make_user("pro_byo")
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key", "QWEN_API_KEY": "test-key"}):
            q = features.start_quiz(u, code=self.CODE, path="main.py")
            self.assertEqual(q["limit"], 12); self.assertGreaterEqual(q["total"], 5)  # Pro features
            self.assertIsNone(q["credits"])
            e = features.fix_error(u, "NameError: name 'x' is not defined",
                                   code="print(x)\n", path="main.py")
            self.assertIsNone(e["credits"])

    def test_standard_templates_open_zip_locked(self):
        from dhruvcoder import sharing
        u = make_user("standard")
        g = features.template_gallery(u)
        self.assertFalse(any(t["locked"] for t in g["templates"]))
        with self.assertRaises(features.FeatureError):
            sharing._require_pro(u, "Zip download")
        sharing._require_pro(make_user("pro_byo"), "Zip download")  # nahi rukega

if __name__ == "__main__":
    unittest.main()


class SetupLock(unittest.TestCase):
    """Humari-key plan par Model Setup band (server+UI), apni-key par khula."""
    @classmethod
    def setUpClass(cls):
        import threading
        from http.server import ThreadingHTTPServer
        from dhruvcoder.server import Handler
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    def call(self, path, method="GET", body=None, token=None):
        import json, urllib.error, urllib.request
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json",
                     **({"Authorization": "Bearer " + token} if token else {})})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def token_for(self, plan):
        from dhruvcoder import security
        u = make_user(plan)
        return security.new_session(u["id"], u), u

    def test_hosted_plan_setup_locked_server_side(self):
        tok, u = self.token_for("standard")
        code, d = self.call("/api/setup/current", token=tok)
        self.assertEqual(code, 200)
        self.assertTrue(d["locked"])
        self.assertIn("DeepSeek Flash", d["model"]["name"])
        self.assertEqual(d["credits"]["credits_remaining"], 100)
        for path, method, body in (
                ("/api/setup/save", "POST",
                 {"provider": "gemini", "model": "x", "api_key": "k"}),
                ("/api/setup/models", "POST", {"provider": "gemini"}),
                ("/api/setup/test", "POST",
                 {"provider": "gemini", "model": "x", "api_key": "k"}),
                ("/api/setup/detect", "GET", None),
                ("/api/providers", "GET", None),
                ("/api/setup", "DELETE", None)):
            code, d = self.call(path, method, body, tok)
            self.assertEqual(code, 403, path)
            self.assertTrue(d.get("locked"), path)

    def test_byo_and_free_setup_open(self):
        for plan in ("free", "pro_byo", "team_byo"):
            tok, u = self.token_for(plan)
            code, d = self.call("/api/setup/current", token=tok)
            self.assertEqual(code, 200, plan)
            self.assertFalse(d["locked"], plan)
            code, d = self.call("/api/providers", token=tok)
            self.assertEqual(code, 200, plan)

    def test_setup_lock_ui_present(self):
        self.assertIn("setuplocked", HTML)
        self.assertIn("setupform", HTML)
        self.assertIn("cur.locked", JS)
        self.assertIn("Model hum set karte hain", JS)
