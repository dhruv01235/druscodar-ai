import json, os, re, gzip, hashlib, secrets, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from . import account, credits, db, security, workspace, agents, terminal, billing, models, languages, providers, themes, features, sharing, multifile, cloud
_DUMMY_HASH="pbkdf2$600000$"+("00"*16)+"$"+("00"*32)
STATIC=os.path.join(os.path.dirname(__file__),"..","static")
DOWNLOAD_DIR=os.path.join(os.path.dirname(__file__),"..","download")
ROUTES=[]
def route(method,pattern):
    def deco(fn): ROUTES.append((method,re.compile("^"+pattern+"$"),fn)); return fn
    return deco
class Ctx:
    def __init__(self,h,body,query,params,raw=b""):
        self.h=h; self.body=body or {}; self.query=query; self.params=params
        self.raw=raw
        auth=h.headers.get("Authorization","")
        self.bearer=auth[7:] if auth.startswith("Bearer ") else ""
        self.cookies={}
        for part in (h.headers.get("Cookie") or "").split(";"):
            if "=" in part:
                k,v=part.strip().split("=",1); self.cookies[k]=v
        # Browser: httpOnly cookie (JS padh nahi sakta). Desktop/API
        # client: Bearer token. Dono ek hi signed token hai.
        self.cookie_auth=bool(not self.bearer and self.cookies.get("dc_session"))
        self.user=security.user_for_token(self.bearer or self.cookies.get("dc_session",""))
        fwd=((h.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
             if os.environ.get("VERCEL") else "")
        self.ip=fwd or (h.client_address[0] if getattr(h,"client_address",None) else "unknown")
    def require(self):
        if not self.user: raise ApiError(401,"login required")
        plan,expired=billing.effective_plan(self.user)
        if expired:
            self.user=dict(self.user); self.user["plan"]="free"
            self.user["plan_expires_at"]=None; self.user["expired_plan"]=expired
        return self.user
def _str(v,field):
    if not isinstance(v,str): raise ApiError(400,field+" text hona chahiye")
    return v
class ApiError(Exception):
    def __init__(self,code,msg,extra=None):
        self.code=code; self.msg=msg; self.extra=extra or {}
def _rl(c,key,limit,window=3600):
    if not security.rate_limit(key,limit,window): raise ApiError(429,"rate limited — thodi der baad try karo")
def _feature(fn):
    try: return fn()
    except features.FeatureError as e: raise ApiError(e.code,e.msg,e.extra)
@route("GET","/api/health")
def health(c): return {"ok":True,"service":"druscodar-ai","auth":"stateless-hmac","providers":models.available(),
 "desktop_download":{"platform":"windows","download":"/download/DruscodarAI-Windows.zip"},
 "local_mode":not bool(os.environ.get("VERCEL")),"desktop":cloud.is_desktop(),
 "cloud_url":cloud.cloud_url() if cloud.is_desktop() else None,
 "mail_configured":account.mail_configured(),"support_email":bool(account.support_email())}
@route("GET","/api/plans")
def plans(c): return {"plans":billing.PLANS}

def _cloud_auth(email,pw,register=False):
    """Desktop: login/register website se. Ek hi account dono jagah."""
    try:
        out=cloud.register(email,pw) if register else cloud.login(email,pw)
    except cloud.CloudError as e:
        raise ApiError(e.code,e.msg,e.extra)
    uid=out["local_user_id"]; me=out["me"]
    user={"id":uid,"email":email,"plan":me.get("plan") or "free","is_admin":0}
    return {"token":security.new_session(uid,user),
            "user":{**user,"credits":me.get("credits")},
            "desktop":True,"cloud_url":cloud.cloud_url(),
            "note":"Website wala account desktop par login ho gaya — plan/credits website se aayenge."}
def _refresh_cloud(u):
    if not cloud.is_desktop(): return None
    link=cloud.link_for(u["id"])
    if not link: return None
    if time.time()-float(link.get("updated_at") or 0)<60:
        return {"plan":link.get("plan"),"credits":cloud.cached_credits(u["id"])}
    return cloud.refresh(u["id"])
@route("POST","/api/auth/register")
def register(c):
    email=_str(c.body.get("email",""),"email").strip().lower(); pw=_str(c.body.get("password",""),"password")
    if cloud.is_desktop():
        _rl(c,"reg-ip:"+c.ip,10,3600)
        return _cloud_auth(email,pw,register=True)
    if len(email)>254 or not re.fullmatch(r"[^@\s'\"<>]+@[^@\s'\"<>]+\.[^@\s'\"<>]+",email) or not security.password_ok(pw):
        raise ApiError(400,"Sahi email + majboot password chahiye (kam se kam 10 character, akshar aur number dono)")
    _rl(c,"reg-ip:"+c.ip,10,3600); _rl(c,"reg:"+email,5,3600)
    pw_hash=security.hash_password(pw)  # timing ek jaisa, enumeration mushkil
    if db.one("SELECT id FROM users WHERE email=?",(email,)):
        raise ApiError(409,"Account ban nahi paya — pehle se account hai to Login karo, warna thodi der baad try karo")
    want_admin=(os.environ.get("DHRUVCODER_FIRST_ADMIN")=="1" and not security.is_hosted())
    try:
        if want_admin:
            # Atomic: do parallel pehle register dono admin na banein
            rows=db.execute_returning(
                "INSERT INTO users(email,password_hash,is_admin) "
                "SELECT ?,?,CASE WHEN (SELECT COUNT(*) FROM users)=0 THEN 1 ELSE 0 END "
                "RETURNING id,is_admin",(email,pw_hash))
            uid=rows[0]["id"]; admin=int(rows[0]["is_admin"])
        else:
            admin=0
            uid=db.execute("INSERT INTO users(email,password_hash,is_admin,email_verified) VALUES(?,?,?,0)",(email,pw_hash,admin))
    except Exception as e:
        # Parallel register race: unique email par doosra saaf 409, 500 nahi
        if "unique" in str(e).lower() or "duplicate" in str(e).lower() or "23505" in str(e):
            raise ApiError(409,"Account ban nahi paya — pehle se account hai to Login karo, warna thodi der baad try karo")
        raise
    db.audit(uid,"register",email)
    sent=account.send_verify(uid,email) if not admin else {"sent":False}
    if admin:
        db.execute("UPDATE users SET email_verified=1 WHERE id=?",(uid,))
    return {"token":security.new_session(uid,{"email":email,"plan":"free","is_admin":admin}),
            "user":{"id":uid,"email":email,"plan":"free","is_admin":admin,
                    "email_verified":bool(admin)},
            "verification_sent":bool(sent.get("sent")),
            "mail_configured":account.mail_configured(),
            "note":("Verification email bhej diya hai — link kholkar verify kar lo. "
                    "Tab tak seemit use chalega." if sent.get("sent") else
                    "Account ban gaya. Email verification abhi setup ho raha hai, "
                    "tab tak poora use chalega.")}
@route("POST","/api/auth/login")
def login(c):
    email=_str(c.body.get("email",""),"email").strip().lower()
    _str(c.body.get("password",""),"password")
    if cloud.is_desktop():
        _rl(c,"login-ip:"+c.ip,30,300); _rl(c,"login:"+email,10,300)
        return _cloud_auth(email,c.body.get("password",""))
    _rl(c,"login-ip:"+c.ip,30,300); _rl(c,"login:"+email,10,300)
    u=db.one("SELECT id,email,plan,is_admin,password_hash,token_version,email_verified FROM users WHERE email=?",(email,))
    if u and str(u["password_hash"]).startswith("!stateless"):
        raise ApiError(401,"Is server par account data nahi hai (ephemeral deploy) — dobara register karo ya persistent DB wala deploy use karo")
    if not u:
        security.verify_password(c.body.get("password",""),_DUMMY_HASH)  # timing ek jaisa
        raise ApiError(401,"Email ya password galat hai — dobara check karke login karo")
    if not security.verify_password(c.body.get("password",""),u["password_hash"]):
        db.audit(u["id"],"login_fail",c.ip)
        raise ApiError(401,"Email ya password galat hai — dobara check karke login karo")
    return {"token":security.new_session(u["id"],u),"user":{"id":u["id"],"email":email,"plan":u["plan"],"is_admin":u["is_admin"],"email_verified":bool(u.get("email_verified"))}}
@route("GET","/api/me")
def me(c):
    u=c.require()
    fresh=_refresh_cloud(u)
    if fresh and fresh.get("plan"):
        u=dict(u); u["plan"]=fresh["plan"]
        return {"id":u["id"],"email":u["email"],"plan":u["plan"],"is_admin":0,
                "plan_expires_at":fresh.get("plan_expires_at"),
                "expired_plan":fresh.get("expired_plan"),
                "credits":fresh.get("credits"),"desktop":True,
                "cloud_url":cloud.cloud_url()}
    return {"id":u["id"],"email":u["email"],"plan":u["plan"],"is_admin":u["is_admin"],
                           "email_verified":bool(u.get("email_verified",1)),
                           "mail_configured":account.mail_configured(),
                           "plan_expires_at":u.get("plan_expires_at"),
                           "expired_plan":u.get("expired_plan"),
                           "credits":(cloud.cached_credits(u["id"]) if cloud.is_desktop()
                                      else credits.balance(u["id"],credits.plan_of(u))),
                           "desktop":cloud.is_desktop(),
                           "cloud_url":cloud.cloud_url() if cloud.is_desktop() else None,
 "mail_configured":account.mail_configured(),"support_email":bool(account.support_email())}
@route("GET","/api/credits")
def credits_route(c):
    u=c.require(); plan=credits.plan_of(u)
    if cloud.is_desktop() and cloud.link_for(u["id"]):
        fresh=_refresh_cloud(u)
        if fresh and fresh.get("plan"): plan=fresh["plan"]
        return {"plan":plan,"api_key_included":plan in credits.PAID_PLANS,
                "credits":(fresh or {}).get("credits") or cloud.cached_credits(u["id"]),
                "desktop":True,"cloud_url":cloud.cloud_url()}
    return {"plan":plan,"api_key_included":plan in credits.PAID_PLANS,
            "credits":credits.balance(u["id"],plan)}
@route("POST","/api/auth/logout")
def logout(c):
    u=c.require()
    security.revoke_token(c.bearer or c.cookies.get("dc_session",""))
    if cloud.is_desktop(): cloud.logout_remote(u["id"])
    db.audit(u["id"],"logout",u["email"]); return {"ok":True}
@route("GET","/api/files")
def files(c):
    u=c.require()
    out=workspace.list_files(u["id"],c.query.get("path",["."])[0])
    for f in out: f["language"]=None if f["dir"] else languages.detect(f["path"])["id"]
    return {"files":out}
@route("GET","/api/file")
def readf(c):
    u=c.require(); p=c.query.get("path",[""])[0]
    return {"path":workspace._guard(p),"content":workspace.read_file(u["id"],p)}
@route("PUT","/api/file")
def writef(c):
    u=c.require(); _rl(c,f"filewrite:{u['id']}",300); path=_str(c.body.get("path"),"path"); content=_str(c.body.get("content",""),"content")
    stored=workspace.write_file(u["id"],path,content,audit_action="file_write")
    if not db.is_pg(): db.audit(u["id"],"file_write",path)
    return {"ok":True,"path":stored}
@route("DELETE","/api/file")
def delf(c):
    u=c.require(); _rl(c,f"filedel:{u['id']}",120); workspace.delete_file(u["id"],c.query.get("path",[""])[0]); return {"ok":True}
@route("POST","/api/terminal")
def term(c):
    u=c.require(); _rl(c,f"term:{u['id']}",120); return terminal.run(u["id"],_str(c.body.get("command",""),"command"))
@route("POST",r"/api/terminal/(?P<id>\d+)/approve")
def term_approve(c):
    u=c.require(); _rl(c,f"termapp:{u['id']}",120); return terminal.approve(u["id"],int(c.params["id"]))
@route("POST","/api/agent/run")
def agent_run(c):
    u=c.require(); _rl(c,f"agent:{u['id']}",300)
    prompt=_str(c.body.get("prompt"),"prompt")
    if not prompt.strip(): raise ApiError(400,"prompt chahiye — kya banana hai woh likho")
    if len(prompt)>2000: raise ApiError(400,"Prompt bahut lamba hai — 2000 akshar se chhota karke bhejo, main baat pehle likho")
    if not re.search(r"[A-Za-z\u0900-\u097F]{3,}",prompt):
        raise ApiError(400,"Samajh nahi aaya kya banana hai — shabdon mein likho, jaise 'calculator banao' ya 'snake game banao'")
    plan=billing.PLANS.get(u["plan"],billing.PLANS["free"])
    key=c.body.get("progress_key")
    if key is not None and not (isinstance(key,str) and re.fullmatch(r"[A-Za-z0-9_-]{8,64}",key)):
        raise ApiError(400,"progress_key galat hai")
    try:
        return agents.orchestrate(u["id"],prompt,_str(c.body.get("path","main.py"),"path"),
                                  c.body.get("language"),runs_per_day=(min(plan["runs_per_day"],5) if (account.mail_configured() and not u.get('email_verified',1) and u['plan']=='free') else plan["runs_per_day"]),
                                  explicit_language=bool(c.body.get("language_explicit")),
                                  progress_key=key,plan=u["plan"])
    except agents.RateLimited as e:
        raise ApiError(429,str(e))
    except credits.CreditError as e:
        raise ApiError(e.code,e.msg,e.extra)
    except agents.PlanRequired as e:
        # Multi-file seema server par: plan user record se, client se nahi.
        raise ApiError(403,e.msg,{"upgrade":True,"plan":u["plan"]})
@route("GET","/api/agent/progress")
def agent_progress(c):
    u=c.require(); key=c.query.get("key",[""])[0]
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}",key): raise ApiError(400,"key galat hai")
    return {"agents":agents.progress_for(u["id"],key)}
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
    u=c.require(); _rl(c,f"runfile:{u['id']}",120)
    path=_str(c.body.get("path"),"path")
    if not path: raise ApiError(400,"path chahiye")
    return terminal.run_file(u["id"],path,c.body.get("language"))
@route("POST",r"/api/run-file/(?P<id>\d+)/approve")
def run_file_approve(c):
    u=c.require(); _rl(c,f"runapp:{u['id']}",120); return terminal.approve_run_file(u["id"],int(c.params["id"]))

def _setup_locked(u):
    """Humari-key plan par Model Setup band hai — server par bhi.
    Plan khatm/apni-key plan par jate hi apne aap khul jayega."""
    plan=credits.plan_of(u)
    if cloud.is_desktop():
        return  # desktop par local model/apni key hamesha chalegi (offline bhi)
    if plan in credits.PAID_PLANS:
        bal=credits.balance(u["id"],plan)
        raise ApiError(403,
            "🔒 Tumhara plan API-hum-denge wala hai — model humari taraf se "
            "set hai ("+credits.model_info()["name"]+"), isliye Model Setup band hai. "
            f"Credits bache hain: {bal['credits_remaining']} / {bal['credits_total']}, "
            f"renew {bal['renews_on']}. Plan khatm ho ya apni-key plan lo to "
            "Model Setup wapas khul jayega.",
            {"locked":True,"plan":plan,"model":credits.model_info(),"credits":bal})
@route("GET","/api/providers")
def provider_list(c):
    if c.user: _setup_locked(c.user)
    return {"local":providers.LOCAL_PROVIDERS,"cloud":providers.CLOUD_PROVIDERS,
            "count":len(providers.ALL)}
@route("GET","/api/setup/detect")
def setup_detect(c):
    _setup_locked(c.require()); return providers.detect_local()
@route("POST","/api/setup/models")
def setup_models(c):
    u=c.require(); _rl(c,f"setupmodels:{u['id']}",60); _setup_locked(u)
    try:
        models=providers.fetch_models(_str(c.body.get("provider",""),"provider"),_str(c.body.get("api_key",""),"api_key"),_str(c.body.get("base_url",""),"base_url"))
        return {"models":models,"count":len(models)}
    except ValueError as e:
        # fetch fail ho to curated list de do, user atke nahi
        p=providers.ALL.get(c.body.get("provider",""),{})
        return {"models":p.get("models",[]),"count":len(p.get("models",[])),"note":str(e)}
@route("POST","/api/setup/test")
def setup_test(c):
    u=c.require(); _rl(c,f"setuptest:{u['id']}",60); _setup_locked(u)
    key=c.body.get("api_key")
    base_url=_str(c.body.get("base_url",""),"base_url")
    if key is None:
        cur=providers._settings_with_key(u["id"]); key=cur["api_key"] if cur else ""
        # Stored key sirf saved provider/base_url par jayegi, arbitrary URL par nahi.
        if cur and base_url and base_url.rstrip("/")!=(cur.get("base_url") or "").rstrip("/"):
            raise ApiError(400,"Saved key sirf saved base URL par test hogi — naye URL ke liye key dobara daalo")
        if cur and not base_url: base_url=cur.get("base_url") or ""
    return providers.test_connection(_str(c.body.get("provider",""),"provider"),
                                     _str(c.body.get("model",""),"model"),base_url,_str(key or "","api_key"))
@route("POST","/api/setup/save")
def setup_save(c):
    u=c.require(); _rl(c,f"setupsave:{u['id']}",60); _setup_locked(u)
    key=c.body.get("api_key")
    if key is not None: _str(key,"api_key")
    return {"settings":providers.save_settings(u["id"],_str(c.body.get("provider",""),"provider"),
            _str(c.body.get("model",""),"model"),_str(c.body.get("base_url",""),"base_url"),key),
            "note":"Save ho gaya — key sahi hai ya nahi, ye Test dabakar check kar lo. Galat key par agent demo/error dega."}
@route("GET","/api/setup/current")
def setup_current(c):
    u=c.require(); plan=credits.plan_of(u)
    if cloud.is_desktop() and plan in credits.PAID_PLANS:
        return {"settings":providers.current_settings(u["id"]),"locked":False,
                "plan":plan,"desktop":True,"model":credits.model_info(),
                "credits":cloud.cached_credits(u["id"]),
                "message":"Desktop par do raaste hain: bina key lagaye chalao to "
                          "website ke credits katega (model hum set karte hain), "
                          "ya apna local model/API key lagao to credit nahi katega "
                          "aur offline bhi chalega."}
    if plan in credits.PAID_PLANS:
        return {"settings":None,"locked":True,"plan":plan,
                "model":credits.model_info(),
                "credits":credits.balance(u["id"],plan),
                "message":"Model humari taraf se set hai — "
                          +credits.model_info()["name"]}
    return {"settings":providers.current_settings(u["id"]),"locked":False,"plan":plan,
            "free_api":credits.free_status(u["id"]) if plan=="free" else None,
            "message":("Teen raaste hain: 1) Druscodar Free API — bina key "
                       "lagaye roz 5 pipeline free, 2) apna local model, "
                       "3) apni API key. Apna model/key lagao to free "
                       "quota nahi katega.") if plan=="free" else None}
@route("DELETE","/api/setup")
def setup_clear(c):
    u=c.require(); _setup_locked(u)
    providers.clear_settings(u["id"]); return {"ok":True}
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
    u=c.require(); _rl(c,f"prefs:{u['id']}",120); theme=c.body.get("theme")
    if theme is not None and theme not in themes.BY_ID: raise ApiError(400,"theme nahi mila")
    if theme is None:  # theme diya gaya ho to pehle SELECT ki zaroorat nahi
        row=db.one("SELECT * FROM user_prefs WHERE user_id=?",(u["id"],))
        theme=row["theme"] if row else "focus"
    auto=1 if c.body.get("auto_theme") else 0
    db.execute("INSERT INTO user_prefs(user_id,theme,auto_theme) VALUES(?,?,?) "
               "ON CONFLICT(user_id) DO UPDATE SET theme=excluded.theme,auto_theme=excluded.auto_theme",
               (u["id"],theme,auto))
    return {"theme":theme,"auto_theme":bool(auto)}
@route("GET","/api/agents")
def agent_list(c): return {"agents":agents.AGENTS,"providers":models.available()}
@route("POST",r"/api/patches/(?P<id>\d+)/approve")
def patch_ok(c):
    u=c.require(); _rl(c,f"patch:{u['id']}",300); return agents.apply_patch(u["id"],int(c.params["id"]))
@route("POST",r"/api/patches/(?P<id>\d+)/reject")
def patch_no(c):
    u=c.require(); _rl(c,f"patch:{u['id']}",300); return agents.reject_patch(u["id"],int(c.params["id"]))
@route("POST","/api/checkpoint")
def cp(c):
    u=c.require(); _rl(c,f"checkpoint:{u['id']}",60)
    if credits.tier_of(u) not in ("pro","team"): raise ApiError(403,"Checkpoint/rollback Pro plan feature hai — Pro Rs.399/mo (API hum denge) ya Pro Apni Key Rs.99/mo")
    return {"checkpoint":workspace.checkpoint(u["id"],_str(c.body.get("label","manual"),"label"))}
@route("POST","/api/rollback")
def rb(c):
    u=c.require(); _rl(c,f"rollback:{u['id']}",60); cp=_str(c.body.get("checkpoint",""),"checkpoint")
    if credits.tier_of(u) not in ("pro","team"):
        # Free ko bhi apne patch se pehle wala undo milega — kaam udne par
        # wapas laane ka raasta band nahi hona chahiye. Manual checkpoint Pro hai.
        ok=False
        if cp.startswith("snap-") and cp[5:].isdigit() and db.is_pg():
            row=db.one("SELECT label FROM workspace_snapshots WHERE id=? AND user_id=?",(int(cp[5:]),u["id"]))
            ok=bool(row and str(row["label"]).startswith("before patch"))
        if not ok: raise ApiError(403,"Manual checkpoint/rollback Pro plan feature hai — lekin patch apply ke baad wala undo tumhe milta hai")
    return {"head":workspace.rollback(u["id"],cp)}
# ---- Stage 2: templates gallery / viva quiz / error-fix ----
# Seema hamesha server par: plan user ke record se aata hai, client
# ke bheje plan/count par kabhi bharosa nahi.
@route("GET","/api/templates")
def template_list(c):
    u=c.require(); return features.template_gallery(u)
@route("POST",r"/api/templates/(?P<id>[a-z0-9-]+)/apply")
def template_apply(c):
    u=c.require()
    if not security.rate_limit(f"tpl:{u['id']}",60,3600): raise ApiError(429,"rate limited")
    return _feature(lambda: features.apply_template(u,c.params["id"]))
@route("POST","/api/quiz/start")
def quiz_start(c):
    u=c.require()
    if not security.rate_limit(f"quiz:{u['id']}",60,3600): raise ApiError(429,"rate limited")
    code=c.body.get("code")
    if code is not None: _str(code,"code")
    want=c.body.get("count")
    if want is not None and (not isinstance(want,int) or isinstance(want,bool) or want<1):
        raise ApiError(400,"count sahi number hona chahiye")
    return _feature(lambda: features.start_quiz(
        u,_str(c.body.get("path",""),"path"),code,want))
@route("POST",r"/api/quiz/(?P<id>\d+)/answer")
def quiz_answer(c):
    u=c.require(); _rl(c,f"quizans:{u['id']}",600)
    idx=c.body.get("index"); choice=c.body.get("choice")
    ans=c.body.get("answer_text")
    if ans is not None: _str(ans,"answer_text")
    return _feature(lambda: features.answer_quiz(
        u,int(c.params["id"]),idx if isinstance(idx,int) else -1,
        choice if isinstance(choice,int) else None,ans))
@route("POST","/api/error-fix")
def error_fix(c):
    u=c.require()
    if not security.rate_limit(f"errfix:{u['id']}",120,3600): raise ApiError(429,"rate limited")
    code=c.body.get("code")
    if code is not None: _str(code,"code")
    return _feature(lambda: features.fix_error(
        u,_str(c.body.get("error",""),"error"),code,
        _str(c.body.get("path",""),"path")))
# ---- Stage 3: share link (Free) / zip + report PDF (Pro) ----
# Share banana/band karna login se; link kholna bina login (/s/...).
# Zip/PDF Pro seema sharing module mein server par lagti hai.
@route("POST","/api/share")
def share_create(c):
    u=c.require()
    if not security.rate_limit(f"share:{u['id']}",30,3600): raise ApiError(429,"rate limited")
    return _feature(lambda: sharing.create_share(
        u,_str(c.body.get("path",""),"path"),_str(c.body.get("title",""),"title")))
@route("GET","/api/shares")
def share_list(c):
    u=c.require(); return sharing.list_shares(u)
@route("DELETE",r"/api/share/(?P<id>\d+)")
def share_revoke(c):
    u=c.require()
    return _feature(lambda: sharing.revoke_share(u,int(c.params["id"])))
@route("POST","/api/download/zip")
def download_zip(c):
    u=c.require()
    if not security.rate_limit(f"zip:{u['id']}",60,3600): raise ApiError(429,"rate limited")
    data,name=_feature(lambda: sharing.make_zip(
        u,_str(c.body.get("path",""),"path"),_str(c.body.get("title",""),"title")))
    return (data,"application/zip",
            {"Content-Disposition":f'attachment; filename="{name}"'})
@route("POST","/api/download/report")
def download_report(c):
    u=c.require()
    if not security.rate_limit(f"report:{u['id']}",60,3600): raise ApiError(429,"rate limited")
    data,name=_feature(lambda: sharing.make_report(
        u,_str(c.body.get("path",""),"path"),_str(c.body.get("title",""),"title"),
        _str(c.body.get("student",""),"student"),
        _str(c.body.get("college",""),"college"),
        _str(c.body.get("subject",""),"subject")))
    return (data,"application/pdf",
            {"Content-Disposition":f'attachment; filename="{name}"'})
# ---- Stage 4: multi-file preview (jod kar) + ek-click Live link ----
@route("GET","/api/preview")
def preview(c):
    u=c.require(); _rl(c,f"preview:{u['id']}",300)
    # Sirf apni files, auth ke saath; CSS/JS jod kar ek band HTML.
    return multifile.preview_for_user(u["id"],c.query.get("path",[""])[0])
@route("POST","/api/live")
def live_create(c):
    u=c.require()
    if not security.rate_limit(f"live:{u['id']}",30,3600): raise ApiError(429,"rate limited")
    return _feature(lambda: sharing.create_live(
        u,_str(c.body.get("path",""),"path"),_str(c.body.get("title",""),"title")))

# ---- Ek account: desktop ke liye cloud gateway (website side) ----
# Desktop paid credit yahin kaat-ta hai, model yahin chalta hai,
# server key desktop par kabhi nahi jaati.
_CLOUD_CALLS={"pipeline":12,"quiz":3,"error_fix":3}
@route("GET","/api/cloud/config")
def cloud_config_get(c):
    return {"desktop":cloud.is_desktop(),
            "cloud_url":cloud.cloud_url() if cloud.is_desktop() else None,
 "mail_configured":account.mail_configured(),"support_email":bool(account.support_email())}
@route("POST","/api/cloud/config")
def cloud_config_set(c):
    if not cloud.is_desktop(): raise ApiError(403,"Ye setting sirf desktop app mein hai")
    u=c.require(); _rl(c,f"cloudcfg:{u['id']}",10)
    try: url=cloud.set_cloud_url(_str(c.body.get("url",""),"url"))
    except cloud.CloudError as e: raise ApiError(e.code,e.msg)
    return {"ok":True,"cloud_url":url,
            "note":"Website ka address badal gaya — logout karke dobara login karo"}
@route("POST","/api/cloud/charge")
def cloud_charge(c):
    u=c.require(); _rl(c,f"cloudcharge:{u['id']}",120)
    action=_str(c.body.get("action",""),"action")
    if action not in _CLOUD_CALLS: raise ApiError(400,"action galat hai")
    plan=credits.plan_of(u)
    if plan not in credits.PAID_PLANS:
        raise ApiError(403,"Credits sirf API-hum-denge plan (Standard/Pro/Team) par hote hain",
                       {"upgrade":True,"plan":plan})
    try:
        credits.require_hosted_or_message(plan)
        bal=credits.charge(u["id"],plan,action)
    except credits.CreditError as e: raise ApiError(e.code,e.msg,e.extra)
    cid=secrets.token_urlsafe(24)
    try:
        db.execute("INSERT INTO cloud_charges(id,user_id,action,plan,calls_left,"
                   "calls_total,expires_at) VALUES(?,?,?,?,?,?,?)",
                   (cid,u["id"],action,plan,_CLOUD_CALLS[action],
                    _CLOUD_CALLS[action],time.time()+900))
    except Exception:
        credits.refund(u["id"],plan,action)  # charge_id mila hi nahi to credit wapas
        raise ApiError(503,"Charge nahi ban paya — credit wapas kar diya, dobara try karo")
    db.audit(u["id"],"cloud_charge",action)
    return {"charge_id":cid,"credits":bal,"calls":_CLOUD_CALLS[action]}
@route("POST","/api/cloud/complete")
def cloud_complete(c):
    u=c.require(); _rl(c,f"cloudcomplete:{u['id']}",600)
    cid=_str(c.body.get("charge_id",""),"charge_id")
    agent=_str(c.body.get("agent",""),"agent")
    prompt=_str(c.body.get("prompt",""),"prompt")
    if agent not in ("planner","coder","reviewer","debugger","security","test","explainer"):
        raise ApiError(400,"agent galat hai")
    if not prompt.strip() or len(prompt)>60000:
        raise ApiError(400,"prompt khaali ya bahut bada hai")
    # Charge action se bandha hai: quiz/error-fix (0.25cr) se mehenga
    # coder/explainer model nahi chalega, sirf debugger chalega.
    rows=db.execute_returning(
        "UPDATE cloud_charges SET calls_left=calls_left-1 WHERE id=? AND user_id=?"
        " AND refunded=0 AND calls_left>0 AND expires_at>?"
        " AND (action='pipeline' OR ?='debugger') RETURNING plan",
        (cid,u["id"],time.time(),agent))
    if not rows:
        raise ApiError(403,"Charge khatm/galat hai — pipeline dobara chalao")
    settings=credits.hosted_settings(agent)
    if not settings:
        db.execute("UPDATE cloud_charges SET errors=errors+1 WHERE id=?",(cid,))
        raise ApiError(503,"Humari API service abhi setup ho rahi hai")
    text,provider=models.complete(prompt,agent,u["id"],settings=settings)
    if not text or str(text).startswith(("[model error]","[provider error")):
        db.execute("UPDATE cloud_charges SET errors=errors+1 WHERE id=?",(cid,))
        raise ApiError(502,"Model se jawab nahi aaya — dobara try karo, credit wapas mil jayega")
    db.execute("UPDATE cloud_charges SET successes=successes+1 WHERE id=?",(cid,))
    return {"text":text,"provider":provider}
@route("POST","/api/cloud/refund")
def cloud_refund(c):
    u=c.require(); _rl(c,f"cloudrefund:{u['id']}",30)
    cid=_str(c.body.get("charge_id",""),"charge_id")
    # Refund sirf jab ek bhi safal model call na hua ho — warna
    # 11 call chala kar aakhri error par poora credit wapas mil jata.
    rows=db.execute_returning(
        "UPDATE cloud_charges SET refunded=1 WHERE id=? AND user_id=? AND refunded=0"
        " AND successes=0 RETURNING action,plan",
        (cid,u["id"]))
    if not rows: return {"ok":False,"credits":credits.balance(u["id"],credits.plan_of(u))}
    bal=credits.refund(u["id"],rows[0]["plan"],rows[0]["action"])
    db.audit(u["id"],"cloud_refund",rows[0]["action"])
    return {"ok":True,"credits":bal}
@route("POST","/api/billing/checkout")
def checkout(c):
    u=c.require(); _rl(c,f"checkout:{u['id']}",30)
    if account.mail_configured() and not u.get("email_verified",1) and c.body.get("plan") not in (None,"free"):
        raise ApiError(403,"Pehle email verify karo — verification link email mein hai. Account page se naya link bhi maang sakte ho.")
    return billing.checkout(u["id"],_str(c.body.get("plan","free"),"plan"),auto_renew=bool(c.body.get("auto_renew")))
@route("POST","/api/billing/verify")
def billing_verify(c):
    u=c.require(); _rl(c,f"billverify:{u['id']}",60)
    try:
        if c.body.get("razorpay_subscription_id"):
            return billing.verify_subscription(
                u["id"],_str(c.body.get("razorpay_subscription_id",""),"subscription"),
                _str(c.body.get("razorpay_payment_id",""),"payment"),
                _str(c.body.get("razorpay_signature",""),"signature"))
        return billing.verify_payment(u["id"],_str(c.body.get("razorpay_order_id",""),"order"),
                                      _str(c.body.get("razorpay_payment_id",""),"payment"),
                                      _str(c.body.get("razorpay_signature",""),"signature"))
    except ValueError as e: raise ApiError(400,str(e))
@route("POST","/api/billing/webhook")
def billing_webhook(c):
    _rl(c,"webhook-ip:"+c.ip,600,3600)
    try:
        return billing.handle_webhook(c.raw,c.h.headers.get("X-Razorpay-Signature",""))
    except ValueError as e: raise ApiError(400,str(e))
def _admin(c):
    u=c.require()
    if not u["is_admin"]: raise ApiError(403,"admin only")
    _rl(c,f"admin:{u['id']}",600,3600)
    return u
@route("GET","/api/admin/users")
def admin_users(c):
    _admin(c)
    rows=db.query("SELECT id,email,plan,is_admin,plan_expires_at,email_verified,created_at FROM users ORDER BY id")
    out=[]
    for r in rows:
        plan,expired=billing.effective_plan(r)
        bal=credits.balance(r["id"],plan)
        out.append({**r,"plan":plan,
                    "credits_remaining":bal["credits_remaining"] if bal else None,
                    "credits_total":bal["credits_total"] if bal else None})
    return {"users":out}
@route("POST",r"/api/admin/users/(?P<id>\d+)/plan")
def admin_set_plan(c):
    admin=_admin(c); uid=int(c.params["id"])
    plan=_str(c.body.get("plan",""),"plan")
    if plan not in billing.PLANS: raise ApiError(400,"plan galat hai")
    if not db.one("SELECT id FROM users WHERE id=?",(uid,)): raise ApiError(404,"user nahi mila")
    days=c.body.get("days",30)
    if not isinstance(days,int) or not (1<=days<=365): raise ApiError(400,"days 1-365")
    out=billing.activate_plan(uid,plan,source="admin",days=days)
    db.audit(admin["id"],"admin_set_plan",f"user {uid} -> {plan} ({days} din)")
    return {"ok":True,"user_id":uid,**out}
@route("POST",r"/api/admin/users/(?P<id>\d+)/credits")
def admin_credits(c):
    admin=_admin(c); uid=int(c.params["id"])
    delta=c.body.get("delta")
    if not isinstance(delta,(int,float)) or isinstance(delta,bool) or delta==0 or abs(delta)>10000:
        raise ApiError(400,"delta sahi number do (jodna hai to +, ghatana hai to -)")
    u=db.one("SELECT id,plan FROM users WHERE id=?",(uid,))
    if not u: raise ApiError(404,"user nahi mila")
    plan=credits.plan_of(u)
    if plan not in credits.PAID_PLANS:
        raise ApiError(400,"Credits sirf humari-key plan par hote hain")
    credits.balance(uid,plan)  # account pakka bane
    # used_credits ulta badlo: +delta credits = used kam
    # used negative ho sakta hai = admin ke jode hue bonus credits
    db.execute("UPDATE credit_accounts SET used_credits=used_credits-?"
               " WHERE user_id=?",(delta,uid))
    db.audit(admin["id"],"admin_credits",f"user {uid} delta {delta}")
    return {"ok":True,"user_id":uid,"credits":credits.balance(uid,plan)}
@route("GET","/api/admin/payments")
def admin_payments(c):
    _admin(c)
    return {"payments":db.query(
        "SELECT p.id,p.user_id,COALESCE(u.email,'(mita hua account)') AS email,"
        "p.plan,p.amount_inr,p.status,p.invoice_no,p.refund_id,"
        "p.razorpay_order_id,p.razorpay_payment_id,p.created_at,p.paid_at"
        " FROM payments p LEFT JOIN users u ON u.id=p.user_id ORDER BY p.id DESC LIMIT 200")}
@route("GET","/api/admin/metrics")
def metrics(c):
    _admin(c)
    paid=db.one("SELECT COALESCE(SUM(amount_inr),0) s,COUNT(*) n FROM payments WHERE status='paid'")
    return {"users":db.one("SELECT COUNT(*) n FROM users")["n"],
            "revenue_inr":paid["s"],"paid_payments":paid["n"],
            "plans":db.query("SELECT plan,COUNT(*) n FROM users GROUP BY plan"),
            "agent_runs":db.one("SELECT COUNT(*) n FROM agent_runs")["n"],
            "patches":db.query("SELECT status,COUNT(*) n FROM patches GROUP BY status"),
            "commands":db.query("SELECT status,COUNT(*) n FROM commands GROUP BY status"),
            "audit":db.query("SELECT action,created_at FROM audit_log ORDER BY id DESC LIMIT 20"),
            "analytics":account.analytics()}
# ---- Founder fixes: password reset / verify / support / bill / backup ----
@route("POST","/api/auth/forgot")
def auth_forgot(c):
    email=_str(c.body.get("email",""),"email").strip().lower()
    _rl(c,"forgot-ip:"+c.ip,10,3600); _rl(c,"forgot:"+email,3,3600)
    if cloud.is_desktop():
        try:
            return cloud.request_public("/api/auth/forgot",{"email":email})
        except cloud.CloudError as e:
            raise ApiError(e.code,e.msg)
    u=db.one("SELECT id,email FROM users WHERE email=?",(email,))
    sent=False
    if u:
        sent=account.send_reset(u["id"],email)["sent"]
    # Jawab hamesha ek jaisa — account hai ya nahi, ye nahi batate
    return {"ok":True,"mail_configured":account.mail_configured(),
            "note":("Agar is email par account hai to password reset link "
                    "bhej diya hai (1 ghante tak chalega). Email na aaye to "
                    "spam folder dekho, ya Support page se likho."
                    if account.mail_configured() else
                    "Email bhejna abhi setup ho raha hai. Password reset ke "
                    "liye Support page se likho — admin reset link bana dega.")}
@route("POST","/api/auth/reset")
def auth_reset(c):
    _rl(c,"reset-ip:"+c.ip,20,3600)
    if cloud.is_desktop():
        try:
            return cloud.request_public("/api/auth/reset",c.body)
        except cloud.CloudError as e:
            raise ApiError(e.code,e.msg)
    try:
        return account.reset_password(_str(c.body.get("token",""),"token"),
                                      _str(c.body.get("password",""),"password"))
    except ValueError as e: raise ApiError(400,str(e))
@route("POST","/api/auth/verify")
def auth_verify(c):
    _rl(c,"verify-ip:"+c.ip,30,3600)
    if cloud.is_desktop():
        try:
            return cloud.request_public("/api/auth/verify",c.body)
        except cloud.CloudError as e:
            raise ApiError(e.code,e.msg)
    try:
        return account.verify_email(_str(c.body.get("token",""),"token"))
    except ValueError as e: raise ApiError(400,str(e))
@route("POST","/api/auth/resend-verify")
def auth_resend_verify(c):
    u=c.require(); _rl(c,f"resendverify:{u['id']}",3,3600)
    if u.get("email_verified",1):
        return {"ok":True,"note":"Email pehle se verify hai ✅"}
    out=account.send_verify(u["id"],u["email"])
    return {"ok":True,"sent":out["sent"],
            "note":("Verification link dobara bhej diya hai — email dekho."
                    if out["sent"] else
                    "Email bhejna abhi setup ho raha hai — tab tak poora "
                    "use chalega, chinta mat karo.")}
@route("POST","/api/account/change-password")
def account_change_password(c):
    u=c.require(); _rl(c,f"chpw:{u['id']}",10,3600)
    try:
        return account.change_password(
            u["id"],_str(c.body.get("old_password",""),"old_password"),
            _str(c.body.get("new_password",""),"new_password"))
    except ValueError as e: raise ApiError(400,str(e))
@route("POST","/api/account/logout-all")
def account_logout_all(c):
    u=c.require()
    db.execute("UPDATE users SET token_version=COALESCE(token_version,0)+1 WHERE id=?",(u["id"],))
    db.audit(u["id"],"logout_all",u["email"])
    return {"ok":True,"note":"Saare device se logout ho gaya — dobara login karo"}
@route("GET","/api/account/export")
def account_export(c):
    u=c.require(); _rl(c,f"export:{u['id']}",10,3600)
    data=account.export_my_data(u)
    return (json.dumps(data,ensure_ascii=False,indent=1).encode(),
            "application/json",
            {"Content-Disposition":'attachment; filename="druscodar-my-data.json"'})
@route("POST","/api/account/delete")
def account_delete(c):
    u=c.require(); _rl(c,f"delacct:{u['id']}",5,3600)
    try:
        return account.delete_account(
            u,_str(c.body.get("password",""),"password"),
            _str(c.body.get("confirm",""),"confirm"))
    except ValueError as e: raise ApiError(400,str(e))
@route("GET","/api/billing/invoices")
def billing_invoices(c):
    u=c.require()
    rows=db.query("SELECT id,plan,amount_inr,status,invoice_no,paid_at,created_at"
                  " FROM payments WHERE user_id=? AND status IN ('paid','refunded')"
                  " ORDER BY id DESC LIMIT 50",(u["id"],))
    for r in rows:
        r["invoice_no"]=account.invoice_no(r)
    return {"invoices":rows}
@route("GET",r"/api/billing/invoice/(?P<id>\d+)")
def billing_invoice(c):
    u=c.require(); _rl(c,f"invoice:{u['id']}",60)
    row=db.one("SELECT * FROM payments WHERE id=?",(int(c.params["id"]),))
    if not row or (row["user_id"]!=u["id"] and not u["is_admin"]):
        raise ApiError(404,"Bill nahi mila")
    if row["status"] not in ("paid","refunded"):
        raise ApiError(400,"Bill sirf paid payment ka banta hai")
    email=u["email"]
    if row["user_id"]!=u["id"]:
        owner=db.one("SELECT email FROM users WHERE id=?",(row["user_id"],))
        email=owner["email"] if owner else "(mita hua account)"
    data,name=account.invoice_pdf(row,email)
    return (data,"application/pdf",
            {"Content-Disposition":f'attachment; filename="{name}"'})
@route("GET","/api/billing/subscription")
def billing_subscription(c):
    u=c.require(); return billing.subscription_status(u["id"])
@route("POST","/api/billing/subscription/cancel")
def billing_subscription_cancel(c):
    u=c.require(); _rl(c,f"subcancel:{u['id']}",10,3600)
    try:
        return billing.cancel_subscription(u["id"])
    except ValueError as e: raise ApiError(400,str(e))
@route("POST","/api/support/ticket")
def support_ticket(c):
    _rl(c,"ticket-ip:"+c.ip,10,3600)
    _rl(c,"ticket-email:"+_str(c.body.get("email",""),"email").strip().lower(),5,3600)
    email=_str(c.body.get("email",""),"email").strip().lower()
    if c.user: email=c.user["email"]
    if not re.fullmatch(r"[^@\s'\"<>]+@[^@\s'\"<>]+\.[^@\s'\"<>]+",email or ""):
        raise ApiError(400,"Sahi email daalo — jawab wahi aayega")
    try:
        return account.create_ticket(c.user["id"] if c.user else None,email,
                                     _str(c.body.get("subject",""),"subject"),
                                     _str(c.body.get("message",""),"message"))
    except ValueError as e: raise ApiError(400,str(e))
@route("POST","/api/track")
def track(c):
    _rl(c,"track-ip:"+c.ip,240,3600)
    try:
        return account.track(_str(c.body.get("event","pageview"),"event"),
                             _str(c.body.get("path","/"),"path"),
                             c.user["id"] if c.user else None,c.ip,
                             c.h.headers.get("User-Agent",""))
    except Exception:
        return {"ok":True}
@route("GET","/api/admin/analytics")
def admin_analytics(c):
    _admin(c); return account.analytics()
@route("GET","/api/admin/setup-status")
def admin_setup_status(c):
    _admin(c); return account.setup_status()
@route("GET","/api/admin/backup")
def admin_backup(c):
    admin=_admin(c); _rl(c,f"backup:{admin['id']}",10,3600)
    data,name=account.backup_json(admin["id"])
    return (data,"application/json",
            {"Content-Disposition":f'attachment; filename="{name}"'})
@route("GET","/api/admin/tickets")
def admin_tickets(c):
    _admin(c)
    return {"tickets":db.query(
        "SELECT id,user_id,email,subject,message,status,created_at"
        " FROM support_tickets ORDER BY id DESC LIMIT 100")}
@route("POST",r"/api/admin/tickets/(?P<id>\d+)/status")
def admin_ticket_status(c):
    admin=_admin(c)
    status=_str(c.body.get("status",""),"status")
    if status not in ("open","answered","closed"):
        raise ApiError(400,"status open/answered/closed mein se ho")
    db.execute("UPDATE support_tickets SET status=? WHERE id=?",
               (status,int(c.params["id"])))
    db.audit(admin["id"],"ticket_status",f"{c.params['id']} {status}")
    return {"ok":True}
@route("POST",r"/api/admin/payments/(?P<id>\d+)/refund")
def admin_refund(c):
    admin=_admin(c); _rl(c,f"refund:{admin['id']}",30,3600)
    try:
        return billing.refund_payment(int(c.params["id"]),admin["id"])
    except ValueError as e: raise ApiError(400,str(e))
@route("POST",r"/api/admin/users/(?P<id>\d+)/reset-link")
def admin_reset_link(c):
    admin=_admin(c); uid=int(c.params["id"])
    u=db.one("SELECT id,email FROM users WHERE id=?",(uid,))
    if not u: raise ApiError(404,"user nahi mila")
    link=account.admin_reset_link(uid)
    db.audit(admin["id"],"admin_reset_link",f"user {uid}")
    return {"ok":True,"reset_link":link,
            "note":"Ye link customer ko khud bhejo (1 ghante tak chalega, "
                   "ek hi baar). Kisi aur ko mat do."}
@route("POST",r"/api/admin/users/(?P<id>\d+)/verify")
def admin_verify_user(c):
    admin=_admin(c); uid=int(c.params["id"])
    if not db.one("SELECT id FROM users WHERE id=?",(uid,)):
        raise ApiError(404,"user nahi mila")
    db.execute("UPDATE users SET email_verified=1,verified_at=? WHERE id=?",
               (time.time(),uid))
    db.audit(admin["id"],"admin_verify",f"user {uid}")
    return {"ok":True}

def _cookie_headers(token):
    # dc_session: httpOnly (XSS chori nahi kar sakta), SameSite=Lax
    # (doosri site se POST par cookie nahi jayegi = CSRF ki pehli deewar).
    # dc_csrf: JS padh sakta hai, har badlaav wali request mein header
    # se wapas aana chahiye (double-submit, doosri deewar).
    secure="; Secure" if os.environ.get("VERCEL") else ""
    csrf=secrets.token_urlsafe(24)
    return [f"dc_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800{secure}",
            f"dc_csrf={csrf}; Path=/; SameSite=Lax; Max-Age=604800{secure}"]
def _clear_cookie_headers():
    secure="; Secure" if os.environ.get("VERCEL") else ""
    return [f"dc_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0{secure}",
            f"dc_csrf=; Path=/; SameSite=Lax; Max-Age=0{secure}"]
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def _send(self,code,obj,ctype="application/json",cache=False,headers=None,raw=False,csp=None):
        nonce=secrets.token_urlsafe(16)
        if ctype.startswith("text/html") and isinstance(obj,bytes):
            # Inline <script>/<style> sirf is nonce ke saath chalega;
            # hamlaawar ka ghusaya hua script bina nonce ke rukega.
            obj=obj.replace(b"<script>",f'<script nonce="{nonce}">'.encode())
            obj=obj.replace(b"<style>",f'<style nonce="{nonce}">'.encode())
        data=obj if isinstance(obj,bytes) else json.dumps(obj,separators=(",",":")).encode()
        if cache:
            etag='"'+hashlib.sha256(data).hexdigest()[:16]+'"'
            if self.headers.get("If-None-Match")==etag:
                self.send_response(304); self.send_header("ETag",etag)
                self.send_header("Cache-Control","no-cache"); self.end_headers(); return
        # Download (zip/PDF) par gzip dobara nahi — file jaisi hai waisi jaye.
        gz=not raw and len(data)>1024 and "gzip" in (self.headers.get("Accept-Encoding") or "")
        if gz: data=gzip.compress(data,6)
        self.send_response(code); self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(data)))
        if gz: self.send_header("Content-Encoding","gzip")
        if cache:
            self.send_header("Cache-Control","no-cache")
            self.send_header("ETag",etag)
        for k,v in (headers or {}).items(): self.send_header(k,v)
        for ck in getattr(self,"_set_cookies",[]): self.send_header("Set-Cookie",ck)
        self._set_cookies=[]
        self.send_header("X-Content-Type-Options","nosniff"); self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Permissions-Policy","camera=(), microphone=(), geolocation=(), payment=(self)")
        self.send_header("Cross-Origin-Opener-Policy","same-origin")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("X-Permitted-Cross-Domain-Policies","none")
        self.send_header("X-Download-Options","noopen")
        if os.environ.get("VERCEL"):
            self.send_header("Strict-Transport-Security","max-age=31536000; includeSubDomains")
        self.send_header("Content-Security-Policy",csp or (
            "default-src 'self'; "
            f"script-src 'self' https://cdnjs.cloudflare.com https://checkout.razorpay.com 'nonce-{nonce}'; "
            "script-src-attr 'none'; "
            "style-src 'self' https://cdnjs.cloudflare.com; style-src-attr 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self' data:; "
            "connect-src 'self' https://api.razorpay.com https://checkout.razorpay.com http://127.0.0.1:* http://localhost:*; "
            "frame-src 'self' https://api.razorpay.com https://checkout.razorpay.com; "
            "worker-src 'none'; manifest-src 'self'; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'"))
        self.end_headers(); self.wfile.write(data)
    def _share_page(self,path):
        # Public share: bina login, sirf token wala. Band/galat link
        # dono 404, no-store taaki revoke turant lage, noindex page mein.
        m=re.fullmatch(r"/s/([A-Za-z0-9_-]{32,64})(/preview(?:/(.*))?)?",path)
        if not m: return False
        db.init_db()
        ip=((self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
            if os.environ.get("VERCEL") else "") or self.client_address[0]
        if not security.rate_limit("sharepage:"+ip,600,3600):
            self._send(429,{"error":"rate limited — thodi der baad try karo"},
                       headers={"Cache-Control":"no-store"}); return True
        share=sharing.get_share(m.group(1))
        if m.group(2) is not None:  # preview: user ki website, poora band dabba
            sub=(m.group(3) or "").strip("/")
            if sub:
                # Dusri page (about.html) — sirf share ke andar wali,
                # traversal guard ke saath; bahar ki file kabhi nahi.
                try: sub=workspace._guard(sub)
                except ValueError: sub=""
                target=sub if share and sub in share["files"] else None
            else:
                target=share["main_path"] if share else None
            if not share or not target or not target.lower().endswith((".html",".htm")):
                self._send(404,{"error":"preview nahi mila"},headers={"Cache-Control":"no-store"}); return True
            # Multi-file website jod kar chalti hai: style.css/script.js
            # andar inline, bahari network band. CSP sandbox header:
            # seedha khule tab bhi opaque origin (default-src 'none'),
            # sirf inline script/style + data: image.
            body=multifile.bundle_html(share["files"],target,
                                       page_link_prefix=f"/s/{m.group(1)}/preview/")
            self._send(200,body.encode(),
                       "text/html; charset=utf-8",raw=True,
                       headers={"Cache-Control":"no-store",
                                "X-Robots-Tag":"noindex, nofollow"},
                       csp="sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; media-src data:; font-src data:; base-uri 'none'; form-action 'none'")
            return True
        if not share:
            self._send(404,sharing.render_share_missing().encode(),
                       "text/html; charset=utf-8",raw=True,
                       headers={"Cache-Control":"no-store"},
                       csp="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            return True
        sharing.count_view(share["id"])
        self._send(200,sharing.render_share_page(share,m.group(1)).encode(),
                   "text/html; charset=utf-8",raw=True,
                   headers={"Cache-Control":"no-store"},
                   csp="default-src 'none'; style-src 'unsafe-inline'; img-src data:; frame-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        return True
    def _handle(self,method):
        parsed=urlparse(self.path); path=parsed.path
        try: length=int(self.headers.get("Content-Length") or 0)
        except (TypeError,ValueError): return self._send(400,{"error":"galat request"})
        if length<0: return self._send(400,{"error":"galat request"})
        if length>2_000_000: return self._send(413,{"error":"payload too large"})
        raw=self.rfile.read(length) if length else b""
        try: body=json.loads(raw) if raw else {}
        except Exception:
            if path.startswith("/api/"):
                return self._send(400,{"error":"galat JSON bheja gaya"})
            body={}
        if not isinstance(body,dict): body={}
        if path.startswith("/s/") and method=="GET" and self._share_page(path):
            return
        if path.startswith("/download/") and method=="GET":
            # Desktop package. Hosted (Vercel) par ye file CDN se static
            # serve hoti hai (function ki size seema se bachne ke liye);
            # local run mein yahi route file deta hai. Sirf download
            # folder ke andar ki .zip, naam mein koi path nahi.
            name=os.path.basename(path)
            fp=os.path.join(DOWNLOAD_DIR,name)
            if (name.endswith(".zip") and os.path.isfile(fp)
                    and os.path.abspath(fp).startswith(os.path.abspath(DOWNLOAD_DIR)+os.sep)):
                return self._send(200,open(fp,'rb').read(),"application/zip",raw=True,
                    headers={"Content-Disposition":f'attachment; filename="{name}"',
                             "Cache-Control":"public, max-age=3600"})
            return self._send(404,{"error":"download nahi mila"})
        if not path.startswith("/api/"):
            _pages={"/terms":"terms.html","/privacy":"privacy.html",
                    "/refund":"refund.html","/support":"support.html",
                    "/about":"about.html","/faq":"faq.html"}
            name="index.html" if path=="/" else _pages.get(path,path.lstrip("/"))
            fp=os.path.join(STATIC,name)
            if os.path.isfile(fp) and os.path.abspath(fp).startswith(os.path.abspath(STATIC)+os.sep):
                ctype=("text/html" if fp.endswith(".html") else "text/javascript" if fp.endswith(".js")
                       else "text/css" if fp.endswith(".css") else "image/png" if fp.endswith(".png")
                       else "image/x-icon" if fp.endswith(".ico")
                       else "application/manifest+json" if fp.endswith(".webmanifest")
                       else "text/plain" if fp.endswith(".txt")
                       else "application/xml" if fp.endswith(".xml")
                       else "application/octet-stream")
                return self._send(200,open(fp,'rb').read(),ctype,cache=True)
            return self._send(404,{"error":"not found"})
        for m,pat,fn in ROUTES:
            if m!=method: continue
            match=pat.match(path)
            if match:
                try:
                    ctx=Ctx(self,body,parse_qs(parsed.query),match.groupdict(),raw)
                    # CSRF: cookie se login hai aur badlaav wali request hai
                    # to dc_csrf cookie ka header se milna lazmi hai.
                    # Bearer (desktop/API) aur webhook is se bahar hain.
                    if (method in ("POST","PUT","DELETE") and ctx.cookie_auth
                            and path!="/api/billing/webhook"):
                        sent=self.headers.get("X-Druscodar-CSRF","")
                        if not sent or not secrets.compare_digest(
                                sent,ctx.cookies.get("dc_csrf","")):
                            return self._send(403,{"error":"CSRF jaanch fail — page refresh karke dobara try karo"})
                    result=fn(ctx)
                    if isinstance(result,dict) and result.get("token") and path in (
                            "/api/auth/login","/api/auth/register"):
                        self._set_cookies=_cookie_headers(result["token"])
                    if path in ("/api/auth/logout","/api/account/logout-all",
                                "/api/account/delete","/api/account/change-password"):
                        self._set_cookies=_clear_cookie_headers()
                    if isinstance(result,tuple):  # binary download (zip/PDF)
                        data,ctype,headers=result
                        return self._send(200,data,ctype,raw=True,
                            headers={"Cache-Control":"no-store",**headers})
                    return self._send(200,result,
                        headers={"Cache-Control":"no-store"})
                except ApiError as e: return self._send(e.code,{"error":e.msg,**e.extra},
                        headers={"Cache-Control":"no-store"})
                except FileNotFoundError:
                    return self._send(404,{"error":"file nahi mili"},
                        headers={"Cache-Control":"no-store"})
                except ValueError as e:
                    msg=str(e)
                    # Andar ke path/secret error mein kabhi bahar nahi
                    if "/" in msg or "\\" in msg or len(msg)>300:
                        msg="request sahi nahi hai — dobara check karke bhejo"
                    return self._send(400,{"error":msg},
                        headers={"Cache-Control":"no-store"})
                except Exception as e:
                    import sys,traceback; traceback.print_exc(file=sys.stderr)
                    return self._send(500,{"error":"internal error"})
        return self._send(404,{"error":"route not found"})
    def do_HEAD(self):
        # Uptime monitor/link-preview ke liye: GET jaisa status, body nahi.
        # _send ko rok kar sirf headers bhejo.
        orig=self._send
        def head_send(code,obj,ctype="application/json",cache=False,headers=None,raw=False,csp=None):
            data=obj if isinstance(obj,bytes) else json.dumps(obj).encode()
            self.send_response(code); self.send_header("Content-Type",ctype)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Cross-Origin-Opener-Policy","same-origin")
            self.send_header("Cross-Origin-Resource-Policy","same-origin")
            if os.environ.get("VERCEL"):
                self.send_header("Strict-Transport-Security","max-age=31536000; includeSubDomains")
            self.end_headers()
        self._send=head_send
        try: self._handle("GET")
        finally: self._send=orig
    def do_OPTIONS(self):
        self.send_response(204); self.send_header("Allow","GET, POST, PUT, DELETE")
        self.send_header("Content-Length","0"); self.end_headers()
    def do_GET(self): self._handle("GET")
    def do_POST(self): self._handle("POST")
    def do_PUT(self): self._handle("PUT")
    def do_DELETE(self): self._handle("DELETE")
def serve(port=8765):
    db.init_db(); print(f"Druscodar AI http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1",port),Handler).serve_forever()
