"""Regression: "model fetch hogaya per select nhi ho raha" (2026-12-17).
Root cause: pickLocal pehle test karta tha, test ok ho tabhi save — Ollama
first-load slow/fail par save kabhi hota hi nahi tha, feedback Step-2 card ke
neeche chhupa tha, selected highlight nahi tha. Cloud dropdown sirf
mousedown par tha, select confirmation nahi tha."""
import json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import db, providers
db.init_db()
ROOT = os.path.join(os.path.dirname(__file__), "..")
JS = open(os.path.join(ROOT, "static", "app.js")).read()
HTML = open(os.path.join(ROOT, "static", "index.html")).read()
CSS = open(os.path.join(ROOT, "static", "style.css")).read()

class FailingChatOllama(BaseHTTPRequestHandler):
    """Tags OK (fetch hota hai), chat 500 (model load fail/slow jaisa)."""
    def log_message(self, *a): pass
    def do_GET(self):
        data = json.dumps({"models": [{"name": "llama3.1:8b", "size": 4700000000,
                                        "details": {"family": "llama"}}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.end_headers(); self.wfile.write(data)
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(500); self.end_headers(); self.wfile.write(b'{"error":"loading"}')

class TestModelSelect(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FailingChatOllama)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def _uid(self, email):
        return db.execute("INSERT INTO users(email,password_hash) VALUES(?,'x')", (email,))

    def test_save_not_gated_on_test(self):
        # Test fail ho tab bhi select/save hona chahiye — yahi asal bug tha
        r = providers.test_connection("ollama", "llama3.1:8b", self.base, "")
        self.assertFalse(r["ok"])
        uid = self._uid("sel1@s.c")
        cur = providers.save_settings(uid, "ollama", "llama3.1:8b", self.base, "")
        self.assertEqual(cur["model"], "llama3.1:8b")
        self.assertTrue(cur["is_local"])

    def test_colon_and_slash_model_names_save(self):
        uid = self._uid("sel2@s.c")
        cur = providers.save_settings(uid, "ollama", "qwen2.5-coder:7b-instruct-q4_K_M", "", "")
        self.assertEqual(cur["model"], "qwen2.5-coder:7b-instruct-q4_K_M")
        uid2 = self._uid("sel3@s.c")
        cur2 = providers.save_settings(uid2, "openrouter",
                                       "meta-llama/llama-3.3-70b-instruct",
                                       "https://openrouter.ai/api/v1", "sk-test123456")
        self.assertEqual(cur2["model"], "meta-llama/llama-3.3-70b-instruct")

    def test_picklocal_saves_before_test(self):
        body = JS.split("async function pickLocal")[1].split("function provMatches")[0]
        self.assertLess(body.index("/api/setup/save"), body.index("testLocalClient("),
                        "pickLocal mein save test se pehle hona chahiye")

    def test_local_card_click_binding_no_inline_onclick(self):
        self.assertNotIn('onclick="pickLocal', JS)
        self.assertIn("localcard", JS)
        self.assertIn("addEventListener('click'",
                      JS.split("async function detectLocal")[1].split("async function pickLocal")[0])
        self.assertIn("data-model=", JS)

    def test_local_feedback_and_highlight(self):
        self.assertIn('id="localmsg"', HTML)
        self.assertLess(HTML.index('id="localmsg"'), HTML.index("Raasta 3"),
                        "local feedback Step-1 card mein hi dikhna chahiye")
        self.assertIn("markSelectedLocal", JS)
        self.assertIn("✅ Selected", JS)
        self.assertIn(".localcard.sel", CSS)

    def test_cloud_dropdown_click_and_confirmation(self):
        drop = JS.split("function renderModelDrop")[1].split("function filterModels")[0]
        self.assertIn("onmousedown", drop)
        self.assertIn("onclick", drop, "touch/click par bhi select hona chahiye")
        self.assertIn("function selectModel", JS)
        self.assertIn('id="modelsel"', HTML)
        self.assertIn("Model select ho gaya", JS)

    def test_save_validates_model_selected(self):
        self.assertIn("function setupReady", JS)
        self.assertIn("if(!setupReady())return", JS.split("async function saveSetup")[1][:120])

if __name__ == "__main__":
    unittest.main()
