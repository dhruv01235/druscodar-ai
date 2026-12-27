"""Purana 9-character password login par chale; policy sirf Register par.

Bug: nayi 10+ policy frontend auth() mein login par bhi lag gayi thi,
isliye purane account wala login hi nahi kar pa raha tha.
"""
import json, os, pathlib, socket, sqlite3, subprocess, sys, tempfile
import time, unittest, urllib.request, urllib.error

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "x.db"))
from dhruvcoder import security


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]; s.close(); return port


def call(base, method, path, body=None):
    req = urllib.request.Request(
        base + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


class TestOldPasswordLogin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.db = os.path.join(cls.tmp, "web.db")
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = {**os.environ, "PORT": str(cls.port), "DHRUVCODER_DB": cls.db}
        env.pop("VERCEL", None); env.pop("DATABASE_URL", None)
        env.pop("DRUSCODAR_DESKTOP", None)
        cls.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "app.py")], cwd=ROOT, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                code, _d = call(cls.base, "GET", "/api/health")
                if code == 200:
                    break
            except Exception:
                pass
            time.sleep(0.1)
        # Purana account seedha DB mein: 9-character password (policy se pehle ka)
        con = sqlite3.connect(cls.db)
        con.execute(
            "INSERT INTO users(email,password_hash,is_admin) VALUES(?,?,0)",
            ("purana@test.in", security.hash_password("Abcd@1234")))  # 9 char
        con.commit(); con.close()

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except Exception:
            cls.proc.kill()

    def test_old_9char_password_login_works(self):
        code, d = call(self.base, "POST", "/api/auth/login",
                       {"email": "purana@test.in", "password": "Abcd@1234"})
        self.assertEqual(code, 200, d)
        self.assertIn("token", d)

    def test_wrong_login_message_has_no_policy(self):
        code, d = call(self.base, "POST", "/api/auth/login",
                       {"email": "purana@test.in", "password": "galat123"})
        self.assertEqual(code, 401)
        self.assertNotIn("10", d.get("error", ""))
        self.assertIn("galat", d.get("error", ""))

    def test_new_register_still_needs_10plus(self):
        code, d = call(self.base, "POST", "/api/auth/register",
                       {"email": "naya@test.in", "password": "Abcd@1234"})
        self.assertEqual(code, 400)
        self.assertIn("10", d.get("error", ""))
        code, d = call(self.base, "POST", "/api/auth/register",
                       {"email": "naya@test.in", "password": "Abcd@12345"})
        self.assertEqual(code, 200, d)

    def test_frontend_policy_only_on_register(self):
        js = (ROOT / "static" / "app.js").read_text()
        auth = js[js.index("async function auth(kind)"):]
        auth = auth[:auth.index("async function logout")]
        self.assertIn("kind==='register'", auth)
        # Login branch mein length policy nahi
        login_part = auth.split("}else if")[1]
        self.assertNotIn("length<10", login_part)
        html = (ROOT / "static" / "index.html").read_text()
        self.assertIn('id="pwhint" hidden', html)


if __name__ == "__main__":
    unittest.main()
