"""Ek hi account: website subscription desktop app par bhi chale.

Do asal server chalakar test: ek website, ek desktop mode
(DRUSCODAR_DESKTOP=1, cloud URL website ki taraf). Desktop login
website se verify, plan/credits website se, paid credit website par
kat-ta hai, password desktop par store nahi hota, offline par saaf
message, purana local account jud jata hai.
"""
import json, os, pathlib, socket, sqlite3, subprocess, sys, tempfile
import time, unittest, urllib.request, urllib.error

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "cloud.db"))

from dhruvcoder import cloud


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]; s.close(); return port


def call(base, method, path, body=None, token=None):
    req = urllib.request.Request(
        base + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


class Server:
    def __init__(self, env):
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        full = {**os.environ, "PORT": str(self.port), **env}
        full.pop("VERCEL", None); full.pop("DATABASE_URL", None)
        self.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "app.py")], cwd=ROOT, env=full,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                code, _d = call(self.base, "GET", "/api/health")
                if code == 200:
                    return
            except Exception:
                pass
            time.sleep(0.1)
        raise RuntimeError("server start nahi hua")

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


class TestCloudUrl(unittest.TestCase):
    def test_validate(self):
        self.assertEqual(cloud.validate_cloud_url("https://x.example.com/"),
                         "https://x.example.com")
        self.assertEqual(cloud.validate_cloud_url("http://127.0.0.1:9999"),
                         "http://127.0.0.1:9999")
        for bad in ("http://evil.example.com", "javascript:alert(1)", "", "ftp://x"):
            with self.assertRaises(cloud.CloudError):
                cloud.validate_cloud_url(bad)


class TestUnifiedAccount(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.web_db = os.path.join(cls.tmp, "web.db")
        cls.desk_db = os.path.join(cls.tmp, "desk.db")
        cls.web = Server({"DHRUVCODER_DB": cls.web_db,
                          "DHRUVCODER_FIRST_ADMIN": "1",
                          "DEEPSEEK_API_KEY": "fake-test-key", "QWEN_API_KEY": "fake-test-key",
                          "DHRUVCODER_WORKSPACES": os.path.join(cls.tmp, "wws")})
        cls.desk = Server({"DHRUVCODER_DB": cls.desk_db,
                           "DRUSCODAR_DESKTOP": "1",
                           "DRUSCODAR_CLOUD_URL": cls.web.base,
                           "DHRUVCODER_WORKSPACES": os.path.join(cls.tmp, "dws")})

    @classmethod
    def tearDownClass(cls):
        cls.desk.stop(); cls.web.stop()

    def test_01_website_plan_desktop_par(self):
        web, desk = self.web.base, self.desk.base
        # Admin (website) + customer website par register
        code, admin = call(web, "POST", "/api/auth/register",
                           {"email": "admin@test.com", "password": "Adminpass123"})
        self.assertEqual(code, 200)
        code, cust = call(web, "POST", "/api/auth/register",
                          {"email": "cust@test.com", "password": "Custpass123"})
        self.assertEqual(code, 200)
        cust_id = cust["user"]["id"]
        # Admin website par Pro deta hai
        code, out = call(web, "POST", f"/api/admin/users/{cust_id}/plan",
                         {"plan": "pro", "days": 30}, admin["token"])
        self.assertEqual(code, 200, out)
        # Desktop par wahi email-password login
        code, d = call(desk, "POST", "/api/auth/login",
                       {"email": "cust@test.com", "password": "Custpass123"})
        self.assertEqual(code, 200, d)
        self.assertEqual(d["user"]["plan"], "pro")
        self.assertEqual(d["user"]["credits"]["credits_remaining"], 300)
        dtok = d["token"]
        # Desktop /api/me par plan+credits website wale
        code, me = call(desk, "GET", "/api/me", token=dtok)
        self.assertEqual(me["plan"], "pro")
        self.assertEqual(me["credits"]["credits_remaining"], 300)
        self.assertTrue(me["desktop"])
        # Galat password desktop par bhi nahi chalega
        code, _ = call(desk, "POST", "/api/auth/login",
                       {"email": "cust@test.com", "password": "Galatpass123"})
        self.assertEqual(code, 401)
        # Desktop pipeline: credit website par katega (model key fake hai,
        # demo fallback code banega, lekin katauti asal hogi)
        code, run = call(desk, "POST", "/api/agent/run",
                         {"prompt": "calculator banao", "path": "index.html"}, dtok)
        self.assertEqual(code, 200, run)
        # Model key fake hai -> demo fallback + saaf warning + credit wapas
        self.assertIn("demo mode", run.get("warning") or "")
        code, wme = call(web, "GET", "/api/me", token=cust["token"])
        self.assertEqual(wme["credits"]["credits_remaining"], 300)
        # Password desktop DB mein kahin nahi, token encrypted hai
        con = sqlite3.connect(self.desk_db); con.row_factory = sqlite3.Row
        row = con.execute("SELECT password_hash FROM users WHERE email='cust@test.com'").fetchone()
        self.assertEqual(row["password_hash"], "!cloud")
        link = con.execute("SELECT cloud_token_enc FROM cloud_links").fetchone()
        self.assertNotIn(cust["token"], link["cloud_token_enc"])
        con.close()
        # Desktop logout = website token bhi band
        code, _ = call(desk, "POST", "/api/auth/logout", {}, dtok)
        self.assertEqual(code, 200)
        code, _ = call(web, "GET", "/api/me", token=cust["token"])
        self.assertEqual(code, 401)

    def test_02_desktop_register_website_par_bhi(self):
        code, d = call(self.desk.base, "POST", "/api/auth/register",
                       {"email": "naya@test.com", "password": "Nayapass123"})
        self.assertEqual(code, 200, d)
        code, w = call(self.web.base, "POST", "/api/auth/login",
                       {"email": "naya@test.com", "password": "Nayapass123"})
        self.assertEqual(code, 200, w)

    def test_03_cloud_gateway_heraphari_band(self):
        web = self.web.base
        code, free = call(web, "POST", "/api/auth/register",
                          {"email": "free@test.com", "password": "Freepass123"})
        # Free plan charge nahi kar sakta
        code, out = call(web, "POST", "/api/cloud/charge",
                         {"action": "pipeline"}, free["token"])
        self.assertEqual(code, 403)
        # Bina charge complete nahi
        code, out = call(web, "POST", "/api/cloud/complete",
                         {"charge_id": "nakli", "agent": "coder",
                          "prompt": "code banao"}, free["token"])
        self.assertEqual(code, 403)

    def test_04_offline_saaf_message(self):
        dead = Server({"DHRUVCODER_DB": os.path.join(self.tmp, "dead.db"),
                       "DRUSCODAR_DESKTOP": "1",
                       "DRUSCODAR_CLOUD_URL": f"http://127.0.0.1:{free_port()}",
                       "DHRUVCODER_WORKSPACES": os.path.join(self.tmp, "deadws")})
        try:
            code, out = call(dead.base, "POST", "/api/auth/login",
                             {"email": "cust@test.com", "password": "Custpass123"})
            self.assertEqual(code, 503)
            self.assertIn("Internet nahi mil raha", out["error"])
            self.assertIn("local model", out["error"])
        finally:
            dead.stop()

    def test_05_cloud_url_setting(self):
        code, d = call(self.desk.base, "POST", "/api/auth/login",
                       {"email": "naya@test.com", "password": "Nayapass123"})
        code, out = call(self.desk.base, "POST", "/api/cloud/config",
                         {"url": "http://evil.example.com"}, d["token"])
        self.assertEqual(code, 400)
        code, out = call(self.web.base, "POST", "/api/cloud/config",
                         {"url": "https://x.example.com"}, d["token"])
        self.assertEqual(code, 403)  # website par ye setting nahi


if __name__ == "__main__":
    unittest.main()


class TestDesktopOllamaNoCors(unittest.TestCase):
    def test_desktop_model_test_server_side(self):
        js = (ROOT / "static" / "app.js").read_text()
        self.assertIn("function isLocalApp()", js)
        pick = js.split("async function pickLocal")[1].split("function provMatches")[0]
        self.assertIn("if(isLocalApp())", pick)
        self.assertIn("/api/setup/test", pick)
        # Desktop branch mein CORS/OLLAMA_ORIGINS wali salah nahi
        desktop_branch = pick.split("if(isLocalApp())")[1].split("}else{")[0]
        self.assertNotIn("OLLAMA_ORIGINS", desktop_branch)
        self.assertNotIn("testLocalClient", desktop_branch)
        detect = js.split("async function detectLocal")[1].split("function renderLocalModels")[0]
        self.assertIn("desktop server se seedha", detect)
