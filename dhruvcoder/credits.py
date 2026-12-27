"""Paid plan credits — humari API key par chalne wala hisaab.

Niyam:
- 1 credit = ek poori code pipeline, error-fix/quiz = 0.25 credit.
- Credits 30 din ke period mein milte hain, bache hue aage nahi judte.
- Roz ka cap bhi hai (ek din mein saare credits nahi ud sakte).
- Katauti ek hi atomic UPDATE se hoti hai — do request saath aayein
  to bhi limit se zyada nahi katega.
- Free plan aur apni API key/local model par credit kabhi nahi kat-ta.
- Server ki DeepSeek/Qwen keys sirf env var se aati hai, yahan kabhi log/print
  nahi hoti aur frontend ko kabhi nahi jaati.
"""
import datetime, os, time
from . import db

PAID_PLANS = ("standard", "pro", "team")  # humari API key wale
BYO_PLANS = ("pro_byo", "team_byo")       # apni key/local model wale, saste
ALL_PLANS = ("free",) + PAID_PLANS + BYO_PLANS
# Feature tier: apni-key plan mein wahi features jo humari-key wale mein
TIER = {"free": "free", "standard": "standard", "pro": "pro",
        "team": "team", "pro_byo": "pro", "team_byo": "team"}
# billing.PLANS se mel khaata hai (test se bandha hai)
CREDITS_PER_MONTH = {"standard": 100, "pro": 300, "team": 1000}
CREDITS_PER_DAY = {"standard": 15, "pro": 40, "team": 120}
COSTS = {"pipeline": 1.0, "error_fix": 0.25, "quiz": 0.25}
PERIOD_DAYS = 30

# Hybrid model: coder+explainer DeepSeek Flash (majboot coding),
# baaki agents Qwen3.7 Flash (sabse sasta). Quality coder par bachi
# rehti hai, kharcha karib Rs.0.33-0.62/credit padta hai.
_DEEPSEEK_MODEL = os.environ.get("DRUSCODAR_DEEPSEEK_MODEL", "deepseek-flash")
_QWEN_MODEL = os.environ.get("DRUSCODAR_QWEN_MODEL", "qwen3.7-flash")
_DEEPSEEK_URL = "https://api.deepseek.com/v1"
_QWEN_URL = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
# Token seema pakki: worst case (DeepSeek peak daam, retry samet)
# ek credit ka kharcha karib Rs.0.90 se upar nahi jata. Coder cap
# itna hai ki aam project ka poora code aa jaye, aadha na rahe.
_AGENT_ROUTE = {"coder": ("deepseek", _DEEPSEEK_MODEL, _DEEPSEEK_URL, 3072),
                "explainer": ("deepseek", _DEEPSEEK_MODEL, _DEEPSEEK_URL, 2048),
                "debugger": ("qwen", _QWEN_MODEL, _QWEN_URL, 1024)}
_DEFAULT_ROUTE = ("qwen", _QWEN_MODEL, _QWEN_URL, 512)
RETRY_OUTPUT_CAP = 1536  # coder retry aadhi seema mein
INPUT_CHAR_CAP = 8000    # hosted/free prompt ki upar seema (~2000 token)
MODEL_INFO = {"name": "DeepSeek Flash coding model",
              "detail": "Coder + samjhais: DeepSeek Flash \u00b7 "
                        "baaki agents: Qwen3.7 Flash",
              "coder_model": _DEEPSEEK_MODEL, "lite_model": _QWEN_MODEL}
FALLBACK_MODEL_INFO = {
    "name": "Druscodar API (Gemini Flash-Lite)",
    "detail": "Paid model setup hone tak humari API Gemini Flash-Lite "
              "par chalegi \u2014 credits wahi katega, rukawat nahi hogi",
    "coder_model": "gemini-flash-lite", "lite_model": "gemini-flash-lite",
    "fallback": True}


def paid_fallback_active():
    """DeepSeek/Qwen keys na hon lekin free Gemini key ho to paid
    customer usi par chalega (credits kaat kar) \u2014 paisa dekar
    'setup ho rahi hai' par nahi atkega."""
    return not hosted_key() and bool(free_key())


def model_info():
    return FALLBACK_MODEL_INFO if paid_fallback_active() else MODEL_INFO


class CreditError(Exception):
    def __init__(self, code, msg, extra=None):
        self.code = code; self.msg = msg; self.extra = extra or {}


def plan_of(user):
    p = str((user or {}).get("plan") or "free").lower()
    return p if p in ALL_PLANS else "free"


def tier_of(user):
    return TIER[plan_of(user)]


def _deepseek_key():
    return (os.environ.get("DEEPSEEK_API_KEY") or "").strip()


def _qwen_key():
    return (os.environ.get("QWEN_API_KEY")
            or os.environ.get("DASHSCOPE_API_KEY") or "").strip()


def hosted_key():
    """Dono keys hon tabhi hosted mode taiyaar hai."""
    return _deepseek_key() if (_deepseek_key() and _qwen_key()) else ""


def hosted_settings(agent="coder"):
    """Humari key wale settings (sirf server ke andar rehte hain).
    DeepSeek/Qwen keys na hon to free Gemini key par fallback \u2014
    paid customer atke nahi, credit wahi kat-ta hai."""
    if not hosted_key():
        if free_key():
            out = free_settings()
            out["_paid_fallback"] = True
            out["_hosted_credit"] = True
            return out
        return None
    provider, model, url, cap = _AGENT_ROUTE.get(agent, _DEFAULT_ROUTE)
    key = _deepseek_key() if provider == "deepseek" else _qwen_key()
    return {"provider": provider, "kind": "openai", "model": model,
            "base_url": url, "api_key": key, "max_output_tokens": cap,
            "_hosted_credit": True}


def settings_for_agent(settings, agent):
    """Hosted settings ho to agent ke hisaab se model/cap badlo,
    apni key wale settings jyon ke tyon rakho."""
    if settings and settings.get("_free_api"):
        caps = {"coder": 2048, "explainer": 1536, "debugger": 1024}
        out = dict(settings)
        out["max_output_tokens"] = caps.get(agent, 512)
        return out
    if not settings or not settings.get("_hosted_credit"):
        return settings
    fresh = hosted_settings(agent)
    return fresh if fresh else settings


def _ist_day(now=None):
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    return datetime.datetime.fromtimestamp(
        now if now is not None else time.time(), ist).strftime("%Y-%m-%d")


def _fmt_date(ts):
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    return datetime.datetime.fromtimestamp(ts, ist).strftime("%d %b %Y")


def _ensure_account(user_id, plan, now=None):
    now = time.time() if now is None else now
    end = now + PERIOD_DAYS * 86400
    # Naya account ya period khatm/plan badla -> naya 30-din period.
    # Bache hue credits aage nahi judte, isliye used=0 se shuru.
    db.execute(
        "INSERT OR IGNORE INTO credit_accounts"
        "(user_id,plan,period_start,period_end,used_credits,day_key,used_today)"
        " VALUES(?,?,?,?,0,?,0)",
        (user_id, plan, now, end, _ist_day(now)))
    db.execute(
        "UPDATE credit_accounts SET plan=?,period_start=?,period_end=?,"
        "used_credits=0,day_key=?,used_today=0"
        " WHERE user_id=? AND (period_end<=? OR plan<>?)",
        (plan, now, end, _ist_day(now), user_id, now, plan))
    return db.one("SELECT * FROM credit_accounts WHERE user_id=?", (user_id,))


def reset_period(user_id, plan):
    """Plan kharidne/badlane par naya 30-din period shuru karo."""
    if plan not in PAID_PLANS:
        return None
    now = time.time()
    _ensure_account(user_id, plan, now)
    db.execute(
        "UPDATE credit_accounts SET plan=?,period_start=?,period_end=?,"
        "used_credits=0,day_key=?,used_today=0 WHERE user_id=?",
        (plan, now, now + PERIOD_DAYS * 86400, _ist_day(now), user_id))
    return balance(user_id, plan)


def balance(user_id, plan):
    if plan not in PAID_PLANS:
        return None
    try:
        from . import cloud
        if cloud.is_desktop() and cloud.link_for(user_id):
            return cloud.cached_credits(user_id)
    except Exception:
        pass
    row = _ensure_account(user_id, plan)
    total = CREDITS_PER_MONTH[plan]
    used = float(row["used_credits"] or 0)
    today = float(row["used_today"] or 0) if row["day_key"] == _ist_day() else 0.0
    return {"plan": plan, "credits_total": total,
            "credits_used": round(used, 2),
            "credits_remaining": round(max(0.0, total - used), 2),
            "credits_per_day": CREDITS_PER_DAY[plan],
            "used_today": round(today, 2),
            "remaining_today": round(max(0.0, CREDITS_PER_DAY[plan] - today), 2),
            "period_end": row["period_end"],
            "renews_on": _fmt_date(row["period_end"])}


def charge(user_id, plan, action, now=None):
    """Atomic katauti. Limit paar ho to CreditError, kuch nahi kat-ta."""
    if plan not in PAID_PLANS:
        return None
    if action not in COSTS:
        raise CreditError(400, "action galat hai")
    amount = COSTS[action]
    now = time.time() if now is None else now
    _ensure_account(user_id, plan, now)
    day = _ist_day(now)
    rows = db.query(
        "UPDATE credit_accounts SET used_credits=used_credits+?,"
        " used_today=CASE WHEN day_key=? THEN used_today+? ELSE ? END,"
        " day_key=?"
        " WHERE user_id=? AND plan=? AND period_end>?"
        " AND used_credits+?<=?"
        " AND (CASE WHEN day_key=? THEN used_today ELSE 0 END)+?<=?"
        " RETURNING used_credits,used_today,period_end",
        (amount, day, amount, amount, day, user_id, plan, now,
         amount, CREDITS_PER_MONTH[plan], day, amount,
         CREDITS_PER_DAY[plan]))
    if rows:
        bal = balance(user_id, plan) or {"plan": plan}
        bal["charged"] = amount
        return bal
    bal = balance(user_id, plan)
    if bal["credits_remaining"] < amount:
        raise CreditError(
            429,
            f"🔒 Is mahine ke {bal['credits_total']} credits khatm ho gaye. "
            f"Naye credits {bal['renews_on']} ko milenge. Tab tak apni API key "
            "laga kar chala sakte ho, ya bada plan le sakte ho.",
            {"upgrade": True, "credits": bal, "reason": "month_limit"})
    raise CreditError(
        429,
        f"🔒 Aaj ke {bal['credits_per_day']} credits khatm ho gaye "
        "(roz ka cap hai taaki credits poora mahina chalein). "
        "Kal raat 12 baje (IST) ke baad fir chalega, ya apni API key "
        "laga kar abhi chala sakte ho.",
        {"upgrade": True, "credits": bal, "reason": "day_limit"})


def refund(user_id, plan, action):
    """Service fail ho jaye to credit wapas — customer ka nuksan nahi."""
    if plan not in PAID_PLANS:
        return None
    if action not in COSTS:
        return None
    amount = COSTS[action]
    day = _ist_day()
    db.execute(
        "UPDATE credit_accounts SET"
        # Floor 0: bina charge ke refund se bonus credits nahi bante
        " used_credits=CASE WHEN used_credits>=? THEN used_credits-? ELSE 0 END,"
        " used_today=CASE WHEN day_key=? AND used_today>=?"
        " THEN used_today-? ELSE used_today END"
        " WHERE user_id=?",
        (amount, amount, day, amount, amount, user_id))
    return balance(user_id, plan)


def require_hosted_or_message(plan):
    """Paid user, apni key nahi, humari key bhi setup nahi -> saaf
    message. Chup-chaap demo kabhi nahi chalega paid plan par."""
    if plan in PAID_PLANS and not hosted_key() and not free_key():
        raise CreditError(
            503,
            "🛠️ Humari API service abhi setup ho rahi hai, isliye bina-key "
            "wala mode abhi nahi chal raha. Tab tak Model Setup mein apni "
            "API key ya local model laga kar chala sakte ho — us par "
            "credit nahi katega.",
            {"reason": "hosted_not_configured", "plan": plan})


# --- Druscodar Free API (Free plan) ---
# Dhruv ki free Gemini key server env se chalti hai. Buyer ke teen
# raaste: local model, apni API key, ya ye Free API. Key kabhi
# frontend/customer ko nahi jaati. Quota: per user roz 5 pipeline,
# kul roz seema env se (default 200) — ek banda saara quota na khaye.
FREE_DAILY_PER_USER = 5
_FREE_MODEL = os.environ.get("DRUSCODAR_FREE_MODEL", "gemini-3.1-flash-lite")
FREE_MODEL_INFO = {"name": "Druscodar Free API",
                   "detail": "Gemini Flash-Lite (sasta, theek-thaak model)",
                   "daily_per_user": FREE_DAILY_PER_USER}

def free_key():
    return (os.environ.get("DRUSCODAR_FREE_GEMINI_API_KEY") or "").strip()

def free_daily_total():
    try:
        return max(1, int(os.environ.get("DRUSCODAR_FREE_DAILY_TOTAL", "200")))
    except Exception:
        return 200

def free_settings():
    if not free_key():
        return None
    return {"provider": "gemini", "kind": "gemini", "model": _FREE_MODEL,
            "base_url": "https://generativelanguage.googleapis.com",
            "api_key": free_key(), "max_output_tokens": 2048,
            "_free_api": True}

def free_status(user_id=None):
    used = None
    if user_id:
        from . import security
        row = db.one("SELECT count FROM daily_usage WHERE user_id=? "
                     "AND action='free_api' AND day_key=?",
                     (user_id, security._ist_day_key()))
        used = int(row["count"]) if row else 0
    return {"available": bool(free_key()), "model": FREE_MODEL_INFO,
            "daily_per_user": FREE_DAILY_PER_USER,
            "used_today": used,
            "remaining_today": (max(0, FREE_DAILY_PER_USER - used)
                                if used is not None else None)}

def reserve_free(user_id):
    """Free quota atomic reserve. Khatm ho to saaf CreditError."""
    from . import security
    if security.reserve_daily(user_id, "free_api",
                              FREE_DAILY_PER_USER) is None:
        raise CreditError(
            429,
            "🔒 Aaj ki Druscodar Free API limit khatm ho gayi "
            f"(roz {FREE_DAILY_PER_USER} pipeline free milte hain). "
            "Apni API key ya local model laga kar abhi chala sakte ho, "
            "ya Standard plan le lo — kal raat 12 baje (IST) free "
            "limit fir mil jayegi.",
            {"reason": "free_quota", "upgrade": True})
    if security.reserve_daily(0, "free_api_total",
                              free_daily_total()) is None:
        security.release_daily(user_id, "free_api")
        raise CreditError(
            429,
            "🔒 Aaj ki kul Free API limit khatm ho gayi hai. Apni API "
            "key ya local model laga kar abhi chala sakte ho, ya "
            "Standard plan le lo.",
            {"reason": "free_quota_total", "upgrade": True})
    return free_status(user_id)

def release_free(user_id):
    from . import security
    security.release_daily(user_id, "free_api")
    security.release_daily(0, "free_api_total")
