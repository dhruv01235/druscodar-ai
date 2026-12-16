import hashlib, hmac, os, secrets, time, base64, struct, json
from . import db
def hash_password(pw):
    salt=secrets.token_bytes(16)
    h=hashlib.pbkdf2_hmac('sha256',pw.encode(),salt,200_000)
    return f"pbkdf2${salt.hex()}${h.hex()}"
def verify_password(pw,stored):
    try:
        _,salt,h=stored.split('$')
        return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',pw.encode(),bytes.fromhex(salt),200_000).hex(),h)
    except Exception: return False
def _secret():
    env=os.environ.get("DHRUVCODER_SECRET") or os.environ.get("SESSION_SECRET")
    if env: return hashlib.sha256(env.encode()).digest()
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
        return hashlib.sha256(b"dhruvcoder-dev-only-secret").digest()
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
    claims={"sub":user_id,"email":user.get("email",""),"plan":user.get("plan","free"),
            "is_admin":int(user.get("is_admin") or 0),"iat":now,"exp":now+7*86400,
            "jti":secrets.token_urlsafe(12)}
    payload=_b64(json.dumps(claims,separators=(",",":")).encode())
    sig=_b64(hmac.new(_secret(),payload.encode(),hashlib.sha256).digest())
    token=payload+"."+sig
    try:
        db.init_db()
        db.execute("INSERT OR REPLACE INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)",
                   (hashlib.sha256(token.encode()).hexdigest(),user_id,claims["exp"]))
    except Exception: pass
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
        if claims: db.execute("INSERT OR IGNORE INTO revoked_tokens(jti,expires_at) VALUES(?,?)",
                              (claims.get("jti",""),claims.get("exp",0)))
        db.execute("DELETE FROM sessions WHERE token_hash=?",
                   (hashlib.sha256(token.encode()).hexdigest(),))
    except Exception: pass
def user_for_token(token):
    if not token: return None
    claims=verify_token(token)
    if claims:
        try:
            db.init_db()
            if db.one("SELECT jti FROM revoked_tokens WHERE jti=?",(claims.get("jti",""),)):
                return None
            row=db.one("SELECT * FROM users WHERE email=?",(claims.get("email",""),)) if claims.get("email") else None
            if row: return row
            # Cold-start / naya instance: DB khaali hai lekin token signed hai.
            # User stub banao taaki API "login required" na bole; password login
            # ke liye persistent DB chahiye (README dekho).
            if claims.get("email"):
                uid=db.execute("INSERT INTO users(email,password_hash,plan,is_admin) VALUES(?,?,?,?)",
                               (claims["email"],"!stateless-token-only",claims.get("plan","free"),
                                int(claims.get("is_admin") or 0)))
                return db.one("SELECT * FROM users WHERE id=?",(uid,))
        except Exception:
            return {"id":claims.get("sub"),"email":claims.get("email",""),
                    "plan":claims.get("plan","free"),"is_admin":claims.get("is_admin",0),
                    "totp_secret":None,"totp_pending":None}
        return None
    if "." in token: return None  # signed format hai, signature fail = reject
    # Legacy opaque session token fallback
    try:
        return db.one("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?",
                      (hashlib.sha256(token.encode()).hexdigest(),time.time()))
    except Exception: return None
def rate_limit(key,limit=10,window=300):
    now=time.time(); row=db.one("SELECT * FROM rate_limits WHERE key=?",(key,))
    if not row or now-row['window_start']>window:
        db.execute("INSERT OR REPLACE INTO rate_limits(key,count,window_start) VALUES(?,1,?)",(key,now)); return True
    if row['count']>=limit: return False
    db.execute("UPDATE rate_limits SET count=count+1 WHERE key=?",(key,)); return True
def totp_secret(): return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')
def totp_code(secret,at=None):
    at=int(at or time.time())//30
    key=base64.b32decode(secret+'='*((8-len(secret)%8)%8))
    msg=struct.pack('>Q',at); h=hmac.new(key,msg,hashlib.sha1).digest()
    o=h[-1]&15; code=struct.unpack('>I',h[o:o+4])[0]&0x7fffffff
    return f"{code%1000000:06d}"
def verify_totp(secret,code):
    return any(hmac.compare_digest(totp_code(secret,time.time()+d*30),str(code)) for d in (-1,0,1))
def safe_join(root,rel):
    root=os.path.abspath(root); path=os.path.abspath(os.path.join(root,rel or '.'))
    if path!=root and not path.startswith(root+os.sep): raise ValueError("path traversal blocked")
    return path
