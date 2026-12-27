"""Virtual team jaanch ki kamiyaan — free fix ke test."""
import os, tempfile, unittest
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "vt.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
os.environ["DRUSCODAR_FREE_GEMINI_API_KEY"] = "test-free-key"
os.environ.pop("DEEPSEEK_API_KEY", None)
os.environ.pop("QWEN_API_KEY", None)
os.environ.pop("DASHSCOPE_API_KEY", None)
from dhruvcoder import agents, billing, credits, db

ROOT = os.path.join(os.path.dirname(__file__), "..")

def read(*parts):
    return open(os.path.join(ROOT, *parts)).read()

class PaidFallback(unittest.TestCase):
    def test_paid_plan_free_gemini_par_chalta_hai(self):
        self.assertTrue(credits.paid_fallback_active())
        s = credits.hosted_settings("coder")
        self.assertEqual(s["provider"], "gemini")
        self.assertTrue(s["_paid_fallback"])
        credits.require_hosted_or_message("standard")  # raise nahi hoga
        self.assertIn("Gemini", credits.model_info()["name"])

    def test_homepage_free_baat_saaf(self):
        html = read("static", "index.html")
        self.assertIn("bina API key ke roz 5 project", html)

    def test_pricing_example_aur_confusion(self):
        js = read("static", "app.js")
        self.assertIn("Example:", js)
        self.assertIn("Key nahi hai to ye mat lo", js)
        self.assertIn("roz 5 project free", billing.PLANS["free"]["api_line"])
        self.assertIn("Standard ₹149", billing.PLANS["pro_byo"]["api_line"])

    def test_ganda_model_error_nahi_dikhta(self):
        orig = agents.models.complete
        agents.models.complete = lambda *a, **k: ("[model error] boom", "demo")
        try:
            text, _ = agents.run_agent("debugger", "game banao", settings={})
            self.assertNotIn("[model error]", text)
            agents.models.complete = lambda *a, **k: (
                "```python\nprint('doosra code')\n```\nSecurity dhyaan rakho, key code mein mat likho.", "x")
            text, _ = agents.run_agent("security", "game banao", settings={})
            self.assertNotIn("```", text)
            self.assertNotIn("doosra code", text)
        finally:
            agents.models.complete = orig

    def test_quiz_pehle_batao(self):
        js = read("static", "app.js")
        self.assertIn("roz wale 5 free quota mein se 1 katega", js)

    def test_email_jhootha_vaada_nahi(self):
        from dhruvcoder import account
        os.environ.pop("RESEND_API_KEY", None)
        os.environ.pop("SMTP_HOST", None)
        self.assertFalse(account.mail_configured())
        sup = read("static", "support.html")
        self.assertIn("jawab email par nahi aayega", sup)
        self.assertIn("admin reset link bana dega", sup)

class CheckoutReuse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db(force=True)

    def test_double_click_wahi_order(self):
        os.environ["RAZORPAY_KEY_ID"] = "rzp_test_x"
        os.environ["RAZORPAY_KEY_SECRET"] = "test-secret"
        calls = []
        orig = billing._razorpay_order
        billing._razorpay_order = lambda uid, plan, amt: (
            calls.append(1) or {"id": "order_test123"})
        try:
            uid = db.execute(
                "INSERT INTO users(email,password_hash) VALUES(?,?)",
                ("vt@test.local", "x"))
            a = billing.checkout(uid, "standard")
            b = billing.checkout(uid, "standard")
            self.assertEqual(a["order_id"], b["order_id"])
            self.assertTrue(b.get("reused"))
            self.assertEqual(len(calls), 1)
        finally:
            billing._razorpay_order = orig

if __name__ == "__main__":
    unittest.main()
