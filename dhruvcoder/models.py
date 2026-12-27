import os, json, urllib.request
PROVIDERS={"openai":"OPENAI_API_KEY","anthropic":"ANTHROPIC_API_KEY","ollama":"OLLAMA_HOST"}
def available():
    return {k:bool(os.environ.get(v)) for k,v in PROVIDERS.items()}
def route(task="code"):
    a=available()
    if task in ("review","security") and a["anthropic"]: return "anthropic"
    if a["openai"]: return "openai"
    if a["anthropic"]: return "anthropic"
    if a["ollama"]: return "ollama"
    return "demo"
def complete(prompt,task="code",user_id=None,settings="fetch"):
    # Setup wizard mein chuna model sabse pehle. settings pehle se laaya
    # gaya ho to dobara DB query nahi (6 agents = 6 queries bachti hain);
    # settings=False matlab user ke paas saved settings nahi hain.
    if user_id and settings!="fetch" and settings and settings.get("provider")=="druscodar-cloud":
        # Desktop paid plan: model website par chalta hai, credit wahi
        # kata hai, server key yahan kabhi nahi aati.
        from . import cloud
        return cloud.complete(user_id,settings.get("charge_id"),task,prompt,timeout=55)
    if user_id and settings!="fetch" and settings:
        try:
            from . import credits, providers
            # Humari key ho to agent ke hisaab se Flash/Flash-Lite + cap;
            # apni key wale settings jyon ke tyon.
            settings=credits.settings_for_agent(settings,task)
            if settings.get("_hosted_credit") or settings.get("_free_api"):
                # Input seema: bada prompt kharcha na badhaye
                prompt=prompt[:credits.INPUT_CHAR_CAP]
            return providers.complete_with(settings,prompt,timeout=25),settings["provider"]+":"+settings["model"]
        except Exception as e:
            from .providers import _friendly_error
            return f"[model error] {_friendly_error(e)}","demo"
    if user_id and settings=="fetch":
        try:
            from . import providers
            settings=providers._settings_with_key(user_id)
            if settings:
                return providers.complete_with(settings,prompt,timeout=25),settings["provider"]+":"+settings["model"]
        except Exception as e:
            from .providers import _friendly_error
            return f"[model error] {_friendly_error(e)}","demo"
    from . import security
    if user_id and security.is_hosted():
        # Hosted par server env key se muft model nahi chalega —
        # credit/free-quota katauti ke bina koi raasta nahi.
        return None,"demo"
    provider=route(task)
    try:
        if provider=="openai":
            req=urllib.request.Request("https://api.openai.com/v1/chat/completions",
                data=json.dumps({"model":os.environ.get("OPENAI_MODEL","gpt-4o-mini"),"messages":[{"role":"user","content":prompt}]}).encode(),
                headers={"Authorization":"Bearer "+os.environ["OPENAI_API_KEY"],"Content-Type":"application/json"})
            d=json.load(urllib.request.urlopen(req,timeout=30)); return d["choices"][0]["message"]["content"],provider
        if provider=="anthropic":
            req=urllib.request.Request("https://api.anthropic.com/v1/messages",
                data=json.dumps({"model":os.environ.get("ANTHROPIC_MODEL","claude-3-5-haiku-latest"),"max_tokens":1024,"messages":[{"role":"user","content":prompt}]}).encode(),
                headers={"x-api-key":os.environ["ANTHROPIC_API_KEY"],"anthropic-version":"2023-06-01","Content-Type":"application/json"})
            d=json.load(urllib.request.urlopen(req,timeout=30)); return d["content"][0]["text"],provider
        if provider=="ollama":
            host=os.environ["OLLAMA_HOST"].rstrip('/')
            req=urllib.request.Request(host+"/api/generate",data=json.dumps({"model":os.environ.get("OLLAMA_MODEL","llama3.1"),"prompt":prompt,"stream":False}).encode(),
                headers={"Content-Type":"application/json"})
            d=json.load(urllib.request.urlopen(req,timeout=60)); return d["response"],provider
    except Exception as e:
        return "[provider error, demo fallback] model se jawab nahi aaya","demo"
    return None,"demo"
