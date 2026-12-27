import os, tempfile, unittest
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "free.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
os.environ["DRUSCODAR_FREE_GEMINI_API_KEY"] = "test-free-key"
from dhruvcoder import credits, db, paths

class FreeApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db(force=True)
    def test_free_settings_no_key_leak_shape(self):
        s = credits.free_settings()
        self.assertEqual(s["provider"], "gemini")
        self.assertIn("flash-lite", s["model"])
        self.assertTrue(s["_free_api"])
    def test_quota_per_user(self):
        for _ in range(credits.FREE_DAILY_PER_USER):
            credits.reserve_free(991)
        with self.assertRaises(credits.CreditError) as e:
            credits.reserve_free(991)
        self.assertIn("Free API limit khatm", e.exception.msg)
        credits.release_free(991)
        credits.reserve_free(991)  # release ke baad fir chalega
    def test_data_dir_outside_project(self):
        d = paths.data_dir()
        proj = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        self.assertFalse(os.path.abspath(d).startswith(proj + os.sep))
    def test_setup_ui_three_raaste(self):
        html = open(os.path.join(os.path.dirname(__file__), "..",
                                 "static", "index.html")).read()
        self.assertIn("Druscodar Free API", html)
        self.assertIn("Raasta 2", html)
        self.assertIn("Raasta 3", html)

if __name__ == "__main__":
    unittest.main()

class TokenCap(unittest.TestCase):
    def test_worst_case_under_one_rupee(self):
        # DeepSeek peak $0.30/$1.20, Qwen $0.03/$0.13 per 1M, $1=Rs90
        deep_out = 3072 + 2048 + credits.RETRY_OUTPUT_CAP
        qwen_out = 512 * 4 + 1024
        tok_in = credits.INPUT_CHAR_CAP // 4
        cost = (tok_in * 3 * .30 + deep_out * 1.20
                + tok_in * 5 * .03 + qwen_out * .13) / 1e6 * 90
        self.assertLess(cost, 1.0)
