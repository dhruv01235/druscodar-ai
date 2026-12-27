"""Ek hi account — website aur desktop app dono jagah.

Desktop app (DRUSCODAR_DESKTOP=1) login/register website ke server se
verify karta hai. Plan/credits website se aate hain, paid credits
website par hi kat-te hain (cloud gateway), server ki API key kabhi
desktop par nahi aati. Password desktop par store nahi hota; website
ka token encrypted karke local DB mein rehta hai, browser ko kabhi
nahi diya jata (browser ko sirf local session token milta hai).

Desktop ki khaas baatein bani rehti hain: local model/Ollama, local
terminal/run, apni API key — ye sab local hi chalte hain. Internet na
ho to paid plan/credits nahi milenge (heraphari rok), lekin apne
local model/key se kaam chalta rahega.
"""
import json, os, re, time, urllib.request, urllib.error
from urllib.parse import urlparse
from . import db

DEFAULT_CLOUD_URL = "https://druscodar-ai.vercel.app"
OFFLINE_MSG = ("🌐 Internet nahi mil raha, isliye website wala account/plan "
               "check nahi ho paya. Internet jodo aur dobara try karo. "
               "Tab tak Model Setup mein apna local model (Ollama) ya "
               "apni API key laga kar kaam chala sakte ho — paid credits "
               "bina internet ke nahi chalte.")


class CloudError(Exception):
    def __init__(self, code, msg, extra=None):
        self.code = code; self.msg = msg; self.extra = extra or {}


def is_desktop():
    return os.environ.get("DRUSCODAR_DESKTOP") == "1" and not os.environ.get("VERCEL")


def _config_path():
    return os.path.join(os.path.dirname(os.path.abspath(db.DB_PATH)), "cloud.json")


def cloud_url():
    env = (os.environ.get("DRUSCODAR_CLOUD_URL") or "").strip()
    if env:
        return env.rstrip("/")
    try:
        with open(_config_path()) as f:
            url = str(json.load(f).get("url") or "").strip()
        if url:
            return url.rstrip("/")
    except Exception:
        pass
    return DEFAULT_CLOUD_URL


def validate_cloud_url(url):
    url = str(url or "").strip().rstrip("/")
    p = urlparse(url)
    if p.scheme == "https" and p.hostname:
        return url
    if p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost"):
        return url  # sirf local test ke liye
    raise CloudError(400, "Website ka address https:// se shuru hona chahiye, "
                          "jaise https://druscodar.example.com")


def set_cloud_url(url):
    url = validate_cloud_url(url)
    path = _config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"url": url}, f)
    return url


def _request(method, path, payload=None, token=None, timeout=20):
    url = cloud_url() + path
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": "DruscodarAI-Desktop"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read() or b"{}")
        except Exception:
            body = {}
        if not isinstance(body, dict):
            body = {}
        msg = body.get("error") or "Website se jawab nahi aaya — dobara try karo"
        raise CloudError(e.code if e.code in (400, 401, 403, 404, 409, 429) else 502,
                         msg, {k: v for k, v in body.items() if k != "error"})
    except Exception:
        raise CloudError(503, OFFLINE_MSG, {"offline": True})


def _enc(token):
    from . import providers
    return providers.encrypt_secret(token)


def _dec(enc):
    from . import providers
    try:
        return providers.decrypt_secret(enc)
    except Exception:
        return ""


def link_for(user_id):
    try:
        return db.one("SELECT * FROM cloud_links WHERE user_id=?", (user_id,))
    except Exception:
        return None


def linked_token(user_id):
    row = link_for(user_id)
    return _dec(row["cloud_token_enc"]) if row else ""


def _sync_shadow(email, me, cloud_token):
    """Local shadow user: files/workspace local, plan website se.
    Password local kabhi store nahi ('!cloud' = login yahan se nahi).
    Admin haq desktop par nahi aata (admin panel website par hai)."""
    plan = me.get("plan") or "free"
    row = db.one("SELECT id,password_hash FROM users WHERE email=?", (email,))
    if row and not str(row["password_hash"]).startswith("!cloud"):
        # Purana sirf-desktop wala local account: uski files usi ke paas
        # rehti hain, plan website se jud jata hai, aur aage se login
        # website wale password se hoga.
        uid = row["id"]
        db.execute("UPDATE users SET plan=?,plan_expires_at=?,is_admin=0,"
                   "password_hash='!cloud' WHERE id=?",
                   (plan, me.get("plan_expires_at"), uid))
    elif row:
        uid = row["id"]
        db.execute("UPDATE users SET plan=?,plan_expires_at=?,is_admin=0 WHERE id=?",
                   (plan, me.get("plan_expires_at"), uid))
    else:
        uid = db.execute(
            "INSERT INTO users(email,password_hash,plan,is_admin,plan_expires_at)"
            " VALUES(?,?,?,0,?)",
            (email, "!cloud", plan, me.get("plan_expires_at")))
    db.execute(
        "INSERT INTO cloud_links(user_id,cloud_user_id,email,cloud_token_enc,"
        "plan,credits_json,updated_at) VALUES(?,?,?,?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET cloud_user_id=excluded.cloud_user_id,"
        "email=excluded.email,cloud_token_enc=excluded.cloud_token_enc,"
        "plan=excluded.plan,credits_json=excluded.credits_json,"
        "updated_at=excluded.updated_at",
        (uid, me.get("id"), email, _enc(cloud_token), plan,
         json.dumps(me.get("credits")), time.time()))
    return uid


def _auth(email, password, register=False):
    path = "/api/auth/register" if register else "/api/auth/login"
    out = _request("POST", path, {"email": email, "password": password})
    if not isinstance(out, dict):
        raise CloudError(502, "Website se ajeeb jawab aaya — dobara try karo")
    token = out.get("token") or ""
    if not token:
        raise CloudError(502, "Website ne login token nahi diya — dobara try karo")
    me = _request("GET", "/api/me", token=token)
    if not isinstance(me, dict):
        raise CloudError(502, "Website se ajeeb jawab aaya — dobara try karo")
    uid = _sync_shadow(email, me, token)
    db.audit(uid, "cloud_register" if register else "cloud_login", email)
    return {"local_user_id": uid, "me": me}


def request_public(path, payload):
    """Desktop se website ke public auth kaam (forgot/reset/verify) —
    account website par hai, isliye wahi hoga."""
    return _request("POST", path, payload)

def login(email, password):
    return _auth(email, password, register=False)


def register(email, password):
    return _auth(email, password, register=True)


def refresh(user_id):
    """Website se taaza plan/credits lao. Offline ho to None (cached
    plan dikhega, lekin paid credits use nahi honge)."""
    token = linked_token(user_id)
    if not token:
        return None
    try:
        me = _request("GET", "/api/me", token=token, timeout=10)
    except CloudError as e:
        if e.code == 401:
            unlink(user_id)
        return None
    row = link_for(user_id)
    if row:
        _sync_shadow(row["email"], me, token)
    return me


def cached_credits(user_id):
    row = link_for(user_id)
    if not row:
        return None
    try:
        return json.loads(row.get("credits_json") or "null")
    except Exception:
        return None


def unlink(user_id):
    try:
        db.execute("DELETE FROM cloud_links WHERE user_id=?", (user_id,))
        # Link gaya to paid plan bhi gaya — desktop par Pro features
        # muft na chalte rahein. Dobara login par plan wapas aayega.
        db.execute("UPDATE users SET plan='free',plan_expires_at=NULL WHERE id=?",
                   (user_id,))
    except Exception:
        pass


def logout_remote(user_id):
    token = linked_token(user_id)
    if token:
        try:
            _request("POST", "/api/auth/logout", {}, token=token, timeout=8)
        except CloudError:
            pass
    unlink(user_id)


def charge(user_id, action):
    """Paid credit website par kaato. Return (charge_id, balance).
    Offline/limit par CloudError — desktop par credit kabhi nahi banta."""
    token = linked_token(user_id)
    if not token:
        raise CloudError(401, "Pehle website wale account se login karo — "
                              "paid plan/credits website se chalte hain")
    out = _request("POST", "/api/cloud/charge", {"action": action}, token=token)
    return out.get("charge_id"), out.get("credits")


def refund(user_id, charge_id):
    if not charge_id:
        return None
    token = linked_token(user_id)
    if not token:
        return None
    try:
        out = _request("POST", "/api/cloud/refund",
                       {"charge_id": charge_id}, token=token, timeout=10)
        return out.get("credits")
    except CloudError:
        return None


def complete(user_id, charge_id, agent, prompt, timeout=60):
    """Humari key wala model website par chalta hai; key desktop par
    kabhi nahi aati, sirf jawab aata hai."""
    token = linked_token(user_id)
    if not token:
        raise CloudError(401, "Website wale account se login karo")
    out = _request("POST", "/api/cloud/complete",
                   {"charge_id": charge_id, "agent": agent,
                    "prompt": str(prompt)[:60000]},
                   token=token, timeout=timeout)
    return out.get("text") or "", out.get("provider") or "druscodar-cloud"
