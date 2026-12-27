import hashlib, hmac, os, secrets, time, base64, json
from . import db
_PBKDF2_ITERS=600_000
def hash_password(pw):
    salt=secrets.token_bytes(16)
    h=hashlib.pbkdf2_hmac('sha256',pw.encode(),salt,_PBKDF2_ITERS)
    return f"pbkdf2${_PBKDF2_ITERS}${salt.hex()}${h.hex()}"
def verify_password(pw,stored):
    try:
        parts=str(stored).split('$')
        if len(parts)==4: _,iters,salt,h=parts; iters=int(iters)
        else: _,salt,h=parts; iters=200_000  # purana format
        if not (1_000<=iters<=2_000_000): return False
        return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',pw.encode(),bytes.fromhex(salt),iters).hex(),h)
    except Exception: return False
_COMMON_PW={"password123","password1234","1234567890","qwerty12345","admin12345",
 "letmein123","welcome123","india12345","druscodar123","iloveyou123",
 "abc1234567","1111111111","1231231231","passw0rd123"}
def password_ok(pw):
    if not (isinstance(pw,str) and 10<=len(pw)<=200
            and any(c.isalpha() for c in pw) and any(c.isdigit() for c in pw)):
        return False
    low=pw.lower()
    if low in _COMMON_PW: return False
    if len(set(low))<5: return False  # aaaaaaaaa1 jaisa kamzor
    return True
def is_hosted():
    # Hosted pehchan ek jagah: Vercel ya explicit flag. Kal ko code
    # kisi aur hosted jagah chale to DRUSCODAR_HOSTED=1 lagana hai,
    # warna terminal/SSRF chhoot khul sakti hai.
    return bool(os.environ.get("VERCEL") or os.environ.get("DRUSCODAR_HOSTED")=="1")
def _secret():
    env=os.environ.get("DHRUVCODER_SECRET") or os.environ.get("SESSION_SECRET")
    if env: return hashlib.sha256(env.encode()).digest()
    if is_hosted():
        raise RuntimeError("DHRUVCODER_SECRET env set karo (hosted deploy ke liye lazmi)")
    # Local dev fallback: stable file beside DB. Production/serverless MUST set
    # DHRUVCODER_SECRET env, warna har instance ka secret alag hoga.
    path=os.path.join(os.path.dirname(os.path.abspath(db.DB_PATH)),".secret")
    try:
        os.makedirs(os.path.dirname(path),exist_ok=True)
        if os.path.exists(path): return bytes.fromhex(open(path).read().strip())
        key=secrets.token_bytes(32)
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        os.write(fd,key.hex().encode()); os.close(fd); return key
    except Exception:
        pass
    if is_hosted():
        # Hosted par env secret lazmi hai — jaana-pehchana fallback
        # secret kabhi nahi (us se koi bhi admin token bana sakta tha).
        raise RuntimeError("DHRUVCODER_SECRET env set karo (hosted deploy ke liye lazmi)")
    # Local file na ban paye to is process ka random secret (known kabhi nahi)
    global _ephemeral_secret
    try: return _ephemeral_secret
    except NameError:
        _ephemeral_secret=secrets.token_bytes(32); return _ephemeral_secret
def _b64(b): return base64.urlsafe_b64encode(b).decode().rstrip("=")
def _unb64(s): return base64.urlsafe_b64decode(s+"="*((4-len(s)%4)%4))
def new_session(user_id,user=None):
    """Stateless HMAC-signed token: kisi bhi instance/process par valid,
    session row DB mein ho ya na ho. Claims mein email/plan/admin hai taaki
    cold-start instance par bhi user pehchana jaye."""
    if user is None:
        try: user=db.one("SELECT * FROM users WHERE id=?",(user_id,))
        except Exception: user=None
    user=user or {}
    now=int(time.time())
    claims={"sub":user_id,"email":user.get("email",""),
            "tv":int(user.get("token_version") or 0),"iat":now,"exp":now+7*86400,
            "jti":secrets.token_urlsafe(12)}
    payload=_b64(json.dumps(claims,separators=(",",":")).encode())
    sig=_b64(hmac.new(_secret(),payload.encode(),hashlib.sha256).digest())
    token=payload+"."+sig
    # Stateless token hai: sessions row likhna har login par ek extra DB
    # write tha, koi kaam ka nahi (revoke revoked_tokens se hota hai).
    return token
def verify_token(token):
    try:
        payload,sig=token.split(".",1)
        expect=_b64(hmac.new(_secret(),payload.encode(),hashlib.sha256).digest())
        if not hmac.compare_digest(sig,expect): return None
        claims=json.loads(_unb64(payload))
        if claims.get("exp",0)<time.time(): return None
        return claims
    except Exception: return None
def revoke_token(token):
    claims=verify_token(token)
    try:
        db.init_db()
        if claims:
            db.execute("INSERT OR IGNORE INTO revoked_tokens(jti,expires_at) VALUES(?,?)",
                       (claims.get("jti",""),claims.get("exp",0)))
            # Logout = us account ke saare purane token band (chori hua
            # token bhi). token_version badhte hi purane claims fail.
            if claims.get("email"):
                db.execute("UPDATE users SET token_version=COALESCE(token_version,0)+1 WHERE email=?",
                           (claims["email"],))
        db.execute("DELETE FROM sessions WHERE token_hash=?",
                   (hashlib.sha256(token.encode()).hexdigest(),))
    except Exception: pass
def user_for_token(token):
    if not token: return None
    claims=verify_token(token)
    if claims:
        # Claims par bharosa kabhi nahi: user DB mein hona chahiye,
        # plan/admin DB se aayenge, logout (jti/token_version) check hoga.
        # DB wipe/delete ke baad token se user dobara zinda nahi hoga.
        try:
            if not claims.get("email"): return None
            if db.one("SELECT jti FROM revoked_tokens WHERE jti=?",(claims.get("jti",""),)):
                return None
            row=db.one("SELECT id,email,plan,is_admin,plan_expires_at,token_version,email_verified "
                       "FROM users WHERE email=?",(claims["email"],))
            if not row: return None
            if int(row.get("token_version") or 0)!=int(claims.get("tv") or 0):
                return None
            return row
        except Exception:
            return None
    if "." in token: return None  # signed format hai, signature fail = reject
    # Legacy opaque session token fallback
    try:
        return db.one("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?",
                      (hashlib.sha256(token.encode()).hexdigest(),time.time()))
    except Exception: return None
def rate_limit(key,limit=10,window=300):
    """Ek hi atomic upsert (pehle SELECT+UPDATE = 2 DB calls the, aur
    race bhi thi). Window expire ho to count reset, warna +1."""
    now=time.time()
    if secrets.randbelow(100)==0:  # purani keys saaf, table phule nahi
        try: db.execute("DELETE FROM rate_limits WHERE window_start<?",(now-86400,))
        except Exception: pass
    rows=db.execute_many([(
        "INSERT INTO rate_limits(key,count,window_start) VALUES(?,1,?) "
        "ON CONFLICT(key) DO UPDATE SET "
        "count=CASE WHEN ?-rate_limits.window_start>? THEN 1 ELSE rate_limits.count+1 END,"
        "window_start=CASE WHEN ?-rate_limits.window_start>? THEN ? ELSE rate_limits.window_start END "
        "RETURNING count",(key,now,now,window,now,window,now))])[0]
    return bool(rows) and rows[0]["count"]<=limit
def _ist_day_key():
    import datetime
    ist=datetime.timezone(datetime.timedelta(hours=5,minutes=30))
    return datetime.datetime.now(ist).strftime("%Y-%m-%d")
def reserve_daily(user_id,action,limit,seed_count=0):
    """Roz ka cap atomic reservation se: parallel request bhi limit
    se zyada nahi ja sakti. seed_count aaj ke purane (counter se pehle
    ke) istemal ke liye hai, sirf pehli baar row bante waqt lagta hai.
    Safal ho to aaj ka kul count, warna None."""
    day=_ist_day_key()
    db.execute("INSERT OR IGNORE INTO daily_usage(user_id,action,day_key,count) VALUES(?,?,?,?)",
               (user_id,action,day,int(seed_count or 0)))
    rows=db.execute_returning(
        "INSERT INTO daily_usage(user_id,action,day_key,count) VALUES(?,?,?,1) "
        "ON CONFLICT(user_id,action,day_key) DO UPDATE SET count=daily_usage.count+1 "
        "WHERE daily_usage.count+1<=? RETURNING count",
        (user_id,action,day,int(limit)))
    return int(rows[0]["count"]) if rows else None
def release_daily(user_id,action):
    """Reservation wapas (kaam hua hi nahi to quota na kate)."""
    try:
        db.execute("UPDATE daily_usage SET count=CASE WHEN count>0 THEN count-1 ELSE 0 END "
                   "WHERE user_id=? AND action=? AND day_key=?",
                   (user_id,action,_ist_day_key()))
    except Exception: pass
def safe_join(root,rel):
    root=os.path.realpath(root)
    path=os.path.realpath(os.path.join(root,rel or '.'))
    if path!=root and not path.startswith(root+os.sep): raise ValueError("path traversal blocked")
    return path
