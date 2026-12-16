import json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import db, providers, models
db.init_db()

class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, obj):
        data = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path == "/api/tags":
            self._json({"models": [
                {"name": "llama3.1:8b", "size": 4700000000,
                 "details": {"family": "llama", "parameter_size": "8B"}},
                {"name": "qwen2.5-coder:7b", "size": 4400000000,
                 "details": {"family": "qwen2", "parameter_size": "7B"}},
                {"name": "my-custom-model:latest", "size": 1000000000, "details": {}}]})
        elif self.path == "/v1/models":
            self._json({"data": [{"id": "local-model-a"}, {"id": "local-model-b"}]})
        else:
            self.send_response(404); self.end_headers()
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path == "/api/chat":
            self._json({"message": {"content": "OK from " + body.get("model", "?")}})
        elif self.path == "/v1/chat/completions":
            self._json({"choices": [{"message": {"content": "OK openai-compat"}}]})
        else:
            self.send_response(404); self.end_headers()

class TestProviders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeOllama)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.port}"
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()

    def test_provider_counts(self):
        self.assertGreaterEqual(len(providers.LOCAL_PROVIDERS), 5)
        self.assertGreaterEqual(len(providers.CLOUD_PROVIDERS), 10)
        for pid in ["ollama","lmstudio","llamacpp","jan","gpt4all","openai","anthropic",
                    "gemini","groq","openrouter","together","mistral","deepseek","xai",
                    "azure","custom"]:
            self.assertIn(pid, providers.ALL)

    def test_detect_ollama_all_models(self):
        orig = providers.LOCAL_PROVIDERS[0]["base_url"]
        providers.LOCAL_PROVIDERS[0]["base_url"] = self.base
        try:
            d = providers.detect_local()
            ollama = [r for r in d["local"] if r["provider"] == "ollama"][0]
            self.assertTrue(ollama["found"])
            names = [m["name"] for m in ollama["models"]]
            self.assertEqual(names, ["llama3.1:8b", "qwen2.5-coder:7b", "my-custom-model:latest"])
            self.assertEqual(ollama["models"][0]["size_gb"], 4.7)
        finally:
            providers.LOCAL_PROVIDERS[0]["base_url"] = orig

    def test_fetch_models_openai_compat(self):
        # custom provider pointing at fake local server via monkeypatched validate
        orig = providers.validate_base_url
        providers.validate_base_url = lambda url, allow_local=False: url.rstrip("/")
        try:
            got = providers.fetch_models("custom", "sk-test", self.base + "/v1")
            self.assertEqual(got, ["local-model-a", "local-model-b"])
        finally:
            providers.validate_base_url = orig

    def test_adapter_shapes(self):
        url, payload, headers = providers.build_request(
            {"provider":"openai","model":"gpt-4o","base_url":"https://api.openai.com/v1","api_key":"sk-x"}, "hi")
        self.assertTrue(url.endswith("/chat/completions"))
        self.assertEqual(headers["Authorization"], "Bearer sk-x")
        url, payload, headers = providers.build_request(
            {"provider":"anthropic","model":"claude-x","base_url":"https://api.anthropic.com","api_key":"sk-a"}, "hi")
        self.assertTrue(url.endswith("/v1/messages")); self.assertEqual(headers["x-api-key"], "sk-a")
        url, payload, headers = providers.build_request(
            {"provider":"gemini","model":"gemini-2.5-flash","base_url":"https://generativelanguage.googleapis.com","api_key":"k"}, "hi")
        self.assertIn(":generateContent", url)
        url, payload, headers = providers.build_request(
            {"provider":"ollama","model":"llama3.1","base_url":"http://127.0.0.1:11434","api_key":""}, "hi")
        self.assertTrue(url.endswith("/api/chat"))
        # any custom model name allowed
        url, payload, _ = providers.build_request(
            {"provider":"custom","model":"koi-bhi-model-xyz","base_url":"https://x.example/v1","api_key":"k"}, "hi")
        self.assertEqual(payload["model"], "koi-bhi-model-xyz")

    def test_parse_responses(self):
        self.assertEqual(providers.parse_response("openai",
            {"choices":[{"message":{"content":"a"}}]}), "a")
        self.assertEqual(providers.parse_response("anthropic",
            {"content":[{"text":"b"}]}), "b")
        self.assertEqual(providers.parse_response("gemini",
            {"candidates":[{"content":{"parts":[{"text":"c"}]}}]}), "c")
        self.assertEqual(providers.parse_response("ollama",
            {"message":{"content":"d"}}), "d")

    def test_key_encryption_roundtrip_and_mask(self):
        enc = providers.encrypt_secret("sk-secret-123456")
        self.assertNotIn("sk-secret", enc)
        self.assertEqual(providers.decrypt_secret(enc), "sk-secret-123456")
        self.assertEqual(providers.mask_key("sk-secret-123456"), "sk-…56")
        self.assertNotIn("secret", providers.mask_key("sk-secret-123456"))

    def test_save_current_never_returns_key(self):
        uid = db.execute("INSERT INTO users(email,password_hash) VALUES('p@p.c','x')")
        cur = providers.save_settings(uid, "groq", "llama-3.3-70b-versatile",
                                      "", "gsk_topsecretkey123")
        self.assertTrue(cur["has_key"])
        self.assertNotIn("topsecret", json.dumps(cur))
        row = db.one("SELECT api_key_enc FROM model_settings WHERE user_id=?", (uid,))
        self.assertNotIn("topsecret", row["api_key_enc"])
        audit = db.query("SELECT detail FROM audit_log WHERE user_id=?", (uid,))
        self.assertNotIn("topsecret", json.dumps(audit))

    def test_save_local_no_key_needed(self):
        uid = db.execute("INSERT INTO users(email,password_hash) VALUES('l@l.c','x')")
        cur = providers.save_settings(uid, "ollama", "qwen2.5-coder:7b", "", "")
        self.assertTrue(cur["is_local"]); self.assertEqual(cur["model"], "qwen2.5-coder:7b")

    def test_cloud_without_key_rejected(self):
        uid = db.execute("INSERT INTO users(email,password_hash) VALUES('n@n.c','x')")
        with self.assertRaises(ValueError):
            providers.save_settings(uid, "openai", "gpt-4o", "", "")

    def test_ssrf_blocks(self):
        for bad in ["http://169.254.169.254/latest/meta-data",
                    "https://169.254.169.254/v1",
                    "https://metadata.google.internal/v1",
                    "https://10.0.0.5/v1", "https://192.168.1.1/v1",
                    "http://api.example.com/v1", "ftp://x.example",
                    "https://127.0.0.1:11434"]:
            with self.assertRaises(ValueError, msg=bad):
                providers.validate_base_url(bad)
        self.assertEqual(providers.validate_base_url("http://127.0.0.1:11434", allow_local=True),
                         "http://127.0.0.1:11434")
        self.assertEqual(providers.validate_base_url("https://api.groq.com/openai/v1"),
                         "https://api.groq.com/openai/v1")

    def test_test_connection_local(self):
        r = providers.test_connection("ollama", "llama3.1:8b", self.base, "")
        self.assertTrue(r["ok"], r)
        self.assertIn("chal raha hai", r["message"])

    def test_agent_uses_selected_model(self):
        uid = db.execute("INSERT INTO users(email,password_hash) VALUES('m@m.c','x')")
        providers.save_settings(uid, "ollama", "my-custom-model:latest", self.base, "")
        text, provider = models.complete("hello", "code", uid)
        self.assertEqual(provider, "ollama:my-custom-model:latest")
        self.assertIn("OK from my-custom-model", text)

    def test_demo_when_nothing_configured(self):
        uid = db.execute("INSERT INTO users(email,password_hash) VALUES('d@d.c','x')")
        text, provider = models.complete("hello", "code", uid)
        self.assertEqual(provider, "demo")

if __name__ == "__main__":
    unittest.main()
