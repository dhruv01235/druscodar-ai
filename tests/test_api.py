import os, sys, tempfile, threading, unittest, json, urllib.request
os.environ.setdefault("DHRUVCODER_DB",os.path.join(tempfile.mkdtemp(),"api.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES",tempfile.mkdtemp())
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from http.server import ThreadingHTTPServer
from dhruvcoder import db
from dhruvcoder.server import Handler, ROUTES
db.init_db()
srv=ThreadingHTTPServer(("127.0.0.1",0),Handler); port=srv.server_address[1]
threading.Thread(target=srv.serve_forever,daemon=True).start()
def call(path,method="GET",body=None,token=None):
    req=urllib.request.Request(f"http://127.0.0.1:{port}{path}",method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type":"application/json",**( {"Authorization":"Bearer "+token} if token else {})})
    try:
        with urllib.request.urlopen(req,timeout=10) as r: return r.status,json.load(r)
    except urllib.error.HTTPError as e: return e.code,json.load(e)
class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code,cls.reg=call("/api/auth/register","POST",{"email":"api@test.in","password":"MajbootPass123"})
        cls.token=cls.reg.get("token")
    def test_health(self):
        code,d=call("/api/health"); self.assertEqual(code,200); self.assertTrue(d["ok"])
    def test_plans(self):
        code,d=call("/api/plans"); self.assertEqual(len(d["plans"]),6)
    def test_register(self): self.assertIn(self.code,(200,409))
    def test_me(self):
        code,d=call("/api/me",token=self.token); self.assertEqual(d["email"],"api@test.in")
    def test_me_unauth(self):
        code,_=call("/api/me"); self.assertEqual(code,401)
    def test_files(self):
        code,d=call("/api/files",token=self.token); self.assertTrue(any(f["name"]=="main.py" for f in d["files"]))
    def test_agent_run(self):
        code,d=call("/api/agent/run","POST",{"prompt":"test task"},self.token)
        self.assertEqual(len(d["steps"]),7)
    def test_terminal_blocked(self):
        code,d=call("/api/terminal","POST",{"command":"rm -rf /"},self.token)
        self.assertEqual(d["status"],"blocked")
    def test_admin_metrics(self):
        code,d=call("/api/admin/metrics",token=self.token); self.assertIn(code,(200,403))
    def test_route_count(self): self.assertGreaterEqual(len(ROUTES),18)
    def test_landing(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/",timeout=10) as r:
            self.assertIn(b"Druscodar AI",r.read())
if __name__=="__main__": unittest.main()
