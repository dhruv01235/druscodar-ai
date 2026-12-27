"""Stage 1 UI sudhaar (26 Dec): dialog, header/admin, landing/login,
folder tree, pipeline progress, rang wala diff, unsaved ishara,
mobile IDE tabs. Security regression bhi: hosted terminal blocked,
diff XSS escape, admin metrics sirf admin ko."""
import json, os, pathlib, re, subprocess, sys, tempfile, threading, unittest, urllib.request, uuid
from unittest import mock
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "s1.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "static/index.html").read_text()
JS = (ROOT / "static/app.js").read_text()
CSS = (ROOT / "static/style.css").read_text()
from dhruvcoder import agents, db, terminal, workspace
from dhruvcoder.server import Handler
from http.server import ThreadingHTTPServer
db.init_db()
srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

def call(path, method="GET", body=None, token=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r: return r.status, json.load(r)
    except urllib.error.HTTPError as e: return e.code, json.load(e)

class Dialogs(unittest.TestCase):
    def test_no_browser_dialogs(self):
        self.assertIsNone(re.search(r"(?<![\w.])(alert|prompt|confirm)\s*\(", JS))
    def test_dialog_markup_and_keyboard(self):
        self.assertIn('id="appdlg"', HTML); self.assertIn('role="dialog"', HTML)
        self.assertIn('aria-modal="true"', HTML)
        self.assertIn("e.key==='Escape'", JS)          # Esc se band
        self.assertIn("dlgPrevFocus", JS)              # focus wapas
        self.assertIn("e.key==='Tab'", JS)             # focus trap
        self.assertIn("textContent=opts.message", JS)  # message escape (XSS nahi)
    def test_all_flows_use_dialog(self):
        for fn in ("deleteFile", "rollback", "runCmd", "runFile", "buy"):
            body = JS.split("function " + fn, 1)[1][:900]
            self.assertTrue("Dlg(" in body or "showDialog(" in body, fn)

class HeaderAdmin(unittest.TestCase):
    def test_nav_and_settings_menu(self):
        for nav in ("landing", "ide", "pricing", "admin"):
            self.assertIn(f'data-nav="{nav}"', HTML)
        menu = HTML.split('id="settingsmenu"', 1)[1].split("</span></span>", 1)[0]
        for item in ("setupbtn", "logoutbtn"):
            self.assertIn(item, menu)
        self.assertIn("Mood Theme", menu)
    def test_admin_hidden_until_server_says_admin(self):
        self.assertIn('id="adminbtn"', HTML)
        self.assertRegex(HTML, r'id="adminbtn"[^>]*hidden')
        self.assertIn("u.is_admin", JS)               # server se pata
        self.assertIn("ab.hidden=!(on&&isAdmin)", JS)
    def test_admin_metrics_403_for_normal_user(self):
        email = f"s1-{uuid.uuid4().hex[:8]}@test.in"
        code, reg = call("/api/auth/register", "POST", {"email": email, "password": "MajbootPass123"})
        self.assertEqual(code, 200)
        code, me = call("/api/me", token=reg["token"])
        self.assertFalse(me["is_admin"])
        code, _ = call("/api/admin/metrics", token=reg["token"])
        self.assertEqual(code, 403)
        code, _ = call("/api/admin/metrics")
        self.assertEqual(code, 401)

class LandingLogin(unittest.TestCase):
    def test_hero_and_css_mock_no_external_image(self):
        self.assertIn("teacher ki tarah samjho", HTML)
        self.assertIn('class="mock"', HTML)
        self.assertIn("mocklesson", HTML)
        # jhalak CSS/mock se; sirf header ka apna logo img hai, bahari image nahi
        self.assertEqual(HTML.count("<img"), 1)
        self.assertIn('class="brandlogo" src="/logo-64.png"', HTML)
        self.assertIn('rel="icon" href="/favicon.ico"', HTML)
        self.assertIn('rel="manifest" href="/manifest.webmanifest"', HTML)
    def test_honest_claims(self):
        self.assertIn("demo mode", HTML)
        self.assertIn("roz 5 project", HTML)  # free plan se match
        self.assertIn("roz 20 runs", HTML)
    def test_login_register_tabs(self):
        for el in ("tab-login", "tab-register", "authsubmit", "showpw"):
            self.assertIn(f'id="{el}"', HTML)
        self.assertIn("authTab", JS); self.assertIn("authSubmit", JS)
        self.assertIn('autocomplete="email"', HTML)

class FolderTree(unittest.TestCase):
    def test_folder_listing_and_open(self):
        uid = 77001
        workspace.write_file(uid, "games/snake.html", "<h1>snake</h1>")
        workspace.write_file(uid, "games/notes.txt", "hi")
        root = workspace.list_files(uid)
        folder = [f for f in root if f["name"] == "games"]
        self.assertTrue(folder and folder[0]["dir"])
        inside = workspace.list_files(uid, "games")
        self.assertEqual(sorted(f["name"] for f in inside), ["notes.txt", "snake.html"])
        self.assertIn("snake", workspace.read_file(uid, "games/snake.html"))
    def test_folder_api_and_traversal_blocked(self):
        email = f"s1f-{uuid.uuid4().hex[:8]}@test.in"
        _, reg = call("/api/auth/register", "POST", {"email": email, "password": "MajbootPass123"})
        tok = reg["token"]
        code, _ = call("/api/file", "PUT", {"path": "games/snake.html", "content": "x"}, tok)
        self.assertEqual(code, 200)
        code, d = call("/api/files", token=tok)
        self.assertTrue(any(f["name"] == "games" and f["dir"] for f in d["files"]))
        code, d = call("/api/files?path=games", token=tok)
        self.assertTrue(any(f["name"] == "snake.html" and not f["dir"] for f in d["files"]))
        code, _ = call("/api/files?path=..%2F..", token=tok)
        self.assertIn(code, (400, 404))
    def test_tree_ui(self):
        self.assertIn("expandedFolders", JS)
        self.assertIn("/api/files'+(path?'?path='", JS)
        self.assertNotIn("andar ki files abhi list nahi hoti", JS)

class PipelineProgress(unittest.TestCase):
    def test_progress_recorded_and_scoped_to_user(self):
        uid, key = 77002, "testkey-" + uuid.uuid4().hex[:12]
        d = agents.orchestrate(uid, "ek chhota program banao", progress_key=key)
        self.assertEqual(len(d["steps"]), 7)
        prog = agents.progress_for(uid, key)
        self.assertEqual([p["agent"] for p in prog], agents.PIPELINE_STAGES)
        self.assertTrue(all(p["status"] == "done" for p in prog), prog)
        # dusra user wahi key se kuch nahi dekh sakta
        other = agents.progress_for(77003, key)
        self.assertTrue(all(p["status"] == "waiting" for p in other))
    def test_progress_endpoint_auth_and_validation(self):
        code, _ = call("/api/agent/progress?key=abcdefgh")
        self.assertEqual(code, 401)
        email = f"s1p-{uuid.uuid4().hex[:8]}@test.in"
        _, reg = call("/api/auth/register", "POST", {"email": email, "password": "MajbootPass123"})
        code, _ = call("/api/agent/progress?key=bad%20key!", token=reg["token"])
        self.assertEqual(code, 400)
        code, d = call("/api/agent/progress?key=abcdefgh1234", token=reg["token"])
        self.assertEqual(code, 200); self.assertEqual(len(d["agents"]), 7)
        code, _ = call("/api/agent/run", "POST",
                       {"prompt": "x", "progress_key": "bad key!"}, reg["token"])
        self.assertEqual(code, 400)
    def test_progress_ui_ticks(self):
        self.assertIn("renderPipeline", JS)
        self.assertIn("progress_key:runKey", JS)
        self.assertIn("/api/agent/progress?key=", JS)
        self.assertIn("chal raha hai", JS)
        self.assertNotIn("Pipeline chal raha hai… '+sec+'s (model slow", JS)

class ColoredDiff(unittest.TestCase):
    def test_diff_classes_and_css(self):
        for cls in ("diffadd", "diffdel", "diffhunk", "diffhead"):
            self.assertIn(cls, JS); self.assertIn("." + cls, CSS)
        self.assertIn("esc(line)", JS)
        self.assertIn("jodi gayi", HTML); self.assertIn("hati hui", HTML)
    def test_diff_xss_escaped_in_node(self):
        esc = re.search(r"const esc=.*", JS).group(0)
        fn = JS.split("function renderDiff", 1)[1].split("// ---- Pipeline", 1)[0]
        script = ("const box={innerHTML:''},summary={textContent:''};"
                  "global.document={getElementById:id=>id==='diff'?box:summary};"
                  + esc + "\nfunction renderDiff" + fn +
                  "renderDiff('--- a\\n+++ b\\n@@ -1 +1 @@\\n-<script>alert(1)</script>\\n+<b>safe</b>');"
                  "console.log(box.innerHTML);console.log(summary.textContent)")
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("<script>", out.stdout)
        self.assertIn("&lt;script&gt;", out.stdout)
        self.assertIn("diffdel", out.stdout); self.assertIn("diffadd", out.stdout)
        self.assertIn("+1 jodi", out.stdout)

class UnsavedIndicator(unittest.TestCase):
    def test_dirty_ui(self):
        self.assertIn('id="dirtydot"', HTML); self.assertIn('id="savebtn"', HTML)
        self.assertIn("isDirty", JS); self.assertIn("savedContent", JS)
        self.assertIn("editor.on('change',markDirty)", JS)
        self.assertIn("dirtybtn", CSS)
        # save par saaf, file badalne par chetaavni dialog
        self.assertIn("savedContent=content;markDirty()", JS)
        self.assertIn("Unsaved changes", JS)

class MobileTabs(unittest.TestCase):
    def test_tabs_markup_and_css(self):
        for tab in ("files", "code", "agent"):
            self.assertIn(f'data-idetab="{tab}"', HTML)
        self.assertIn('data-mobile-tab="code"', HTML)
        self.assertIn(".idetabs{display:none}", CSS)  # desktop par nahi
        mobile = CSS.split("Stage 1 UI sudhaar", 1)[1]
        self.assertIn("@media(max-width:800px)", mobile)
        self.assertIn('[data-mobile-tab="files"]>main', mobile)
        self.assertIn('[data-mobile-tab="agent"]>main', mobile)
        self.assertIn("function ideTab", JS)
    def test_desktop_layout_kept(self):
        block = CSS.split("IDE layout balance", 1)[1]
        self.assertIn("minmax(440px", block)

class SecurityRegression(unittest.TestCase):
    def test_hosted_terminal_and_run_blocked(self):
        env = {k: v for k, v in os.environ.items() if k != "DHRUVCODER_ALLOW_EXEC"}
        env["VERCEL"] = "1"
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(terminal.run(77004, "ls")["status"], "blocked")
            self.assertEqual(terminal.run_file(77004, "main.py", "python")["status"], "blocked")
            # approve path bhi hosted par nahi khulta
            self.assertEqual(terminal.run(77004, "ls", approved=True)["status"], "blocked")

if __name__ == "__main__":
    unittest.main()
