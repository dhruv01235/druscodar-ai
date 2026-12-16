import os, sys, tempfile, unittest
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import db, themes
db.init_db()
ROOT = os.path.join(os.path.dirname(__file__), "..")

class TestThemes(unittest.TestCase):
    def test_count_and_required(self):
        self.assertGreaterEqual(len(themes.THEMES), 12)
        for tid in ["focus","calm","energy","creative","nightowl","daylight",
                    "hacker","minimal","sunset","ocean","forest","rose"]:
            self.assertIn(tid, themes.BY_ID)
    def test_unique_ids_and_fields(self):
        ids = [t["id"] for t in themes.THEMES]
        self.assertEqual(len(ids), len(set(ids)))
        for t in themes.THEMES:
            self.assertTrue(t["name"] and t["emoji"] and t["mood"] and t["editor_theme"])
            for k in ["bg","surface","card","text","muted","accent","on_accent",
                      "border","input_bg","pre_bg"]:
                self.assertRegex(t["vars"][k], r"^#[0-9a-f]{6}$", t["id"]+":"+k)
    def test_contrast_wcag(self):
        for t in themes.THEMES:
            v = t["vars"]
            self.assertGreaterEqual(themes.contrast(v["text"], v["bg"]), 4.5, t["id"])
            self.assertGreaterEqual(themes.contrast(v["text"], v["card"]), 4.5, t["id"])
            self.assertGreaterEqual(themes.contrast(v["on_accent"], v["accent"]), 4.5, t["id"])
            self.assertGreaterEqual(themes.contrast(v["muted"], v["bg"]), 4.5, t["id"])
    def test_light_and_dark_exist(self):
        self.assertGreater(themes.contrast("#000000", themes.BY_ID["daylight"]["vars"]["bg"]), 10)
        self.assertGreater(themes.contrast("#ffffff", themes.BY_ID["nightowl"]["vars"]["bg"]), 10)
    def test_suggest_by_hour(self):
        self.assertEqual(themes.suggest_for_hour(7), "daylight")
        self.assertEqual(themes.suggest_for_hour(10), "focus")
        self.assertEqual(themes.suggest_for_hour(18), "sunset")
        self.assertEqual(themes.suggest_for_hour(2), "nightowl")
        for h in range(24):
            self.assertIn(themes.suggest_for_hour(h), themes.BY_ID)
    def test_persist_pref(self):
        uid = db.execute("INSERT INTO users(email,password_hash) VALUES('t@t.c','x')")
        db.execute("INSERT INTO user_prefs(user_id,theme,auto_theme) VALUES(?,?,?)",
                   (uid, "hacker", 1))
        row = db.one("SELECT * FROM user_prefs WHERE user_id=?", (uid,))
        self.assertEqual(row["theme"], "hacker"); self.assertEqual(row["auto_theme"], 1)
    def test_ui_wiring(self):
        html = open(os.path.join(ROOT, "static/index.html")).read()
        js = open(os.path.join(ROOT, "static/app.js")).read()
        css = open(os.path.join(ROOT, "static/style.css")).read()
        for x in ["themesearch", "themedrop", "themecards", "autotheme", "Mood Theme"]:
            self.assertIn(x, html)
        for x in ["applyTheme", "filterThemes", "themeKey", "dc_theme",
                  "editortheme", "toggleAutoTheme", "/api/prefs"]:
            self.assertIn(x, js)
        self.assertIn("var(--bg)", css); self.assertIn("transition", css)

if __name__ == "__main__":
    unittest.main()
