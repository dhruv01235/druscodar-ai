"""Stage 3 (26 Dec): share link (Free), zip download (Pro),
assignment report PDF (Pro).

Suraksha pakki: token guess na ho + DB mein sirf hash, share page
par sirf share ki gayi file (email/API key/dusri file kabhi nahi),
code escape (XSS nahi), preview sandbox mein (allow-same-origin
nahi), revoke par link turant mare, zip mein traversal naam na
ghuse, Free par zip/PDF server 403 de, PDF asal khulne layak ho,
hosted terminal blocked rahe."""
import hashlib, io, json, os, pathlib, re, sys, tempfile, threading
import unittest, urllib.error, urllib.request, uuid, zipfile, zlib
from unittest import mock
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "s3.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "static/index.html").read_text()
JS = (ROOT / "static/app.js").read_text()
CSS = (ROOT / "static/style.css").read_text()
from dhruvcoder import db, pdfmini, security, sharing, terminal, workspace
from dhruvcoder.features import FeatureError
from dhruvcoder.server import Handler
from http.server import ThreadingHTTPServer
db.init_db()
srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

def call(path, method="GET", body=None, token=None, raw=False):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read()
            return r.status, dict(r.headers), (data if raw else json.loads(data or b"{}"))
    except urllib.error.HTTPError as e:
        data = e.read()
        return e.code, dict(e.headers), (data if raw else json.loads(data or b"{}"))

def make_user(plan="free"):
    email = f"s3-{uuid.uuid4().hex[:10]}@test.in"
    uid = db.execute("INSERT INTO users(email,password_hash,plan) VALUES(?,?,?)",
                     (email, "x", plan))
    user = {"id": uid, "email": email, "plan": plan, "is_admin": 0}
    user["token"] = security.new_session(uid, user)
    return user

CALC_HTML = ("<!doctype html><html><body><h1>Calculator</h1>"
             "<script>let total=0;function add(a,b){return a+b}"
             "document.title=add(2,3)</script></body></html>")

class ShareLink(unittest.TestCase):
    def setUp(self):
        self.u = make_user("free")
        workspace.write_file(self.u["id"], "index.html", CALC_HTML)
        workspace.write_file(self.u["id"], "private-notes.txt",
                             "PRIVATE-MARKER-meri-diary")

    def test_create_free_token_strong_hash_only_in_db(self):
        r = sharing.create_share(self.u, "index.html", "Mera Calculator")
        token = r["url"].split("/s/")[1]
        self.assertGreaterEqual(len(token), 40)          # 256-bit
        self.assertRegex(token, r"^[A-Za-z0-9_-]+$")
        row = db.one("SELECT * FROM shares WHERE id=?", (r["id"],))
        self.assertEqual(row["token_hash"],
                         hashlib.sha256(token.encode()).hexdigest())
        self.assertNotIn(token, json.dumps(row))          # asal token kahin nahi
        self.assertNotIn(self.u["email"], json.dumps(row))

    def test_public_page_no_login_code_lesson_preview_branding(self):
        r = sharing.create_share(self.u, "index.html", "Mera Calculator")
        code, headers, page = call(r["url"], raw=True)
        page = page.decode()
        self.assertEqual(code, 200)
        self.assertIn("Mera Calculator", page)
        self.assertIn("Lesson 1", page)                   # samjhais
        self.assertIn("Lesson 2", page)
        self.assertIn("Druscodar AI se banaya", page)     # branding
        self.assertIn('href="/"', page)                   # site ka raasta
        self.assertIn('sandbox="allow-scripts"', page)    # preview sandbox
        self.assertNotIn("allow-same-origin", page)
        self.assertIn("noindex", page)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertIn("default-src 'none'",
                      headers.get("Content-Security-Policy", ""))
        self.assertEqual(headers.get("Referrer-Policy"), "no-referrer")

    def test_share_only_chosen_file_no_private_leak(self):
        r = sharing.create_share(self.u, "index.html", "Calc")
        _, _, page = call(r["url"], raw=True)
        page = page.decode()
        self.assertNotIn("PRIVATE-MARKER", page)          # dusri file nahi
        self.assertNotIn("private-notes", page)
        self.assertNotIn(self.u["email"], page)           # malik ka email nahi
        self.assertEqual(r["files"], ["index.html"])

    def test_xss_in_code_and_title_escaped(self):
        workspace.write_file(self.u["id"], "evil.html",
                             "<script>alert('xss')</script>"
                             "<img src=x onerror=alert(2)>")
        r = sharing.create_share(self.u, "evil.html",
                                 "<script>alert('title')</script>")
        _, _, page = call(r["url"], raw=True)
        page = page.decode()
        self.assertNotIn("<script>alert('xss')</script>", page)
        self.assertNotIn("<script>alert('title')</script>", page)
        self.assertNotIn("<img src=x onerror", page)
        self.assertIn("&lt;script&gt;", page)

    def test_preview_route_sandboxed_and_isolated(self):
        r = sharing.create_share(self.u, "index.html", "Calc")
        code, headers, body = call(r["url"] + "/preview", raw=True)
        self.assertEqual(code, 200)
        self.assertIn(b"Calculator", body)
        csp = headers.get("Content-Security-Policy", "")
        self.assertIn("sandbox allow-scripts", csp)
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("allow-same-origin", csp)
        self.assertEqual(headers.get("Cache-Control"), "no-store")

    def test_revoke_kills_link_immediately(self):
        r = sharing.create_share(self.u, "index.html", "Calc")
        self.assertEqual(call(r["url"], raw=True)[0], 200)
        sharing.revoke_share(self.u, r["id"])
        self.assertEqual(call(r["url"], raw=True)[0], 404)
        self.assertEqual(call(r["url"] + "/preview", raw=True)[0], 404)
        self.assertIsNone(sharing.get_share(r["url"].split("/s/")[1]))

    def test_other_user_cannot_revoke_or_list(self):
        r = sharing.create_share(self.u, "index.html", "Calc")
        other = make_user("free")
        with self.assertRaises(FeatureError) as cm:
            sharing.revoke_share(other, r["id"])
        self.assertEqual(cm.exception.code, 404)
        self.assertEqual(call(r["url"], raw=True)[0], 200)   # ab bhi chalu
        self.assertEqual(sharing.list_shares(other)["shares"], [])

    def test_bad_and_tampered_token_404(self):
        r = sharing.create_share(self.u, "index.html", "Calc")
        token = r["url"].split("/s/")[1]
        tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
        self.assertEqual(call("/s/" + tampered, raw=True)[0], 404)
        self.assertEqual(call("/s/" + "x" * 43, raw=True)[0], 404)
        self.assertEqual(call("/s/chhota", raw=True)[0], 404)
        self.assertIsNone(sharing.get_share("../../etc/passwd"))
        self.assertIsNone(sharing.get_share(""))

    def test_whole_project_and_folder_share(self):
        workspace.write_file(self.u["id"], "game/index.html", CALC_HTML)
        workspace.write_file(self.u["id"], "game/style.css", "body{}")
        r = sharing.create_share(self.u, "game", "Game")
        self.assertEqual(sorted(r["files"]),
                         ["game/index.html", "game/style.css"])
        self.assertEqual(r["main_path"], "game/index.html")
        r2 = sharing.create_share(self.u, "", "Sab")
        self.assertNotIn("private-notes.txt", r2["files"])  # private naam wali file share se bache

    def test_share_missing_file_and_traversal_refused(self):
        with self.assertRaises(FeatureError):
            sharing.create_share(self.u, "nahi-hai.py", "X")
        with self.assertRaises(ValueError):
            sharing.create_share(self.u, "../secret", "X")

    def test_active_share_cap(self):
        u = make_user("free")
        workspace.write_file(u["id"], "a.py", "print(1)\n")
        for _ in range(sharing.SHARE_MAX_ACTIVE):
            sharing.create_share(u, "a.py", "A")
        with self.assertRaises(FeatureError) as cm:
            sharing.create_share(u, "a.py", "A")
        self.assertEqual(cm.exception.code, 409)

    def test_share_api_requires_login(self):
        self.assertEqual(call("/api/share", "POST", {"path": "index.html"})[0], 401)
        self.assertEqual(call("/api/shares")[0], 401)
        code, _, d = call("/api/share", "POST", {"path": "index.html"},
                          token=self.u["token"])
        self.assertEqual(code, 200); self.assertTrue(d["url"].startswith("/s/"))

class ZipDownload(unittest.TestCase):
    def setUp(self):
        self.free = make_user("free")
        self.pro = make_user("pro")
        for u in (self.free, self.pro):
            workspace.write_file(u["id"], "main.py",
                                 "def add(a,b):\n    return a+b\n")
            workspace.write_file(u["id"], "web/index.html", CALC_HTML)

    def test_free_refused_by_server_with_upgrade(self):
        with self.assertRaises(FeatureError) as cm:
            sharing.make_zip(self.free, "")
        self.assertEqual(cm.exception.code, 403)
        self.assertTrue(cm.exception.extra["upgrade"])
        code, _, d = call("/api/download/zip", "POST", {"path": ""},
                          token=self.free["token"])
        self.assertEqual(code, 403); self.assertTrue(d["upgrade"])

    def test_pro_zip_valid_only_own_files(self):
        workspace.write_file(self.free["id"], "dusre-ki-file.txt",
                             "DUSRA-USER-MARKER")
        code, headers, data = call("/api/download/zip", "POST", {"path": ""},
                                   token=self.pro["token"], raw=True)
        self.assertEqual(code, 200)
        self.assertIn("attachment", headers.get("Content-Disposition", ""))
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(sorted(z.namelist()),
                         ["README.md", "main.py", "web/index.html"])
        self.assertIn(b"def add", z.read("main.py"))
        self.assertNotIn(b"DUSRA-USER-MARKER",
                         b"".join(z.read(n) for n in z.namelist()))

    def test_zip_entry_traversal_names_never_enter(self):
        evil = {"../bahar.txt": "x", "/etc/passwd": "x",
                "C:/windows/evil.txt": "x", "a/../../b.txt": "x",
                "theek\\naam.txt": "x", ".git/config": "x",
                "sahi.txt": "theek hai"}
        with mock.patch.object(workspace, "all_files", return_value=evil):
            data, _ = sharing.make_zip(self.pro, "")
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertEqual(names, ["sahi.txt"])
        for n in names:
            self.assertNotIn("..", n); self.assertFalse(n.startswith("/"))

    def test_zip_size_and_count_caps(self):
        big = {f"f{i}.txt": "x" * 1000 for i in range(10)}
        with mock.patch.object(workspace, "all_files", return_value=big), \
             mock.patch.object(sharing, "ZIP_MAX_BYTES", 5000):
            with self.assertRaises(FeatureError) as cm:
                sharing.make_zip(self.pro, "")
            self.assertEqual(cm.exception.code, 413)
        with mock.patch.object(workspace, "all_files", return_value=big), \
             mock.patch.object(sharing, "ZIP_MAX_FILES", 5):
            with self.assertRaises(FeatureError) as cm:
                sharing.make_zip(self.pro, "")
            self.assertEqual(cm.exception.code, 413)

    def test_team_plan_also_allowed(self):
        team = make_user("team")
        workspace.write_file(team["id"], "main.py", "print(1)\n")
        data, name = sharing.make_zip(team, "")
        self.assertTrue(name.endswith(".zip")); self.assertTrue(data)

class ReportPdf(unittest.TestCase):
    def setUp(self):
        self.free = make_user("free")
        self.pro = make_user("pro")
        for u in (self.free, self.pro):
            workspace.write_file(
                u["id"], "calculator.py",
                "# Calculator: jod-ghatao\n"
                "def add(a, b):\n    return a + b\n\n"
                "total = add(2, 3)\nprint('Natija:', total)\n")

    def _pdf_text(self, data):
        streams = re.findall(rb"stream\n(.*?)endstream", data, re.S)
        return b"".join(zlib.decompress(s.rstrip(b"\n"))
                        for s in streams).decode("cp1252")

    def test_free_refused_by_server_with_upgrade(self):
        with self.assertRaises(FeatureError) as cm:
            sharing.make_report(self.free, "calculator.py")
        self.assertEqual(cm.exception.code, 403)
        code, _, d = call("/api/download/report", "POST",
                          {"path": "calculator.py"}, token=self.free["token"])
        self.assertEqual(code, 403); self.assertTrue(d["upgrade"])

    def test_pro_pdf_real_college_format(self):
        code, headers, data = call(
            "/api/download/report", "POST",
            {"path": "calculator.py", "title": "Calculator Project",
             "student": "Dhruv Saraswat", "college": "GLA University",
             "subject": "Computer Science"},
            token=self.pro["token"], raw=True)
        self.assertEqual(code, 200)
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", data[-32:])
        self.assertIn(".pdf", headers.get("Content-Disposition", ""))
        text = self._pdf_text(data)
        for marker in ("ASSIGNMENT REPORT", "Calculator Project",
                       "Dhruv Saraswat", "Roll No.", "GLA University",
                       "1. Aim", "2. Flow", "3. Code", "def add",
                       "4. Explanation", "Lesson 2", "5. Conclusion",
                       "Druscodar AI se banaya", "Page 1"):
            self.assertIn(marker, text, marker)

    def test_pdf_xref_offsets_exact(self):
        data, _ = sharing.make_report(self.pro, "calculator.py",
                                      title="Calc")
        x = int(re.search(rb"startxref\n(\d+)", data).group(1))
        self.assertEqual(data[x:x + 4], b"xref")
        for num, off in enumerate(
                re.findall(rb"(\d{10}) 00000 n", data), 1):
            self.assertTrue(
                data[int(off):].startswith(f"{num} 0 obj".encode()), num)

    def test_pdf_blank_student_leaves_place(self):
        data, _ = sharing.make_report(self.pro, "calculator.py")
        text = self._pdf_text(data)
        self.assertIn("Student Name:", text)
        self.assertIn("____________________", text)

    def test_pdf_hinglish_and_special_chars_survive(self):
        workspace.write_file(
            self.pro["id"], "hinglish.py",
            "# Ye mera program hai — ₹500 nahi lagega 📖\n"
            "naam = 'Dhruv'\nprint('Namaste', naam)  # देवनागरी comment\n")
        data, _ = sharing.make_report(self.pro, "hinglish.py",
                                      title="Hinglish Project")
        text = self._pdf_text(data)
        self.assertIn("Ye mera program hai", text)
        self.assertIn("Rs. 500", text)
        self.assertIn("Namaste", text)

    def test_pdf_long_code_multipage_capped(self):
        workspace.write_file(self.pro["id"], "lamba.py",
                             "\n".join(f"x{i} = {i}" for i in range(2000)))
        data, _ = sharing.make_report(self.pro, "lamba.py", title="Lamba")
        text = self._pdf_text(data)
        self.assertIn("Page 2", text)
        self.assertIn("pehli", text)          # cap ka note
        self.assertLess(len(data), 400_000)

    def test_pdfmini_clean_never_crashes(self):
        self.assertEqual(pdfmini.clean("a**b** `c` 📖"), "ab c ")
        self.assertIn("Rs.", pdfmini.clean("₹100"))
        pdf = pdfmini.Pdf("T (test) \\ slash")
        pdf.para("Bracket (test) aur \\ slash aur 'quote'")
        self.assertTrue(pdf.build().startswith(b"%PDF"))

class UiAndRegression(unittest.TestCase):
    def test_ui_wiring_and_xss_escape(self):
        for marker in ('id="sharebox"', 'id="reportbox"', 'id="sharebtn"',
                       'id="zipbtn"', 'id="reportbtn"', 'id="sharelist"'):
            self.assertIn(marker, HTML)
        for fn in ("createShare", "loadShares", "revokeShare",
                   "downloadZip", "downloadReport", "toggleShare",
                   "toggleReport"):
            self.assertIn("function " + fn, JS)
        stage3 = JS.split("Stage 3: Share link", 1)[1]
        self.assertIn("esc(d.title)", stage3)
        self.assertIn("esc(s.title)", stage3)
        self.assertIn("inp.value=full", stage3)   # link textContent/value se
        self.assertIsNone(re.search(
            r"(?<![\w.])(alert|prompt|confirm)\s*\(", stage3))
        self.assertIn(".sharerow", CSS)
        # purani suraksha: IDE preview iframe ab bhi bina same-origin
        self.assertIn('sandbox="allow-scripts"', HTML)
        self.assertNotIn("allow-same-origin", HTML)
        self.assertNotIn("allow-same-origin", JS)

    def test_hosted_terminal_still_blocked(self):
        with mock.patch.dict(os.environ, {"VERCEL": "1"}):
            os.environ.pop("DHRUVCODER_ALLOW_EXEC", None)
            self.assertEqual(terminal.run(1, "ls")["status"], "blocked")
            self.assertEqual(
                terminal.run_file(1, "main.py")["status"], "blocked")

    def test_full_flow_free_user(self):
        u = make_user("free")
        workspace.write_file(u["id"], "index.html", CALC_HTML)
        code, _, d = call("/api/share", "POST", {"path": "index.html"},
                          token=u["token"])
        self.assertEqual(code, 200)
        self.assertEqual(call(d["url"], raw=True)[0], 200)     # bina login
        code, _, lst = call("/api/shares", token=u["token"])
        self.assertEqual(len(lst["shares"]), 1)
        self.assertEqual(lst["shares"][0]["views"], 1)
        code, _, _ = call(f"/api/share/{lst['shares'][0]['id']}", "DELETE",
                          token=u["token"])
        self.assertEqual(code, 200)
        self.assertEqual(call(d["url"], raw=True)[0], 404)     # link mara
        self.assertEqual(call("/api/download/zip", "POST", {},
                              token=u["token"])[0], 403)
        self.assertEqual(call("/api/download/report", "POST", {},
                              token=u["token"])[0], 403)

if __name__ == "__main__":
    unittest.main()
