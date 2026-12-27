"""2026-12-27 video-frame fixes: khaali diff, pricing expand scroll,
ek hi API wording, 6 plan 3+3 grid."""
import pathlib
import unittest

from dhruvcoder import agents, billing

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "style.css").read_text(encoding="utf-8")


class TestNoChangeDiff(unittest.TestCase):
    def test_same_code_message(self):
        self.assertEqual(
            agents._make_diff("x=1\n", "x=1\n", "main.py"),
            "File mein pehle se yahi code hai — koi badlaav nahi")

    def test_changed_code_has_diff_lines(self):
        d = agents._make_diff("x=1\n", "x=2\n", "main.py")
        self.assertIn("-x=1", d)
        self.assertIn("+x=2", d)

    def test_frontend_never_empty_box(self):
        self.assertNotIn("(koi diff nahi)", JS)
        self.assertIn("File mein pehle se yahi code hai", JS)


class TestPricingFixes(unittest.TestCase):
    def test_details_scroll_into_view(self):
        self.assertIn("det.scrollIntoView", JS)

    def test_api_wording_one_everywhere(self):
        for key in ("standard", "pro", "team"):
            feats = billing.PLANS[key]["features"]
            self.assertTrue(any(f.startswith("✅ API hum denge") for f in feats), key)
            self.assertFalse(any("API key humari" in f for f in feats), key)

    def test_credit_numbers_unchanged(self):
        self.assertEqual(billing.PLANS["standard"]["credits_per_month"], 100)
        self.assertEqual(billing.PLANS["pro"]["credits_per_month"], 300)
        self.assertEqual(billing.PLANS["team"]["credits_per_month"], 1000)

    def test_plans_grid_3_2_1(self):
        self.assertIn("#plans{display:grid;grid-template-columns:repeat(3", CSS)
        self.assertIn("@media(max-width:900px){#plans{grid-template-columns:repeat(2", CSS)
        self.assertIn("@media(max-width:560px){#plans{grid-template-columns:minmax(0,1fr)}", CSS)


if __name__ == "__main__":
    unittest.main()
