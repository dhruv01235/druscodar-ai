import json, os, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from . import db, security, workspace, agents, terminal, billing, models, languages, providers, themes
STATIC=os.path.join(os.path.dirname(__file__),"..","static")
ROUTES=[]
def route(method,pattern):
    def deco(fn): ROUTES.append((method,re.compile("^"+pattern+"$"),fn)); return fn
    return deco
class Ctx:
    def __init__(self,h,body,query,params):
        self.h=h; self.body=body or {}; self.query=query; self.params=params
        auth=h.headers.get("Authorization","")
        self.user=security.user_for_token(auth[7:] if auth.startswith("Bearer ") else "")
    def require(self):
        if not self.user: raise ApiError(401,"login required")
        return self.user
class ApiError(Exception):
    def __init__(self,code,msg): self.code=code; self.msg=msg
@route("GET","/api/health")
def health(c): return {"ok":True,"service":"druscodar-ai","auth":"stateless-hmac","providers":models.available()}
@route("GET","/api/plans")
def plans(c): return {"plans":billing.PLANS}
@route("POST","/api/auth/register")
def register(c):
    email=c.body.get("email","").strip().lower(); pw=c.body.get("password","")
    if "@" not in email or len(pw)<8: raise ApiError(400,"email + 8+ char password chahiye")
    if not security.rate_limit("reg:"+email,5,3600): raise ApiError(429,"rate limited")
    if db.one("SELECT id FROM users WHERE email=?",(email,)): raise ApiError(409,"account already exists")
    admin=1 if db.one("SELECT COUNT(*) n FROM users")["n"]==0 else 0
    uid=db.execute("INSERT INTO users(email,password_hash,is_admin) VALUES(?,?,?)",(email,security.hash_password(pw),admin))
    db.audit(uid,"register",email)
    return {"token":security.new_session(uid,{"email":email,"plan":"free","is_admin":admin}),"user":{"id":uid,"email":email,"plan":"free","is_admin":admin}}
@route("POST","/api/auth/login")
def login(c):
    email=c.body.get("email","").strip().lower()
    if not security.rate_limit("login:"+email,10,300): raise ApiError(429,"too many attempts")
    u=db.one("SELECT * FROM users WHERE email=?",(email,))
    if u and str(u["password_hash"]).startswith("!stateless"):
        raise ApiError(401,"Is server par account data nahi hai (ephemeral deploy) — dobara register karo ya persistent DB wala deploy use karo")
    if not u or not security.verify_password(c.body.get("password",""),u["password_hash"]): raise ApiError(401,"invalid credentials")
    if u["totp_secret"] and not security.verify_totp(u["totp_secret"],c.body.get("totp","")): raise ApiError(401,"TOTP code chahiye")
    return {"token":security.new_session(u["id"],u),"user":{"id":u["id"],"email":email,"plan":u["plan"],"is_admin":u["is_admin"]}}
@route("GET","/api/me")
def me(c):
    u=c.require(); return {"id":u["id"],"email":u["email"],"plan":u["plan"],"is_admin":u["is_admin"],"mfa":bool(u["totp_secret"])}
@route("POST","/api/auth/logout")
def logout(c):
    u=c.require(); auth=c.h.headers.get("Authorization","")
    security.revoke_token(auth[7:] if auth.startswith("Bearer ") else "")
    db.audit(u["id"],"logout",u["email"]); return {"ok":True}
@route("POST","/api/auth/mfa/enable")
def mfa(c):
    u=c.require(); secret=security.totp_secret()
    db.execute("UPDATE users SET totp_pending=? WHERE id=?",(secret,u["id"]))
    return {"secret":secret,"note":"Authenticator app mein add karke code se confirm karo, tabhi MFA on hoga."}
@route("POST","/api/auth/mfa/confirm")
def mfa_confirm(c):
    u=c.require()
    if not u["totp_pending"] or not security.verify_totp(u["totp_pending"],c.body.get("totp","")): raise ApiError(400,"galat TOTP code")
    db.execute("UPDATE users SET totp_secret=totp_pending, totp_pending=NULL WHERE id=?",(u["id"],))
    db.audit(u["id"],"mfa_enabled",u["email"]); return {"ok":True,"mfa":True}
@route("GET","/api/files")
def files(c):
    u=c.require()
    out=workspace.list_files(u["id"],c.query.get("path",["."])[0])
    for f in out: f["language"]=None if f["dir"] else languages.detect(f["path"])["id"]
    return {"files":out}
@route("GET","/api/file")
def readf(c):
    u=c.require(); p=c.query.get("path",[""])[0]; return {"path":p,"content":workspace.read_file(u["id"],p)}
@route("PUT","/api/file")
def writef(c):
    u=c.require(); workspace.write_file(u["id"],c.body["path"],c.body.get("content","")); db.audit(u["id"],"file_write",c.body["path"]); return {"ok":True}
@route("DELETE","/api/file")
def delf(c):
    u=c.require(); workspace.delete_file(u["id"],c.query.get("path",[""])[0]); return {"ok":True}
@route("POST","/api/terminal")
def term(c):
    u=c.require(); return terminal.run(u["id"],c.body.get("command",""))
@route("POST",r"/api/terminal/(?P<id>\d+)/approve")
def term_approve(c):
    u=c.require(); return terminal.approve(u["id"],int(c.params["id"]))
@route("POST","/api/agent/run")
def agent_run(c):
    u=c.require()
    if not c.body.get("prompt"): raise ApiError(400,"prompt chahiye")
    return agents.orchestrate(u["id"],c.body["prompt"],c.body.get("path","main.py"),c.body.get("language"))
@route("GET","/api/languages")
def langs(c):
    q=c.query.get("q",[""])[0]
    return {"languages":languages.search(q),"count":len(languages.LANGUAGES)}
@route("GET","/api/languages/detect")
def lang_detect(c):
    lang=languages.detect(c.query.get("path",[""])[0])
    return {"language":{k:v for k,v in lang.items() if k!="run"}|{"runnable":bool(lang["run"])}}
@route("POST","/api/run-file")
def run_file(c):
    u=c.require()
    if not c.body.get("path"): raise ApiError(400,"path chahiye")
    return terminal.run_file(u["id"],c.body["path"],c.body.get("language"))
@route("POST",r"/api/run-file/(?P<id>\d+)/approve")
def run_file_approve(c):
    u=c.require(); return terminal.approve_run_file(u["id"],int(c.params["id"]))
@route("GET","/api/providers")
def provider_list(c):
    return {"local":providers.LOCAL_PROVIDERS,"cloud":providers.CLOUD_PROVIDERS,
            "count":len(providers.ALL)}
@route("GET","/api/setup/detect")
def setup_detect(c):
    c.require(); return providers.detect_local()
@route("POST","/api/setup/models")
def setup_models(c):
    c.require()
    try:
        models=providers.fetch_models(c.body.get("provider",""),c.body.get("api_key",""),c.body.get("base_url",""))
        return {"models":models,"count":len(models)}
    except ValueError as e:
        # fetch fail ho to curated list de do, user atke nahi
        p=providers.ALL.get(c.body.get("provider",""),{})
        return {"models":p.get("models",[]),"count":len(p.get("models",[])),"note":str(e)}
@route("POST","/api/setup/test")
def setup_test(c):
    u=c.require()
    key=c.body.get("api_key")
    if key is None:
        cur=providers._settings_with_key(u["id"]); key=cur["api_key"] if cur else ""
    return providers.test_connection(c.body.get("provider",""),c.body.get("model",""),
                                     c.body.get("base_url",""),key)
@route("POST","/api/setup/save")
def setup_save(c):
    u=c.require()
    return {"settings":providers.save_settings(u["id"],c.body.get("provider",""),
            c.body.get("model",""),c.body.get("base_url",""),c.body.get("api_key"))}
@route("GET","/api/setup/current")
def setup_current(c):
    u=c.require(); return {"settings":providers.current_settings(u["id"])}
@route("DELETE","/api/setup")
def setup_clear(c):
    u=c.require(); providers.clear_settings(u["id"]); return {"ok":True}
@route("GET","/api/themes")
def theme_list(c):
    import datetime
    return {"themes":themes.THEMES,"count":len(themes.THEMES),
            "suggested":themes.suggest_for_hour(datetime.datetime.now().hour)}
@route("GET","/api/prefs")
def prefs_get(c):
    u=c.require(); row=db.one("SELECT * FROM user_prefs WHERE user_id=?",(u["id"],))
    return {"theme":row["theme"] if row else None,
            "auto_theme":bool(row["auto_theme"]) if row else False}
@route("POST","/api/prefs")
def prefs_save(c):
    u=c.require(); theme=c.body.get("theme")
    if theme is not None and theme not in themes.BY_ID: raise ApiError(400,"theme nahi mila")
    row=db.one("SELECT * FROM user_prefs WHERE user_id=?",(u["id"],))
    theme=theme if theme is not None else (row["theme"] if row else "focus")
    auto=1 if c.body.get("auto_theme") else 0
    db.execute("INSERT INTO user_prefs(user_id,theme,auto_theme) VALUES(?,?,?) "
               "ON CONFLICT(user_id) DO UPDATE SET theme=excluded.theme,auto_theme=excluded.auto_theme",
               (u["id"],theme,auto))
    return {"theme":theme,"auto_theme":bool(auto)}
@route("GET","/api/agents")
def agent_list(c): return {"agents":agents.AGENTS,"providers":models.available()}
@route("POST",r"/api/patches/(?P<id>\d+)/approve")
def patch_ok(c):
    u=c.require(); return agents.apply_patch(u["id"],int(c.params["id"]))
@route("POST",r"/api/patches/(?P<id>\d+)/reject")
def patch_no(c):
    u=c.require(); return agents.reject_patch(u["id"],int(c.params["id"]))
@route("POST","/api/checkpoint")
def cp(c):
    u=c.require(); return {"checkpoint":workspace.checkpoint(u["id"],c.body.get("label","manual"))}
@route("POST","/api/rollback")
def rb(c):
    u=c.require(); return {"head":workspace.rollback(u["id"],c.body.get("checkpoint",""))}
@route("POST","/api/billing/checkout")
def checkout(c):
    u=c.require(); return billing.checkout(u["id"],c.body.get("plan","free"))
@route("GET","/api/admin/metrics")
def metrics(c):
    u=c.require()
    if not u["is_admin"]: raise ApiError(403,"admin only")
    return {"users":db.one("SELECT COUNT(*) n FROM users")["n"],
            "agent_runs":db.one("SELECT COUNT(*) n FROM agent_runs")["n"],
            "patches":db.query("SELECT status,COUNT(*) n FROM patches GROUP BY status"),
            "commands":db.query("SELECT status,COUNT(*) n FROM commands GROUP BY status"),
            "audit":db.query("SELECT action,created_at FROM audit_log ORDER BY id DESC LIMIT 20")}
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def _send(self,code,obj,ctype="application/json"):
        data=obj if isinstance(obj,bytes) else json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type",ctype)
        self.send_header("X-Content-Type-Options","nosniff"); self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self' https://cdnjs.cloudflare.com 'unsafe-inline'; style-src 'self' https://cdnjs.cloudflare.com 'unsafe-inline'; img-src 'self' data:; connect-src 'self' http://127.0.0.1:* http://localhost:*; frame-ancestors 'none'")
        self.end_headers(); self.wfile.write(data)
    def _handle(self,method):
        parsed=urlparse(self.path); path=parsed.path
        length=int(self.headers.get("Content-Length") or 0)
        if length>2_000_000: return self._send(413,{"error":"payload too large"})
        raw=self.rfile.read(length) if length else b""
        try: body=json.loads(raw) if raw else {}
        except Exception: body={}
        if not isinstance(body,dict): body={}
        if not path.startswith("/api/"):
            name="index.html" if path=="/" else path.lstrip("/")
            fp=os.path.join(STATIC,name)
            if os.path.isfile(fp) and os.path.abspath(fp).startswith(os.path.abspath(STATIC)+os.sep):
                ctype="text/html" if fp.endswith(".html") else "text/javascript" if fp.endswith(".js") else "text/css"
                return self._send(200,open(fp,'rb').read(),ctype)
            return self._send(404,{"error":"not found"})
        for m,pat,fn in ROUTES:
            if m!=method: continue
            match=pat.match(path)
            if match:
                try: return self._send(200,fn(Ctx(self,body,parse_qs(parsed.query),match.groupdict())))
                except ApiError as e: return self._send(e.code,{"error":e.msg})
                except FileNotFoundError as e: return self._send(404,{"error":str(e)})
                except ValueError as e: return self._send(400,{"error":str(e)})
                except Exception: return self._send(500,{"error":"internal error"})
        return self._send(404,{"error":"route not found"})
    def do_GET(self): self._handle("GET")
    def do_POST(self): self._handle("POST")
    def do_PUT(self): self._handle("PUT")
    def do_DELETE(self): self._handle("DELETE")
def serve(port=8765):
    db.init_db(); print(f"Druscodar AI http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1",port),Handler).serve_forever()
