"""Account bharosa wale kaam — sab free upaay se.

Password reset, email verification, support ticket, bill/invoice PDF,
backup download, apna data export/mitana, analytics (apne data se).
Email env se: RESEND_API_KEY (free tier) ya SMTP_* — dono na hon to
saaf setup message, admin reset link bana sakta hai. Koi paid service
lazmi nahi. Token DB mein sirf hash bankar rehta hai, ek baar chalta
hai, samay seema ke saath.
"""
import datetime, hashlib, html, json, os, secrets, smtplib, time
import urllib.request
from email.message import EmailMessage
from . import db, pdfmini, security

RESET_TTL = 3600          # 1 ghanta
VERIFY_TTL = 48 * 3600    # 2 din


def site_url():
    return (os.environ.get("DRUSCODAR_SITE_URL")
            or "https://druscodar-ai.vercel.app").rstrip("/")


def support_email():
    return (os.environ.get("SUPPORT_EMAIL") or "").strip()


# ---------------- Email (free: Resend free tier ya SMTP) ----------------
def mail_configured():
    return bool(os.environ.get("RESEND_API_KEY")
                or os.environ.get("SMTP_HOST"))


def _mail_from():
    return (os.environ.get("MAIL_FROM") or os.environ.get("SMTP_FROM")
            or os.environ.get("SMTP_USER") or "Druscodar AI <onboarding@resend.dev>")


def send_mail(to, subject, text):
    """True = bhej diya. Env na ho ya fail ho to False (crash kabhi nahi)."""
    if not to or not mail_configured():
        return False
    try:
        if os.environ.get("RESEND_API_KEY"):
            req = urllib.request.Request(
                "https://api.resend.com/emails",
                data=json.dumps({"from": _mail_from(), "to": [to],
                                 "subject": subject, "text": text}).encode(),
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer " + os.environ["RESEND_API_KEY"]})
            with urllib.request.urlopen(req, timeout=20) as r:
                return 200 <= r.status < 300
        host = os.environ["SMTP_HOST"]
        port = int(os.environ.get("SMTP_PORT") or 587)
        msg = EmailMessage()
        msg["From"] = _mail_from(); msg["To"] = to; msg["Subject"] = subject
        msg.set_content(text)
        with smtplib.SMTP(host, port, timeout=20) as s:
            if os.environ.get("SMTP_TLS", "1") != "0":
                s.starttls()
            if os.environ.get("SMTP_USER"):
                s.login(os.environ["SMTP_USER"],
                        os.environ.get("SMTP_PASS") or "")
            s.send_message(msg)
        return True
    except Exception:
        return False


# ---------------- Ek-baar wale token (reset / verify) ----------------
def _hash(token):
    return hashlib.sha256(str(token).encode()).hexdigest()


def make_token(user_id, purpose):
    ttl = RESET_TTL if purpose == "reset" else VERIFY_TTL
    token = secrets.token_urlsafe(32)
    # Purane unused token usi kaam ke band — naya link hi chalega
    db.execute("UPDATE auth_tokens SET used_at=? WHERE user_id=? AND purpose=?"
               " AND used_at IS NULL", (time.time(), user_id, purpose))
    db.execute("INSERT INTO auth_tokens(user_id,purpose,token_hash,expires_at)"
               " VALUES(?,?,?,?)",
               (user_id, purpose, _hash(token), time.time() + ttl))
    return token


def claim_token(token, purpose):
    """Atomic ek-baar istemal. Sahi ho to user_id, warna None."""
    if not token or not isinstance(token, str) or len(token) > 200:
        return None
    rows = db.execute_returning(
        "UPDATE auth_tokens SET used_at=? WHERE token_hash=? AND purpose=?"
        " AND used_at IS NULL AND expires_at>? RETURNING user_id",
        (time.time(), _hash(token), purpose, time.time()))
    return int(rows[0]["user_id"]) if rows else None


def send_verify(user_id, email):
    token = make_token(user_id, "verify")
    link = f"{site_url()}/?verify={token}"
    ok = send_mail(email, "Druscodar AI — email verify karo",
                   "Namaste!\n\nDruscodar AI account verify karne ke liye ye "
                   f"link kholo (2 din tak chalega):\n{link}\n\n"
                   "Agar ye account tumne nahi banaya to is email ko "
                   "ignore kar do.\n— Druscodar AI")
    return {"sent": ok, "mail_configured": mail_configured()}


def send_reset(user_id, email):
    token = make_token(user_id, "reset")
    link = f"{site_url()}/?reset={token}"
    ok = send_mail(email, "Druscodar AI — password reset",
                   "Namaste!\n\nPassword badalne ke liye ye link kholo "
                   f"(1 ghante tak chalega, ek hi baar):\n{link}\n\n"
                   "Agar tumne reset nahi maanga to is email ko ignore "
                   "kar do — password wahi rahega.\n— Druscodar AI")
    return {"sent": ok, "mail_configured": mail_configured()}


def admin_reset_link(user_id):
    """Email setup na ho tab admin ye link customer ko khud de de."""
    return f"{site_url()}/?reset={make_token(user_id, 'reset')}"


def verify_email(token):
    uid = claim_token(token, "verify")
    if not uid:
        raise ValueError("Verification link galat hai ya samay khatm ho gaya — "
                         "login karke naya link maang lo")
    db.execute("UPDATE users SET email_verified=1,verified_at=? WHERE id=?",
               (time.time(), uid))
    db.audit(uid, "email_verified", "")
    return {"ok": True, "note": "✅ Email verify ho gaya — ab poori suvidha chalegi"}


def reset_password(token, new_password):
    if not security.password_ok(new_password):
        raise ValueError("Majboot password chahiye (kam se kam 10 character, "
                         "akshar aur number dono)")
    uid = claim_token(token, "reset")
    if not uid:
        raise ValueError("Reset link galat hai ya samay khatm ho gaya — "
                         "dobara 'Password bhool gaye' se naya link maango")
    # Naya password + saare purane login band (chori token bhi)
    db.execute("UPDATE users SET password_hash=?,"
               "token_version=COALESCE(token_version,0)+1 WHERE id=?",
               (security.hash_password(new_password), uid))
    db.audit(uid, "password_reset", "")
    return {"ok": True, "note": "✅ Password badal gaya — naye password se login karo"}


def change_password(user_id, old_password, new_password):
    row = db.one("SELECT password_hash FROM users WHERE id=?", (user_id,))
    if not row or not security.verify_password(old_password or "",
                                               row["password_hash"]):
        raise ValueError("Purana password galat hai")
    if not security.password_ok(new_password):
        raise ValueError("Majboot password chahiye (kam se kam 10 character, "
                         "akshar aur number dono)")
    db.execute("UPDATE users SET password_hash=?,"
               "token_version=COALESCE(token_version,0)+1 WHERE id=?",
               (security.hash_password(new_password), user_id))
    db.audit(user_id, "password_changed", "")
    return {"ok": True,
            "note": "✅ Password badal gaya — suraksha ke liye dobara login karo"}


# ---------------- Bill / invoice ----------------
def _ist(ts):
    tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    return datetime.datetime.fromtimestamp(float(ts), tz).strftime("%d %b %Y")


def invoice_no(payment):
    if payment.get("invoice_no"):
        return payment["invoice_no"]
    year = datetime.datetime.now().year
    return f"DC-{year}-{int(payment['id']):06d}"


def invoice_pdf(payment, email):
    gstin = (os.environ.get("DRUSCODAR_GSTIN") or "").strip()
    biz = (os.environ.get("DRUSCODAR_BUSINESS_NAME") or "Druscodar AI").strip()
    addr = (os.environ.get("DRUSCODAR_BUSINESS_ADDRESS") or "").strip()
    plan = str(payment.get("plan") or "").replace("_byo", " (Apni Key)")
    status = payment.get("status") or ""
    pdf = pdfmini.Pdf("Druscodar AI Bill " + invoice_no(payment))
    pdf.center(biz, size=18, bold=True)
    if addr:
        pdf.center(addr, size=10)
    if gstin:
        pdf.center("GSTIN: " + gstin, size=10)
    pdf.center("Bill / Invoice", size=13, bold=True).rule()
    pdf.para(f"Bill number: {invoice_no(payment)}")
    pdf.para(f"Tareekh: {_ist(payment.get('paid_at') or time.time())}")
    pdf.para(f"Customer: {email}")
    pdf.rule()
    pdf.para(f"Plan: Druscodar AI {plan} plan (30 din)")
    pdf.para(f"Rakam: Rs. {int(payment.get('amount_inr') or 0)}")
    if gstin:
        pdf.para("GST samet (inclusive) — alag se GST nahi joda gaya hai.")
    else:
        pdf.para("GST abhi lagu nahi hai — bill bina GST ke hai.")
    pdf.para(f"Payment status: {status}")
    if payment.get("razorpay_payment_id"):
        pdf.para(f"Payment ID: {payment['razorpay_payment_id']}")
    if status == "refunded":
        pdf.para("Ye rakam refund ho chuki hai.")
    pdf.rule()
    pdf.para("Dhanyavaad! Sawaal ho to website ke Support page se likho.")
    return pdf.build(), f"druscodar-bill-{invoice_no(payment)}.pdf"


# ---------------- Support ticket ----------------
def create_ticket(user_id, email, subject, message):
    subject = str(subject or "").strip()[:160]
    message = str(message or "").strip()[:4000]
    if len(message) < 5:
        raise ValueError("Apna sawaal thoda saaf likho (kam se kam kuch shabd)")
    if not subject:
        subject = "Support sawaal"
    tid = db.execute(
        "INSERT INTO support_tickets(user_id,email,subject,message,status)"
        " VALUES(?,?,?,?,'open')", (user_id, email, subject, message))
    db.audit(user_id or 0, "support_ticket", subject)
    if support_email():
        send_mail(support_email(), f"[Druscodar Support #{tid}] {subject}",
                  f"Customer: {email}\n\n{message}")
    if mail_configured():
        note = ("✅ Sawaal mil gaya — jawab tumhare email par aayega. "
                f"Ticket number: {tid}")
    else:
        note = ("✅ Sawaal mil gaya aur admin ke paas pahunch gaya hai. "
                "Email bhejna abhi setup ho raha hai, isliye jawab email "
                "par nahi aayega — ticket number sambhal kar rakho aur "
                f"Support page se isi number ke saath fir likho. Ticket number: {tid}")
    return {"ok": True, "ticket_id": tid, "note": note,
            "mail_configured": mail_configured()}


# ---------------- Apna data: export + mitana ----------------
_USER_TABLES = ["daily_usage", "sessions", "audit_log", "agent_runs",
                "patches", "commands", "model_settings", "user_prefs",
                "subscriptions", "workspace_files", "workspace_snapshots",
                "quiz_sessions", "shares", "credit_accounts", "cloud_links",
                "cloud_charges", "auth_tokens", "support_tickets"]


def export_my_data(user):
    uid = user["id"]
    files = db.query("SELECT path,content FROM workspace_files WHERE user_id=?",
                     (uid,))
    payments = db.query("SELECT id,plan,amount_inr,status,invoice_no,created_at"
                        " FROM payments WHERE user_id=? ORDER BY id", (uid,))
    return {"email": user["email"], "plan": user.get("plan"),
            "exported_at": _ist(time.time()),
            "files": files, "payments": payments,
            "note": "Ye tumhara data hai. Password/API key ismein kabhi nahi hota."}


def delete_account(user, password, confirm):
    if str(confirm or "").strip().upper() != "DELETE":
        raise ValueError("Pakka karne ke liye DELETE likho")
    row = db.one("SELECT password_hash,is_admin FROM users WHERE id=?",
                 (user["id"],))
    if not row or not security.verify_password(password or "",
                                               row["password_hash"]):
        raise ValueError("Password galat hai — account nahi mita")
    if int(row.get("is_admin") or 0):
        admins = db.one("SELECT COUNT(*) n FROM users WHERE is_admin=1")["n"]
        if int(admins) <= 1:
            raise ValueError("Tum akela admin ho — pehle dusra admin banao, "
                             "warna site bina admin ke reh jayegi")
    uid = user["id"]
    for table in _USER_TABLES:
        try:
            db.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))
        except Exception:
            pass
    # Payment record hisaab-kitab ke liye rehta hai, pehchan mit jati hai
    db.execute("DELETE FROM users WHERE id=?", (uid,))
    return {"ok": True,
            "note": "Account aur tumhara data mit gaya. Payment record "
                    "hisaab ke liye bina naam-email ke rehta hai."}


# ---------------- Backup (admin) ----------------
_BACKUP_SKIP_COLS = {"model_settings": {"api_key_enc"},
                     "cloud_links": {"cloud_token_enc"}}
_BACKUP_TABLES = ["users", "subscriptions", "payments", "credit_accounts",
                  "workspace_files", "workspace_snapshots", "shares",
                  "model_settings", "user_prefs", "audit_log", "agent_runs",
                  "support_tickets", "app_settings"]


def backup_json(admin_id):
    """Poora backup ek JSON file mein. API key/token kabhi nahi jata.
    Password hash jata hai taaki restore par login bache — file ko
    surakshit rakho, kisi ko mat bhejo."""
    out = {"service": "druscodar-ai", "exported_at": _ist(time.time()),
           "note": "Surakshit rakho — ismein password hash hai. "
                   "API key/token ismein nahi hai.", "tables": {},
           "manifest": {}}
    for table in _BACKUP_TABLES:
        # Fail ho to poora backup fail — adhoora backup chup-chaap
        # safal dikhna sabse khatarnak hai.
        total = db.one(f"SELECT COUNT(*) n FROM {table}")["n"]
        if total > 50000:
            raise ValueError(f"Backup ruk gaya: {table} mein {total} rows hain, "
                             "seema 50000 hai — pehle bade backup ka intezaam karo")
        rows = db.query(f"SELECT * FROM {table} LIMIT 50000")
        skip = _BACKUP_SKIP_COLS.get(table, set())
        clean = [{k: (str(v) if not isinstance(v, (str, int, float, type(None)))
                      else v) for k, v in r.items() if k not in skip}
                 for r in rows]
        out["tables"][table] = clean
        digest = hashlib.sha256(json.dumps(
            clean, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        out["manifest"][table] = {"rows": len(clean), "sha256": digest}
    db.audit(admin_id, "backup_download", "")
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    return (json.dumps(out, ensure_ascii=False).encode(),
            f"druscodar-backup-{stamp}.json")


# ---------------- Analytics (apne data se, koi paid service nahi) ----------------
def track(event, path, user_id, ip, ua):
    event = str(event or "pageview")[:40]
    path = str(path or "/")[:120]
    if not path.startswith("/"):
        path = "/" + path
    day = datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    ).strftime("%Y-%m-%d")
    visitor = hashlib.sha256(
        f"{ip}|{ua}|{day}".encode()).hexdigest()[:24]
    db.execute("INSERT INTO analytics_events(event,path,visitor_hash,user_id)"
               " VALUES(?,?,?,?)", (event, path, visitor, user_id))
    return {"ok": True}


def _count(sql, args=()):
    row = db.one(sql, args)
    return int(row["n"]) if row and row.get("n") is not None else 0


def analytics():
    now = time.time()
    week = now - 7 * 86400
    users = _count("SELECT COUNT(*) n FROM users")
    paid_users = _count("SELECT COUNT(DISTINCT user_id) n FROM payments"
                        " WHERE status='paid'")
    revenue = db.one("SELECT COALESCE(SUM(amount_inr),0) s FROM payments"
                     " WHERE status='paid'")
    refunded = db.one("SELECT COALESCE(SUM(amount_inr),0) s,COUNT(*) n"
                      " FROM payments WHERE status='refunded'")
    views = views_week = visitors = 0
    top_paths = []
    try:
        views = _count("SELECT COUNT(*) n FROM analytics_events"
                       " WHERE event='pageview'")
        visitors = _count("SELECT COUNT(DISTINCT visitor_hash) n"
                          " FROM analytics_events WHERE event='pageview'")
        top_paths = db.query(
            "SELECT path,COUNT(*) n FROM analytics_events"
            " WHERE event='pageview' GROUP BY path ORDER BY n DESC LIMIT 8")
    except Exception:
        pass
    # created_at TEXT (SQLite) / TIMESTAMPTZ (PG) — 7 din ka hisaab
    # dono par chale isliye tareekh string se tulna
    since = datetime.datetime.fromtimestamp(
        week, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    try:
        new_users_week = _count(
            "SELECT COUNT(*) n FROM users WHERE created_at>=?", (since,))
        runs_week = _count(
            "SELECT COUNT(*) n FROM agent_runs WHERE created_at>=?", (since,))
    except Exception:
        new_users_week = runs_week = 0
    return {
        "users": users, "new_users_7d": new_users_week,
        "verified_users": _count(
            "SELECT COUNT(*) n FROM users WHERE email_verified=1"),
        "paid_users": paid_users,
        "conversion_pct": round(100 * paid_users / users, 1) if users else 0,
        "revenue_inr": int(revenue["s"] or 0) if revenue else 0,
        "refunded_inr": int(refunded["s"] or 0) if refunded else 0,
        "refunds": int(refunded["n"] or 0) if refunded else 0,
        "pageviews": views, "visitors": visitors,
        "agent_runs": _count("SELECT COUNT(*) n FROM agent_runs"),
        "agent_runs_7d": runs_week,
        "open_tickets": _count(
            "SELECT COUNT(*) n FROM support_tickets WHERE status='open'"),
        "plans": db.query("SELECT plan,COUNT(*) n FROM users GROUP BY plan"),
        "top_paths": top_paths,
        "funnel": {"visitors": visitors, "registered": users,
                   "paid": paid_users},
    }


def setup_status():
    """Admin ko ek nazar mein: kya laga hai, kya bacha hai (sirf haan/na)."""
    def has(*names):
        return any((os.environ.get(n) or "").strip() for n in names)
    return {
        "deepseek_key": has("DEEPSEEK_API_KEY"),
        "qwen_key": has("QWEN_API_KEY", "DASHSCOPE_API_KEY"),
        "free_gemini_key": has("DRUSCODAR_FREE_GEMINI_API_KEY"),
        "razorpay_keys": has("RAZORPAY_KEY_ID") and has("RAZORPAY_KEY_SECRET"),
        "razorpay_webhook": has("RAZORPAY_WEBHOOK_SECRET"),
        "email": mail_configured(),
        "support_email": bool(support_email()),
        "gstin": has("DRUSCODAR_GSTIN"),
        "site_url": site_url(),
    }
