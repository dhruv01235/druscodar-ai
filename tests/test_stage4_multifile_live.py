"""Stage 4 (26 Dec): multi-file project (Pro) + ek-click Live link.

Pakka karna hai: Pro website maange to index.html+style.css+script.js
alag files banein, Free explicit multi maange to server 403 de (client
plan bheje tab bhi), Free website purani ek file hi bane, preview/
share/live mein CSS+JS jod kar chalein lekin bahari network band rahe,
patch/diff/share/zip/PDF multi-file par sahi chalein, Live link bina
login poori website khole aur band karne par mar jaye, hosted
terminal blocked rahe, preview sandbox mein allow-same-origin na ho."""
import io, json, os, pathlib, re, sys, tempfile, threading
import unittest, urllib.error, urllib.request, uuid, zipfile
from unittest import mock
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "s4.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "static/index.html").read_text()
JS = (ROOT / "static/app.js").read_text()
CSS = (ROOT / "static/style.css").read_text()
from dhruvcoder import (agents, db, features, multifile, providers, security,
                        sharing, terminal, workspace)
# Pro ab humari-key plan hai; in tests mein apni key + model-fail demo
# fallback se multi-file ka purana vyavhaar jaanchte hain.
_orig_complete_with = providers.complete_with
def setUpModule():
    providers.complete_with = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('offline test'))
def tearDownModule():
    providers.complete_with = _orig_complete_with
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
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read()
            return r.status, dict(r.headers), (data if raw else json.loads(data or b"{}"))
    except urllib.error.HTTPError as e:
        data = e.read()
        return e.code, dict(e.headers), (data if raw else json.loads(data or b"{}"))

def make_user(plan="free"):
    email = f"s4-{uuid.uuid4().hex[:10]}@test.in"
    uid = db.execute("INSERT INTO users(email,password_hash,plan) VALUES(?,?,?)",
                     (email, "x", plan))
    user = {"id": uid, "email": email, "plan": plan, "is_admin": 0}
    if plan == "pro":
        # Apni key lagi ho to humari-key plan par bhi... nahi: plan ko
        # pro_byo rakho taaki demo fallback chale, features Pro wale hi hain.
        db.execute("UPDATE users SET plan='pro_byo' WHERE id=?", (uid,))
        user["plan"] = "pro_byo"
        db.execute("INSERT INTO model_settings(user_id,provider,model,base_url,api_key_enc)"
                   " VALUES(?,?,?,?,?)",
                   (uid, "gemini", "gemini-2.5-flash",
                    "https://generativelanguage.googleapis.com",
                    providers.encrypt_secret("test-own-key")))
    user["token"] = security.new_session(uid, user)
    return user

TRIO = {
    "index.html": ("<!doctype html><html><head><title>Dukaan</title>"
                   "<link rel=\"stylesheet\" href=\"style.css\"></head>"
                   "<body><h1 class=\"hero-title\">Meri Dukaan</h1>"
                   "<button id=\"buy\">Kharido</button><p id=\"msg\"></p>"
                   "<script src=\"script.js\"></script></body></html>\n"),
    "style.css": ".hero-title{color:#ff6600;font-size:42px}\n",
    "script.js": ("let count=0;\ndocument.getElementById('buy')"
                  ".addEventListener('click',function(){count++;"
                  "document.getElementById('msg').textContent="
                  "'CSS-JS-MARKER '+count;});\n"),
}

def write_trio(uid, base=""):
    for name, content in TRIO.items():
        workspace.write_file(uid, (base + "/" if base else "") + name, content)

class Bundle(unittest.TestCase):
    def test_css_js_inlined_markers(self):
        out = multifile.bundle_html(TRIO, "index.html")
        self.assertIn(".hero-title{color:#ff6600", out)     # CSS laga
        self.assertIn("CSS-JS-MARKER", out)                 # JS laga
        self.assertIn("<style>", out); self.assertIn("<script>", out)
        self.assertNotIn('href="style.css"', out)
        self.assertNotIn('src="script.js"', out)

    def test_external_network_stripped(self):
        files = dict(TRIO)
        files["index.html"] = (
            "<!doctype html><html><head>"
            "<link rel=\"stylesheet\" href=\"https://evil.example/x.css\">"
            "<link rel=\"stylesheet\" href=\"style.css\">"
            "<meta http-equiv=\"refresh\" content=\"0;url=https://evil.example\">"
            "<base href=\"https://evil.example/\">"
            "</head><body><img src=\"https://evil.example/p.png\">"
            "<script src=\"https://evil.example/x.js\"></script>"
            "<script src=\"//evil.example/y.js\"></script>"
            "<a href=\"javascript:alert(1)\">click</a>"
            "<script src=\"script.js\"></script></body></html>")
        files["style.css"] = ("@import url('https://evil.example/f.css');\n"
                              "body{background:url(https://evil.example/bg.png)}\n"
                              ".hero-title{color:red}\n")
        out = multifile.bundle_html(files, "index.html")
        self.assertNotIn("evil.example", out)
        self.assertNotIn("javascript:alert", out)
        self.assertIn(".hero-title{color:red}", out)

    def test_close_tag_escape_cannot_break_box(self):
        files = dict(TRIO)
        files["script.js"] = "let s='</script><script>alert(1)</'+'script>';\n"
        files["style.css"] = "a{content:'</style><script>alert(2)</script>'}\n"
        out = multifile.bundle_html(files, "index.html")
        self.assertNotIn("</script><script>alert(1)", out)
        self.assertNotIn("</style><script>alert(2)", out)
        self.assertIn("<\\/script>", out)

    def test_sibling_auto_inject_only_when_no_style_script(self):
        files = {"index.html": "<!doctype html><html><body><h1>Hi</h1></body></html>",
                 "style.css": "h1{color:blue}", "script.js": "let a=1;"}
        out = multifile.bundle_html(files, "index.html")
        self.assertIn("h1{color:blue}", out); self.assertIn("let a=1;", out)
        # pehle se inline style hai to sibling CSS chup-chaap nahi ghusega
        files["index.html"] = ("<!doctype html><html><head><style>h1{color:green}"
                               "</style></head><body><h1>Hi</h1>"
                               "<script>let b=2;</script></body></html>")
        out = multifile.bundle_html(files, "index.html")
        self.assertNotIn("color:blue", out); self.assertNotIn("let a=1", out)

    def test_subfolder_and_parent_refs(self):
        files = {"site/index.html": ("<!doctype html><html><head>"
                                     "<link rel=\"stylesheet\" href=\"css/main.css\">"
                                     "</head><body><script src=\"../shared.js\">"
                                     "</script></body></html>"),
                 "site/css/main.css": "body{color:purple}",
                 "shared.js": "let shared=1;"}
        out = multifile.bundle_html(files, "site/index.html")
        self.assertIn("color:purple", out); self.assertIn("let shared=1", out)
        # project se bahar ka ref kabhi nahi
        files["site/index.html"] = files["site/index.html"].replace(
            "../shared.js", "../../etc/passwd.js")
        out = multifile.bundle_html(files, "site/index.html")
        self.assertNotIn("passwd", out)

    def test_extract_and_validate_and_split(self):
        text = multifile.files_to_text(TRIO)
        self.assertEqual(sorted(multifile.extract_files(text)), sorted(TRIO))
        evil = ("### FILE: ../bahar.html\n```html\n<html></html>\n```\n"
                "### FILE: /etc/passwd\n```\nx\n```")
        self.assertEqual(multifile.extract_files(evil), {})
        self.assertIsNone(multifile.validate_files(TRIO))
        bad = dict(TRIO); bad["script.js"] = "function x(){"
        self.assertIn("script.js", multifile.validate_files(bad))
        single = ("<!doctype html><html><head><style>h1{color:red}</style></head>"
                  "<body><h1>Hi</h1><script>let z=3;</script></body></html>")
        split = multifile.split_single_html(single)
        self.assertEqual(sorted(split), sorted(TRIO))
        self.assertIn("color:red", split["style.css"])
        self.assertIn("let z=3", split["script.js"])
        self.assertIn('href="style.css"', split["index.html"])
        self.assertIn('src="script.js"', split["index.html"])
        self.assertIsNone(multifile.validate_files(split))

class AgentMultiFile(unittest.TestCase):
    def test_pro_website_makes_trio_patch_diff_apply(self):
        u = make_user("pro")
        r = agents.orchestrate(u["id"], "meri dukaan ki website banao",
                               "main.py", plan="pro_byo")
        self.assertEqual(r["patch"]["files"],
                         ["index.html", "script.js", "style.css"])
        for name in TRIO:
            self.assertIn("+++ " + name, r["patch"]["diff"])   # diff har file ka
        self.assertIn("multi-file", r["explanation"])
        self.assertIn("Lesson 2", r["explanation"])
        self.assertNotIn("teeno ek hi file", r["explanation"])
        a = agents.apply_patch(u["id"], r["patch"]["id"])
        self.assertEqual(a["files"], ["index.html", "script.js", "style.css"])
        for name in TRIO:
            self.assertTrue(workspace.read_file(u["id"], name).strip())
        pv = multifile.preview_for_user(u["id"], "index.html")
        self.assertIn("linear-gradient", pv["html"])           # CSS preview mein
        self.assertIn("Website live hai", pv["html"])          # JS preview mein
        self.assertEqual(pv["files"], ["index.html", "script.js", "style.css"])

    def test_free_explicit_multi_refused_server_side(self):
        u = make_user("free")
        with self.assertRaises(agents.PlanRequired):
            agents.orchestrate(u["id"],
                               "website banao html css js alag files mein",
                               "main.py", plan="free")
        # API par bhi 403 + upgrade, client plan bheje tab bhi
        code, _, d = call("/api/agent/run", "POST",
                          {"prompt": "multi-file website banao", "path": "main.py",
                           "plan": "pro"}, token=u["token"])
        self.assertEqual(code, 403); self.assertTrue(d["upgrade"])
        self.assertIn("Pro", d["error"])

    def test_free_website_still_single_file(self):
        u = make_user("free")
        r = agents.orchestrate(u["id"], "meri website banao", "main.py",
                               plan="free")
        self.assertEqual(r["patch"]["path"], "index.html")
        self.assertNotIn("files", r["patch"])

    def test_pro_single_file_request_respected_and_game_single(self):
        u = make_user("pro")
        r = agents.orchestrate(u["id"], "website banao ek hi file mein",
                               "main.py", plan="pro_byo")
        self.assertNotIn("files", r["patch"])
        r2 = agents.orchestrate(u["id"], "ek browser game banana hai",
                                "main.py", plan="pro_byo")
        self.assertEqual(r2["patch"]["path"], "index.html")
        self.assertNotIn("files", r2["patch"])

    def test_pro_explicit_multi_game_and_python(self):
        u = make_user("pro")
        r = agents.orchestrate(u["id"], "browser game banao alag files mein",
                               "main.py", plan="pro_byo")
        self.assertEqual(r["patch"]["files"],
                         ["index.html", "script.js", "style.css"])
        agents.apply_patch(u["id"], r["patch"]["id"])
        self.assertIn("canvas", workspace.read_file(u["id"], "index.html"))
        self.assertIn("frame", workspace.read_file(u["id"], "script.js"))
        r2 = agents.orchestrate(u["id"], "python multi-file project banao",
                                "main.py", "python", explicit_language=True,
                                plan="pro_byo")
        self.assertEqual(r2["patch"]["files"], ["helper.py", "main.py"])
        agents.apply_patch(u["id"], r2["patch"]["id"])
        self.assertIn("from helper import", workspace.read_file(u["id"], "main.py"))

    def test_model_single_html_split_into_trio(self):
        u = make_user("pro")
        single = ("```html\n<!doctype html><html><head><style>h1{color:teal}"
                  "</style></head><body><h1>Model Website</h1>"
                  "<script>let m=1;function go(){return m}</script>"
                  "</body></html>\n```")
        with mock.patch.object(agents.models, "route", return_value="cloud"), \
             mock.patch.object(agents, "run_agent",
                               side_effect=lambda a, *x, **k:
                               (single, "fake-model") if a == "coder"
                               else (a + " ok", "fake-model")), \
             mock.patch.object(agents, "make_explanation",
                               return_value=("Lesson 1 x", "fake")):
            r = agents.orchestrate(u["id"], "website banao", "main.py",
                                   plan="pro_byo")
        self.assertEqual(r["patch"]["files"],
                         ["index.html", "script.js", "style.css"])
        agents.apply_patch(u["id"], r["patch"]["id"])
        self.assertIn("color:teal", workspace.read_file(u["id"], "style.css"))

    def test_patch_reject_and_tampered_envelope(self):
        u = make_user("pro")
        r = agents.orchestrate(u["id"], "website banao", "main.py", plan="pro_byo")
        agents.reject_patch(u["id"], r["patch"]["id"])
        with self.assertRaises(ValueError):
            agents.apply_patch(u["id"], r["patch"]["id"])
        # envelope mein traversal ghusaya jaye to apply mana kare
        pid = db.execute(
            "INSERT INTO patches(user_id,path,diff,new_content) VALUES(?,?,?,?)",
            (u["id"], "index.html", "x",
             json.dumps({"__multifile__": 1,
                         "files": {"../bahar.html": "<html></html>",
                                   "x.js": "let a=1;"}})))
        with self.assertRaises(ValueError):
            agents.apply_patch(u["id"], pid)

    def test_existing_trio_folder_edited_in_place(self):
        u = make_user("pro")
        write_trio(u["id"], "projects/dukaan")
        r = agents.orchestrate(u["id"], "website sudharo, naya design do",
                               "projects/dukaan/index.html", plan="pro_byo")
        self.assertEqual(r["patch"]["files"],
                         ["projects/dukaan/index.html",
                          "projects/dukaan/script.js",
                          "projects/dukaan/style.css"])

class TemplateTrio(unittest.TestCase):
    def test_gallery_and_free_lock_pro_apply(self):
        g = features.template_gallery(make_user("free"))
        trio = next(t for t in g["templates"] if t["id"] == "website-trio")
        self.assertTrue(trio["locked"])
        self.assertEqual(trio["files"], ["index.html", "style.css", "script.js"])
        with self.assertRaises(FeatureError) as cm:
            features.apply_template(make_user("free"), "website-trio")
        self.assertEqual(cm.exception.code, 403)
        pro = make_user("pro")
        r = features.apply_template(pro, "website-trio")
        self.assertEqual(len(r["files"]), 3)
        self.assertIn("multi-file", r["explanation"])
        pv = multifile.preview_for_user(pro["id"], r["main_path"])
        self.assertIn("linear-gradient", pv["html"])
        self.assertIn("Website live hai", pv["html"])
        # file tree: folder ke andar teeno dikhein
        names = [f["name"] for f in
                 workspace.list_files(pro["id"], "projects/website-trio")]
        self.assertEqual(sorted(names),
                         ["index.html", "script.js", "style.css"])

class ShareZipPdfMulti(unittest.TestCase):
    def setUp(self):
        self.pro = make_user("pro")
        write_trio(self.pro["id"], "dukaan")
        workspace.write_file(self.pro["id"], "dukaan/private.txt",
                             "PRIVATE-MARKER")

    def test_share_folder_preview_bundled(self):
        r = sharing.create_share(self.pro, "dukaan", "Dukaan Website")
        code, headers, page = call(r["url"], raw=True)
        page = page.decode()
        self.assertEqual(code, 200)
        self.assertIn("3 alag files", page)  # private.txt share se bahar
        self.assertNotIn("PRIVATE-MARKER", page)
        self.assertIn("style.css", page); self.assertIn("script.js", page)
        self.assertIn('sandbox="allow-scripts"', page)
        self.assertNotIn("allow-same-origin", page)
        code, headers, body = call(r["url"] + "/preview", raw=True)
        body = body.decode()
        self.assertEqual(code, 200)
        self.assertIn(".hero-title{color:#ff6600", body)   # CSS laga
        self.assertIn("CSS-JS-MARKER", body)               # JS laga
        csp = headers.get("Content-Security-Policy", "")
        self.assertIn("sandbox allow-scripts", csp)
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("allow-same-origin", csp)
        self.assertEqual(headers.get("X-Robots-Tag"), "noindex, nofollow")

    def test_zip_and_pdf_include_trio(self):
        data, _ = sharing.make_zip(self.pro, "dukaan")
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        # private.txt zip mein bhi nahi jati (secret file suraksha)
        self.assertEqual(sorted(names),
                         ["dukaan/index.html",
                          "dukaan/script.js", "dukaan/style.css"])
        pdf, _ = sharing.make_report(self.pro, "dukaan", title="Dukaan")
        self.assertTrue(pdf.startswith(b"%PDF"))
        import zlib
        text = b"".join(zlib.decompress(s.rstrip(b"\n")) for s in
                        re.findall(rb"stream\n(.*?)endstream", pdf, re.S)
                        ).decode("cp1252")
        for marker in ("dukaan/index.html", "dukaan/style.css",
                       "dukaan/script.js", ".hero-title", "CSS-JS-MARKER"):
            self.assertIn(marker, text, marker)

class LiveLink(unittest.TestCase):
    def setUp(self):
        self.u = make_user("free")
        write_trio(self.u["id"])
        workspace.write_file(self.u["id"], "private-notes.txt",
                             "PRIVATE-MARKER-diary")
        workspace.write_file(self.u["id"], "secret.py", "KEY='PRIVATE-MARKER'")

    def test_one_click_live_whole_website_no_login(self):
        code, _, d = call("/api/live", "POST", {"path": "index.html"},
                          token=self.u["token"])
        self.assertEqual(code, 200)
        self.assertTrue(d["live_url"].endswith("/preview/"))
        self.assertEqual(d["files"],
                         ["index.html", "script.js", "style.css"])
        self.assertIn("live preview link", d["note"])      # saaf bataya
        self.assertIn("band kar sakte ho", d["note"])
        # bina login live link = poori website (CSS+JS lage hue)
        code, headers, body = call(d["live_url"], raw=True)
        body = body.decode()
        self.assertEqual(code, 200)
        self.assertIn("Meri Dukaan", body)
        self.assertIn(".hero-title{color:#ff6600", body)
        self.assertIn("CSS-JS-MARKER", body)
        self.assertNotIn("PRIVATE-MARKER", body)
        # code wala page bhi, private file wahan bhi nahi
        code, _, page = call(d["url"], raw=True)
        self.assertNotIn("PRIVATE-MARKER", page.decode())
        self.assertNotIn("private-notes", page.decode())

    def test_live_revoke_kills_both_links(self):
        _, _, d = call("/api/live", "POST", {"path": "style.css"},
                       token=self.u["token"])
        self.assertEqual(call(d["live_url"], raw=True)[0], 200)
        code, _, _ = call(f"/api/share/{d['id']}", "DELETE",
                          token=self.u["token"])
        self.assertEqual(code, 200)
        self.assertEqual(call(d["live_url"], raw=True)[0], 404)
        self.assertEqual(call(d["url"], raw=True)[0], 404)

    def test_live_requires_login_and_website(self):
        self.assertEqual(call("/api/live", "POST", {"path": "index.html"})[0],
                         401)
        u2 = make_user("free")     # sirf main.py hai, website nahi
        code, _, d = call("/api/live", "POST", {"path": "main.py"},
                          token=u2["token"])
        self.assertEqual(code, 400)
        self.assertIn("website", d["error"].lower())

    def test_live_second_page_and_traversal(self):
        workspace.write_file(self.u["id"], "about.html",
                             "<!doctype html><html><head>"
                             "<link rel=\"stylesheet\" href=\"style.css\"></head>"
                             "<body><h1>About</h1><a href=\"index.html\">Home</a>"
                             "</body></html>")
        workspace.write_file(self.u["id"], "index.html",
                             TRIO["index.html"].replace(
                                 "</body>", "<a href=\"about.html\">About</a></body>"))
        _, _, d = call("/api/live", "POST", {"path": "index.html"},
                       token=self.u["token"])
        code, _, body = call(d["live_url"], raw=True)
        self.assertIn(d["url"] + "/preview/about.html", body.decode())
        code, _, body = call(d["live_url"] + "about.html", raw=True)
        self.assertEqual(code, 200)
        self.assertIn(".hero-title", body.decode())
        # share se bahar ki file preview se nahi milegi
        self.assertEqual(call(d["live_url"] + "private-notes.txt",
                              raw=True)[0], 404)
        self.assertEqual(call(d["live_url"] + "../private-notes.txt",
                              raw=True)[0], 404)

    def test_preview_api_auth_and_own_files_only(self):
        self.assertEqual(call("/api/preview?path=index.html")[0], 401)
        code, _, d = call("/api/preview?path=script.js", token=self.u["token"])
        self.assertEqual(code, 200)
        self.assertEqual(d["path"], "index.html")
        self.assertIn("CSS-JS-MARKER", d["html"])
        other = make_user("free")
        code, _, d2 = call("/api/preview?path=index.html",
                           token=other["token"])
        self.assertEqual(code, 400)     # dusre ki website nahi mili
        code, _, _ = call("/api/preview?path=../secret", token=self.u["token"])
        self.assertIn(code, (400, 404))

class UiAndRegression(unittest.TestCase):
    def test_ui_wiring(self):
        for marker in ('id="livebtn"', 'id="livebox"', 'id="liveresult"',
                       "🌐 Live karo"):
            self.assertIn(marker, HTML)
        self.assertIn("function createLive", JS)
        stage4 = JS.split("Stage 4: ek-click Live link", 1)[1]
        self.assertIn("wa.me/?text=", stage4)              # WhatsApp bhejna
        self.assertIn("encodeURIComponent(waText)", stage4)
        self.assertIn("esc(d.title)", stage4)
        self.assertIn("esc(d.note)", stage4)
        self.assertIn("inp.value=live", stage4)
        self.assertIsNone(re.search(r"(?<![\w.])(alert|prompt|confirm)\s*\(",
                                    stage4))
        self.assertIn("/api/preview?path=", JS)            # jod kar preview
        self.assertIn(".livebtn", CSS); self.assertIn(".wabtn", CSS)
        self.assertIn('sandbox="allow-scripts"', HTML)
        self.assertNotIn("allow-same-origin", HTML)
        self.assertNotIn("allow-same-origin", JS)

    def test_hosted_terminal_still_blocked(self):
        with mock.patch.dict(os.environ, {"VERCEL": "1"}):
            os.environ.pop("DHRUVCODER_ALLOW_EXEC", None)
            self.assertEqual(terminal.run(1, "ls")["status"], "blocked")
            self.assertEqual(terminal.run_file(1, "main.py")["status"],
                             "blocked")

    def test_full_flow_pro_website_to_live(self):
        u = make_user("pro")
        code, _, d = call("/api/agent/run", "POST",
                          {"prompt": "meri bakery ki website banao",
                           "path": "main.py"}, token=u["token"])
        self.assertEqual(code, 200)
        self.assertEqual(d["patch"]["files"],
                         ["index.html", "script.js", "style.css"])
        code, _, a = call(f"/api/patches/{d['patch']['id']}/approve", "POST",
                          {}, token=u["token"])
        self.assertEqual(code, 200)
        self.assertEqual(a["files"], ["index.html", "script.js", "style.css"])
        code, _, pv = call("/api/preview?path=index.html", token=u["token"])
        self.assertIn("linear-gradient", pv["html"])
        code, _, live = call("/api/live", "POST", {"path": "index.html"},
                             token=u["token"])
        self.assertEqual(code, 200)
        code, _, body = call(live["live_url"], raw=True)   # bina login
        self.assertEqual(code, 200)
        self.assertIn("bakery", body.decode().lower())
        self.assertIn("Website live hai", body.decode())

if __name__ == "__main__":
    unittest.main()
