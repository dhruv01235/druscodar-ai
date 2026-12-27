import os, re, json, sqlite3, threading, urllib.request, urllib.parse, http.client, ssl, time, random
from . import paths as _paths
_default_db=os.path.join(_paths.data_dir(),"app.db")
DB_PATH=os.environ.get("DHRUVCODER_DB", _default_db)
DATABASE_URL=os.environ.get("DATABASE_URL","").strip()
_lock=threading.Lock()
def is_pg(): return bool(DATABASE_URL)
def ist_day_start_utc(now=None):
    """Aaj ke IST (Asia/Kolkata) din ki shuruaat, UTC datetime mein.
    Roz wale credits/limits India ke raat 12 baje reset hon, server ke
    UTC CURRENT_DATE se nahi (woh India mein subah 5:30 padta tha).
    India mein DST nahi hai, isliye +05:30 fixed offset sahi hai."""
    import datetime
    ist=datetime.timezone(datetime.timedelta(hours=5,minutes=30))
    now_ist=(now or datetime.datetime.now(datetime.timezone.utc)).astimezone(ist)
    start_ist=now_ist.replace(hour=0,minute=0,second=0,microsecond=0)
    return start_ist.astimezone(datetime.timezone.utc)
def day_start_param(now=None):
    """created_at>=? ke liye boundary, DB ke format mein.
    Postgres: TIMESTAMPTZ se tulna ke liye offset wala ISO.
    SQLite: created_at TEXT 'YYYY-MM-DD HH:MM:SS' (UTC) hai, wahi format."""
    start=ist_day_start_utc(now)
    if is_pg(): return start.strftime("%Y-%m-%d %H:%M:%S+00:00")
    return start.strftime("%Y-%m-%d %H:%M:%S")
TABLES="""
users(id {pk}, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, plan TEXT DEFAULT 'free', is_admin INTEGER DEFAULT 0, plan_expires_at REAL, token_version INTEGER DEFAULT 0, email_verified INTEGER DEFAULT 1, verified_at REAL, created_at {ts});
daily_usage(user_id INTEGER NOT NULL, action TEXT NOT NULL, day_key TEXT NOT NULL, count INTEGER DEFAULT 0, PRIMARY KEY(user_id,action,day_key));
sessions(token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at REAL NOT NULL);
rate_limits(key TEXT PRIMARY KEY, count INTEGER, window_start REAL);
audit_log(id {pk}, user_id INTEGER, action TEXT, detail TEXT, created_at {ts});
agent_runs(id {pk}, user_id INTEGER, prompt TEXT, status TEXT, steps TEXT, result TEXT, created_at {ts});
patches(id {pk}, user_id INTEGER, path TEXT, diff TEXT, new_content TEXT, status TEXT DEFAULT 'pending', checkpoint TEXT, base_hash TEXT, created_at {ts});
commands(id {pk}, user_id INTEGER, command TEXT, status TEXT, output TEXT, created_at {ts});
model_settings(user_id INTEGER PRIMARY KEY, provider TEXT, model TEXT, base_url TEXT, api_key_enc TEXT, updated_at {ts});
user_prefs(user_id INTEGER PRIMARY KEY, theme TEXT, auto_theme INTEGER DEFAULT 0);
revoked_tokens(jti TEXT PRIMARY KEY, expires_at REAL);
subscriptions(id {pk}, user_id INTEGER, plan TEXT, status TEXT, provider TEXT, provider_ref TEXT, provider_sub_id TEXT, current_end REAL, cancel_at_end INTEGER DEFAULT 0, created_at {ts});
workspace_files(user_id INTEGER NOT NULL, path TEXT NOT NULL, content TEXT NOT NULL, updated_at {ts}, PRIMARY KEY(user_id,path));
workspace_snapshots(id {pk}, user_id INTEGER NOT NULL, label TEXT, files TEXT NOT NULL, created_at {ts});
agent_progress(run_key TEXT NOT NULL, user_id INTEGER NOT NULL, agent TEXT NOT NULL, status TEXT NOT NULL, updated_at {ts}, PRIMARY KEY(run_key,agent));
quiz_sessions(id {pk}, user_id INTEGER NOT NULL, path TEXT, questions TEXT NOT NULL, answers TEXT DEFAULT '{{}}', created_at {ts});
shares(id {pk}, user_id INTEGER NOT NULL, token_hash TEXT UNIQUE NOT NULL, title TEXT, main_path TEXT, files TEXT NOT NULL, explanation TEXT, revoked INTEGER DEFAULT 0, views INTEGER DEFAULT 0, created_at {ts});
credit_accounts(user_id INTEGER PRIMARY KEY, plan TEXT, period_start REAL, period_end REAL, used_credits REAL DEFAULT 0, day_key TEXT, used_today REAL DEFAULT 0, updated_at {ts});
payments(id {pk}, user_id INTEGER NOT NULL, plan TEXT, amount_inr INTEGER, status TEXT DEFAULT 'created', razorpay_order_id TEXT, razorpay_payment_id TEXT, invoice_no TEXT, refund_id TEXT, refunded_at REAL, subscription_id TEXT, created_at {ts}, paid_at REAL);
cloud_links(user_id INTEGER PRIMARY KEY, cloud_user_id INTEGER, email TEXT, cloud_token_enc TEXT, plan TEXT, credits_json TEXT, updated_at REAL);
cloud_charges(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, action TEXT, plan TEXT, calls_left INTEGER DEFAULT 0, calls_total INTEGER DEFAULT 0, errors INTEGER DEFAULT 0, successes INTEGER DEFAULT 0, refunded INTEGER DEFAULT 0, expires_at REAL, created_at {ts});
schema_migrations(version INTEGER PRIMARY KEY, applied_at {ts});
auth_tokens(id {pk}, user_id INTEGER NOT NULL, purpose TEXT NOT NULL, token_hash TEXT UNIQUE NOT NULL, expires_at REAL NOT NULL, used_at REAL, created_at {ts});
analytics_events(id {pk}, event TEXT, path TEXT, visitor_hash TEXT, user_id INTEGER, created_at {ts});
support_tickets(id {pk}, user_id INTEGER, email TEXT, subject TEXT, message TEXT, status TEXT DEFAULT 'open', created_at {ts});
app_settings(key TEXT PRIMARY KEY, value TEXT)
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
     "user_prefs":"user_id","revoked_tokens":"jti","schema_migrations":"version",
     "credit_accounts":"user_id","cloud_links":"user_id","cloud_charges":"id","app_settings":"key"}
_ID_TABLES={"users","audit_log","agent_runs","patches","commands","subscriptions","workspace_snapshots","quiz_sessions","shares","payments","auth_tokens","analytics_events","support_tickets"}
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
_tls=threading.local()
def _pg_post(payload):
    """Persistent HTTPS connection (per thread): har query par naya TLS
    handshake nahi. Stale connection par ek baar fresh retry."""
    body=json.dumps(payload).encode()
    host=urllib.parse.urlsplit(DATABASE_URL).hostname
    headers={"Content-Type":"application/json","Neon-Connection-String":DATABASE_URL}
    for attempt in (1,2,3,4):
        conn=getattr(_tls,"conn",None)
        if conn is None:
            conn=http.client.HTTPSConnection(host,timeout=30,
                context=ssl.create_default_context())
            _tls.conn=conn
        try:
            conn.request("POST","/sql",body=body,headers=headers)
            resp=conn.getresponse(); raw=resp.read()
            if resp.status>=400:
                msg=raw.decode(errors='replace')
                # Neon free compute connection limit: retryable errors par
                # chhota backoff retry (error ko safalta mein badalta hai)
                if resp.status>=500 and attempt<4 and any(k in msg for k in
                        ("Too many connections","server_login","Cannot allocate memory","retryable")):
                    time.sleep(0.15*attempt+random.random()*0.25)
                    continue
                raise RuntimeError(f"postgres error {resp.status}: {msg[:300]}")
            return json.loads(raw) if raw else {}
        except (http.client.HTTPException,OSError):
            try: conn.close()
            except Exception: pass
            _tls.conn=None
            # Non-idempotent query dobara chalane se double charge ho
            # sakta hai. Sirf pehli koshish par stale connection ka
            # retry (request server tak gayi hi nahi thi aam taur par),
            # uske baad error upar — caller faisla karega.
            if attempt>1: raise
def _fix_rows(rows):
    for r in rows:  # Neon HTTP numbers ko string bhejta hai
        for k,v in list(r.items()):
            if isinstance(v,str) and k in ("id","patch_id","n","count","user_id","is_admin","auto_theme","version","revoked","views","size","token_version","email_verified","cancel_at_end"):
                try: r[k]=int(v)
                except ValueError: pass
    return rows
def _pg(sql,args=()):
    d=_pg_post({"query":_translate(sql),"params":list(args)})
    return _fix_rows(d.get("rows",[]))
def execute_many(statements):
    """Kai statements ek hi Neon HTTP call (transaction) mein.
    statements: [(sql,args),...] -> har statement ke rows ki list.
    Batch format fail ho to sequential fallback (statements idempotent/
    independent hone chahiye jahan ye use ho)."""
    if not statements: return []
    if is_pg():
        try:
            d=_pg_post({"queries":[{"query":_translate(s),"params":list(a)}
                                   for s,a in statements]})
            results=d.get("results")
            if isinstance(results,list) and len(results)==len(statements):
                return [_fix_rows(r.get("rows",[])) for r in results]
            raise RuntimeError("batch response shape unexpected")
        except Exception as e:
            # Connection-limit error par sequential fallback load dugna
            # kar dega — woh mat karo, error upar jaane do.
            if "batch response shape" not in str(e):
                raise  # batch aadha laga ho to dobara chalana khatarnak hai
            return [_pg(s,a) for s,a in statements]
    out=[]
    with _lock, conn() as c:
        for s,a in statements:
            cur=c.execute(s,a)
            out.append([dict(r) for r in cur.fetchall()] if cur.description else [])
        c.commit()
    return out
def conn():
    _paths.ensure_data_dir()
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)),exist_ok=True)
    c=sqlite3.connect(DB_PATH); c.row_factory=sqlite3.Row; return c
def _table_columns():
    """TABLES se (table, column, type-def) ki list — purane DB mein
    naye column jodne (migration) ke liye. CREATE TABLE IF NOT EXISTS
    purani table mein naya column NAHI jodta; yahi galti live par
    users.plan_expires_at gayab rehne aur Admin Panel ke
    "internal error" ki wajah thi (2026-12-27)."""
    out=[]
    for stmt in TABLES.split(";"):
        stmt=stmt.strip()
        if not stmt: continue
        m=re.match(r"(\w+)\((.*)\)",stmt,re.S)
        if not m: continue
        table,cols=m.group(1),m.group(2)
        parts=[];depth=0;cur=""
        for ch in cols:
            if ch=="(": depth+=1
            elif ch==")": depth-=1
            if ch=="," and depth==0: parts.append(cur);cur=""
            else: cur+=ch
        parts.append(cur)
        for p in parts:
            p=p.strip()
            if not p or p.upper().startswith(("PRIMARY","UNIQUE","FOREIGN","CHECK")):
                continue
            bits=p.split(None,1)
            if len(bits)<2 or "{pk}" in bits[1]: continue
            out.append((table,bits[0],bits[1].replace("{{","{").replace("}}","}")))
    return out
def _column_type(typedef,pg):
    t=typedef.replace("{ts}","TIMESTAMPTZ DEFAULT now()" if pg
                        else "TEXT DEFAULT CURRENT_TIMESTAMP")
    if pg: t=t.replace("REAL","DOUBLE PRECISION")
    # Purani table mein column jodte waqt UNIQUE/NOT NULL/PRIMARY KEY
    # nahi lag sakta (rows pehle se hain) — sirf type + DEFAULT rakho.
    t=re.sub(r"\bUNIQUE\b","",t,flags=re.I)
    t=re.sub(r"\bNOT\s+NULL\b","",t,flags=re.I)
    t=re.sub(r"\bPRIMARY\s+KEY\b","",t,flags=re.I)
    return re.sub(r"\s+"," ",t).strip()
def _pg_add_column_statements():
    return [f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {c} {_column_type(d,True)}"
            for t,c,d in _table_columns()]
_initialized=False
def init_db(force=False):
    global _initialized
    if _initialized and not force: return
    with _lock:
        if _initialized and not force: return
        if is_pg():
            stmts=[(s,()) for s in _schema(True)]
            stmts+= [
                     ("CREATE INDEX IF NOT EXISTS idx_agent_runs_user_time ON agent_runs(user_id,created_at)",()),
                     ("CREATE INDEX IF NOT EXISTS idx_patches_user_status ON patches(user_id,status)",()),
                     ("CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_log(user_id,id)",())]
            execute_many(stmts)  # cold start: ~19 calls -> 1
            # Column migration TABLES badalne par ek baar: purani tables
            # mein TABLES ke saare column pakke karo. Version TABLES ke
            # hash se banta hai, taaki naya column jodte hi migration
            # khud dobara chal jaye (version bump bhoolne ki galti na ho).
            import hashlib
            want=int(hashlib.sha256(TABLES.encode()).hexdigest()[:6],16)
            row=one("SELECT 1 AS ok FROM schema_migrations WHERE version=?",(want,))
            if not row:
                execute_many([(s,()) for s in _pg_add_column_statements()]+
                             [("INSERT INTO schema_migrations(version) VALUES(?) ON CONFLICT DO NOTHING",(want,))])
            _initialized=True
            return
        with conn() as c:
            for stmt in _schema(False): c.execute(stmt)
            for table,col,typedef in _table_columns():
                cols=[r[1] for r in c.execute(f"PRAGMA table_info({table})")]
                if cols and col not in cols:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {_column_type(typedef,False)}")
            c.execute("INSERT OR IGNORE INTO schema_migrations(version) VALUES(1)")
        _initialized=True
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
def execute_returning(sql,args=()):
    """INSERT/UPDATE ... RETURNING ke rows, dono DB par commit ke saath.
    Atomic claim/reservation ke liye (parallel race band karne ko)."""
    if is_pg(): return _pg(sql,args)
    with _lock, conn() as c:
        cur=c.execute(sql,args)
        rows=[dict(r) for r in cur.fetchall()] if cur.description else []
        c.commit(); return rows
_SECRET_RE=None
def audit(user_id,action,detail=""):
    global _SECRET_RE
    if _SECRET_RE is None:
        import re as _re
        _SECRET_RE=_re.compile(r"(sk-[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{16,}|AKIA[A-Z0-9]{16}|AQ\.[A-Za-z0-9_-]{16,})")
    detail=_SECRET_RE.sub("[secret chhupaya]",str(detail))
    execute("INSERT INTO audit_log(user_id,action,detail) VALUES(?,?,?)",(user_id,action,detail[:500]))
