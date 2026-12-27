import os,sys,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from dhruvcoder import db
class Translate(unittest.TestCase):
    def test_placeholders(self):
        self.assertEqual(db._translate("SELECT * FROM users WHERE id=? AND email=?"),
                         "SELECT * FROM users WHERE id=$1 AND email=$2")
    def test_or_ignore(self):
        self.assertIn("ON CONFLICT DO NOTHING",db._translate("INSERT OR IGNORE INTO revoked_tokens(jti) VALUES(?)"))
    def test_or_replace(self):
        s=db._translate("INSERT OR REPLACE INTO rate_limits(key,count,window_start) VALUES(?,1,?)")
        self.assertIn("ON CONFLICT(key) DO UPDATE SET count=EXCLUDED.count",s)
    def test_excluded(self):
        self.assertIn("EXCLUDED.theme",db._translate("INSERT INTO user_prefs VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET theme=excluded.theme"))
    def test_pg_schema_has_workspace(self):
        joined=" ".join(db._schema(True))
        self.assertIn("workspace_files",joined); self.assertIn("workspace_snapshots",joined)
        self.assertIn("SERIAL",joined)
    def test_logout_ui_hidden(self):
        js=open(os.path.join(os.path.dirname(__file__),"..","static","app.js")).read()
        self.assertIn("authUI",js); self.assertIn("logoutbtn",js); self.assertNotIn("mfabtn",js)
if __name__=="__main__": unittest.main()
