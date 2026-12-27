"""Stage 2 (26 Dec): templates gallery, viva quiz, error-fix.
Seema server par hai — Free user Pro template/zyada sawal/zyada
error-fix maange to server mana kare. Demo mode mein sab asal chale.
Security regression: gallery mein code leak nahi, quiz jawab leak
nahi, hosted terminal blocked, XSS escape UI mein."""
import json, os, pathlib, re, sys, tempfile, threading, unittest
import urllib.request, uuid
from unittest import mock
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "s2.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "static/index.html").read_text()
JS = (ROOT / "static/app.js").read_text()
CSS = (ROOT / "static/style.css").read_text()
from dhruvcoder import agents, db, features, terminal, workspace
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

def make_user(plan="free"):
    email = f"s2-{uuid.uuid4().hex[:10]}@test.in"
    uid = db.execute("INSERT INTO users(email,password_hash,plan) VALUES(?,?,?)",
                     (email, "x", plan))
    return {"id": uid, "email": email, "plan": plan, "is_admin": 0}

class Templates(unittest.TestCase):
    def test_gallery_counts_and_locks(self):
        g = features.template_gallery(make_user("free"))
        self.assertEqual((g["free_count"], g["pro_count"]), (4, 7))
        self.assertEqual(len(g["templates"]), 11)
        for t in g["templates"]:
            self.assertEqual(t["locked"], t["plan"] == "pro")
            self.assertTrue(t["learn"] and t["desc"] and t["name"])
        g2 = features.template_gallery(make_user("pro"))
        self.assertFalse(any(t["locked"] for t in g2["templates"]))

    def test_gallery_never_leaks_code(self):
        blob = json.dumps(features.template_gallery(make_user("free")))
        for marker in ("placeFood", "druscodar-todo", "<script", "def play"):
            self.assertNotIn(marker, blob)

    def test_required_templates_present(self):
        ids = {t["id"] for t in features.TEMPLATES}
        for need in ("browser-game", "calculator", "portfolio", "todo-app",
                     "quiz-app", "marks-grade", "weather-ui", "expense-tracker"):
            self.assertIn(need, ids)

    def test_every_template_code_actually_valid(self):
        for t in features.TEMPLATES:
            for name, code in t["files"].items():
                lang = ("html" if name.endswith(".html") else
                        "javascript" if name.endswith(".js") else
                        "css" if name.endswith(".css") else "python")
                self.assertIsNone(agents.sanity_check(code, lang), t["id"])
                self.assertNotIn("http://", code, t["id"])   # bahari resource nahi
                self.assertNotIn("https://", code, t["id"])
                self.assertNotIn("innerHTML", code, t["id"])  # user text = textContent

    def test_apply_free_creates_project_lesson_preview(self):
        u = make_user()
        r = features.apply_template(u, "calculator")
        self.assertEqual(r["main_path"], "projects/calculator/index.html")
        self.assertEqual(r["preview"]["kind"], "html")
        self.assertIn("Lesson 1", r["explanation"])
        self.assertIn("Lesson 2", r["explanation"])
        code = workspace.read_file(u["id"], r["main_path"])
        self.assertIn("Calculator", code)

    def test_free_user_pro_template_refused_by_server(self):
        u = make_user("free")
        with self.assertRaises(features.FeatureError) as ctx:
            features.apply_template(u, "portfolio")
        self.assertEqual(ctx.exception.code, 403)
        self.assertTrue(ctx.exception.extra["upgrade"])
        self.assertIn("Standard", ctx.exception.msg)
        # file bani hi nahi
        with self.assertRaises(Exception):
            workspace.read_file(u["id"], "projects/portfolio/index.html")

    def test_pro_user_gets_pro_template(self):
        r = features.apply_template(make_user("pro"), "expense-tracker")
        self.assertTrue(r["main_path"].endswith("index.html"))

    def test_reapply_never_overwrites_user_edits(self):
        u = make_user()
        r1 = features.apply_template(u, "todo-app")
        workspace.write_file(u["id"], r1["main_path"], "mera apna code")
        r2 = features.apply_template(u, "todo-app")
        self.assertNotEqual(r1["main_path"], r2["main_path"])
        self.assertEqual(workspace.read_file(u["id"], r1["main_path"]),
                         "mera apna code")

    def test_unknown_template_404(self):
        with self.assertRaises(features.FeatureError) as ctx:
            features.apply_template(make_user(), "../secret")
        self.assertEqual(ctx.exception.code, 404)

class Quiz(unittest.TestCase):
    def setUp(self):
        self.u = make_user()
        self.r = features.apply_template(self.u, "browser-game")

    def test_free_cap_is_server_side(self):
        q = features.start_quiz(self.u, path=self.r["main_path"], want=50)
        self.assertEqual(q["total"], 5)
        self.assertEqual(q["limit"], 5)
        self.assertIn("Standard", q["upgrade_note"])

    def test_pro_gets_full_quiz(self):
        pro = make_user("pro")
        r = features.apply_template(pro, "browser-game")
        q = features.start_quiz(pro, path=r["main_path"], want=50)
        self.assertEqual(q["total"], 12)

    def test_answers_not_leaked_to_client(self):
        q = features.start_quiz(self.u, path=self.r["main_path"])
        blob = json.dumps(q["questions"])
        self.assertNotIn('"answer"', blob)
        self.assertNotIn("explanation", blob)
        for qq in q["questions"]:
            if qq["type"] == "mcq":
                self.assertEqual(len(qq["options"]), 4)
                self.assertEqual(len(set(qq["options"])), 4)

    def test_demo_questions_bound_to_code(self):
        qs = features.scan_quiz_questions(
            features.TEMPLATES[0]["files"]["index.html"], "html")
        self.assertGreaterEqual(len(qs), 12)
        text = " ".join(q["question"] + " " + " ".join(q.get("options") or []) for q in qs)
        self.assertIn("placeFood", text)       # asal function
        self.assertIn("keydown", text)         # asal event
        types = {q["type"] for q in qs}
        self.assertEqual(types, {"mcq", "short"})

    def test_answer_check_score_and_no_reanswer(self):
        q = features.start_quiz(self.u, path=self.r["main_path"])
        row = db.one("SELECT questions FROM quiz_sessions WHERE id=?",
                     (q["quiz_id"],))
        stored = json.loads(row["questions"])
        idx = next(i for i, x in enumerate(stored) if x.get("type") == "mcq")
        first = stored[idx]
        a = features.answer_quiz(self.u, q["quiz_id"], idx, choice=first["answer"])
        self.assertTrue(a["correct"]); self.assertEqual(a["score"], 1)
        self.assertIn("✅", a["explanation"])
        again = features.answer_quiz(self.u, q["quiz_id"], idx,
                                     choice=(first["answer"] + 1) % 4)
        self.assertTrue(again["already_answered"])
        self.assertEqual(again["score"], 1)    # score badla nahi

    def test_short_answer_checked(self):
        pro = make_user("pro")
        r = features.apply_template(pro, "browser-game")
        q = features.start_quiz(pro, path=r["main_path"])
        row = db.one("SELECT questions FROM quiz_sessions WHERE id=?",
                     (q["quiz_id"],))
        stored = json.loads(row["questions"])
        idx = next(i for i, x in enumerate(stored) if x["type"] == "short")
        a = features.answer_quiz(pro, q["quiz_id"], idx,
                                 answer_text="  " + stored[idx]["answer_text"] + " ")
        self.assertTrue(a["correct"])

    def test_other_users_quiz_is_404(self):
        q = features.start_quiz(self.u, path=self.r["main_path"])
        with self.assertRaises(features.FeatureError) as ctx:
            features.answer_quiz(make_user(), q["quiz_id"], 0, choice=0)
        self.assertEqual(ctx.exception.code, 404)

    def test_tiny_code_refused(self):
        with self.assertRaises(features.FeatureError):
            features.start_quiz(self.u, code="x=1")

    def test_model_questions_validated(self):
        code = features.TEMPLATES[0]["files"]["index.html"]
        good = json.dumps([{"question": "placeFood() function kya karta hai?",
            "options": ["Khana nayi jagah rakhta hai", "Score zero karta hai",
                        "Page band karta hai", "Rang badalta hai"],
            "answer": 0, "explanation": "placeFood khane ki nayi jagah tay karta hai."}])
        self.assertEqual(len(features.validate_model_questions(good, code, "html")), 1)
        kahani = json.dumps([{"question": "Chand par pehla kadam kisne rakha tha?",
            "options": ["Armstrong", "Gagarin", "Kalpana", "Rakesh"],
            "answer": 0, "explanation": "Ye aam gyaan ka sawal hai, code se alag."}])
        self.assertEqual(features.validate_model_questions(kahani, code, "html"), [])
        bad = json.dumps([{"question": "placeFood() kya karta hai?",
            "options": ["a", "a", "b", "c"], "answer": 9,
            "explanation": "galat options aur jawab"}])
        self.assertEqual(features.validate_model_questions(bad, code, "html"), [])
        xss = json.dumps([{"question": "placeFood <script>alert(1)</script> kya hai?",
            "options": ["a", "b", "c", "d"], "answer": 0,
            "explanation": "script wala sawal reject hona chahiye."}])
        self.assertEqual(features.validate_model_questions(xss, code, "html"), [])
        self.assertEqual(features.validate_model_questions("kahani text", code, "html"), [])

    def test_model_garbage_falls_back_to_scan(self):
        with mock.patch.object(features.models, "route", return_value="openai"), \
             mock.patch.object(features.models, "complete",
                               return_value=("bilkul kahani, koi sawal nahi", "openai")):
            q = features.start_quiz(self.u, path=self.r["main_path"])
        self.assertEqual(q["total"], 5)        # scan fallback se bane
        self.assertEqual(q["provider"], "demo-fallback")

class ErrorFix(unittest.TestCase):
    def fix(self, err, code="", path="", user=None):
        return features.fix_error(user or make_user(), err, code, path)

    def test_syntax_missing_colon_patch_and_approve(self):
        u = make_user()
        code = "score = 0\nif score > 5\n    print(score)\n"
        workspace.write_file(u["id"], "bad.py", code)
        r = self.fix("SyntaxError: expected ':'", code, "bad.py", u)
        self.assertEqual(r["error_type"], "SyntaxError")
        self.assertEqual(r["suggested_line"], "if score > 5:")
        self.assertIsNotNone(r["patch"])
        self.assertIn("colon", r["cause"])
        self.assertTrue(r["teacher"])
        agents.apply_patch(u["id"], r["patch"]["id"])
        self.assertIn("if score > 5:", workspace.read_file(u["id"], "bad.py"))

    def test_nameerror_spelling_suggestion(self):
        r = self.fix("NameError: name 'scroe' is not defined",
                     "score = 0\nprint(scroe)\n")
        self.assertEqual(r["error_type"], "NameError")
        self.assertEqual(r["suggested_line"], "print(score)")

    def test_js_reference_error(self):
        r = self.fix("ReferenceError: scor is not defined",
                     "let score = 0;\nconsole.log(scor);")
        self.assertEqual(r["error_type"], "ReferenceError")
        self.assertIn("score", r["cause"])

    def test_common_python_errors_recognised(self):
        cases = [
            ("IndentationError: unexpected indent", "def f():\n\tprint(1)\n        print(2)\n"),
            ("TypeError: can only concatenate str (not \"int\") to str", "print('a'+1)"),
            ("ValueError: invalid literal for int() with base 10: 'abc'", "n=int('abc')"),
            ("ZeroDivisionError: division by zero", "print(10/0)"),
            ("IndexError: list index out of range", "a=[1]\nprint(a[5])"),
            ("KeyError: 'marks'", "s={}\nprint(s['marks'])"),
            ("AttributeError: 'int' object has no attribute 'append'", "n=5\nn.append(1)"),
            ("ModuleNotFoundError: No module named 'numpy2'", "import numpy2"),
        ]
        for err, code in cases:
            r = self.fix(err, code)
            self.assertNotEqual(r["error_type"], "Unknown", err)
            self.assertTrue(r["cause"] and r["fix_steps"] and r["teacher"], err)

    def test_unknown_error_gets_teacher_guidance(self):
        r = self.fix("Kuch ajeeb sa error xyz123", "print(1)")
        self.assertEqual(r["error_type"], "Unknown")
        self.assertIn("asal error message", r["cause"])
        self.assertIsNone(r["patch"])

    def test_patch_only_when_code_matches_file(self):
        u = make_user()
        workspace.write_file(u["id"], "bad.py", "print('asal file')\n")
        r = self.fix("SyntaxError: expected ':'",
                     "if True\n    print(1)\n", "bad.py", u)
        self.assertIsNone(r["patch"])          # chipkaya code file se alag
        self.assertEqual(r["suggested_line"], "if True:")

    def test_free_daily_limit_server_side(self):
        u = make_user("free")
        for _ in range(features.ERROR_FIX_LIMITS["free"]):
            db.audit(u["id"], "error_fix", "SyntaxError")
        with self.assertRaises(features.FeatureError) as ctx:
            self.fix("NameError: name 'x' is not defined", "print(x)", user=u)
        self.assertEqual(ctx.exception.code, 429)
        self.assertTrue(ctx.exception.extra["upgrade"])
        pro = make_user("pro")
        for _ in range(features.ERROR_FIX_LIMITS["free"]):
            db.audit(pro["id"], "error_fix", "SyntaxError")
        r = self.fix("NameError: name 'x' is not defined", "print(x)", user=pro)
        self.assertEqual(r["limit"], 160)

    def test_path_traversal_no_patch_no_crash(self):
        r = self.fix("SyntaxError: expected ':'",
                     "if True\n    print(1)\n", "../../etc/passwd")
        self.assertIsNone(r["patch"])

    def test_empty_error_refused(self):
        with self.assertRaises(features.FeatureError):
            self.fix("   ")

class ApiAndUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        email = f"s2api-{uuid.uuid4().hex[:8]}@test.in"
        code, reg = call("/api/auth/register", "POST",
                         {"email": email, "password": "MajbootPass123"})
        cls.token = reg["token"]; cls.email = email

    def test_gallery_requires_login(self):
        code, _ = call("/api/templates")
        self.assertEqual(code, 401)

    def test_full_flow_free_user(self):
        code, g = call("/api/templates", token=self.token)
        self.assertEqual(code, 200); self.assertEqual(len(g["templates"]), 11)
        code, r = call("/api/templates/browser-game/apply", "POST", {}, self.token)
        self.assertEqual(code, 200)
        self.assertIn("Lesson 1", r["explanation"])
        code, denied = call("/api/templates/portfolio/apply", "POST", {}, self.token)
        self.assertEqual(code, 403); self.assertTrue(denied["upgrade"])
        code, q = call("/api/quiz/start", "POST",
                       {"path": r["main_path"], "count": 99}, self.token)
        self.assertEqual(code, 200); self.assertEqual(q["total"], 5)
        code, a = call(f"/api/quiz/{q['quiz_id']}/answer", "POST",
                       {"index": 0, "choice": 0}, self.token)
        self.assertEqual(code, 200); self.assertIn("explanation", a)
        code, e = call("/api/error-fix", "POST",
                       {"error": "NameError: name 'scroe' is not defined",
                        "code": "score=0\nprint(scroe)"}, self.token)
        self.assertEqual(code, 200); self.assertEqual(e["error_type"], "NameError")

    def test_ui_wiring_and_xss_escape(self):
        for marker in ('id="templates"', 'id="templategallery"',
                       'id="quizbox"', 'id="errbox"', 'data-nav="templates"'):
            self.assertIn(marker, HTML)
        for fn in ("loadTemplates", "applyTemplate", "startQuiz",
                   "answerQuiz", "runErrorFix"):
            self.assertIn("function " + fn, JS)
        stage2 = JS.split("Stage 2: Templates gallery", 1)[1]
        # user/server text bina esc ke innerHTML mein nahi
        self.assertIn("esc(t.name)", stage2)
        self.assertIn("esc(d.cause)", stage2)
        self.assertIn("textContent=q.question", stage2)
        self.assertIsNone(re.search(r"(?<![\w.])(alert|prompt|confirm)\s*\(", stage2))
        self.assertIn(".tplgrid", CSS)
        # layout bandish: right panel 440px+ wali line ab bhi hai
        self.assertIn("minmax(440px", CSS)

    def test_hosted_terminal_still_blocked(self):
        with mock.patch.dict(os.environ, {"VERCEL": "1"}):
            os.environ.pop("DHRUVCODER_ALLOW_EXEC", None)
            r = terminal.run(1, "ls")
            self.assertEqual(r["status"], "blocked")
            r2 = terminal.run_file(1, "main.py")
            self.assertEqual(r2["status"], "blocked")

if __name__ == "__main__":
    unittest.main()
