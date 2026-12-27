import os, pathlib, sys, tempfile, unittest
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import billing, features

ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "static/index.html").read_text()
JS = (ROOT / "static/app.js").read_text()
CSS = (ROOT / "static/style.css").read_text()


class PricingDetails(unittest.TestCase):
    def test_plan_credits_match_server_limits(self):
        from dhruvcoder import credits
        for plan, p in billing.PLANS.items():
            tier = credits.TIER[plan]
            if plan in credits.BYO_PLANS:
                self.assertEqual(p["error_fix_per_day"],
                                 features.ERROR_FIX_LIMITS_BYO[plan])
                self.assertEqual(p["credits_per_month"], 0)
                self.assertFalse(p["api_key_included"])
            else:
                self.assertEqual(p["error_fix_per_day"],
                                 features.ERROR_FIX_LIMITS[tier])
            self.assertEqual(p["quiz_questions"], features.QUIZ_LIMITS[tier])
            self.assertGreater(p["runs_per_day"], 0)
            if plan in credits.PAID_PLANS:
                self.assertEqual(p["credits_per_month"],
                                 credits.CREDITS_PER_MONTH[plan])
                self.assertEqual(p["credits_per_day"],
                                 credits.CREDITS_PER_DAY[plan])
                self.assertTrue(p["api_key_included"])
                self.assertIn("API hum denge", p["api_line"])
            else:
                self.assertIn("apni API key", p["api_line"])

    def test_click_expands_details(self):
        self.assertIn("function togglePlan(k)", JS)
        self.assertIn('class="card plancard', JS)
        self.assertIn('data-act="togglePlan" data-arg="${k}"', JS)
        self.assertIn('class="plandetails"', JS)
        self.assertIn("aria-expanded", JS)
        self.assertIn("Saari details dekho", JS)

    def test_details_show_credits_and_ist_renewal(self):
        self.assertIn("mahine ke ${p.credits_per_month}", JS)
        self.assertIn("1 credit = ek poori code pipeline", JS)
        self.assertIn("Error-fix = <b>0.25 credit</b>", JS)
        self.assertIn("30 din", JS)
        self.assertIn("raat 12 baje (IST)", JS)
        self.assertIn("API hum denge", HTML)
        self.assertIn("apiline", JS)
        self.assertIn("apibadge", JS)

    def test_choose_button_no_accidental_toggle_or_checkout(self):
        # Choose par click block toggle na kare, seedha buy() chale
        self.assertIn('data-act="buy" data-arg="${k}" data-stop="1"', JS)
        # details button checkout na kare
        self.assertIn('data-act="togglePlan" data-arg="${k}" data-stop="1"', JS)

    def test_css_selected_and_mobile(self):
        self.assertIn(".plancard.sel", CSS)
        self.assertIn(".plandetails[hidden]{display:none}", CSS)


if __name__ == "__main__":
    unittest.main()
