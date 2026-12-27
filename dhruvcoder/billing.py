import base64, hashlib, hmac, json, os, time, urllib.request
from . import credits, db, security

# Price affordable + profitable: humari key wale plan mein worst-case
# kharcha ~Rs.1.10/credit hai, isliye monthly credit cap hai.
# DeepSeek+Qwen hybrid: ~Rs.0.33-0.62/credit. Standard 100cr, Pro 300cr,
# Team 1000cr — har plan munafe mein rehta hai.
PLANS={
 "free":{"name":"Free","price_inr":0,"agents":6,"runs_per_day":20,
  "error_fix_per_day":10,"quiz_questions":5,
  "credits_per_month":0,"credits_per_day":0,"api_key_included":False,
  "api_line":"🎁 Bina key roz 5 project free (Druscodar Free API) — ya apna local model / apni API key",
  "features":["1 workspace","4 free project templates","Viva quiz: 5 sawal",
   "Error-fix: roz 10 (apni key/demo par)","Project share link + ek-click 🌐 Live link (bina login khule)",
   "🎁 Bina key roz 5 project free — Druscodar Free API (roz 5 pipeline)",
   "Apni API key / local model par roz 20 runs","Community support"]},
 "standard":{"name":"Standard","price_inr":149,"agents":6,"runs_per_day":15,
  "error_fix_per_day":60,"quiz_questions":12,
  "credits_per_month":100,"credits_per_day":15,"api_key_included":True,
  "api_line":"✅ API hum denge — key daalne ka jhanjhat nahi",
  "highlight":"Key nahi hai / jhanjhat nahi chahiye? Yehi lo — bina key seedha code banao",
  "features":["✅ API hum denge — kuch daalna nahi, seedha code banao",
   "🪙 Example: 100 credits = 100 project pipeline, ya 400 error-fix/quiz, ya mila-jula",
   "Kiske liye: jiske paas API key nahi hai ya key ka jhanjhat nahi chahiye",
   "Mahine ke 100 credits (roz zyada se zyada 15) — pipeline 1 credit, error-fix/quiz 0.25 credit",
   "Saare 11 project templates","Viva quiz: poora 12 sawal",
   "3 workspace","Project share link + ek-click 🌐 Live link",
   "Lesson-style samjhais har code ke saath"]},
 "pro":{"name":"Pro","price_inr":399,"agents":6,"runs_per_day":40,
  "error_fix_per_day":160,"quiz_questions":12,
  "credits_per_month":300,"credits_per_day":40,"api_key_included":True,
  "api_line":"✅ API hum denge — key daalne ka jhanjhat nahi",
  "features":["✅ API hum denge — bina key daale code banao",
   "Mahine ke 300 credits (pipeline 1, error-fix/quiz 0.25) (roz zyada se zyada 40)",
   "Unlimited workspaces","Poori template gallery (11 templates)",
   "Multi-file project (HTML+CSS+JS alag files)",
   "Viva quiz: poora 12 sawal","Project zip download",
   "Assignment report PDF (college format)",
   "Model hum set karte hain — key/model chunne ka jhanjhat nahi",
   "Checkpoint/rollback","Priority support"]},
 "team":{"name":"Team","price_inr":1199,"agents":6,"runs_per_day":120,
  "error_fix_per_day":480,"quiz_questions":12,
  "credits_per_month":1000,"credits_per_day":120,"api_key_included":True,
  "api_line":"✅ API hum denge — key daalne ka jhanjhat nahi",
  "features":["✅ API hum denge — poori team bina key daale chalaye",
   "Mahine ke 1000 credits (pipeline 1, error-fix/quiz 0.25) (roz zyada se zyada 120)",
   "Team workspaces","Poori template gallery",
   "Multi-file project (HTML+CSS+JS alag files)",
   "Viva quiz: poora 12 sawal","Project zip download",
   "Assignment report PDF","Admin metrics","Audit log","SSO roadmap"]},
 "pro_byo":{"name":"Pro (Apni Key)","price_inr":99,"agents":6,"runs_per_day":500,
  "error_fix_per_day":200,"quiz_questions":12,
  "credits_per_month":0,"credits_per_day":0,"api_key_included":False,
  "api_line":"🔑 Sirf unke liye jinke paas pehle se apni API key ya Ollama hai — key nahi hai to Standard ₹149 lo",
  "features":["🔑 Apna local model (Ollama) ya apni API key lagao — kharcha tumhara, isliye sasta",
   "Kiske liye: jiske paas pehle se key/Ollama hai aur zyada chalana hai. Key nahi hai to ye mat lo — Standard ₹149 (API hum denge) sahi rahega",
   "Pro ke saare features","Credit limit nahi (fair-use: roz 500 runs)",
   "Unlimited workspaces","Poori template gallery (11 templates)",
   "Multi-file project (HTML+CSS+JS alag files)","Viva quiz: poora 12 sawal",
   "Project zip download","Assignment report PDF (college format)",
   "Checkpoint/rollback","Priority support"]},
 "team_byo":{"name":"Team (Apni Key)","price_inr":399,"agents":6,"runs_per_day":2000,
  "error_fix_per_day":1000,"quiz_questions":12,
  "credits_per_month":0,"credits_per_day":0,"api_key_included":False,
  "api_line":"Apna local model ya apni API key lagao",
  "features":["🔑 Apna local model ya apni API key lagao — kharcha tumhara, isliye sasta",
   "Team ke saare features","Credit limit nahi (fair-use: roz 2000 runs)",
   "Team workspaces","Poori template gallery",
   "Multi-file project (HTML+CSS+JS alag files)","Viva quiz: poora 12 sawal",
   "Project zip download","Assignment report PDF","Admin metrics",
   "Audit log","SSO roadmap"]},
}

PLAN_DAYS = 30

def razorpay_configured():
    return bool(os.environ.get("RAZORPAY_KEY_ID")
                and os.environ.get("RAZORPAY_KEY_SECRET"))

def activate_plan(user_id, plan, source="payment", days=PLAN_DAYS):
    """Plan 30 din ke liye activate + credits reset. Idempotent caller
    payment status se rakhta hai (webhook dobara aaye to dobara nahi)."""
    expires = time.time() + days * 86400 if plan != "free" else None
    db.execute("UPDATE users SET plan=?,plan_expires_at=? WHERE id=?",
               (plan, expires, user_id))
    db.execute("INSERT INTO subscriptions(user_id,plan,status,provider,provider_ref)"
               " VALUES(?,?,?,?,?)",
               (user_id, plan, "active", source, f"{source}-{user_id}-{plan}"))
    credits.reset_period(user_id, plan)
    db.audit(user_id, "plan_activated", f"{plan} via {source}")
    return {"plan": plan, "plan_expires_at": expires,
            "credits": credits.balance(user_id, plan)}

def effective_plan(user):
    """Expire ho gaya paid plan -> Free par wapas (lazy, har request par).
    Return (plan, expired_plan_or_None)."""
    plan = credits.plan_of(user)
    exp = (user or {}).get("plan_expires_at")
    if plan != "free" and exp and float(exp) < time.time():
        db.execute("UPDATE users SET plan='free',plan_expires_at=NULL WHERE id=?",
                   (user["id"],))
        db.audit(user["id"], "plan_expired", plan)
        return "free", plan
    return plan, None

def _razorpay_order(user_id, plan, amount_inr):
    key = os.environ["RAZORPAY_KEY_ID"]; secret = os.environ["RAZORPAY_KEY_SECRET"]
    payload = {"amount": amount_inr * 100, "currency": "INR",
               "receipt": f"druscodar-{user_id}-{plan}-{int(time.time())}",
               "notes": {"user_id": str(user_id), "plan": plan}}
    req = urllib.request.Request(
        "https://api.razorpay.com/v1/orders",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Basic " + base64.b64encode(
                     f"{key}:{secret}".encode()).decode()})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def checkout(user_id, plan, auto_renew=False):
    if plan not in PLANS: raise ValueError("Plan galat hai — pricing se sahi plan chuno")
    amount = PLANS[plan]["price_inr"]
    if plan == "free":
        # Free par Choose dabana error nahi hai — pehle se Free ho.
        return {"plan": "free", "mode": "free", "amount_inr": 0,
                "note": "Tum pehle se Free plan par ho — kuch karne ki zaroorat nahi. "
                        "Standard (Rs.149/month, API hum denge) lena ho to woh chuno."}
    if auto_renew:
        return subscribe(user_id, plan)
    if (os.environ.get("DHRUVCODER_DEMO_BILLING") == "1" and not security.is_hosted()):
        out = activate_plan(user_id, plan, source="demo")
        return {"plan": plan, "mode": "demo", "amount_inr": amount,
                "note": "Demo mode: plan activate ho gaya (30 din).", **out}
    if not razorpay_configured():
        # Bina keys ke plan kabhi activate nahi hoga.
        return {"plan": plan, "mode": "unpaid", "amount_inr": amount,
                "note": "💳 Payment abhi setup ho raha hai — Razorpay jald "
                        "chalega. Tab tak Free plan chalao; bina payment "
                        "plan activate nahi hoga."}
    # Double-click / dobara try par wahi taaza order reuse — do order nahi.
    import datetime as _dt
    _since = (_dt.datetime.now(_dt.timezone.utc)
              - _dt.timedelta(minutes=30)).strftime(
                  "%Y-%m-%d %H:%M:%S+00:00" if db.is_pg()
                  else "%Y-%m-%d %H:%M:%S")
    recent = db.one(
        "SELECT id,razorpay_order_id FROM payments WHERE user_id=? "
        "AND plan=? AND amount_inr=? AND status='created' "
        "AND razorpay_order_id IS NOT NULL AND created_at>=? "
        "ORDER BY id DESC LIMIT 1", (user_id, plan, amount, _since))
    if recent:
        return {"plan": plan, "mode": "razorpay", "amount_inr": amount,
                "payment_id": recent["id"],
                "order_id": recent["razorpay_order_id"],
                "key_id": os.environ["RAZORPAY_KEY_ID"], "reused": True,
                "note": "Wahi order khul raha hai jo abhi bana tha — "
                        "do baar paisa nahi katega."}
    try:
        order = _razorpay_order(user_id, plan, amount)
    except Exception:
        raise ValueError("Payment shuru nahi ho paya — thodi der baad dobara try karo, paisa nahi kata hai")
    pid = db.execute(
        "INSERT INTO payments(user_id,plan,amount_inr,status,razorpay_order_id)"
        " VALUES(?,?,?,'created',?)", (user_id, plan, amount, order["id"]))
    db.audit(user_id, "checkout_started", f"{plan} order {order['id']}")
    return {"plan": plan, "mode": "razorpay", "amount_inr": amount,
            "payment_id": pid, "order_id": order["id"],
            "key_id": os.environ["RAZORPAY_KEY_ID"],
            "note": "Razorpay par payment karo — success par plan apne aap "
                    "activate ho jayega (30 din)."}

def _mark_paid_and_activate(order_id, payment_id, source):
    row = db.one("SELECT * FROM payments WHERE razorpay_order_id=?", (order_id,))
    if not row:
        return None
    if row["status"] == "paid":
        return {"already": True, "plan": row["plan"]}  # webhook dobara = no-op
    if row["status"] != "created":
        # Refunded/failed payment replay karke plan muft wapas nahi milega
        db.audit(row["user_id"], "payment_replay_blocked",
                 f"order {order_id} status {row['status']}")
        return None
    # Atomic claim: sirf 'created' se 'paid' — verify + webhook parallel
    # aayein to activation ek hi baar, refund ke baad kabhi nahi
    claimed = db.execute_returning(
        "UPDATE payments SET status='paid',razorpay_payment_id=?,paid_at=?"
        " WHERE id=? AND status='created' RETURNING id",
        (payment_id, time.time(), row["id"]))
    if not claimed:
        return {"already": True, "plan": row["plan"]}
    if not row.get("invoice_no"):
        db.execute("UPDATE payments SET invoice_no=? WHERE id=?",
                   (f"DC-{time.strftime('%Y')}-{int(row['id']):06d}", row["id"]))
    out = activate_plan(row["user_id"], row["plan"], source=source)
    db.audit(row["user_id"], "payment_success",
             f"{row['plan']} Rs.{row['amount_inr']} via {source}")
    return out

def verify_payment(user_id, order_id, payment_id, signature):
    secret = os.environ.get("RAZORPAY_KEY_SECRET") or ""
    if not secret:
        raise ValueError("Payment abhi setup ho raha hai")
    expect = hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(),
                      hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expect, str(signature or "")):
        db.audit(user_id, "payment_verify_failed", str(order_id)[:80])
        raise ValueError("Payment verify nahi hua — signature galat hai")
    row = db.one("SELECT * FROM payments WHERE razorpay_order_id=?", (order_id,))
    if not row or row["user_id"] != user_id:
        raise ValueError("Ye order tumhara nahi hai")
    return _mark_paid_and_activate(order_id, payment_id, "razorpay")

def handle_webhook(raw_body, signature):
    secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET") or ""
    if not secret:
        raise ValueError("Webhook setup nahi hai")
    expect = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expect, str(signature or "")):
        raise ValueError("Webhook signature galat hai")
    event = json.loads(raw_body or b"{}")
    if not isinstance(event, dict):
        raise ValueError("Webhook data galat hai")
    kind = event.get("event", "")
    payload = event.get("payload") or {}
    entity = ((payload.get("payment") or {}).get("entity")) or {}
    if kind in ("payment.captured", "order.paid") and entity.get("order_id"):
        row = db.one("SELECT amount_inr FROM payments WHERE razorpay_order_id=?",
                     (entity["order_id"],))
        if row and entity.get("amount") is not None and (
                int(entity["amount"]) != int(row["amount_inr"]) * 100
                or str(entity.get("currency") or "INR") != "INR"):
            db.audit(0, "webhook_amount_mismatch", str(entity["order_id"])[:80])
            return {"ok": True, "event": kind, "activated": False}
        out = _mark_paid_and_activate(entity["order_id"], entity.get("id", ""),
                                      "razorpay_webhook")
        return {"ok": True, "event": kind, "activated": bool(out)}
    if kind in ("refund.processed", "refund.created", "payment.refunded"):
        ref = ((payload.get("refund") or {}).get("entity")) or {}
        pay_id = ref.get("payment_id") or entity.get("id")
        row = db.one("SELECT * FROM payments WHERE razorpay_payment_id=?",
                     (pay_id,))
        if row and row["status"] != "refunded":
            db.execute("UPDATE payments SET status='refunded',refund_id=?,"
                       "refunded_at=? WHERE id=?",
                       (ref.get("id", ""), time.time(), row["id"]))
            _downgrade_after_refund(row["user_id"], row["plan"])
        return {"ok": True, "event": kind, "activated": False}
    if kind in ("subscription.charged", "subscription.activated"):
        sub = ((payload.get("subscription") or {}).get("entity")) or {}
        row = db.one("SELECT * FROM subscriptions WHERE provider_sub_id=?",
                     (sub.get("id", ""),))
        if row and entity.get("id"):
            _activate_subscription(row, entity["id"], "razorpay_webhook")
            return {"ok": True, "event": kind, "activated": True}
        return {"ok": True, "event": kind, "activated": False}
    if kind in ("subscription.cancelled", "subscription.completed",
                "subscription.halted"):
        sub = ((payload.get("subscription") or {}).get("entity")) or {}
        db.execute("UPDATE subscriptions SET status=? WHERE provider_sub_id=?",
                   (kind.split(".")[1], sub.get("id", "")))
        return {"ok": True, "event": kind, "activated": False}
    return {"ok": True, "event": kind, "activated": False}

# ---------------- Refund + Auto-renew (Razorpay Subscriptions) ----------------
# Keys na hon to saaf setup message; maujooda one-time flow jyon ka tyon.
def _razorpay_api(method, path, payload=None):
    key = os.environ["RAZORPAY_KEY_ID"]; secret = os.environ["RAZORPAY_KEY_SECRET"]
    req = urllib.request.Request(
        "https://api.razorpay.com" + path, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json",
                 "Authorization": "Basic " + base64.b64encode(
                     f"{key}:{secret}".encode()).decode()})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def _downgrade_after_refund(user_id, plan):
    u = db.one("SELECT plan FROM users WHERE id=?", (user_id,))
    if u and u["plan"] == plan:
        db.execute("UPDATE users SET plan='free',plan_expires_at=NULL WHERE id=?",
                   (user_id,))
        db.execute("UPDATE subscriptions SET status='refunded'"
                   " WHERE user_id=? AND plan=? AND status='active'",
                   (user_id, plan))
    db.audit(user_id, "plan_refunded", plan)


def refund_payment(payment_id, admin_id):
    """Admin refund: Razorpay se paisa wapas, plan/credits band.
    Ek hi baar hoga — status atomic claim se bandha hai."""
    row = db.one("SELECT * FROM payments WHERE id=?", (payment_id,))
    if not row:
        raise ValueError("Payment nahi mila")
    if row["status"] == "refunded":
        raise ValueError("Ye payment pehle hi refund ho chuka hai")
    if row["status"] != "paid":
        raise ValueError("Sirf paid payment ka refund hota hai "
                         f"(abhi status: {row['status']})")
    if not razorpay_configured() or not row.get("razorpay_payment_id"):
        raise ValueError("Refund abhi setup ho raha hai — Razorpay keys "
                         "lagne ke baad yahi se refund hoga")
    claimed = db.execute_returning(
        "UPDATE payments SET status='refund_pending' WHERE id=? AND status='paid'"
        " RETURNING id", (payment_id,))
    if not claimed:
        raise ValueError("Refund pehle se chal raha hai ya ho chuka hai")
    try:
        out = _razorpay_api(
            "POST", f"/v1/payments/{row['razorpay_payment_id']}/refund",
            {"amount": int(row["amount_inr"]) * 100,
             "notes": {"payment_id": str(payment_id), "plan": row["plan"]}})
    except Exception:
        db.execute("UPDATE payments SET status='paid' WHERE id=?", (payment_id,))
        raise ValueError("Razorpay refund fail ho gaya — paisa nahi gaya, "
                         "thodi der baad dobara try karo")
    db.execute("UPDATE payments SET status='refunded',refund_id=?,refunded_at=?"
               " WHERE id=?", (out.get("id", ""), time.time(), payment_id))
    _downgrade_after_refund(row["user_id"], row["plan"])
    db.audit(admin_id, "admin_refund",
             f"payment {payment_id} Rs.{row['amount_inr']}")
    return {"ok": True, "payment_id": payment_id, "status": "refunded",
            "refund_id": out.get("id", ""),
            "note": "✅ Refund ho gaya — paisa customer ke account mein "
                    "5-7 kaam ke din mein aayega, plan band ho gaya"}


def _razorpay_plan_id(plan):
    """Env mein plan id ho to wahi, warna API se bana kar DB mein rakho."""
    try:
        mapping = json.loads(os.environ.get("RAZORPAY_PLAN_IDS") or "{}")
    except Exception:
        mapping = {}
    if mapping.get(plan):
        return mapping[plan]
    row = db.one("SELECT value FROM app_settings WHERE key=?",
                 (f"razorpay_plan_{plan}",))
    if row and row["value"]:
        return row["value"]
    out = _razorpay_api("POST", "/v1/plans", {
        "period": "monthly", "interval": 1,
        "item": {"name": f"Druscodar AI {PLANS[plan]['name']}",
                 "amount": PLANS[plan]["price_inr"] * 100,
                 "currency": "INR",
                 "description": f"{PLANS[plan]['name']} plan — har mahine auto-renew"}})
    pid = out["id"]
    db.execute("INSERT INTO app_settings(key,value) VALUES(?,?)"
               " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (f"razorpay_plan_{plan}", pid))
    return pid


def subscribe(user_id, plan):
    """Auto-renew shuru karo. Keys na hon to one-time wala setup message."""
    if plan not in PLANS or plan == "free":
        raise ValueError("Auto-renew ke liye paid plan chuno")
    amount = PLANS[plan]["price_inr"]
    if (os.environ.get("DHRUVCODER_DEMO_BILLING") == "1" and not security.is_hosted()):
        out = activate_plan(user_id, plan, source="demo_subscription")
        return {"plan": plan, "mode": "demo", "amount_inr": amount,
                "auto_renew": True,
                "note": "Demo mode: auto-renew plan activate ho gaya.", **out}
    if not razorpay_configured():
        return {"plan": plan, "mode": "unpaid", "amount_inr": amount,
                "auto_renew": True,
                "note": "💳 Payment abhi setup ho raha hai — Razorpay keys "
                        "lagte hi auto-renew bhi chalega. Tab tak Free "
                        "plan chalao; bina payment plan activate nahi hoga."}
    import datetime as _dt
    _since = (_dt.datetime.now(_dt.timezone.utc)
              - _dt.timedelta(minutes=30)).strftime(
                  "%Y-%m-%d %H:%M:%S+00:00" if db.is_pg()
                  else "%Y-%m-%d %H:%M:%S")
    recent = db.one(
        "SELECT provider_sub_id FROM subscriptions WHERE user_id=? "
        "AND plan=? AND status='created' AND provider='razorpay_subscription' "
        "AND created_at>=? ORDER BY id DESC LIMIT 1",
        (user_id, plan, _since))
    if recent and recent.get("provider_sub_id"):
        return {"plan": plan, "mode": "razorpay_subscription",
                "amount_inr": amount, "auto_renew": True,
                "subscription_id": recent["provider_sub_id"],
                "key_id": os.environ["RAZORPAY_KEY_ID"], "reused": True,
                "note": "Wahi auto-renew khul raha hai jo abhi bana tha."}
    try:
        sub = _razorpay_api("POST", "/v1/subscriptions", {
            "plan_id": _razorpay_plan_id(plan), "total_count": 12,
            "customer_notify": 1,
            "notes": {"user_id": str(user_id), "plan": plan}})
    except Exception:
        raise ValueError("Auto-renew shuru nahi ho paya — thodi der baad "
                         "dobara try karo, paisa nahi kata hai")
    db.execute("INSERT INTO subscriptions(user_id,plan,status,provider,"
               "provider_ref,provider_sub_id) VALUES(?,?,?,?,?,?)",
               (user_id, plan, "created", "razorpay_subscription",
                sub["id"], sub["id"]))
    db.audit(user_id, "subscription_started", f"{plan} {sub['id']}")
    return {"plan": plan, "mode": "razorpay_subscription",
            "amount_inr": amount, "auto_renew": True,
            "subscription_id": sub["id"],
            "key_id": os.environ["RAZORPAY_KEY_ID"],
            "note": "Razorpay par pehla payment karo — fir har mahine "
                    "apne aap renew hoga. Kabhi bhi band kar sakte ho."}


def verify_subscription(user_id, subscription_id, payment_id, signature):
    secret = os.environ.get("RAZORPAY_KEY_SECRET") or ""
    if not secret:
        raise ValueError("Payment abhi setup ho raha hai")
    expect = hmac.new(secret.encode(),
                      f"{payment_id}|{subscription_id}".encode(),
                      hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expect, str(signature or "")):
        db.audit(user_id, "subscription_verify_failed", str(subscription_id)[:80])
        raise ValueError("Payment verify nahi hua — signature galat hai")
    row = db.one("SELECT * FROM subscriptions WHERE provider_sub_id=?",
                 (subscription_id,))
    if not row or row["user_id"] != user_id:
        raise ValueError("Ye subscription tumhara nahi hai")
    return _activate_subscription(row, payment_id, "razorpay_subscription")


def _activate_subscription(row, payment_id, source):
    plan = row["plan"]
    amount = PLANS[plan]["price_inr"]
    # Kisi bhi status ka purana row = ye payment pehle aa chuka hai;
    # refund ke baad replay par naya activation nahi hoga
    existing = db.one("SELECT id FROM payments WHERE razorpay_payment_id=?",
                      (payment_id,))
    if existing:
        return {"already": True, "plan": plan}
    pid = db.execute(
        "INSERT INTO payments(user_id,plan,amount_inr,status,"
        "razorpay_payment_id,subscription_id,paid_at)"
        " VALUES(?,?,?,'paid',?,?,?)",
        (row["user_id"], plan, amount, payment_id,
         row["provider_sub_id"], time.time()))
    db.execute("UPDATE payments SET invoice_no=? WHERE id=?",
               (f"DC-{time.strftime('%Y')}-{int(pid):06d}", pid))
    db.execute("UPDATE subscriptions SET status='active',current_end=?"
               " WHERE id=?", (time.time() + PLAN_DAYS * 86400, row["id"]))
    out = activate_plan(row["user_id"], plan, source=source)
    db.audit(row["user_id"], "subscription_charged",
             f"{plan} Rs.{amount} via {source}")
    return out


def subscription_status(user_id):
    row = db.one("SELECT * FROM subscriptions WHERE user_id=?"
                 " AND provider='razorpay_subscription'"
                 " ORDER BY id DESC LIMIT 1", (user_id,))
    if not row:
        return {"subscription": None,
                "note": "Auto-renew band hai — plan har 30 din mein "
                        "khud lena hota hai"}
    return {"subscription": {
                "plan": row["plan"], "status": row["status"],
                "cancel_at_end": bool(row.get("cancel_at_end")),
                "current_end": row.get("current_end")},
            "note": ("Auto-renew chal raha hai — agla payment apne aap katega"
                     if row["status"] == "active" and not row.get("cancel_at_end")
                     else "Auto-renew band hone wala hai — plan samay par "
                          "khatm ho jayega")}


def cancel_subscription(user_id):
    row = db.one("SELECT * FROM subscriptions WHERE user_id=?"
                 " AND provider='razorpay_subscription' AND status='active'"
                 " ORDER BY id DESC LIMIT 1", (user_id,))
    if not row:
        raise ValueError("Chalta hua auto-renew nahi mila")
    if razorpay_configured():
        try:
            _razorpay_api("POST",
                          f"/v1/subscriptions/{row['provider_sub_id']}/cancel",
                          {"cancel_at_cycle_end": 1})
        except Exception:
            raise ValueError("Auto-renew band nahi ho paya — thodi der "
                             "baad dobara try karo")
    db.execute("UPDATE subscriptions SET cancel_at_end=1 WHERE id=?",
               (row["id"],))
    db.audit(user_id, "subscription_cancelled", row["plan"])
    return {"ok": True,
            "note": "✅ Auto-renew band ho gaya — plan is mahine ke ant "
                    "tak chalega, fir paisa nahi katega"}
