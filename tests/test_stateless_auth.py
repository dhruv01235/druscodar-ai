import json, os, subprocess, sys, tempfile, unittest
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

def run_proc(code, env):
    e = dict(os.environ); e.update(env)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                       text=True, env=e, cwd=ROOT, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip().splitlines()[-1]

class StatelessAuth(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = {"DHRUVCODER_DB": os.path.join(self.tmp, "app.db"),
                    "DHRUVCODER_SECRET": "test-secret-for-cold-start",
                    "DHRUVCODER_WORKSPACES": os.path.join(self.tmp, "ws")}
    def test_register_one_process_login_another_shared_db(self):
        out = run_proc(
            "from dhruvcoder import db,security\n"
            "db.init_db()\n"
            "uid=db.execute(\"INSERT INTO users(email,password_hash,is_admin) VALUES(?,?,1)\","
            "('a@b.com',security.hash_password('password123')))\n"
            "print(security.new_session(uid,{'email':'a@b.com','plan':'free','is_admin':1}))",
            self.env)
        token = out
        # naya process, wahi secret+DB: token valid + password login
        out2 = run_proc(
            "from dhruvcoder import db,security\n"
            "db.init_db()\n"
            f"u=security.user_for_token({token!r})\n"
            "assert u and u['email']=='a@b.com', u\n"
            "row=db.one(\"SELECT * FROM users WHERE email='a@b.com'\")\n"
            "assert security.verify_password('password123',row['password_hash'])\n"
            "print('ok')", self.env)
        self.assertEqual(out2, "ok")
    def test_token_rejected_after_db_wipe_no_resurrect(self):
        out = run_proc(
            "from dhruvcoder import db,security\n"
            "db.init_db()\n"
            "uid=db.execute(\"INSERT INTO users(email,password_hash) VALUES(?,?)\","
            "('c@d.com',security.hash_password('password123')))\n"
            "print(security.new_session(uid,{'email':'c@d.com','plan':'pro','is_admin':0}))",
            self.env)
        env2 = dict(self.env); env2["DHRUVCODER_DB"] = os.path.join(self.tmp, "fresh.db")
        out2 = run_proc(
            "from dhruvcoder import security\n"
            f"u=security.user_for_token({out!r})\n"
            "assert u is None, u  # claims se user zinda nahi hota (security audit)\n"
            "print('ok')", env2)
        self.assertEqual(out2, "ok")
    def test_tampered_and_wrong_secret_rejected(self):
        out = run_proc(
            "from dhruvcoder import db,security\n"
            "db.init_db()\n"
            "uid=db.execute(\"INSERT INTO users(email,password_hash) VALUES(?,?)\","
            "('e@f.com',security.hash_password('password123')))\n"
            "print(security.new_session(uid,{'email':'e@f.com'}))", self.env)
        bad = out[:-2] + "xx"
        out2 = run_proc(
            "from dhruvcoder import security\n"
            f"assert security.user_for_token({bad!r}) is None\n"
            "print('ok')", self.env)
        self.assertEqual(out2, "ok")
        env3 = dict(self.env); env3["DHRUVCODER_SECRET"] = "doosra-secret"
        out3 = run_proc(
            "from dhruvcoder import security\n"
            f"assert security.user_for_token({out!r}) is None\n"
            "print('ok')", env3)
        self.assertEqual(out3, "ok")
    def test_client_local_fetch_and_csp(self):
        js = open(os.path.join(ROOT, "static", "app.js")).read()
        self.assertIn("127.0.0.1:11434", js)
        self.assertIn("fetchLocalClient", js)
        self.assertIn("OLLAMA_ORIGINS", js)
        srv = open(os.path.join(ROOT, "dhruvcoder", "server.py")).read()
        self.assertIn("http://127.0.0.1:*", srv)
    def test_premium_themes(self):
        from dhruvcoder import themes
        self.assertEqual(len(themes.THEMES), 12)
        for t in themes.THEMES:
            v = t["vars"]
            for k in ("accent2", "glow", "gradient"):
                self.assertTrue(v.get(k), (t["id"], k))
            self.assertGreaterEqual(themes.contrast(v["text"], v["bg"]), 4.5)
            self.assertGreaterEqual(themes.contrast(v["muted"], v["bg"]), 4.5)
            self.assertGreaterEqual(themes.contrast(v["on_accent"], v["accent"]), 4.5)
        css = open(os.path.join(ROOT, "static", "style.css")).read()
        self.assertIn("backdrop-filter", css)
        self.assertIn("themepreview", css)
if __name__ == "__main__":
    unittest.main()
