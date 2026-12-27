import os, sys, tempfile, unittest, json, threading, urllib.request, urllib.error
os.environ["DHRUVCODER_DB"]=os.path.join(tempfile.mkdtemp(),"test.db")
os.environ["DHRUVCODER_WORKSPACES"]=tempfile.mkdtemp()
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from dhruvcoder import db, server
from http.server import ThreadingHTTPServer
db.init_db()
srv=ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
threading.Thread(target=srv.serve_forever,daemon=True).start()
BASE=f"http://127.0.0.1:{srv.server_address[1]}"
def call(path,method="GET",body=None,headers=None):
    req=urllib.request.Request(BASE+path,method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type":"application/json",**(headers or {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status,dict(r.headers),r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code,dict(e.headers),e.read().decode()
class Hardening(unittest.TestCase):
    def test_cookie_session_and_csrf(self):
        code,h,body=call("/api/auth/register","POST",
            {"email":"hard@test.in","password":"MajbootPass123"})
        self.assertEqual(code,200,body)
        # Set-Cookie ek se zyada hai; urllib headers dict aakhri rakhta hai,
        # isliye raw check ke liye dobara login karke headers dekho
        code,h,body=call("/api/auth/login","POST",
            {"email":"hard@test.in","password":"MajbootPass123"})
        self.assertEqual(code,200,body)
        token=json.loads(body)["token"]
        # Cookie se /api/me chale
        code,_,body=call("/api/me",headers={"Cookie":f"dc_session={token}; dc_csrf=abc123"})
        self.assertEqual(code,200,body)
        # Cookie auth + POST bina CSRF header = 403
        code,_,_=call("/api/prefs","POST",{"theme":"focus"},
                      {"Cookie":f"dc_session={token}; dc_csrf=abc123"})
        self.assertEqual(code,403)
        # Sahi CSRF header = 200
        code,_,body=call("/api/prefs","POST",{"theme":"focus"},
            {"Cookie":f"dc_session={token}; dc_csrf=abc123",
             "X-Druscodar-CSRF":"abc123"})
        self.assertEqual(code,200,body)
        # Bearer (desktop/API) CSRF ke bina chale
        code,_,body=call("/api/prefs","POST",{"theme":"focus"},
            {"Authorization":"Bearer "+token})
        self.assertEqual(code,200,body)
    def test_headers_and_csp(self):
        code,h,body=call("/")
        self.assertEqual(code,200)
        csp=h.get("Content-Security-Policy","")
        self.assertIn("script-src-attr 'none'",csp)
        self.assertNotIn("'unsafe-inline';",csp.split("style-src")[0])
        self.assertIn("nonce-",csp)
        self.assertIn('nonce="',body)  # inline script par nonce laga
        self.assertEqual(h.get("Cross-Origin-Resource-Policy"),"same-origin")
        self.assertEqual(h.get("X-Frame-Options"),"DENY")
        self.assertNotIn("onclick=",body)
    def test_api_no_store_and_bad_json(self):
        code,h,_=call("/api/plans")
        self.assertEqual(h.get("Cache-Control"),"no-store")
        req=urllib.request.Request(BASE+"/api/auth/login",method="POST",
            data=b"{galat",headers={"Content-Type":"application/json"})
        try:
            urllib.request.urlopen(req); self.fail("400 aana chahiye tha")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code,400)
    def test_no_token_in_frontend(self):
        for name in ("index.html","app.js","support.html"):
            text=open(os.path.join(os.path.dirname(__file__),"..","static",name)).read()
            self.assertNotIn("dc_token",text,name)
            self.assertNotIn('onclick="',text,name)
class RefundReplay(unittest.TestCase):
    def test_refunded_payment_replay_blocked(self):
        from dhruvcoder import billing
        uid=db.execute("INSERT INTO users(email,password_hash,plan) VALUES(?,?,?)",
                       ("replay@test.in","x","free"))
        db.execute("INSERT INTO payments(user_id,plan,amount_inr,status,razorpay_order_id)"
                   " VALUES(?,?,149,'refunded','order_replay1')",(uid,"standard"))
        out=billing._mark_paid_and_activate("order_replay1","pay_x","test")
        self.assertIsNone(out)
        row=db.one("SELECT plan FROM users WHERE id=?",(uid,))
        self.assertEqual(row["plan"],"free")
if __name__=="__main__": unittest.main()
