import os, re, json, sqlite3, threading, urllib.request, urllib.parse
_default_db=(os.path.join("/tmp","dhruvcoder","app.db") if os.environ.get("VERCEL")
             else os.path.join(os.path.dirname(__file__),"..","data","app.db"))
DB_PATH=os.environ.get("DHRUVCODER_DB", _default_db)
DATABASE_URL=os.environ.get("DATABASE_URL","").strip()
_lock=threading.Lock()
def is_pg(): return bool(DATABASE_URL)
TABLES="""
users(id {pk}, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, plan TEXT DEFAULT 'free', is_admin INTEGER DEFAULT 0, totp_secret TEXT, totp_pending TEXT, created_at {ts});
sessions(token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at REAL NOT NULL);
rate_limits(key TEXT PRIMARY KEY, count INTEGER, window_start REAL);
audit_log(id {pk}, user_id INTEGER, action TEXT, detail TEXT, created_at {ts});
agent_runs(id {pk}, user_id INTEGER, prompt TEXT, status TEXT, steps TEXT, result TEXT, created_at {ts});
patches(id {pk}, user_id INTEGER, path TEXT, diff TEXT, new_content TEXT, status TEXT DEFAULT 'pending', checkpoint TEXT, created_at {ts});
commands(id {pk}, user_id INTEGER, command TEXT, status TEXT, output TEXT, created_at {ts});
model_settings(user_id INTEGER PRIMARY KEY, provider TEXT, model TEXT, base_url TEXT, api_key_enc TEXT, updated_at {ts});
user_prefs(user_id INTEGER PRIMARY KEY, theme TEXT, auto_theme INTEGER DEFAULT 0);
revoked_tokens(jti TEXT PRIMARY KEY, expires_at REAL);
subscriptions(id {pk}, user_id INTEGER, plan TEXT, status TEXT, provider TEXT, provider_ref TEXT, created_at {ts});
workspace_files(user_id INTEGER NOT NULL, path TEXT NOT NULL, content TEXT NOT NULL, updated_at {ts}, PRIMARY KEY(user_id,path));
workspace_snapshots(id {pk}, user_id INTEGER NOT NULL, label TEXT, files TEXT NOT NULL, created_at {ts});
schema_migrations(version INTEGER PRIMARY KEY, applied_at {ts})
"""
def _schema(pg):
    pk="SERIAL PRIMARY KEY" if pg else "INTEGER PRIMARY KEY"
    ts="TIMESTAMPTZ DEFAULT now()" if pg else "TEXT DEFAULT CURRENT_TIMESTAMP"
    real="DOUBLE PRECISION" if pg else "REAL"
    body=TABLES.format(pk=pk,ts=ts).replace("REAL",real)
    return [f"CREATE TABLE IF NOT EXISTS {s.strip()}" for s in body.split(";") if s.strip()]
# --- Neon serverless HTTP adapter (stdlib only, no psycopg) ---
def _pg_endpoint():
    u=urllib.parse.urlsplit(DATABASE_URL)
    host=u.hostname or ""
    if "neon.tech" not in host:
        raise RuntimeError("DATABASE_URL: sirf Neon Postgres supported hai (HTTP SQL API)")
    return f"https://{host}/sql"
_PK={"sessions":"token_hash","rate_limits":"key","model_settings":"user_id",
     "user_prefs":"user_id","revoked_tokens":"jti","schema_migrations":"version"}
_ID_TABLES={"users","audit_log","agent_runs","patches","commands","subscriptions","workspace_snapshots"}
def _translate(sql):
    s=sql.strip().rstrip(";")
    m=re.match(r"INSERT OR IGNORE INTO (\w+)",s,re.I)
    if m: s=re.sub(r"INSERT OR IGNORE INTO","INSERT INTO",s,flags=re.I)+" ON CONFLICT DO NOTHING"
    m=re.match(r"INSERT OR REPLACE INTO (\w+)\(([^)]+)\)",s,re.I)
    if m:
        table,cols=m.group(1),[c.strip() for c in m.group(2).split(",")]
        pk=_PK.get(table,cols[0])
        s=re.sub(r"INSERT OR REPLACE INTO","INSERT INTO",s,flags=re.I)
        s+=f" ON CONFLICT({pk}) DO UPDATE SET "+", ".join(f"{c}=EXCLUDED.{c}" for c in cols if c!=pk)
    s=s.replace("excluded.","EXCLUDED.")
    # ? placeholders -> $n (no literal ? in our SQL strings)
    out=[];n=0
    for ch in s:
        if ch=="?": n+=1;out.append(f"${n}")
        else: out.append(ch)
    return "".join(out)
def _pg(sql,args=()):
    body=json.dumps({"query":_translate(sql),"params":list(args)}).encode()
    req=urllib.request.Request(_pg_endpoint(),data=body,headers={
        "Content-Type":"application/json","Neon-Connection-String":DATABASE_URL})
    try:
        with urllib.request.urlopen(req,timeout=30) as r: d=json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"postgres error {e.code}: {e.read().decode()[:300]}")
    rows=d.get("rows",[])
    for r in rows:  # Neon HTTP numbers ko string bhejta hai
        for k,v in list(r.items()):
            if isinstance(v,str) and k in ("id","n","count","user_id","is_admin","auto_theme","version"):
                try: r[k]=int(v)
                except ValueError: pass
    return rows
def conn():
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)),exist_ok=True)
    c=sqlite3.connect(DB_PATH); c.row_factory=sqlite3.Row; return c
def init_db():
    with _lock:
        if is_pg():
            for stmt in _schema(True): _pg(stmt)
            _pg("ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_pending TEXT")
            _pg("INSERT INTO schema_migrations(version) VALUES(2) ON CONFLICT DO NOTHING")
            return
        with conn() as c:
            for stmt in _schema(False): c.execute(stmt)
            cols=[r[1] for r in c.execute("PRAGMA table_info(users)")]
            if "totp_pending" not in cols: c.execute("ALTER TABLE users ADD COLUMN totp_pending TEXT")
            c.execute("INSERT OR IGNORE INTO schema_migrations(version) VALUES(1)")
def query(sql,args=()):
    if is_pg(): return _pg(sql,args)
    with conn() as c: return [dict(r) for r in c.execute(sql,args).fetchall()]
def one(sql,args=()):
    r=query(sql,args); return r[0] if r else None
def execute(sql,args=()):
    if is_pg():
        s=sql.strip()
        m=re.match(r"INSERT (?:OR \w+ )?INTO (\w+)",s,re.I)
        if m and m.group(1) in _ID_TABLES and "RETURNING" not in s.upper():
            rows=_pg(s.rstrip(";")+" RETURNING id",args)
            return rows[0]["id"] if rows else None
        _pg(s,args); return None
    with _lock, conn() as c:
        cur=c.execute(sql,args); c.commit(); return cur.lastrowid
def audit(user_id,action,detail=""):
    execute("INSERT INTO audit_log(user_id,action,detail) VALUES(?,?,?)",(user_id,action,str(detail)[:500]))
