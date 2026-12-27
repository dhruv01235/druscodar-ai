"""Universal model provider layer: local (Ollama/LM Studio/llama.cpp/Jan/
GPT4All) auto-detection + cloud providers, any model name allowed.
API keys encrypted at rest (HMAC-stream + encrypt-then-MAC, stdlib only),
never returned to browser or logs."""
import base64, hashlib, hmac, ipaddress, json, os, secrets, socket
import urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
from . import db, security

LOCAL_PROVIDERS = [
 {"id":"ollama","name":"Ollama (local)","base_url":"http://127.0.0.1:11434","kind":"ollama",
  "hint":"Laptop par download kiye saare Ollama models apne aap milenge"},
 {"id":"lmstudio","name":"LM Studio (local)","base_url":"http://127.0.0.1:1234/v1","kind":"openai",
  "hint":"LM Studio server on karo, loaded model milega"},
 {"id":"llamacpp","name":"llama.cpp server (local)","base_url":"http://127.0.0.1:8080/v1","kind":"openai",
  "hint":"llama-server chal raha ho to model milega"},
 {"id":"jan","name":"Jan (local)","base_url":"http://127.0.0.1:1337/v1","kind":"openai",
  "hint":"Jan app ka local API server"},
 {"id":"gpt4all","name":"GPT4All (local)","base_url":"http://127.0.0.1:4891/v1","kind":"openai",
  "hint":"GPT4All local server mode"},
 {"id":"textgen","name":"Text Generation WebUI (local)","base_url":"http://127.0.0.1:5000/v1","kind":"openai",
  "hint":"oobabooga OpenAI-compatible API"},
]
CLOUD_PROVIDERS = [
 {"id":"openai","name":"OpenAI","base_url":"https://api.openai.com/v1","kind":"openai",
  "models":["gpt-4o","gpt-4o-mini","gpt-4.1","gpt-4.1-mini","o3-mini","o1"]},
 {"id":"anthropic","name":"Anthropic Claude","base_url":"https://api.anthropic.com","kind":"anthropic",
  "models":["claude-sonnet-4-5","claude-opus-4-1","claude-3-5-haiku-latest","claude-3-5-sonnet-latest"]},
 {"id":"gemini","name":"Google Gemini","base_url":"https://generativelanguage.googleapis.com","kind":"gemini",
  "models":["gemini-2.5-pro","gemini-2.5-flash","gemini-2.5-flash-lite","gemini-2.0-flash"]},
 {"id":"groq","name":"Groq","base_url":"https://api.groq.com/openai/v1","kind":"openai",
  "models":["llama-3.3-70b-versatile","llama-3.1-8b-instant","deepseek-r1-distill-llama-70b","mixtral-8x7b-32768"]},
 {"id":"openrouter","name":"OpenRouter (sab models ek key se)","base_url":"https://openrouter.ai/api/v1","kind":"openai",
  "models":["openai/gpt-4o-mini","anthropic/claude-sonnet-4.5","google/gemini-2.5-flash","meta-llama/llama-3.3-70b-instruct","deepseek/deepseek-chat"]},
 {"id":"together","name":"Together AI","base_url":"https://api.together.xyz/v1","kind":"openai",
  "models":["meta-llama/Llama-3.3-70B-Instruct-Turbo","deepseek-ai/DeepSeek-V3","Qwen/Qwen2.5-Coder-32B-Instruct"]},
 {"id":"mistral","name":"Mistral AI","base_url":"https://api.mistral.ai/v1","kind":"openai",
  "models":["mistral-large-latest","mistral-small-latest","codestral-latest"]},
 {"id":"deepseek","name":"DeepSeek","base_url":"https://api.deepseek.com/v1","kind":"openai",
  "models":["deepseek-flash","deepseek-chat","deepseek-reasoner"]},
 {"id":"qwen","name":"Qwen (Alibaba)","base_url":"https://dashscope-intl.aliyuncs.com/compatible-mode/v1","kind":"openai",
  "models":["qwen3.7-flash","qwen3.8-flash"]},
 {"id":"xai","name":"xAI Grok","base_url":"https://api.x.ai/v1","kind":"openai",
  "models":["grok-4","grok-3","grok-3-mini"]},
 {"id":"azure","name":"Azure OpenAI","base_url":"","kind":"openai","models":[],
  "hint":"Apna Azure endpoint URL + deployment model naam daalo"},
 {"id":"custom","name":"Custom (koi bhi OpenAI-compatible API)","base_url":"","kind":"openai","models":[],
  "hint":"Base URL + API key + model naam — har model chalega"},
]
ALL = {p["id"]: p for p in LOCAL_PROVIDERS + CLOUD_PROVIDERS}

# ---------- secret encryption at rest ----------
def _master_key():
    env = os.environ.get("DHRUVCODER_SECRET") or os.environ.get("SESSION_SECRET")
    if env:
        return hashlib.sha256(env.encode()).digest()
    if security.is_hosted():
        raise RuntimeError("DHRUVCODER_SECRET env set karo (hosted deploy ke liye lazmi)")
    path = os.path.join(os.path.dirname(db.DB_PATH), ".secret")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    try:
        if os.path.exists(path):
            return bytes.fromhex(open(path).read().strip())
    except Exception:
        pass  # corrupt/aadhi file: neeche nayi banegi ya race wala padhega
    key = secrets.token_bytes(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(fd, key.hex().encode()); os.close(fd)
        return key
    except FileExistsError:
        return bytes.fromhex(open(path).read().strip())

def encrypt_secret(plain):
    if not plain: return ""
    key = _master_key(); nonce = secrets.token_bytes(16)
    data = plain.encode(); stream = b""; ctr = 0
    while len(stream) < len(data):
        stream += hmac.new(key, nonce + ctr.to_bytes(4, "big"), hashlib.sha256).digest(); ctr += 1
    cipher = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(key, b"tag" + nonce + cipher, hashlib.sha256).digest()[:16]
    return base64.b64encode(nonce + tag + cipher).decode()

def decrypt_secret(enc):
    if not enc: return ""
    try:
        raw = base64.b64decode(enc); nonce, tag, cipher = raw[:16], raw[16:32], raw[32:]
        key = _master_key()
        expect = hmac.new(key, b"tag" + nonce + cipher, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, expect): return ""
        stream = b""; ctr = 0
        while len(stream) < len(cipher):
            stream += hmac.new(key, nonce + ctr.to_bytes(4, "big"), hashlib.sha256).digest(); ctr += 1
        return bytes(a ^ b for a, b in zip(cipher, stream)).decode()
    except Exception:
        return ""

def mask_key(key):
    if not key: return ""
    return (key[:3] + "…" + key[-2:]) if len(key) > 6 else "•••"

# ---------- SSRF guard ----------
_BLOCKED_HOSTS = {"metadata.google.internal", "metadata", "instance-data"}
def _hosted():
    return security.is_hosted()
def _decode_ip(host):
    try: return ipaddress.ip_address(host)
    except ValueError: pass
    try:
        if host.lower().startswith("0x"): return ipaddress.ip_address(int(host,16))
        if host.isdigit(): return ipaddress.ip_address(int(host))
        parts=host.split(".")
        if len(parts)==4 and all(x.isdigit() for x in parts):
            return ipaddress.ip_address(bytes(int(x,8) if len(x)>1 and x.startswith("0") else int(x) for x in parts))
    except Exception: pass
    return None
_PRIVATE_NETS=[ipaddress.ip_network(n) for n in
    ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","100.64.0.0/10","169.254.0.0/16",
     "127.0.0.0/8","0.0.0.0/8","192.0.0.0/24","192.0.2.0/24","198.51.100.0/24",
     "203.0.113.0/24","224.0.0.0/4","240.0.0.0/4","::1/128","::/128","fc00::/7",
     "fe80::/10","ff00::/8","2001:db8::/32")]
def _unwrap_ip(ip):
    # IPv4-mapped / 6to4 / Teredo IPv6 ke andar chhupa IPv4 nikalo —
    # [::ffff:169.254.169.254] jaisa bypass yahin band hota hai.
    for attr in ("ipv4_mapped","sixtofour","teredo"):
        try:
            inner=getattr(ip,attr,None)
            if inner is not None:
                return inner[1] if attr=="teredo" else inner
        except Exception: pass
    return ip
def _ip_blocked(ip):
    ip=_unwrap_ip(ip)
    # is_private nahi: 198.18/15 (benchmarking) ko bhi private kehta hai
    # aur kuch DNS wahi dete hain. Asal private nets neeche band hain.
    if (ip.is_loopback or ip.is_link_local or ip.is_multicast
            or ip.is_unspecified):
        return True
    return any(ip.version==n.version and ip in n for n in _PRIVATE_NETS)
def validate_base_url(url, allow_local=False):
    u = urlparse(str(url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("Sahi URL daalo, jaise https://api.example.com/v1")
    if u.username or u.password:
        raise ValueError("URL mein username/password allowed nahi hai")
    host = u.hostname.lower()
    if host in _BLOCKED_HOSTS or host.endswith(".internal"):
        raise ValueError("Ye URL allowed nahi hai")
    ip = _decode_ip(host)
    if ip is not None and _unwrap_ip(ip) is not ip:
        raise ValueError("Ye IP allowed nahi hai")  # mapped/6to4 roop kabhi sahi provider nahi
    is_local = host in ("localhost",) or (ip is not None and _unwrap_ip(ip).is_loopback)
    if is_local:
        if not allow_local or _hosted():
            raise ValueError("Local URL sirf local (apne computer) version ke liye hai")
        return url.rstrip("/")
    if u.scheme != "https":
        raise ValueError("Cloud provider ke liye https URL chahiye")
    if ip is not None:
        if _ip_blocked(ip): raise ValueError("Ye IP allowed nahi hai")
        return url.rstrip("/")
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except Exception:
        raise ValueError("Provider host resolve nahi ho raha — URL check karo")
    for info in infos:
        rip = ipaddress.ip_address(info[4][0])
        if _ip_blocked(rip): raise ValueError("Ye URL allowed nahi hai")
    return url.rstrip("/")

# ---------- HTTP helper (mockable in tests) ----------
def _guard_request_url(url):
    """Har asal request se theek pehle dobara jaanch — DNS rebinding
    (validate ke baad IP badal jana) ka khidki chhota karo. Redirect
    pehle se band hai. Local model sirf local version mein."""
    u=urlparse(str(url or ""))
    host=(u.hostname or "").lower()
    if not host or host in _BLOCKED_HOSTS or host.endswith(".internal"):
        raise ValueError("Ye URL allowed nahi hai")
    ip=_decode_ip(host)
    if ip is not None and _unwrap_ip(ip) is not ip:
        raise ValueError("Ye IP allowed nahi hai")
    if host=="localhost" or (ip is not None and _unwrap_ip(ip).is_loopback):
        if _hosted(): raise ValueError("Local URL hosted version par allowed nahi hai")
        return
    if u.scheme!="https":
        raise ValueError("Cloud provider ke liye https URL chahiye")
    if ip is not None:
        if _ip_blocked(ip): raise ValueError("Ye IP allowed nahi hai")
        return
    try:
        infos=socket.getaddrinfo(host,443,proto=socket.IPPROTO_TCP)
    except Exception:
        raise ValueError("Provider host resolve nahi ho raha")
    for info in infos:
        if _ip_blocked(ipaddress.ip_address(info[4][0])):
            raise ValueError("Ye URL allowed nahi hai")
def _http_json(url, payload=None, headers=None, timeout=10):
    _guard_request_url(url)
    req = urllib.request.Request(url,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST" if payload is not None else "GET")
    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*a,**k): return None
    opener=urllib.request.build_opener(_NoRedirect)
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read(5_000_001).decode() or "{}")

def _friendly_error(e, provider_name="provider"):
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (400, 401, 403): return "API key galat lagti hai ya permission nahi hai — key check karke phir try karo."
        if e.code == 404: return "Model ya URL nahi mila — model naam / base URL check karo."
        if e.code == 429: return "Rate limit / quota khatm — thodi der baad try karo ya plan check karo."
        return f"{provider_name} ne error diya (HTTP {e.code})."
    if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError, socket.timeout)):
        return f"{provider_name} se connect nahi ho raha — internet/server check karo."
    return f"Kuch gadbad hui: {type(e).__name__}"

# ---------- local detection ----------
def _probe_local(p):
    try:
        if p["kind"] == "ollama":
            d = _http_json(p["base_url"] + "/api/tags", timeout=2)
            models = [{"name": m.get("name", ""), "size_gb": round((m.get("size") or 0) / 1e9, 1),
                       "family": (m.get("details") or {}).get("family", ""),
                       "params": (m.get("details") or {}).get("parameter_size", "")}
                      for m in d.get("models", []) if m.get("name")]
        else:
            d = _http_json(p["base_url"] + "/models", timeout=2)
            models = [{"name": m.get("id", ""), "size_gb": None, "family": "", "params": ""}
                      for m in d.get("data", []) if m.get("id")]
        return {"provider": p["id"], "name": p["name"], "base_url": p["base_url"],
                "found": True, "models": models}
    except Exception:
        return {"provider": p["id"], "name": p["name"], "base_url": p["base_url"],
                "found": False, "models": []}

def detect_local():
    if _hosted():
        return {"local":[{"provider":p["id"],"name":p["name"],"base_url":p["base_url"],
                          "found":False,"models":[]} for p in LOCAL_PROVIDERS],
                "found_count":0,"servers_found":0,
                "note":"Hosted version server se local model detect nahi kar sakta."}
    with ThreadPoolExecutor(max_workers=len(LOCAL_PROVIDERS)) as ex:
        results = list(ex.map(_probe_local, LOCAL_PROVIDERS))
    return {"local": results,
            "found_count": sum(len(r["models"]) for r in results),
            "servers_found": sum(1 for r in results if r["found"])}

# ---------- provider model list ----------
def fetch_models(provider_id, api_key="", base_url=""):
    if not isinstance(provider_id,str) or not isinstance(api_key,str) or not isinstance(base_url,str):
        raise ValueError("provider, api_key aur base_url text hone chahiye")
    p = ALL.get(provider_id)
    if not p: raise ValueError("Provider nahi mila")
    base = validate_base_url(base_url or p["base_url"],
                             allow_local=p in LOCAL_PROVIDERS)
    try:
        if p["kind"] == "ollama":
            d = _http_json(base + "/api/tags", timeout=5)
            return [m["name"] for m in d.get("models", []) if m.get("name")]
        if p["kind"] == "anthropic":
            d = _http_json(base + "/v1/models",
                           headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"}, timeout=10)
            return [m["id"] for m in d.get("data", []) if m.get("id")]
        if p["kind"] == "gemini":
            d = _http_json(base + "/v1beta/models", headers={"x-goog-api-key": api_key}, timeout=10)
            return [m["name"].replace("models/", "") for m in d.get("models", [])
                    if "generateContent" in (m.get("supportedGenerationMethods") or ["generateContent"])]
        d = _http_json(base + "/models",
                       headers={"Authorization": "Bearer " + api_key} if api_key else {}, timeout=10)
        return [m["id"] for m in d.get("data", []) if m.get("id")]
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(_friendly_error(e, p["name"]))

# ---------- settings storage ----------
def save_settings(user_id, provider_id, model, base_url="", api_key=None):
    if not isinstance(provider_id,str): raise ValueError("provider text hona chahiye")
    if not isinstance(model,str): raise ValueError("model text hona chahiye")
    if not isinstance(base_url,str): raise ValueError("base_url text hona chahiye")
    if api_key is not None and not isinstance(api_key,str): raise ValueError("api_key text hona chahiye")
    p = ALL.get(provider_id)
    if not p: raise ValueError("Provider select karo")
    model = model.strip()
    if not model: raise ValueError("Model select karo ya naam likho")
    if len(model)>120 or ".." in model or model.startswith("/") or any(ord(ch)<32 or ch in "<>?#" for ch in model):
        raise ValueError("Model ka naam galat lag raha hai — sahi model naam likho")
    base = validate_base_url(base_url or p["base_url"], allow_local=p in LOCAL_PROVIDERS)
    existing = db.one("SELECT * FROM model_settings WHERE user_id=?", (user_id,))
    if api_key is None:
        # Purani key sirf tab barkarar jab provider+base_url wahi hon —
        # warna key naye (custom) endpoint par chali jayegi.
        same = existing and existing["provider"] == provider_id and \
            (existing["base_url"] or "").rstrip("/") == base.rstrip("/")
        enc = existing["api_key_enc"] if same else ""
    else:
        enc = encrypt_secret(api_key.strip())
    if p not in LOCAL_PROVIDERS and not enc:
        raise ValueError("API key daalo — bina key cloud model nahi chalega")
    db.execute("INSERT INTO model_settings(user_id,provider,model,base_url,api_key_enc) VALUES(?,?,?,?,?) "
               "ON CONFLICT(user_id) DO UPDATE SET provider=excluded.provider,model=excluded.model,"
               "base_url=excluded.base_url,api_key_enc=excluded.api_key_enc,updated_at=CURRENT_TIMESTAMP",
               (user_id, provider_id, model, base, enc))
    db.audit(user_id, "model_setup", f"{provider_id}:{model}")  # secret kabhi audit mein nahi
    return current_settings(user_id)

def current_settings(user_id):
    row = db.one("SELECT * FROM model_settings WHERE user_id=?", (user_id,))
    if not row: return None
    key = decrypt_secret(row["api_key_enc"])
    return {"provider": row["provider"], "provider_name": ALL.get(row["provider"], {}).get("name", row["provider"]),
            "model": row["model"], "base_url": row["base_url"],
            "api_key_masked": mask_key(key), "has_key": bool(key),
            "is_local": row["provider"] in {p["id"] for p in LOCAL_PROVIDERS}}

def _settings_with_key(user_id):
    row = db.one("SELECT * FROM model_settings WHERE user_id=?", (user_id,))
    if not row: return None
    key = decrypt_secret(row["api_key_enc"])
    local_ids = {p["id"] for p in LOCAL_PROVIDERS}
    if row["provider"] not in local_ids and not key:
        return None  # khaali key wala cloud settings asal mein set nahi hai
    return {"provider": row["provider"], "model": row["model"], "base_url": row["base_url"],
            "api_key": key}

def clear_settings(user_id):
    db.execute("DELETE FROM model_settings WHERE user_id=?", (user_id,))
    db.audit(user_id, "model_setup_cleared", "")

# ---------- universal completion adapter ----------
def build_request(settings, prompt):
    """Return (url, payload, headers) — shape testable without network."""
    p = ALL.get(settings["provider"], {"kind": "openai", "name": settings["provider"]})
    base, model, key = settings["base_url"].rstrip("/"), settings["model"], settings.get("api_key", "")
    if p["kind"] == "ollama":
        return base + "/api/chat", {"model": model, "stream": False,
               "messages": [{"role": "user", "content": prompt}]}, {}
    cap = int(settings.get("max_output_tokens") or 8192)
    if p["kind"] == "anthropic":
        return base + "/v1/messages", {"model": model, "max_tokens": cap,
               "messages": [{"role": "user", "content": prompt}]}, \
               {"x-api-key": key, "anthropic-version": "2023-06-01"}
    if p["kind"] == "gemini":
        from urllib.parse import quote as _q
        return f"{base}/v1beta/models/{_q(model,safe='')}:generateContent", \
               {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": cap}}, {"x-goog-api-key": key}
    return base + "/chat/completions", {"model": model, "max_tokens": cap,
           "messages": [{"role": "user", "content": prompt}]}, \
           ({"Authorization": "Bearer " + key} if key else {})

def parse_response(provider_id, d):
    kind = ALL.get(provider_id, {}).get("kind", "openai")
    if kind == "ollama":
        return (d.get("message") or {}).get("content") or d.get("response", "")
    if kind == "anthropic":
        return "".join(b.get("text", "") for b in d.get("content", []))
    if kind == "gemini":
        cands = d.get("candidates") or [{}]
        return "".join(part.get("text", "") for part in
                       ((cands[0].get("content") or {}).get("parts") or []))
    return ((d.get("choices") or [{}])[0].get("message") or {}).get("content", "")

def complete_with(settings, prompt, timeout=60):
    url, payload, headers = build_request(settings, prompt)
    d = _http_json(url, payload, headers, timeout=timeout)
    return parse_response(settings["provider"], d)

def test_connection(provider_id, model, base_url="", api_key=""):
    p = ALL.get(provider_id)
    if not p: raise ValueError("Provider select karo")
    base = validate_base_url(base_url or p["base_url"], allow_local=p in LOCAL_PROVIDERS)
    settings = {"provider": provider_id, "model": str(model or "").strip(),
                "base_url": base, "api_key": (api_key or "").strip()}
    if not settings["model"]: raise ValueError("Model select karo")
    if len(settings["model"])>120 or ".." in settings["model"] or settings["model"].startswith("/") or any(ord(ch)<32 or ch in "<>?#" for ch in settings["model"]):
        raise ValueError("Model ka naam galat lag raha hai — sahi model naam likho")
    # Local bada model (jaise 26b) pehli baar load hone mein time leta
    # hai — desktop par test server se hota hai, CORS ka sawaal nahi.
    timeout = 120 if p in LOCAL_PROVIDERS else 30
    try:
        text = complete_with(settings, "Reply with only: OK", timeout=timeout)
        return {"ok": True, "reply": (text or "")[:80],
                "message": f"✅ {p['name']} · {settings['model']} chal raha hai!"}
    except Exception as e:
        if p in LOCAL_PROVIDERS:
            return {"ok": False, "message":
                    f"❌ {p['name']} se connect nahi ho raha — "
                    f"{p['name'].split(' (')[0]} app chal raha hai ya nahi dekho, "
                    "model download hai ya nahi check karo, phir dobara try karo."}
        return {"ok": False, "message": "❌ " + _friendly_error(e, p["name"])}
