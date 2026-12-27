"""Stage 5: desktop download package + local mode + phone flow.

- Site par Download button (header + hero), package /download/ se.
- Package mein embedded Python runtime, launcher, app code;
  data/.env/tests/secret kabhi nahi.
- Local mode: terminal/run chale (Windows builtins ke saath),
  hosted (VERCEL) par hamesha blocked — security regression.
- Ollama detect: hai to list, nahi to ollama.com + pull guide.
- API key encrypted + masked.
- Phone (390px): CSS/layout markers, setup/quiz/preview flow.
"""
import hashlib, io, json, os, pathlib, sys, tempfile, threading, unittest
import urllib.request, zipfile
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "s5.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())

from dhruvcoder import db, languages, providers, terminal, workspace
db.init_db()

HTML = (ROOT / "static" / "index.html").read_text()
CSS = (ROOT / "static" / "style.css").read_text()
JS = (ROOT / "static" / "app.js").read_text()
DL = "/download/DruscodarAI-Windows.zip"


class TestDownloadButton(unittest.TestCase):
    def test_header_download_button(self):
        self.assertIn('id="downloadbtn"', HTML)
        self.assertIn(f'href="{DL}" download', HTML)
        self.assertIn("Download (Windows)", HTML)

    def test_hero_download_cta_with_size(self):
        self.assertIn("downloadcta", HTML)
        self.assertIn("Desktop Download (Windows, ~11 MB)", HTML)
        self.assertIn("Python alag se install karne ki zaroorat nahi", HTML)
        self.assertIn("START-Druscodar.bat", HTML)

    def test_setup_page_download_and_phone_guide(self):
        self.assertIn("Windows desktop version download karo", HTML)
        self.assertIn("Phone par ho?", HTML)
        self.assertIn("Google Gemini", HTML)

    def test_vercel_static_download_not_function(self):
        cfg = json.loads((ROOT / "vercel.json").read_text())
        builds = {b["src"]: b["use"] for b in cfg["builds"]}
        self.assertEqual(builds.get("download/**"), "@vercel/static")
        # function bundle mein zip nahi jana chahiye (size seema)
        py = [b for b in cfg["builds"] if b["use"] == "@vercel/python"][0]
        self.assertNotIn("download/**", py["config"]["includeFiles"])
        routes = cfg["routes"]
        fs = [i for i, r in enumerate(routes) if r.get("handle") == "filesystem"]
        catch = [i for i, r in enumerate(routes) if r.get("dest") == "/api/index.py"]
        self.assertTrue(fs and catch and fs[0] < catch[0],
                        "filesystem (static zip) catch-all se pehle hona chahiye")
        dl = [r for r in routes if r.get("src") == "/download/(.*)"][0]
        self.assertIn("attachment", dl["headers"]["Content-Disposition"])

    def test_vercelignore_allows_only_download_zip(self):
        lines = (ROOT / ".vercelignore").read_text().splitlines()
        self.assertIn("*.zip", lines)
        self.assertIn("!download/DruscodarAI-Windows.zip", lines)
        self.assertLess(lines.index("*.zip"), lines.index("!download/DruscodarAI-Windows.zip"))


class TestPackageBuilder(unittest.TestCase):
    def _fake_embed(self, tmp):
        p = os.path.join(tmp, "embed.zip")
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("python.exe", b"fake-python")
            z.writestr("python312.zip", b"fake-stdlib")
            z.writestr("python312._pth", "python312.zip\n.\n")
            z.writestr("LICENSE.txt", "PSF")
        return p, hashlib.sha256(open(p, "rb").read()).hexdigest()

    def test_package_contents_and_no_secrets(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import build_desktop
        with tempfile.TemporaryDirectory() as tmp:
            embed, sha = self._fake_embed(tmp)
            out = os.path.join(tmp, "pkg.zip")
            info = build_desktop.build(embed, out, expected_sha=sha)
            names = info["files"]
            for must in ("DruscodarAI/START-Druscodar.bat",
                         "DruscodarAI/START-HERE.txt",
                         "DruscodarAI/app/app.py",
                         "DruscodarAI/app/dhruvcoder/server.py",
                         "DruscodarAI/app/dhruvcoder/terminal.py",
                         "DruscodarAI/app/static/index.html",
                         "DruscodarAI/runtime/python.exe",
                         "DruscodarAI/runtime/LICENSE.txt"):
                self.assertIn(must, names)
            for n in names:
                low = n.lower()
                for bad in (".env", ".secret", "__pycache__", ".pyc",
                            "/data/", "tests/", ".db"):
                    self.assertNotIn(bad, low, n)
            with zipfile.ZipFile(out) as z:
                bat = z.read("DruscodarAI/START-Druscodar.bat")
                self.assertIn(b"\r\n", bat)  # Windows CRLF
                self.assertIn(b"runtime\\python.exe", bat)
                self.assertIn(b"app\\app.py", bat)
                self.assertIn(b"127.0.0.1:8765", bat)
                self.assertIn(b"DRUSCODAR_DESKTOP=1", bat)
                self.assertNotIn(b"DHRUVCODER_FIRST_ADMIN", bat)  # ek hi account: admin website par
                guide = z.read("DruscodarAI/START-HERE.txt").decode()
                self.assertIn("ollama pull", guide)
                self.assertIn("Extract All", guide)

    def test_builder_rejects_wrong_embed_hash(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import build_desktop
        with tempfile.TemporaryDirectory() as tmp:
            embed, _ = self._fake_embed(tmp)
            with self.assertRaises(SystemExit):
                build_desktop.build(embed, os.path.join(tmp, "x.zip"),
                                    expected_sha="0" * 64)

    def test_real_package_if_built(self):
        pkg = ROOT / "download" / "DruscodarAI-Windows.zip"
        if not pkg.exists():
            self.skipTest("package abhi build nahi hua")
        self.assertGreater(pkg.stat().st_size, 10_000_000)
        self.assertLess(pkg.stat().st_size, 13_000_000)
        with zipfile.ZipFile(pkg) as z:
            names = z.namelist()
            self.assertIn("DruscodarAI/runtime/python.exe", names)
            self.assertIn("DruscodarAI/runtime/_sqlite3.pyd", names)
            inner = zipfile.ZipFile(io.BytesIO(
                z.read("DruscodarAI/runtime/python312.zip")))
            std = set(inner.namelist())
            for m in ("sqlite3/__init__.pyc", "http/server.pyc", "ssl.pyc"):
                self.assertIn(m, std)

    def test_app_py_bootstraps_path_for_embedded_python(self):
        src = (ROOT / "app.py").read_text()
        self.assertIn("sys.path.insert(0", src)
        self.assertIn("pehle se use ho raha hai", src)


class TestDownloadRouteLocal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from http.server import ThreadingHTTPServer
        from dhruvcoder import server
        cls.tmp = tempfile.mkdtemp()
        with open(os.path.join(cls.tmp, "DruscodarAI-Windows.zip"), "wb") as f:
            f.write(b"PK-fake-package")
        cls.old = server.DOWNLOAD_DIR
        server.DOWNLOAD_DIR = cls.tmp
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        from dhruvcoder import server
        server.DOWNLOAD_DIR = cls.old
        cls.srv.shutdown()

    def test_download_serves_zip_with_disposition(self):
        with urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}{DL}", timeout=10) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.read(), b"PK-fake-package")
            self.assertIn("attachment", r.headers["Content-Disposition"])
            self.assertEqual(r.headers["Content-Type"], "application/zip")

    def test_download_traversal_blocked(self):
        for path in ("/download/../vercel.json", "/download/%2e%2e%2fapp.py",
                     "/download/nahi-hai.zip", "/download/app.py"):
            try:
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{self.port}{path}", timeout=10) as r:
                    self.fail(f"{path} par {r.status} aaya, 404 hona chahiye tha")
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 404, path)

    def test_health_advertises_desktop(self):
        with urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}/api/health", timeout=10) as r:
            d = json.load(r)
        self.assertEqual(d["desktop_download"]["download"], DL)
        self.assertIn("local_mode", d)


class TestLocalTerminal(unittest.TestCase):
    UID = 9501

    def setUp(self):
        workspace.user_root(self.UID)  # main.py + README seed

    def test_builtins_work_without_system_tools(self):
        r = terminal.run(self.UID, "ls")
        self.assertEqual(r["status"], "done"); self.assertIn("main.py", r["output"])
        r = terminal.run(self.UID, "dir")
        self.assertEqual(r["status"], "done"); self.assertIn("README.md", r["output"])
        r = terminal.run(self.UID, "echo hello druscodar")
        self.assertEqual(r["output"], "hello druscodar")
        r = terminal.run(self.UID, "cat main.py")
        self.assertEqual(r["status"], "done"); self.assertIn("Hello from Druscodar", r["output"])
        r = terminal.run(self.UID, "head -n 1 main.py")
        self.assertEqual(r["status"], "done"); self.assertEqual(len(r["output"].splitlines()), 1)
        r = terminal.run(self.UID, "wc main.py")
        self.assertIn("lines", r["output"])
        r = terminal.run(self.UID, "pwd")
        self.assertEqual(r["status"], "done")

    def test_builtin_cannot_escape_workspace(self):
        for cmd in ("cat ../app.db", "cat /etc/passwd", "ls ..", "cat ../../etc/passwd"):
            r = terminal.run(self.UID, cmd)
            self.assertEqual(r["status"], "blocked", cmd)
            self.assertNotIn("root:", r["output"])

    def test_python_version_uses_app_python(self):
        for cmd in ("python3 --version", "python --version"):
            r = terminal.run(self.UID, cmd)
            self.assertEqual(r["status"], "done", cmd)
            self.assertIn("Python 3.", r["output"])

    def test_python_script_needs_approval_then_runs(self):
        self.assertEqual(terminal.classify("python main.py"), "approval")
        self.assertEqual(terminal.classify("python3 main.py"), "approval")
        r = terminal.run(self.UID, "python3 main.py")
        self.assertEqual(r["status"], "pending_approval")
        a = terminal.approve(self.UID, r["id"])
        self.assertEqual(a["status"], "done")
        self.assertIn("Hello from Druscodar", a["output"])

    def test_run_file_python_without_system_python3(self):
        # Desktop par python3 PATH par na ho tab bhi embedded Python chale
        with mock.patch.object(languages.shutil, "which", return_value=None):
            steps, err = languages.run_command("python", "main.py")
        self.assertIsNone(err)
        self.assertEqual(steps[0][0], sys.executable)
        d = terminal.run_file(self.UID, "main.py", "python")
        self.assertEqual(d["status"], "pending_approval")
        a = terminal.approve_run_file(self.UID, d["id"])
        self.assertEqual(a["status"], "done")
        self.assertIn("Hello from Druscodar", a["output"])

    def test_hosted_terminal_and_run_still_blocked(self):
        # SECURITY REGRESSION: hosted (VERCEL) par sab band rahe
        with mock.patch.dict(os.environ, {"VERCEL": "1"}):
            os.environ.pop("DHRUVCODER_ALLOW_EXEC", None)
            for cmd in ("ls", "echo hi", "python3 --version", "cat main.py"):
                r = terminal.run(self.UID, cmd)
                self.assertEqual(r["status"], "blocked", cmd)
                self.assertIn("Hosted version", r["output"])
            r = terminal.run_file(self.UID, "main.py", "python")
            self.assertEqual(r["status"], "blocked")
            self.assertFalse(terminal._exec_allowed())


class TestLocalDetectAndKey(unittest.TestCase):
    UID = 9502

    def test_detect_found_lists_models(self):
        fake = {"provider": "ollama", "name": "Ollama (local)",
                "base_url": "http://127.0.0.1:11434", "found": True,
                "models": [{"name": "llama3.2:latest", "size_gb": 2.0,
                            "family": "llama", "params": "3B"}]}
        with mock.patch.object(providers, "_probe_local",
                               side_effect=lambda p: fake if p["id"] == "ollama"
                               else {"provider": p["id"], "name": p["name"],
                                     "base_url": p["base_url"],
                                     "found": False, "models": []}):
            d = providers.detect_local()
        self.assertEqual(d["found_count"], 1)
        self.assertEqual(d["servers_found"], 1)

    def test_detect_not_found_shape(self):
        with mock.patch.object(providers, "_probe_local",
                               side_effect=lambda p: {
                                   "provider": p["id"], "name": p["name"],
                                   "base_url": p["base_url"],
                                   "found": False, "models": []}):
            d = providers.detect_local()
        self.assertEqual(d["found_count"], 0)
        self.assertEqual(len(d["local"]), 6)

    def test_not_found_ui_gives_ollama_install_steps(self):
        self.assertIn("koi local model nahi mila", JS)
        self.assertIn("ollama.com/download", JS)
        self.assertIn("ollama pull llama3.2", JS)
        self.assertIn("Local models dhoondo", JS)

    def test_gemini_key_encrypted_and_masked(self):
        key = "AIzaSyFAKE-KEY-stage5-test-1234567890"
        s = providers.save_settings(self.UID, "gemini", "gemini-2.5-flash",
                                    "", key)
        self.assertTrue(s["has_key"])
        self.assertNotIn(key, json.dumps(s))
        self.assertIn("…", s["api_key_masked"])
        row = db.one("SELECT api_key_enc FROM model_settings WHERE user_id=?",
                     (self.UID,))
        self.assertNotIn(key, row["api_key_enc"])  # DB mein plaintext nahi
        cur = providers.current_settings(self.UID)
        self.assertNotIn(key, json.dumps(cur))
        providers.clear_settings(self.UID)


class TestPhoneFlow(unittest.TestCase):
    def test_viewport_meta(self):
        self.assertIn('name="viewport" content="width=device-width,initial-scale=1"', HTML)

    def test_phone_css_block(self):
        block = CSS.split("Stage 5: desktop download + phone flow")[1]
        self.assertIn("@media(max-width:800px)", block)
        # input zoom na mare + poori chaudai (390px par setup aasan)
        self.assertIn("input,textarea{width:100%;margin:4px 0;font-size:16px}", block)
        # dropdown screen se bahar na jaye
        self.assertIn(".langdrop{min-width:min(270px,86vw);max-width:86vw}", block)
        self.assertIn(".langpick{display:block;width:100%}", block)
        # tap targets
        self.assertIn("#setup button{min-height:44px}", block)
        self.assertIn(".toolrow button{flex:1 1 42%", block)
        self.assertIn(".idetabs button{min-height:44px}", block)
        self.assertIn(".quizopt{min-height:44px}", block)
        # download CTA phone par poori line
        self.assertIn(".herocta .ctabig", block)
        self.assertIn("flex:1 1 100%", block)

    def test_mobile_ide_tabs_present(self):
        for tab in ("files", "code", "agent"):
            self.assertIn(f'data-idetab="{tab}"', HTML)
        self.assertIn('data-mobile-tab="code"', HTML)
        self.assertIn(".idetabs{display:flex", CSS)
        self.assertIn('.ide[data-mobile-tab="agent"]>main', CSS)
        self.assertIn("function ideTab", JS)

    def test_phone_flow_surfaces_exist(self):
        # prompt -> pipeline -> approve -> preview -> samjhais -> quiz
        for marker in ('id="taskprompt"', 'id="runagentbtn"', 'id="pipeline"',
                       'id="approve"', 'id="reject"', 'id="previewframe"',
                       'id="steps"', 'id="quizbox"', 'id="diff"'):
            self.assertIn(marker, HTML)
        # setup wizard: provider search, key, model, test, save
        for marker in ('id="provsearch"', 'id="apikey"', 'id="modelsearch"',
                       "testSetup()", "saveSetup()", "detectLocal()"):
            self.assertIn(marker, HTML + JS)
        self.assertIn('type="password"', HTML)  # API key chhupa rahe

    def test_no_fixed_width_over_390_in_phone_rules(self):
        # phone block mein koi fixed min-width 390 se bada na ho
        import re
        block = CSS.split("Stage 5: desktop download + phone flow")[1]
        for m in re.finditer(r"min-width:(\d+)px", block):
            self.assertLessEqual(int(m.group(1)), 390, m.group(0))


if __name__ == "__main__":
    unittest.main()
