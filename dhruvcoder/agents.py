import difflib, hashlib, html as _html, json, re
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FutTimeout
from . import credits, db, models, security, workspace, languages, multifile, cloud
AGENTS=["planner","coder","reviewer","debugger","security","test"]
PIPELINE_STAGES=["planner","coder","explainer","reviewer","debugger","security","test"]

# ---------- asal pipeline progress (UI tick ke liye) ----------
# Client ek random run_key bhejta hai; har agent khatm hote hi yahan
# 'done' likha jata hai aur UI /api/agent/progress poll karke tick
# dikhati hai. Progress likhna best-effort hai — fail ho to run nahi
# rukta. Key server par format-check hoti hai, aur padhna sirf usi
# user ke liye hai jisne run chalaya (user_id match zaroori).
def _progress(user_id,key,agent,status):
    if not key: return
    try:
        db.execute("INSERT INTO agent_progress(run_key,user_id,agent,status) VALUES(?,?,?,?) "
                   "ON CONFLICT(run_key,agent) DO UPDATE SET status=excluded.status",
                   (key,user_id,agent,status))
    except Exception:
        pass
def _progress_reset(user_id,key):
    if not key: return
    try:
        # Purane runs ki progress saaf, taaki table badhti na rahe.
        db.execute("DELETE FROM agent_progress WHERE user_id=? AND run_key<>?",(user_id,key))
        for a in AGENTS: _progress(user_id,key,a,"running")
        _progress(user_id,key,"explainer","waiting")
    except Exception:
        pass
def progress_for(user_id,key):
    rows=db.query("SELECT agent,status FROM agent_progress WHERE user_id=? AND run_key=?",
                  (user_id,key))
    by={r["agent"]:r["status"] for r in rows}
    return [{"agent":a,"status":by.get(a,"waiting")} for a in PIPELINE_STAGES]

# ---------- task samajh: browser/website wali maang -> index.html ----------
_WEB_RE=re.compile(r"browser\s*(game|app)|website|web\s*site|web\s*app|webapp|webpage|web\s*page|"
                   r"landing\s*page|three\.?js|canvas\s*game|online\s*game|\bhtml\b|वेबसाइट",re.I)
# "browser me 2 d game banao" jaisi Hinglish maang: browser aur game/app/
# website ke beech mein me/mein/par/2 d jaise shabd aa sakte hain. Dono
# kram pakdo (browser ... game, game ... browser), Devanagari bhi.
_BROWSER_WORD=r"(?:browser|ब्राउज़र|ब्राउजर)"
_WEB_THING=r"(?:game|app|website|web\s*site|web\s*app|webpage|web\s*page|गेम|वेबसाइट|ऐप)"
_WEB_NEAR_RE=re.compile(
    _BROWSER_WORD+r"\b[^.!?\n]{0,60}?\b"+_WEB_THING+r"\b|"
    r"\b"+_WEB_THING+r"\b[^.!?\n]{0,60}?"+_BROWSER_WORD+r"\b|"
    r"\b[23]\s*d\b[^.!?\n]{0,40}?\b(?:game|गेम)\b|"
    r"\b(?:game|गेम)\b[^.!?\n]{0,40}?\b[23]\s*d\b",re.I)
def _is_web_request(prompt):
    p=str(prompt or "")
    return bool(_WEB_RE.search(p) or _WEB_NEAR_RE.search(p))
def _game_dimension(prompt,code=""):
    """'2D' / '3D' / '' — prompt pehle, warna asal code ke nishan."""
    p=str(prompt or "")
    if re.search(r"\b2\s*d\b|2डी",p,re.I): return "2D"
    if re.search(r"\b3\s*d\b|3डी",p,re.I): return "3D"
    c=str(code or "")
    if re.search(r"function\s+proj\s*\(",c): return "3D"
    if re.search(r"\bstars\b|spawnStar",c): return "2D"
    return ""
_LANG_WORDS={"python":"python","java":"java","c++":"cpp","golang":"go","rust":"rust","php":"php",
             "ruby":"ruby","kotlin":"kotlin","swift":"swift","c#":"csharp"}
_LANG_FILE={"python":"main.py","java":"Main.java","cpp":"main.cpp","go":"main.go","rust":"main.rs",
            "php":"index.php","ruby":"main.rb","kotlin":"Main.kt","swift":"main.swift","csharp":"Program.cs",
            "html":"index.html","javascript":"app.js","typescript":"app.ts","c":"main.c"}
_GAME_APP_RE=re.compile(r"\b(game|गेम|app|ऐप)\b|snake|calculator|todo|photo\s*edit",re.I)
def _named_lang(prompt):
    low=str(prompt or "").lower()
    # 'javascript' mein 'java' chhupa hai — pehle use hatao
    low2=low.replace("javascript","").replace("java script","")
    for k,v in _LANG_WORDS.items():
        if re.search(r"(?<![a-z])"+re.escape(k)+r"(?![a-z])",low2): return v
    if "javascript" in low or "java script" in low: return "javascript"
    return None
_FILE_RE=re.compile(r"\b([\w][\w-]*\.(?:html|htm|py|js|ts|css|java|cpp|c|php|rb|go|rs))\b",re.I)

def choose_target(prompt,path="main.py",lang_id=None,explicit_language=False):
    """(path, lang) — prompt ki saaf maang sabse pehle: 'python me X' ->
    main.py, 'game/app banao' -> index.html, chahe jo file khuli ho.
    Language khud chuni ho to file ka extension bhi usi ka hoga
    (Java code main.py mein kabhi nahi jayega)."""
    p=str(prompt or "")
    m=_FILE_RE.search(p)
    if m:
        return m.group(1),languages.detect(m.group(1))
    named=_named_lang(p)
    if named and named!="javascript":
        return _LANG_FILE.get(named,path),languages.get(named)
    if _is_web_request(p) or _GAME_APP_RE.search(p):
        if explicit_language and lang_id and lang_id not in ("html","javascript"):
            # Takraav: chuni language jeetegi, par sahi file mein —
            # warning orchestrate deta hai.
            return _LANG_FILE.get(lang_id,path),languages.get(lang_id)
        return "index.html",languages.get("html")
    if explicit_language and lang_id:
        lang=languages.get(lang_id)
        if lang:
            # Chuni language aur khuli file ka extension takraye to
            # sahi extension wali file banao.
            if languages.detect(path)["id"]!=lang_id:
                return _LANG_FILE.get(lang_id,path),lang
            return path,lang
    lang=languages.get(lang_id) or languages.detect(path)
    return path,lang

# ---------- coder output se asal code nikaalna ----------
def extract_code(text,lang_id=None):
    """Fenced code block (sabse bada, language match pehle) ya bina fence
    wala saaf code. Chat text mile to None."""
    if not text: return None
    blocks=re.findall(r"```([A-Za-z0-9+#.-]*)\s*\n(.*?)```",str(text),re.S)
    if blocks:
        want={"html":{"html","htm",""},"javascript":{"javascript","js",""},
              "python":{"python","py",""}}.get(lang_id)
        pool=[b for b in blocks if want is None or b[0].lower() in want] or blocks
        code=max(pool,key=lambda b:len(b[1]))[1].strip("\n")
        return code if code.strip() else None
    t=str(text).strip()
    if lang_id=="html" and ("<!doctype" in t.lower() or "<html" in t.lower()):
        i=t.lower().find("<!doctype"); j=t.lower().find("<html")
        start=min(x for x in (i,j) if x>=0)
        return t[start:]
    # bina fence: sirf tab jab code jaisa dikhe (kai line + code nishan)
    if "\n" in t and re.search(r"(^|\n)\s*(def |class |import |from |function |const |let |var |#include|public |package |fn |func )",t):
        return t
    return None

def _strip_strings_comments(code):
    code=re.sub(r"/\*.*?\*/","",code,flags=re.S)
    code=re.sub(r"//[^\n]*","",code)
    code=re.sub(r"'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|`(?:\\.|[^`\\])*`","''",code)
    return code

def _balanced(code):
    pairs={")":"(","]":"[","}":"{"}; stack=[]
    for ch in _strip_strings_comments(code):
        if ch in "([{": stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop()!=pairs[ch]: return False
    return not stack

def sanity_check(code,lang_id=None):
    """Error string ya None. Kata hua / syntax-error wala code rokna hai."""
    if not code or len(code.strip())<10: return "code khaali ya bahut chhota hai"
    if "```" in code: return "code mein markdown fence reh gaya"
    if code.rstrip().endswith(("...","…")): return "code beech mein kata hua lag raha hai"
    if lang_id=="python":
        try: compile(code,"<coder>","exec")
        except SyntaxError as e: return f"Python syntax error (line {e.lineno}): {e.msg}"
    elif lang_id=="json":
        try: json.loads(code)
        except Exception as e: return f"JSON galat hai: {e}"
    elif lang_id=="html":
        low=code.lower()
        if "<html" not in low and "<!doctype" not in low: return "HTML document nahi hai"
        if "</html>" not in low: return "HTML adhoora hai (</html> nahi mila) — kata hua code"
        if low.count("<script")!=low.count("</script>"): return "script tag adhoora hai"
        if low.count("<style")!=low.count("</style>"): return "style tag adhoora hai"
        for js in re.findall(r"<script[^>]*>(.*?)</script>",code,re.S|re.I):
            if js.strip() and not _balanced(js): return "JavaScript mein bracket band nahi hua (kata/error wala code)"
    elif lang_id in ("javascript","typescript","java","c","cpp","csharp","go","rust","php","kotlin","swift","scala","dart"):
        if not _balanced(code): return "bracket band nahi hua (kata/error wala code)"
    return None

# ---------- code samjhais: kahani nahi, coding teacher ki class ----------
# Dhruv ka design (26 Dec): samjhais chhoti 3-4 line wali NAHI — poora code
# detail mein, ek-ek step, numbered Lessons mein, jaise college/school ke
# coding teacher padhate hain. Har concept ka apna Topic block: (a) hota kya
# hai, (b) is code mein kahan/kyun, (c) chhota example. Topic khatm, agla.
def _func_names(code,lang_id):
    if lang_id=="python":
        return re.findall(r"^\s*(?:def|class)\s+(\w+)",code,re.M)
    return re.findall(r"function\s+(\w+)\s*\(",code)+re.findall(r"(?:const|let|var)\s+(\w+)\s*=\s*(?:\([^)]*\)|\w+)\s*=>",code)

def _js_part(code,lang_id):
    if lang_id=="html":
        return "\n".join(re.findall(r"<script[^>]*>(.*?)</script>",code,re.S|re.I))
    return code

def _explain_cap(code):
    """Samjhais ki lambai code ke size ke hisaab se: chhota code = chhoti
    class, bada code = lambi class. Detail par bandish nahi, bas behisab
    lambi kahani rokni hai."""
    lines=len(str(code or "").splitlines())
    return max(7500,min(15000,5500+lines*150))

def _snippet(src,pattern,limit=72):
    """Code ki asal line ka chhota tukda example ke liye, ya ''."""
    m=re.search(pattern,src)
    if not m: return ""
    line=src[m.start():].split("\n")[0].strip().rstrip(";")
    return line if len(line)<=limit else line[:limit-1].rstrip()+"…"

def scan_concepts(code,lang_id):
    """Code scan karke asal mein use hue concepts pakdo — hawa mein list nahi.
    Har concept: (key, naam, hota-kya-hai, is-code-mein-kahan-kyun, example).
    Zyada se zyada 7, sabse zaroori pehle. Beginner zero-knowledge: har shabd
    aasan bhasha mein samjhaya, example asal code se ya usi jaisa chhota."""
    code=str(code or "")
    py=lang_id=="python"
    src=code if py else _js_part(code,lang_id)
    clean=_strip_strings_comments(src) if not py else re.sub(r"#[^\n]*","",src)
    found={}
    def add(key,name,what,where,example):
        if key not in found: found[key]=(key,name,what,where,example)
    # Variable
    if py:
        vs=[v for v in re.findall(r"^\s*([A-Za-z_]\w*)\s*=(?!=)",clean,re.M)
            if v not in ("if","for","while","return")]
    else:
        vs=[]
        for seg in re.findall(r"\b(?:let|const|var)\s+([^;\n]+)",clean):
            for part in seg.split(","):
                part=part.strip()
                if part.startswith("["):
                    vs+=re.findall(r"[A-Za-z_$][\w$]*",part.split("]")[0])
                else:
                    m2=re.match(r"([A-Za-z_$][\w$]*)\s*(?:=|$)",part)
                    if m2: vs.append(m2.group(1))
    if vs:
        uniq=list(dict.fromkeys(vs))
        uniq=sorted(uniq,key=lambda v:(len(v)<3,uniq.index(v)))
        names=", ".join(f"`{v}`" for v in uniq[:4])
        snip=(_snippet(src,r"\b(?:let|const|var)\s+\w+\s*=\s*[\d\[\{][^,;]{0,24}") or _snippet(src,r"\b(?:let|const|var)\s+\w+\s*=[^,;]{0,24}")) if not py else _snippet(src,r"^\s*\w+\s*=[^\n]{0,30}")
        add("variable","Variable",
            "Variable matlab naam wala khaana (dabba) jisme koi value rakhi jaati hai — jaise school bag par naam ki patti: patti dekh kar pata chalta hai andar kya hai. Value kabhi bhi badli ja sakti hai, isiliye naam \"variable\" yani badalne wala.",
            f"Is code mein {names} jaise khaane bane hain. Game/program chalte waqt inki value badalti rehti hai aur code naam lekar wahi taaza value utha leta hai.",
            (f"`{snip.split(',')[0]}` — dekho, ek khaana bana aur usme shuru ki value rakh di." if snip else
             "`score = 0` matlab score naam ke khaane mein 0 rakha; baad mein `score = score + 1` se woh badh jayega."))
    # Function
    fns=list(dict.fromkeys(_func_names(src,"python" if py else "html")))
    if fns:
        names=", ".join(f"`{f}()`" for f in fns[:4])
        add("function","Function",
            "Function matlab kaam ka naam wala dabba. Kuch lines ko ek naam de diya, phir jab bhi woh kaam chahiye, poori lines dobara likhne ki jagah sirf naam lekar bula liya. Jaise chai banane ki recipe ek baar likh lo, phir \"chai banao\" kehna kaafi hai.",
            f"Is code mein {names} aise hi dabbe hain — har ek apna ek khaas kaam karta hai. Bade kaam ko chhote dabbon mein baantne se code padhna, samajhna aur galti dhoondhna teeno aasan ho jata hai.",
            (f"`{fns[0]}()` likhte hi us dabbe ke andar wala poora kaam chal padta hai — bulana ek line, kaam poora." ))
    # Loop
    m=re.search(r"\bfor\s*\(([^)]{1,45})\)",clean) or re.search(r"\bwhile\s*\(([^)]{1,45})\)",clean)
    if py:
        m=re.search(r"^\s*(for\s+\w+\s+in\s+[^\n:]{1,40}|while\s+[^\n:]{1,40}):",clean,re.M)
    fe=re.search(r"(\w+)\.forEach\s*\(",clean)
    if m or fe:
        tok=f"for({m.group(1).strip()})" if m and not py else (m.group(1).strip() if m else f"{fe.group(1)}.forEach(...)")
        add("loop","Loop",
            "Loop matlab ek hi kaam ko baar-baar karwana, bina wahi line sau baar likhe. Computer ko bol diya \"ye kaam tab tak dohrao jab tak shart poori hai\" — jaise teacher bole \"das baar ye line copy mein likho\", tumhe har baar naya order nahi milta.",
            f"Is code mein `{tok}` wala loop hai. Har chakkar mein andar wala kaam ek baar hota hai, phir loop khud agle chakkar par chala jata hai.",
            ("`for i in range(3): print(i)` chalega to 0, 1, 2 print hoga — ek line, teen baar kaam." if py else
             "`for(let i=0;i<3;i++)` chalega to andar wala kaam 3 baar hoga — i har baar 0, 1, 2 banta hai."))
    # Array / List
    m=re.search(r"([A-Za-z_]\w*)\s*=\s*\[",clean)
    push=re.search(r"([A-Za-z_]\w*)\.(?:push|append)\s*\(",clean)
    if m or push or (py and re.search(r"\[[^\]]*\bfor\b[^\]]*\]",clean)):
        nm=(m or push).group(1) if (m or push) else "list"
        verb="append" if py else "push"
        add("array","Array/List",
            "Array (Python mein List) matlab cheezon ki ek kataar/list ek hi naam ke neeche — jaise ek train ke dabbe: ek naam \"train\", andar kai dabbe, har dabbe ka apna number (0, 1, 2...). Alag-alag naam rakhne ki jagah saari cheezein ek list mein sambhal jaati hain.",
            f"Is code mein `{nm}` woh list hai. Nayi cheez aati hai to `{nm}.{verb}(...)` se list ke aakhir mein jud jati hai, aur loop list ke har dabbe par ek-ek karke kaam karta hai.",
            (f"`{nm} = []` khaali list hai; `{nm}.{verb}(x)` se pehli cheez jud gayi, `{nm}[0]` se wohi pehli cheez wapas mil jayegi."))
    # Condition
    m=re.search(r"\bif\s*\(([^)]{1,40})\)",clean)
    if py: m=re.search(r"^\s*(?:if|elif)\s+([^\n:]{1,40}):",clean,re.M)
    if m:
        tok=f"if({m.group(1).strip()})" if not py else f"if {m.group(1).strip()}"
        add("condition","Condition (if)",
            "Condition matlab \"agar aisa ho to ye karo, warna mat karo\" wala faisla. Program khud sochta hai: shart sach hai to andar wala kaam, jhooth hai to use chhod kar aage. Bilkul jaise tum kehte ho \"baarish hui to chhata le jaunga\".",
            f"Is code mein `{tok}` aisi hi shart hai — har baar check hoti hai aur usi hisaab se program apna raasta chunta hai.",
            ("`if marks >= 33: print(\"Pass\")` — marks 33 ya zyada hue tabhi Pass print hoga." if py else
             "`if(score>10)` ke andar wala kaam sirf tab hoga jab score 10 se bada ho."))
    # Event
    m=re.search(r"addEventListener\(\s*['\"](\w+)['\"]",src) or re.search(r"\bon(click|keydown|keyup|input|change|submit)\s*=",src)
    if m and not py:
        ev=m.group(1)
        add("event","Event",
            "Event matlab user ke kisi action ka intezaar — button dabana, key dabana, mouse ghumana. Code chup-chaap baitha rehta hai, jaise hi woh action hota hai, turant react karta hai. Jaise ghanti bajte hi darwaza kholna.",
            f"Is code mein `{ev}` event suna ja raha hai — jaise hi user woh action karta hai, usse bandha hua code chal padta hai. Isi se game/page tumhare haath ke ishaare par chalta hai.",
            f"`addEventListener('{ev}', ...)` matlab: \"jab bhi {ev} ho, mujhe bata dena, main turant kaam karunga.\"")
    # Object / Dictionary
    m=re.search(r"([A-Za-z_]\w*)\s*=\s*\{",clean)
    if m:
        if py:
            add("dictionary","Dictionary",
                "Dictionary matlab naam ke saath value jod kar rakhna, jaise asal shabd-kosh (dictionary) mein shabd ke saamne uska matlab. Number se nahi, naam se cheez milti hai.",
                f"Is code mein `{m.group(1)}` aisi hi jodiyon wala khaana hai — naam bolo, uski value mil jayegi.",
                "`student = {\"name\": \"Dhruv\", \"marks\": 90}` mein `student[\"marks\"]` bolte hi 90 mil jayega.")
        else:
            add("object","Object",
                "Object matlab ek cheez ki saari jaankari ek dabbe mein band — jaise ek student ka bag: naam, class, roll number sab ek jagah, har cheez apne naam ke saath.",
                f"Is code mein `{m.group(1)}` jaise dabbe bane hain — ek cheez ki alag-alag values naam ke saath rakhi hain, taaki code `dabba.naam` bol kar seedha wahi value utha le.",
                "`let player = {x: 0, score: 5}` mein `player.score` bolte hi 5 mil jayega.")
    # Class
    m=re.search(r"\bclass\s+(\w+)",clean)
    if m:
        add("class","Class",
            "Class matlab cheez banane ka saancha (mould) — jaise mithaas ka saancha ek, lekin usse sau laddoo ban sakte hain, sab ek jaise aakar ke. Saancha ek baar banao, phir usse jitni cheezein chahiye bana lo.",
            f"Is code mein `{m.group(1)}` woh saancha hai — usse bani har cheez ke paas apni values hoti hain, lekin banawat sabki ek jaisi.",
            f"`class {m.group(1)}` saancha hai; usse bani do cheezein alag-alag hongi, ek ko badalne se dusri nahi badlegi.")
    # DOM / Canvas (sirf web)
    if not py and re.search(r"getElementById|querySelector|getContext|<canvas",code):
        tok="canvas" if "<canvas" in code.lower() else "document"
        add("dom","DOM/Canvas",
            "DOM matlab browser ke andar page ka naksha — JavaScript usi nakse se page ki cheezein pakadta aur badalta hai. Canvas usi page par laga ek khaali board hai jispar JavaScript drawing banata hai, jaise safed board par marker se.",
            f"Is code mein `{tok}` ke zariye JavaScript page/screen se baat karta hai — wahi se drawing banti hai aur screen par dikhti hai.",
            "`document.getElementById('c')` matlab page mein `c` naam wali cheez pakad lo, phir uspar jo chaaho karo.")
    # Import / Module (Python)
    m=re.search(r"^\s*(?:import|from)\s+([\w.]+)",clean,re.M) if py else None
    if m:
        add("import","Import/Module",
            "Import matlab ready-made madad bahar se bulana. Har kaam khud likhne ki jagah, pehle se bane hue auzaar (library) ko bula liya — jaise khana banane se pehle bazaar se masala le aana.",
            f"Is code mein `{m.group(1)}` ki taiyaar taakat use hui hai, isliye woh kaam khud likhna nahi pada.",
            f"`import {m.group(1)}` likhte hi uske saare auzaar tumhare code mein aa jate hain.")
    # API / fetch
    if not py and re.search(r"\bfetch\s*\(",clean):
        add("api","API (fetch)",
            "API matlab internet par kisi dusre computer se data mangwana — jaise hotel mein waiter ko order diya, woh kitchen se khana la diya. `fetch` woh waiter hai.",
            "Is code mein `fetch(...)` server se jaankari laata hai aur page par dikhata hai, bina page dobara khole.",
            "`fetch(url)` bolte hi data mangwaya jata hai; aane par code use page par laga deta hai.")
    # Try/Except (Python)
    if py and re.search(r"^\s*try\s*:",clean,re.M):
        add("exception","Try/Except",
            "Try/Except matlab suraksha jaali: risky kaam `try` mein chalao, galti ho jaye to program girne ki jagah `except` wala hissa sambhal leta hai — jaise circus mein neeche jaali lagi hoti hai.",
            "Is code mein `try` ke andar woh kaam hai jisme galti ho sakti thi; galti aayi to bhi program rukega nahi, saaf message dega.",
            "`try: number = int(text)` fail ho to `except` mein \"galat number\" bol sakte ho, program band nahi hoga.")
    # Input/Output (Python)
    if py and re.search(r"\binput\s*\(",clean):
        add("io","Input/Output",
            "Input matlab user se kuch lena, Output matlab jawab screen par dikhana — program aur user ki baatcheet yahi hai.",
            "Is code mein `input()` se user se jawab liya jata hai aur `print()` se natija dikhta hai.",
            "`name = input(\"Naam? \")` poochhega, `print(\"Namaste\", name)` jawab dikhayega.")
    elif py and re.search(r"\bprint\s*\(",clean):
        add("io","Output (print)",
            "Output matlab program ka jawab screen par dikhana. `print()` program ki awaaz hai.",
            "Is code mein `print()` se natija screen par dikhta hai. User se kuch lena (input) is code mein nahi hai.",
            "`print(\"Namaste\")` chalega to screen par Namaste likha aayega.")
    order=["variable","function","loop","array","condition","event","dom","object",
           "dictionary","class","import","api","exception","io"]
    return [found[k] for k in order if k in found][:8]

_CONCEPT_KEYWORDS={"loop":("loop",),"array":("array","list"),"function":("function",),
 "variable":("variable",),"condition":("condition",),"event":("event",),
 "object":("object",),"dictionary":("dictionary","dict"),"class":("class",),
 "dom":("dom","canvas"),"import":("import","module"),"api":("api","fetch"),
 "exception":("try","except","exception"),"io":("input","output")}

def _present_lines(prompt,path,lang_id,code,concepts,is_game,files=None):
    """🎤 Present karte waqt bolne wali 3-4 chhoti lines — ratta nahi, samajh."""
    low=str(code or "").lower()
    names=", ".join(c[1].split(" (")[0] for c in concepts[:4])
    if lang_id=="html" and is_game:
        dim=_game_dimension(prompt,code)
        lines=[f"\"Maine ek {dim+' ' if dim else ''}browser game banaya hai jo seedha browser mein chalta hai — kuch install nahi karna padta.\"",
               "\"Isme HTML, CSS aur JavaScript use hue hain: design CSS se, aur game ki saari harkat JavaScript se hoti hai.\""]
        if "requestanimationframe" in low:
            lines.append("\"Code ka flow hai: canvas par screen banti hai, loop har pal game update karta hai, aur keyboard event se player control hota hai.\"")
        if "function proj" in low.replace("  "," "):
            lines.append("\"Khaas baat: `proj()` function door ki cheez chhoti dikha kar flat screen par 3D ka feel deta hai.\"")
        elif "spawnstar" in low:
            lines.append("\"Player ko arrow keys se ghuma kar stars collect karne par score badhta hai — `update()` har pal takraav check karta hai.\"")
        elif names:
            lines.append(f"\"Is code mein {names} jaise concepts lage hain, har ek ka kaam maine samjha hua hai.\"")
        return lines[:4]
    if lang_id=="html":
        if files and len(files)>1:
            return ["\"Maine ek multi-file website banayi hai — index.html, style.css aur script.js, teen alag files mein.\"",
                    "\"HTML dhaancha hai, CSS design hai, JavaScript harkat hai; link aur script tag teeno ko jodte hain.\"",
                    f"\"Code mein {names} jaise concepts lage hain, aur website ka live link bhi ban sakta hai.\"" if names else "\"Teeno files alag hain isliye design ya harkat badalna aasan hai.\""]
        return ["\"Maine ek web page banaya hai jo browser mein seedha khulta hai.\"",
                "\"HTML se page ka dhaancha, CSS se design aur JavaScript se harkat aati hai.\"",
                f"\"Code mein {names} jaise concepts lage hain.\"" if names else "\"Code ek hi file mein saaf hisson mein baanta hai.\""]
    if lang_id=="python":
        fns=_func_names(code,"python")
        flow=f"`{fns[0]}()` se shuruaat hoti hai" if fns else "code upar se neeche chalta hai"
        return [f"\"Maine Python mein ek chhota program banaya hai — {str(prompt or '')[:60]}.\"",
                f"\"Code ka flow: {flow}, aur har function apna ek khaas kaam karta hai.\"",
                f"\"Isme {names} jaise concepts lage hain, har ek ka kaam main bata sakta hoon.\"" if names else "\"Har hissa chhota aur saaf rakha hai taaki samajhna aasan ho.\""]
    return [f"\"Maine `{path}` mein ek chhota project banaya hai — {str(prompt or '')[:60]}.\"",
            f"\"Isme {names} jaise concepts lage hain.\"" if names else "\"Code chhote saaf hisson mein baanta hai.\"",
            "\"Har hisse ka kaam main apne shabdon mein samjha sakta hoon.\""]

def explain_code(prompt,path,lang_id,code,files=None):
    """Asal bane code ko padh kar lesson-style samjhais (demo / model fail par).
    Coding teacher ki class jaisa design, zero-knowledge beginner ke liye:
    📖 Lesson 1 project+flow, 📚 Lesson 2 concepts topic-wise (kya hai / is
    code mein kahan / example), 🧩 Lesson 3 code ke hisse step-by-step,
    ▶️ Kaise chalega, 🔧 Badalna ho to, 🎤 Present karte waqt ye bolo.
    Lambai code ke size ke hisaab se — detail poori, boriyat nahi."""
    code=str(code or ""); low=code.lower(); p=str(prompt or "")
    is_game=bool(re.search(r"game|गेम",p,re.I)) or "canvas" in low
    dim=_game_dimension(p,code)
    parts=[]; run=[]; tips=[]; flow=[]
    if lang_id=="html":
        what=(f"Ek {dim+' ' if dim else ''}browser game banaya hai `{path}` mein — approve karte hi preview mein khel sakte ho. "
              "Dekho, browser game matlab woh game jo seedha browser (Chrome jaise) ke andar chalta hai, "
              "kuch install nahi karna padta. Isiliye code Python mein nahi, HTML/CSS/JavaScript mein hai: "
              "HTML page ka dhaancha, CSS uska rang-roop, aur JavaScript uska dimaag."
              if is_game else
              f"Ek web page banaya hai `{path}` mein — approve karte hi preview mein dikhega. "
              +("HTML page ka dhaancha hai, CSS uska rang-roop, aur JavaScript uska dimaag — teeno ek hi file mein hain." if "<script" in low else
                "HTML page ka dhaancha hai aur CSS uska rang-roop — is page mein JavaScript nahi laga, ye seedha dikhne wala page hai."))
        if files and len(files)>1:
            names=", ".join(f"`{f}`" for f in sorted(files))
            what=(f"Ek multi-file website banayi hai — {len(files)} alag files: {names}. "
                  "Dekho, asal website aise hi banti hai: `index.html` page ka dhaancha hai, "
                  "`style.css` uska rang-roop (design), aur `script.js` uska dimaag (harkat). "
                  "HTML wali file `<link>` se CSS ko aur `<script src>` se JavaScript ko jodti hai, "
                  "isliye preview mein teeno milkar poori website chalti hai. "
                  "Approve karte hi preview mein dikhegi, aur 🌐 Live karo se iska live link bhi ban jayega.")
        if is_game and dim=="2D":
            flow=["Page khulta hai, upar title aur neeche canvas (khaali board) dikhta hai — uspar neela player aur peele stars bane hote hain.",
                  "JavaScript ka engine (`frame()`) har pal board saaf karke player aur stars dobara banata hai — yahi tez dohraav harkat ka ehsaas deta hai.",
                  "Tum arrow key ya W/A/S/D dabate ho to event sun kar player chaaron taraf (upar-neeche, left-right) ghumta hai.",
                  "Player kisi star ko chhoota hai to score ek badh jata hai aur woh star nayi jagah par aa jata hai."]
        elif is_game:
            flow=["Page khulta hai, upar title aur neeche canvas (khaali board) dikhta hai.",
                  "JavaScript ka engine (`frame()`) har pal board saaf karke poori duniya dobara banata hai — yahi tez dohraav harkat ka ehsaas deta hai.",
                  "Tum key dabate ho to event sun kar player left-right hota hai.",
                  "Door se naye blocks aate hain, paas aakar ya to paar ho jate hain (score badhta hai) ya takra jate hain (game dobara shuru)."]
        else:
            flow=["Page khulta hai aur HTML ka dhaancha screen par dikhta hai.",
                  "CSS usi dhaanche ko rang aur sajawat deta hai."] + \
                 (["JavaScript click/typing jaise action par page ko badalta hai."] if "<script" in low else [])
        if files and len(files)>1:
            flow=["Browser pehle `index.html` kholta hai — page ka dhaancha screen par aata hai.",
                  "HTML ki `<link>` wali line `style.css` ko bulati hai, design lag jata hai.",
                  "Phir `<script src>` wali line `script.js` chalati hai — button aur harkat zinda ho jati hai.",
                  "Teeno files alag hain, lekin preview/live link mein jod kar ek poori website chalti hai."]
            parts.append(("Teen files ka bandhan (`<link>` + `<script src>`)",
                          "Ye do chhoti lines teeno files ko jodti hain: `<link rel=\"stylesheet\" href=\"style.css\">` design bulati hai "
                          "aur `<script src=\"script.js\"></script>` harkat. Naam galat likha to design/harkat gayab — isliye file ke naam aur ye naam hamesha ek jaise rakho."))
        if "<style" in low:
            parts.append(("Design (`<style>` CSS)",
                          "Ye hissa page ke rang, background aur sajawat tay karta hai — jaise ghar banne ke baad uski painting. "
                          "Code badle bina sirf yahan ke rang badal do to poora page naya lagne lagega."))
        if "<canvas" in low:
            m=re.search(r'<canvas[^>]*id=["\']?([\w-]+)',code,re.I)
            parts.append((f"Screen (`<canvas{('#'+m.group(1)) if m else ''}>`)",
                          "Canvas matlab page par laga khaali board. JavaScript isi board par har pal drawing banata hai — "
                          +("player aur stars sab yahi dikhte hain. Board khaali hota hai, drawing code karta hai." if dim=="2D" else "player, blocks, raasta sab yahi dikhta hai. Board khaali hota hai, drawing code karta hai.")))
        if re.search(r"function\s+proj\s*\(",code):
            parts.append(("3D ka jaadu (`proj()`)",
                          "Ye function door ki cheez ko chhota aur paas ki cheez ko bada dikhata hai — bilkul jaise asal zindagi mein door ki building chhoti lagti hai. "
                          "Screen asal mein flat (2D) hai, lekin isi hisaab se dimaag ko 3D ka feel aata hai. Game ki sabse khaas chaal yahi hai."))
        if re.search(r"function\s+cube\s*\(",code):
            parts.append(("Cube banana (`cube()`)",
                          "Ye function player aur blocks ko rang-birange dabbon (cube) ki tarah board par banata hai. "
                          "Upar halki safed parat se dabbe par chamak aati hai, taaki woh flat na lage."))
        if "keydown" in low or "keys" in low:
            keys=[]
            if re.search(r"keys\.a|['\"]a['\"]",code): keys.append("A")
            if re.search(r"keys\.d|['\"]d['\"]",code): keys.append("D")
            if "ArrowLeft" in code: keys.append("←")
            if "ArrowRight" in code: keys.append("→")
            if "ArrowUp" in code and dim=="2D": keys.append("↑")
            elif "ArrowUp" in code or "Space" in code: keys.append("Space/↑")
            if "ArrowDown" in code: keys.append("↓")
            if re.search(r"keys\.w",code): keys.append("W")
            if re.search(r"keys\.s",code): keys.append("S")
            k="/".join(keys) or "keyboard"
            if dim=="2D":
                parts.append(("Controls (`keydown`)",
                              f"Ye hissa tumhari {k} dabane ko sunta rehta hai — jaise gaadi ka steering. "
                              "Key dabi hai ya nahi, ye `keys` mein yaad rakha jata hai, aur `update()` har pal dekh kar player ko chaaron taraf ghumata hai."))
                run.append(f"**{k}** dabao — player chaaron taraf ghumega, peele stars collect karo.")
            else:
                parts.append(("Controls (`keydown`)",
                              f"Ye hissa tumhari {k} dabane ko sunta rehta hai — jaise gaadi ka steering. "
                              "Key dabi hai ya nahi, ye ek list mein yaad rakha jata hai, aur engine har pal dekh kar cube ko left-right ghumata hai."))
                run.append(f"**{k}** dabao — cube left-right hoga, laal blocks se bachna hai.")
        if re.search(r"\bstars\b|spawnStar",code):
            parts.append(("Stars (`stars` + `spawnStar()`)",
                          "Ye peele stars ki list hai. `spawnStar()` har star ko board par kahin bhi (random jagah) rakhta hai. "
                          "Player star ko chhoo le to score badhta hai aur wohi star nayi random jagah par chala jata hai — game kabhi khatm nahi hota."))
        if re.search(r"\bobs\b|obstacle",low):
            parts.append(("Rukaavatein (`obs`)",
                          "Ye laal blocks ki list hai. Naye blocks door se paida hote hain aur har pal tumhari taraf badhte hain. "
                          "Paas aakar takraayein to score zero aur game dobara shuru; paar ho jayein to score badh jata hai."))
        if "requestanimationframe" in low:
            m=re.search(r"function\s+(\w+)\s*\([^)]*\)\s*\{[^}]*requestAnimationFrame",code,re.S)
            fname=m.group(1) if m else "frame"
            parts.append((f"Game ka engine (`{fname}()`)",
                          "Ye game ka dil hai. Ye har pal (second mein kai baar) board saaf karke sab kuch nayi jagah par dobara banata hai — "
                          "jaise film ke frames ek ke baad ek chalte hain aur harkat dikhti hai. `requestAnimationFrame` browser ko kehta hai: agla frame taiyaar karo."))
        if "score" in low:
            parts.append(("Score ginna (`score`)",
                          "Star collect karne par number ek badh jata hai aur upar dikhta hai — yahi game ka hisaab-kitaab hai."
                          if dim=="2D" else
                          "Block paar karne par number ek badh jata hai aur upar dikhta hai. Takraane par zero ho jata hai — yahi game ka hisaab-kitaab hai."))
        known={"proj","cube","frame","spawnStar","drawPlayer","drawStars","update"}
        for fn in _func_names(code,lang_id):
            if fn not in known and len(parts)<8:
                parts.append((f"`{fn}()` wala hissa",
                              "Ye function apna ek khaas kaam karta hai jab bhi use bulaya jata hai — naam padh kar hi uske kaam ka andaaza lag sakta hai. "
                              "Kaam ko aise chhote dabbon mein rakhna achhi coding ki pehchaan hai."))
                known.add(fn)
        if "<script" in low and not parts:
            parts.append(("JavaScript (`<script>`)",
                          "Ye page ka dimaag hai — click aur harkat par kya hoga, yehi tay karta hai."))
        run.insert(0,"Neeche **Approve Patch** dabao — file save hote hi **Live Preview** mein khul jayega.")
        if not is_game: run.append("Preview mein page dekho, kuch badalna ho to agent ko dobara bolo.")
        colors=list(dict.fromkeys(re.findall(r"#[0-9a-fA-F]{6}\b",code)))
        if colors:
            tips.append(f"**Rang badlo:** code mein `{colors[0]}` dhoondo aur apna pasandeeda rang likh do"+(f" (baaki rang: {', '.join('`'+c+'`' for c in colors[1:3])})" if len(colors)>1 else "")+".")
        m=re.search(r"speed\s*:\s*([\d.]+)",code)
        if m and dim=="2D": tips.append(f"**Speed badlo:** `speed:{m.group(1)}` ka number bada karoge to player tez ghumega, chhota karoge to dheere.")
        m=re.search(r"\.z\s*-=\s*([\d.]+)",code)
        if m: tips.append(f"**Speed badlo:** `o.z-={m.group(1)}` wali line mein number bada karoge to blocks tez aayenge, chhota karoge to game aasan hoga.")
        m=re.search(r"t%(\d+)",code)
        if m: tips.append(f"**Blocks zyada/kam:** `t%{m.group(1)}` ka number chhota = zyada blocks, bada = kam blocks.")
        if len(tips)<2 and colors and "<canvas" in low:
            tips.append("**Size badlo:** `<canvas width=... height=...>` ke number badal kar screen badi-chhoti kar sakte ho.")
    elif lang_id=="python":
        what=(f"`{path}` mein Python code banaya hai — tumhari maang: {p[:70]}. "
              "Python ek aasan bhasha hai jisme code lagbhag angrezi jaise padha jata hai; "
              "computer use upar se neeche, line-dar-line chalata hai.")
        fns=_func_names(code,lang_id)
        flow=["Program upar se shuru hota hai — pehle tayaari (import) hoti hai." if re.search(r"^\s*(?:import|from)\s+",code,re.M) else "Program upar se shuru hota hai, line-dar-line neeche chalta hai."]
        if fns: flow.append(f"Phir `{fns[-1] if 'main' in fns else fns[0]}()` wala hissa kaam shuru karta hai aur baaki functions ko zaroorat par bulata hai.")
        flow.append("Aakhir mein natija screen par dikhta hai.")
        imps=re.findall(r"^\s*(?:import|from)\s+([\w.]+)",code,re.M)
        if imps:
            parts.append((f"Tayaari (`import {imps[0]}`)",
                          "Ye line bahar ki ready-made madad bulati hai — jaise khana banane se pehle saaman nikaal lena. "
                          "Iske bina woh auzaar code mein milenge hi nahi."))
        for fn in fns[:6]:
            if fn=="main":
                parts.append(("Shuruaat (`main()`)",
                              "Ye program ka darwaza hai — chalane par sabse pehle yahi hissa kaam shuru karta hai aur baaki hisson ko sahi kram mein bulata hai."))
            else:
                parts.append((f"`{fn}()` wala hissa",
                              "Ye ek chhota khaas kaam karta hai, jab bhi bulaya jaye. Bade kaam ko aise chhote hisson mein baantne se "
                              "code samajhna aasan hota hai aur galti bhi jaldi pakdi jati hai."))
        if "print(" in code:
            parts.append(("Natija dikhana (`print`)",
                          "Jo bhi jawab banta hai, ye use screen par likh kar dikhata hai — program ki awaaz samjho."))
        if "input(" in code:
            parts.append(("Tumse poochhna (`input`)",
                          "Chalate waqt ye tumse kuch likhne ko kehta hai, phir tumhare jawab par kaam karta hai."))
        run.append(f"**Approve Patch** dabao, phir upar **▶ Run** dabao — `{path}` chalega aur natija neeche terminal mein dikhega. (Hosted/online version par Run band hai — wahan code padh kar samjho, chalana desktop/local version mein hoga.)")
        if "print(" in code:
            tips.append("**Message badlo:** `print(...)` ke andar wala text apne shabdon se badal do.")
        nums=re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w])",re.sub(r"'[^']*'|\"[^\"]*\"","",code))
        if nums: tips.append(f"**Number badlo:** code ke number (jaise `{nums[0]}`) badal kar natija badalta dekho — seekhne ka sabse mazedaar tareeka.")
        if len(tips)<2: tips.append("**Naya hissa jodo:** agent ko bolo \"isme ek aur feature jodo\" — purana code sudhar kar naya patch dega.")
    else:
        what=f"`{path}` mein code banaya hai — tumhari maang: {p[:70]}"
        flow=["Code upar se neeche chalta hai, har hissa apna kaam karke agle ko raasta deta hai."]
        for fn in _func_names(code,lang_id)[:7]:
            parts.append((f"`{fn}()` wala hissa",
                          "Ye apna ek khaas kaam karta hai jab bulaya jata hai — bade kaam ke chhote hisse, taaki code samajhna aasan rahe."))
        if not parts:
            parts.append((f"`{path}` ki file","Poora code isi ek file mein hai, upar se neeche padhne par kaam ka flow samajh aayega."))
        run.append("**Approve Patch** dabao — code file mein lag jayega, phir run/preview karke dekho.")
        tips.append("**Badalna ho to:** agent ko saaf bolo kya badle — rang, naam ya behaviour — naya patch bana dega.")
    parts=parts[:8]
    concepts=scan_concepts(code,lang_id)
    present=_present_lines(p,path,lang_id,code,concepts,is_game,files)
    def build(parts,tips):
        lines=["📖 **Lesson 1: Project kya hai aur code ka flow**",
               f"- 🎯 **Kya banaya:** {what}"]
        lines+=[f"- **Step {i}:** {s}" for i,s in enumerate(flow,1)]
        lines+=["","📚 **Lesson 2: Concepts ek-ek karke**",
                 "- Dekho, is code mein jo-jo concept laga hai, woh ek-ek karke samjhenge. Har topic mein teen baatein: ye hota kya hai, is code mein kahan lagaya, aur ek chhota example. Ek topic khatm, phir agla."]
        if concepts:
            for i,(_,name,what_c,where,example) in enumerate(concepts,1):
                lines+=["",f"**Topic {i}: {name}**",
                        f"- **Ye hota kya hai:** {what_c}",
                        f"- **Is code mein:** {where}",
                        f"- **Chhota example:** {example}"]
        else:
            lines.append("- Is code mein khaas concept nahi laga, seedha-saada code hai — Lesson 3 mein hisse samajh lo, kaafi hai.")
        lines+=["","🧩 **Lesson 3: Code ke hisse step-by-step**",
                 "- Ab code ko upar se neeche, hissa-dar-hissa dekhte hain — har hissa kya karta hai aur kyun hai."]
        lines+=[f"- **Step {i} — {t}:** {d}" for i,(t,d) in enumerate(parts,1)]
        lines+=["","▶️ **Kaise chalega**"]+[f"- {r}" for r in run]
        lines+=["","🔧 **Badalna ho to**"]+[f"- {t}" for t in tips]
        lines+=["","🎤 **Present karte waqt ye bolo**"]+[f"- {t}" for t in present]
        return "\n".join(lines)
    run,tips=run[:3],tips[:3]
    out=build(parts,tips)
    cap=_explain_cap(code)
    # Bahut bada code ho to pehle kam-zaroori cheezein ghatao; concepts ki
    # class aur presentation hamesha poori bachegi.
    while len(out)>cap and len(tips)>2: tips.pop(); out=build(parts,tips)
    while len(out)>cap and len(parts)>5: parts.pop(); out=build(parts,tips)
    return out

_EXPLAIN_HEADS=("Lesson 1","Lesson 2","Lesson 3",
                "Kaise chalega","Badalna ho to","Present karte waqt ye bolo")
def _clean_explanation(text,code,path,lang_id=None):
    """Model ki samjhais tabhi rakho jab lesson format sahi, asal code se
    bandhi, har concept topic ke saath example ho aur concepts asal scan se
    match karein — warna None (template lagegi). Kahani screen tak nahi."""
    t=str(text or "").strip()
    if not t or "```" in t or t.startswith(("[model error]","[provider error")): return None
    if any(h not in t for h in _EXPLAIN_HEADS): return None
    if not (t.index("Lesson 1")<t.index("Lesson 2")<t.index("Lesson 3")): return None
    ids=[path]+_func_names(code,"html")+_func_names(code,"python")
    if not any(i and i in t for i in ids): return None
    # Concepts (Lesson 2): topic title asal scan se match karein, jo code
    # mein nahi woh topic na aaye, har topic ke saath example ho.
    scanned={k for k,*_ in scan_concepts(code,lang_id)}
    sec=t.split("Lesson 2",1)[1].split("Lesson 3",1)[0]
    topics=re.split(r"\*\*Topic\s*\d+\s*[:.]\s*",sec)[1:]
    if scanned and len(topics)<min(3,len(scanned)): return None
    matched=set()
    for topic in topics:
        title=topic.split("**")[0].lower()
        hit=None
        for key,words in _CONCEPT_KEYWORDS.items():
            if any(re.search(r"\b"+re.escape(w)+r"\b",title) for w in words):
                hit=key; break
        if hit is None or hit not in scanned: return None  # hawa mein topic
        if "example" not in topic.lower(): return None     # bina example topic nahi
        matched.add(hit)
    if len(matched)<min(3,len(scanned)): return None
    present=t.split("Present karte waqt ye bolo",1)[1]
    if len([l for l in present.splitlines() if l.strip().startswith("-")])<2: return None
    lines=[l.strip() for l in t.splitlines() if l.strip()]
    if any(len(l)>420 for l in lines): return None  # lamba paragraph = kahani
    out="\n".join(lines[:140])
    return out if 800<=len(out)<=_explain_cap(code) else None

def make_explanation(user_id,prompt,path,lang,code,settings,coder_provider,files=None):
    """Code banne ke BAAD ki samjhais: model ho to usse, warna template se.
    Kahani/khaali kabhi nahi — lesson format hamesha pakka."""
    template=explain_code(prompt,path,lang["id"],code,files=files)
    if coder_provider in ("demo","demo-fallback"):
        return template,"demo"
    concepts=", ".join(c[1] for c in scan_concepts(code,lang["id"])) or "koi khaas nahi"
    ask=("Tum Druscodar AI ke coding teacher ho, jaise college/school ke teacher class mein padhate hain. "
         "User ko coding bilkul nahi aati, use ye project present bhi karna hai. Neeche bane code ko "
         "Hinglish (Roman) mein detail se, ek-ek step samjhao — chhoti 3-4 line wali samjhais NAHI, "
         "poori class jaisi samjhais ho, lekin boriyat bilkul na ho: saaf headings, chhoti lines.\n"
         "Format bilkul yehi rakho, iske bahar kuch mat likho, code block bilkul nahi:\n"
         "📖 **Lesson 1: Project kya hai aur code ka flow**\n"
         "- 🎯 **Kya banaya:** 2-3 lines mein project aur technology\n"
         "- **Step 1:** code ka flow pehle kya hota hai, phir kya — step-dar-step 3-5 lines\n"
         "📚 **Lesson 2: Concepts ek-ek karke**\n"
         "**Topic 1: Concept ka naam**\n"
         "- **Ye hota kya hai:** aasan bhasha mein, roz-marra ki misaal ke saath 2-3 lines\n"
         "- **Is code mein:** kahan aur kyun lagaya, asal function/variable ka naam lekar\n"
         "- **Chhota example:** ek chhota sa example jo turant samajh aaye\n"
         "(har concept ka aisa hi alag Topic block — ek topic khatm, phir agla)\n"
         "🧩 **Lesson 3: Code ke hisse step-by-step**\n"
         "- **Step 1 — Hisse ka naam (`asal cheez`):** woh hissa kya karta hai aur kyun hai, 2 lines\n"
         "▶️ **Kaise chalega**\n- controls/steps chhoti lines mein\n"
         "🔧 **Badalna ho to**\n- 2-3 tips: rang/speed/size kahan badle, asal value/line ka naam lekar\n"
         "🎤 **Present karte waqt ye bolo**\n- 3-4 chhoti lines jo beginner seedha bol sake\n"
         f"Code scan se mile concepts sirf ye hain: {concepts}. Lesson 2 mein sirf yehi concepts topic-wise "
         "samjhao, jo concept code mein nahi hai woh bilkul mat likho. Har topic ke saath example zaroor do.\n"
         "Rules: koi shabd bina samjhaye mat chhodo (canvas, variable jaise shabd pehli baar aayein to ek line "
         "mein matlab batao), teacher ki boli rakho — \"dekho\", \"matlab\", \"jaise\" — lekin professional. "
         "Har baat asal code se bandhi ho, hawa mein baat nahi, koi lamba paragraph nahi.\n"
         f"Task: {prompt}\nFile: {path} ({lang['name']})\n"
         +(f"Ye multi-file project hai, alag files: {', '.join(sorted(files))}. "
           "Lesson 1 mein teeno files ka kaam aur unka bandhan (link/script tag) zaroor samjhao; "
           "'ek hi file' bilkul mat likho. Neeche code jod kar diya hai.\n" if files and len(files)>1 else "")
         +f"Code:\n{str(code)[:10000]}")
    try:
        text,provider=models.complete(ask,"explainer",user_id,settings=settings)
    except Exception:
        return template,"demo-fallback"
    cleaned=_clean_explanation(text,code,path,lang["id"])
    return (cleaned,provider) if cleaned else (template,"demo-fallback")

# ---------- demo mode: asal chalne wala code, sirf baat nahi ----------
def _demo_html_app(prompt,title):
    low=str(prompt).lower()
    if "calculator" in low:
        body="""<input id="d" readonly placeholder="0"><div id="keys"></div>
<script>
const d=document.getElementById('d');let expr='';
for(const k of ['7','8','9','/','4','5','6','*','1','2','3','-','0','.','=','+','C']){
 const b=document.createElement('button');b.textContent=k;
 b.onclick=()=>{if(k==='C'){expr=''}else if(k==='='){
   try{expr=String(Function('return ('+expr+')')())}catch(e){expr='Galti!'}
  }else{expr+=k}d.value=expr};
 document.getElementById('keys').appendChild(b)}
</script>"""
        style="input{font-size:28px;width:260px;text-align:right;padding:8px}#keys{display:grid;grid-template-columns:repeat(4,70px);gap:6px;justify-content:center;margin-top:10px}button{font-size:22px;padding:14px;cursor:pointer}"
    elif "todo" in low or "to-do" in low:
        body="""<input id="t" placeholder="Naya kaam likho"><button id="add">Jodo</button><ul id="list"></ul>
<script>
const list=document.getElementById('list');
document.getElementById('add').onclick=()=>{
 const v=document.getElementById('t').value.trim();if(!v)return;
 const li=document.createElement('li');li.textContent=v+' ';
 const done=document.createElement('button');done.textContent='Ho gaya';
 done.onclick=()=>li.style.textDecoration='line-through';
 const del=document.createElement('button');del.textContent='Hatao';
 del.onclick=()=>li.remove();
 li.append(done,del);list.appendChild(li);
 document.getElementById('t').value=''};
</script>"""
        style="input{font-size:18px;padding:8px}button{font-size:16px;padding:8px 14px;margin:4px;cursor:pointer}li{font-size:20px;text-align:left;margin:8px auto;width:fit-content}"
    elif "photo" in low:
        body="""<input type="file" accept="image/*" id="f"><br><img id="img" style="max-width:90%;margin:12px"><br>
<label>Chamkao <input type="range" id="br" min="50" max="200" value="100"></label>
<label>Rang <input type="range" id="sat" min="0" max="300" value="100"></label>
<button id="gray">Black-White</button>
<script>
const img=document.getElementById('img');
document.getElementById('f').onchange=e=>{img.src=URL.createObjectURL(e.target.files[0])};
const br=document.getElementById('br'),sat=document.getElementById('sat');
function apply(){img.style.filter='brightness('+br.value+'%) saturate('+sat.value+'%)'}
br.oninput=apply;sat.oninput=apply;
document.getElementById('gray').onclick=()=>img.style.filter='grayscale(100%)';
</script>"""
        style="button,input{font-size:16px;margin:6px}"
    else:
        body="""<header><h1>"""+title+"""</h1><p>Swagat hai! Ye tumhari website hai.</p></header>
<section><h2>Hum kya karte hain</h2><p>Yahan apni dukaan/kaam ki jaankari likho.</p>
<button id="btn">Sampark karo</button><p id="msg"></p></section>
<script>
document.getElementById('btn').onclick=()=>{
 document.getElementById('msg').textContent='Dhanyavaad! Hum jald sampark karenge.'};
</script>"""
        style="header{background:#1e293b;padding:30px;border-radius:12px}button{font-size:18px;padding:10px 22px;cursor:pointer}"
    return ("<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><title>"+title+"</title>\n"
      "<style>body{font-family:system-ui;margin:30px;background:#0b1020;color:#fff;text-align:center}"+style+"</style></head>\n"
      "<body><h2>"+title+"</h2>"+body+
      "\n<p style=\"opacity:.7\">Demo mode mein bana hai — model setup karne par aur bada/custom banega.</p>\n</body></html>\n")

def _demo_snake(title):
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>"""+title+"""</title>
<style>body{margin:0;background:#0b1020;color:#fff;font-family:system-ui;text-align:center}
canvas{background:#111827;display:block;margin:10px auto;border:2px solid #22c55e}</style></head>
<body><h2>Snake Game</h2><p>Arrow keys / W A S D se saanp ghumao, laal khana khao. Score: <b id="s">0</b></p>
<canvas id="c" width="400" height="400"></canvas>
<script>
const x=document.getElementById('c').getContext('2d'),cell=20;
let snake=[{x:10,y:10}],dir={x:1,y:0},food={x:15,y:10},score=0;
addEventListener('keydown',e=>{
 if(e.key==='ArrowUp'||e.key==='w')dir={x:0,y:-1};
 if(e.key==='ArrowDown'||e.key==='s')dir={x:0,y:1};
 if(e.key==='ArrowLeft'||e.key==='a')dir={x:-1,y:0};
 if(e.key==='ArrowRight'||e.key==='d')dir={x:1,y:0};
 if(e.key.startsWith('Arrow'))e.preventDefault()});
function frame(){
 const head={x:snake[0].x+dir.x,y:snake[0].y+dir.y};
 if(head.x<0||head.y<0||head.x>=20||head.y>=20||snake.some(p=>p.x===head.x&&p.y===head.y)){
  snake=[{x:10,y:10}];score=0;document.getElementById('s').textContent=0}
 else{snake.unshift(head);
  if(head.x===food.x&&head.y===food.y){score++;
   document.getElementById('s').textContent=score;
   food={x:Math.floor(Math.random()*20),y:Math.floor(Math.random()*20)}}
  else snake.pop()}
 x.clearRect(0,0,400,400);
 x.fillStyle='#ef4444';x.fillRect(food.x*cell,food.y*cell,cell-2,cell-2);
 x.fillStyle='#22c55e';
 for(const p of snake)x.fillRect(p.x*cell,p.y*cell,cell-2,cell-2);
 setTimeout(()=>requestAnimationFrame(frame),140)}
frame();
</script></body></html>
"""

def _demo_python(prompt,stamp):
    low=str(prompt).lower()
    if "factorial" in low:
        return "# Factorial\ndef factorial(n):\n    jawab = 1\n    for i in range(2, n + 1):\n        jawab = jawab * i\n    return jawab\n\ndef main():\n    n = int(input('Number likho: '))\n    print(n, 'ka factorial =', factorial(n))\n\nif __name__ == '__main__':\n    main()\n"
    if any(k in low for k in ("marks","percentage","grade","result")):
        return "# Marks / Percentage / Grade\ndef grade(percent):\n    if percent >= 90: return 'A+'\n    if percent >= 75: return 'A'\n    if percent >= 60: return 'B'\n    if percent >= 45: return 'C'\n    if percent >= 33: return 'D'\n    return 'Fail'\n\ndef main():\n    kul = float(input('Kul marks (total): '))\n    mile = float(input('Mile marks: '))\n    percent = mile / kul * 100 if kul else 0\n    print('Percentage:', round(percent, 2), '%')\n    print('Grade:', grade(percent))\n\nif __name__ == '__main__':\n    main()\n"
    if "calculator" in low:
        return "# Calculator\ndef calculate(a, op, b):\n    if op == '+':\n        return a + b\n    if op == '-':\n        return a - b\n    if op == '*':\n        return a * b\n    if op == '/':\n        return a / b if b != 0 else 'Zero se bhaag nahi hota'\n    return 'Galat nishaan'\n\ndef main():\n    a = float(input('Pehla number: '))\n    op = input('Nishaan (+ - * /): ').strip()\n    b = float(input('Dusra number: '))\n    print('Jawab:', calculate(a, op, b))\n\nif __name__ == '__main__':\n    main()\n"
    if "todo" in low or "to-do" in low:
        return "# To-Do list\nkaam = []\n\ndef dikhao():\n    if not kaam:\n        print('List khaali hai')\n    for i, k in enumerate(kaam, 1):\n        print(i, '-', k)\n\ndef main():\n    while True:\n        print('1) Kaam jodo  2) List dekho  3) Band karo')\n        choice = input('Number chuno: ').strip()\n        if choice == '1':\n            kaam.append(input('Kaam likho: '))\n        elif choice == '2':\n            dikhao()\n        elif choice == '3':\n            break\n        else:\n            print('1, 2 ya 3 likho')\n\nif __name__ == '__main__':\n    main()\n"
    if "guess" in low:
        return "# Number guessing game\nimport random\n\ndef main():\n    secret = random.randint(1, 100)\n    tries = 0\n    while True:\n        guess = int(input('1-100 mein number guess karo: '))\n        tries += 1\n        if guess < secret:\n            print('Aur bada number socho')\n        elif guess > secret:\n            print('Aur chhota number socho')\n        else:\n            print('Sahi! Kul', tries, 'baar mein pakda')\n            break\n\nif __name__ == '__main__':\n    main()\n"
    if "table" in low or "pahada" in low:
        return "# Pahada\ndef main():\n    n = int(input('Kis number ka pahada? '))\n    for i in range(1, 11):\n        print(n, 'x', i, '=', n * i)\n\nif __name__ == '__main__':\n    main()\n"
    return ("# Druscodar AI demo: "+stamp+"\n"
            "# Demo mode hai — asal bada program model setup ke baad banega.\n"
            "def main():\n    print("+repr(stamp)+")\n"
            "    print('Demo mode: Model Setup mein apni key/local model lagao, phir asal code banega.')\n\n"
            "if __name__ == '__main__':\n    main()\n")

def _demo_code(prompt,path,lang_id):
    stamp=re.sub(r'\s+',' ',str(prompt))[:80]
    if lang_id=="html":
        title=_html.escape(stamp or "Druscodar AI")
        if re.search(r"snake|साँप|सांप",str(prompt),re.I):
            return _demo_snake(title)
        if re.search(r"game|गेम",str(prompt),re.I) and _game_dimension(prompt)=="2D":
            return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<style>body{{margin:0;background:#0b1020;color:#fff;font-family:system-ui;text-align:center}}
canvas{{background:linear-gradient(#1e293b,#0b1020);display:block;margin:10px auto;border:2px solid #38bdf8}}</style></head>
<body><h2>🎮 {title}</h2><p>Arrow keys ya W/A/S/D se neele player ko ghumao, peele stars collect karo. Score: <b id="s">0</b></p>
<canvas id="c" width="640" height="420"></canvas>
<script>
const cv=document.getElementById('c'),x=cv.getContext('2d');
let player={{x:300,y:190,size:34,speed:4}},score=0,stars=[],keys={{}};
function spawnStar(){{stars.push({{x:20+Math.random()*600,y:20+Math.random()*380,size:14}})}}
for(let i=0;i<5;i++) spawnStar();
addEventListener('keydown',e=>{{keys[e.key]=1;if(e.key.startsWith('Arrow'))e.preventDefault()}});
addEventListener('keyup',e=>keys[e.key]=0);
function update(){{if(keys.ArrowLeft||keys.a)player.x-=player.speed;
 if(keys.ArrowRight||keys.d)player.x+=player.speed;
 if(keys.ArrowUp||keys.w)player.y-=player.speed;
 if(keys.ArrowDown||keys.s)player.y+=player.speed;
 player.x=Math.max(0,Math.min(640-player.size,player.x));
 player.y=Math.max(0,Math.min(420-player.size,player.y));
 for(const star of stars){{const dx=player.x+player.size/2-star.x,dy=player.y+player.size/2-star.y;
  if(Math.hypot(dx,dy)<32){{star.x=20+Math.random()*600;star.y=20+Math.random()*380;
   score++;document.getElementById('s').textContent=score}}}}}}
function drawPlayer(){{x.fillStyle='#22d3ee';x.fillRect(player.x,player.y,player.size,player.size);
 x.fillStyle='#fff';x.fillRect(player.x+8,player.y+10,6,6);x.fillRect(player.x+21,player.y+10,6,6)}}
function drawStars(){{x.fillStyle='#facc15';for(const star of stars){{
 x.beginPath();x.arc(star.x,star.y,star.size/2,0,Math.PI*2);x.fill()}}}}
function frame(){{update();x.clearRect(0,0,640,420);drawStars();drawPlayer();requestAnimationFrame(frame)}}
frame();
</script></body></html>
"""
        if re.search(r"game|गेम",str(prompt),re.I):
            return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<style>body{{margin:0;background:#0b1020;color:#fff;font-family:system-ui;text-align:center}}
canvas{{background:linear-gradient(#16213e,#0b1020);display:block;margin:10px auto;border:2px solid #38bdf8}}</style></head>
<body><h2>🎮 {title}</h2><p>A/D ya ←/→ se cube ghumao, laal blocks se bacho. Score: <b id="s">0</b></p>
<canvas id="c" width="640" height="420"></canvas>
<script>
const cv=document.getElementById('c'),x=cv.getContext('2d');let px=0,score=0,obs=[],keys={{}},t=0;
addEventListener('keydown',e=>keys[e.key]=1);addEventListener('keyup',e=>keys[e.key]=0);
function proj(wx,wy,wz){{const s=300/(wz+4);return[320+(wx-px)*s,300-wy*s,s]}}
function cube(wx,wy,wz,size,col){{const[a,b,s]=proj(wx,wy,wz),w=size*s;
 x.fillStyle=col;x.fillRect(a-w/2,b-w,w,w);
 x.fillStyle='rgba(255,255,255,.25)';x.fillRect(a-w/2,b-w,w,w/4)}}
function frame(){{t++;if(keys.a||keys.ArrowLeft)px=Math.max(-3,px-.08);
 if(keys.d||keys.ArrowRight)px=Math.min(3,px+.08);
 if(t%55===0)obs.push({{x:[-2,0,2][Math.floor(Math.random()*3)],z:26}});
 x.clearRect(0,0,640,420);x.strokeStyle='#38bdf8';
 for(let i=-3;i<=3;i++){{const[a,b]=proj(i,0,0),[c,d]=proj(i,0,30);
  x.beginPath();x.moveTo(a,b);x.lineTo(c,d);x.stroke()}}
 obs.sort((p,q)=>q.z-p.z);
 for(const o of obs){{o.z-=.22;cube(o.x,0,o.z,1.1,'#ef4444');
  if(o.z<.6&&o.z>-.4&&Math.abs(o.x-px)<.8){{score=0;obs=[];alert('💥 Takra gaye! Dobara shuru.')}}
  if(o.z<-.6&&!o.done){{o.done=1;score++;document.getElementById('s').textContent=score}}}}
 obs=obs.filter(o=>o.z>-2);cube(px,0,0,1,'#22d3ee');requestAnimationFrame(frame)}}
frame();
</script></body></html>
"""
        return _demo_html_app(prompt,title)
    if lang_id=="python":
        return _demo_python(prompt,stamp)
    lang=languages.get(lang_id)
    body=(lang["template"] if lang else "") or f"Druscodar AI: {stamp}\n"
    head=languages.comment_stamp(lang_id,stamp)
    return body if not head or head in body else head+body

def _demo(agent,prompt,context="",path="main.py",lang_id="python",multi=None):
    if multi:
        names=", ".join(sorted(multi))
        if agent=="planner": return f"Plan:\n1) Task samjho: {str(prompt)[:80]}\n2) Multi-file project banao: {names}\n3) Diff dekho, approve karo\n4) Preview mein poori website chalao, phir 🌐 Live karo"
        if agent=="coder": return multifile.files_to_text(multi)
        if agent=="reviewer": return f"Reviewer: {names} — teeno files ka diff dekho, link/script ke naam file se milte hain ya nahi check karo."
        if agent=="test": return "Test: approve karke preview chalao — design (CSS) aur button (JS) dono chalein to sahi hai. Phir 🌐 Live karo se link banao."
    if agent=="planner": return f"Plan:\n1) Task samjho: {str(prompt)[:80]}\n2) {path} mein code likho\n3) Diff dekho, approve karo\n4) Preview/run karke check karo"
    if agent=="coder": return f"```{lang_id}\n{_demo_code(prompt,path,lang_id)}```"
    if agent=="reviewer": return f"Reviewer: {path} ka diff dekho — '{str(prompt)[:50]}' ke hisaab se code sahi lage to approve karo. Galti ho to checkpoint se wapas la sakte ho."
    if agent=="debugger": return f"Debugger: {path} mein error aaye to Error Fix mein message chipkao, wajah aur fix milega."
    if agent=="security": return "Security: API key/password code mein mat likho, preview band dabbe (sandbox) mein chalta hai, hosted par terminal band hai."
    if agent=="test": return ("Test: approve karke Live Preview mein chalao, buttons/controls dabakar dekho." if lang_id=="html" else f"Test: approve karke {path} chalao (desktop/local par Run, hosted par code padh kar check karo).")
    return "OK"

_INSTRUCTIONS={
 "planner":"Sirf 5-8 chhoti lines ka plan do. Code bilkul mat likho, lambi kahani nahi. File ka naam plan mein rakho.",
 "coder":"Sirf EK fenced code block do — us file ka POORA naya content. Block ke bahar ek shabd bhi nahi. "
         "Code adhoora mat chhodo, syntax sahi rakho, saare bracket/tag band karo.",
 "reviewer":"Max 5 chhoti lines: kya check karna hai. Code block mat do.",
 "debugger":"Max 5 chhoti lines: sambhav error aur fix ka ishara. Code block mat do.",
 "security":"Max 5 chhoti lines: security dhyaan. Code block mat do.",
 "test":"Max 5 chhoti lines: kaise test karein. Code block mat do.",
}
def _agent_prompt(agent,prompt,context,path,lang,multi=None):
    extra=""
    if agent=="coder" and multi:
        names=", ".join(sorted(multi))
        extra=(f" Ye MULTI-FILE project hai. Sirf ye files banao: {names}. "
               "Har file ke liye pehle ek line '### FILE: <path>' likho, phir us file ka POORA content ek fenced code block mein. "
               "Blockon ke bahar kuch mat likho. index.html mein <link rel=\"stylesheet\" href=\"style.css\"> aur "
               "<script src=\"script.js\"></script> zaroor rakho; CSS sirf style.css mein, JavaScript sirf script.js mein "
               "(inline <style>/<script> mat likho). Bahar ki koi library/CDN/image nahi — sab apni files mein. "
               "Syntax sahi rakho, saare bracket/tag band karo, code adhoora mat chhodo.")
        return (f"Tum Druscodar AI ke {agent} agent ho.{extra}\n"
                f"Task: {prompt}\n{context}")
    if agent=="coder":
        if lang["id"]=="html":
            extra=(" Ye ek hi self-contained index.html hoga: CSS aur JavaScript usi file ke andar. "
                   "Browser game/website Python se nahi banta — HTML/CSS/JS hi likho. "
                   "Bahar ki library sirf cdnjs se (three.js wahi se), warna vanilla canvas/WebGL use karo. "
                   "Game ho to keyboard controls ke saath turant khelne layak banao.")
        else:
            extra=f" Code {lang['name']} mein likho, file {path} ka poora content do."
    return (f"Tum Druscodar AI ke {agent} agent ho. {_INSTRUCTIONS.get(agent,'Chhota jawab do.')}{extra}\n"
            f"Task: {prompt}\n{context}")

def run_agent(agent,prompt,context="",user_id=None,settings="fetch",path="main.py",lang_id="python",multi=None):
    lang=languages.get(lang_id) or languages.detect(path)
    try:
        text,provider=models.complete(_agent_prompt(agent,prompt,context,path,lang,multi),agent,user_id,settings=settings)
    except Exception:
        # Ganda technical error user ko kabhi nahi — saaf demo review.
        return _demo(agent,prompt,context,path,lang["id"],multi),"demo-fallback"
    if not text: return _demo(agent,prompt,context,path,lang["id"],multi),"demo"
    if str(text).startswith("[model error]") or str(text).startswith("[provider error"):
        return _demo(agent,prompt,context,path,lang["id"],multi),"demo-fallback"
    if agent!="coder":
        # Reviewer/debugger/security/test sirf review dein, doosra code nahi.
        cleaned=re.sub(r"```.*?```","",str(text),flags=re.S).strip()
        cleaned=re.sub(r"\[(model|provider) error[^\]]*\]","",cleaned).strip()
        if len(cleaned)<20:
            return _demo(agent,prompt,context,path,lang["id"],multi),"demo-fallback"
        return cleaned,provider
    return text,provider

def _shorten(agent,text):
    if agent=="coder": return text
    lines=[l for l in str(text).strip().splitlines() if l.strip()]
    return "\n".join(lines[:8 if agent=="planner" else 6])[:900]

NO_CHANGE_DIFF="File mein pehle se yahi code hai \u2014 koi badlaav nahi"
def _make_diff(old,new,path):
    """Diff banao; code wahi ka wahi ho to khaali box ki jagah saaf message."""
    diff="\n".join(difflib.unified_diff(old.splitlines(),new.splitlines(),
                                         fromfile=path,tofile=path,lineterm=""))
    return diff or NO_CHANGE_DIFF

def _base_hash(content):
    return hashlib.sha256(str(content or "").encode()).hexdigest()
def propose_patch(user_id,prompt,path="main.py",lang_id=None):
    path,lang=choose_target(prompt,path,lang_id)
    try: old=workspace.read_file(user_id,path)
    except Exception: old=""
    new=_demo_code(prompt,path,lang["id"])
    diff=_make_diff(old,new,path)
    pid=db.execute("INSERT INTO patches(user_id,path,diff,new_content,base_hash) VALUES(?,?,?,?,?)",(user_id,path,diff,new,_base_hash(old)))
    return {"id":pid,"path":path,"diff":diff,"status":"pending"}

class RateLimited(Exception): pass
class PlanRequired(Exception):
    """Server-side plan seema — client jo bhi bheje, faisla yahi hota hai."""
    code=403
    def __init__(self,msg): super().__init__(msg); self.msg=msg

def _multi_target(prompt,path,lang,plan,explicit_language,user_id):
    """Multi-file project bane to (files_dict_demo, base, is_web), warna None.
    Niyam: alag files saaf maangi + Free = Pro seema (403). Pro + website
    maang = apne aap 3 files. Free + website = purani ek file, jaisa tha.
    'Ek hi file' kaha to hamesha ek file."""
    if multifile.is_single_file_request(prompt): return None
    explicit=multifile.is_explicit_multifile(prompt)
    pro=credits.tier_of({"plan":plan}) in ("pro","team")
    if explicit and not pro:
        raise PlanRequired("🔒 Multi-file project (index.html + style.css + script.js alag files) "
                           "Pro plan feature hai — Pro (Rs.399/month) mein khulega. "
                           "Free/Standard mein ek file wali website/game bilkul waisa hi banta rahega.")
    website=multifile.is_website_request(prompt)
    if not explicit and not (pro and website and lang["id"]=="html"):
        return None
    if explicit and explicit_language and lang["id"]!="html":
        website=False
    is_web=lang["id"]=="html" or website
    base=""
    if is_web:
        # Pehle se multi-file folder mein kaam ho raha hai to wahi sudhaaro,
        # warna root mein saaf trio banao.
        folder=path.rsplit("/",1)[0] if "/" in path else ""
        if folder and path.lower().endswith((".html",".htm")):
            try: keys=set(workspace.all_files(user_id))
            except Exception: keys=set()
            if folder+"/style.css" in keys or folder+"/script.js" in keys:
                base=folder
        if re.search(r"\bgame\b",str(prompt or ""),re.I):
            # Multi-file game: demo game ko asal 3 files mein baanto.
            return multifile.split_single_html(
                _demo_code(prompt,"index.html","html"),base),base,True
        return multifile.demo_website_files(prompt,base),base,True
    folder=path.rsplit("/",1)[0] if "/" in path else ""
    if lang["id"]=="python":
        return multifile.demo_python_files(prompt,folder),folder,False
    ext="."+path.rsplit(".",1)[-1] if "." in path else ".txt"
    helper=(folder+"/" if folder else "")+"helper"+ext
    return {path:_demo_code(prompt,path,lang["id"]),
            helper:languages.comment_stamp(lang["id"],"helper file — madad wala hissa") or "helper\n"},folder,False

def _remap_base(files,expected):
    """Model ne sirf basename diye hon aur project folder mein ho to
    unhe sahi folder mein rakho; ajnabee file naam gira do."""
    if not files: return files
    by_base={p.rsplit("/",1)[-1]:p for p in expected}
    out={}
    for p,c in files.items():
        if p in expected: out[p]=c
        elif "/" not in p and p in by_base: out[by_base[p]]=c
        elif not expected: out[p]=c
    return out or files

def _parse_multi_output(text,expected,base,is_web):
    files=_remap_base(multifile.extract_files(text),expected)
    if is_web and multifile.main_html_path(files):
        files=multifile.normalize_web_files(files)
    err=multifile.validate_files(files)
    if not err and is_web and not multifile.main_html_path(files):
        err="index.html nahi mili"
    if err and is_web:
        # Model ek hi HTML de de to use asal 3 files mein baant do.
        single=extract_code(text,"html")
        if single and not sanity_check(single,"html"):
            split=multifile.split_single_html(single,base)
            if not multifile.validate_files(split):
                return split,None
    return files,err

def _retry_settings(settings):
    """Retry seema ke andar: hosted/free par output cap aadha."""
    if settings and (settings.get("_hosted_credit") or settings.get("_free_api")):
        out=dict(settings); out["max_output_tokens"]=credits.RETRY_OUTPUT_CAP
        return out
    return settings

def orchestrate(user_id,prompt,path="main.py",lang_id=None,runs_per_day=None,explicit_language=False,progress_key=None,plan="free"):
    orig_path=path
    path,lang=choose_target(prompt,path,lang_id,explicit_language)
    # Folder pehchan asal khuli file se — choose_target root index.html
    # de deta hai, usse purana trio folder kho jata.
    multi_info=_multi_target(prompt,path if _FILE_RE.search(str(prompt or "")) else orig_path,
                             lang,plan,explicit_language,user_id)
    multi=multi_info[0] if multi_info else None
    multi_base=multi_info[1] if multi_info else ""
    multi_web=multi_info[2] if multi_info else False
    if multi:
        path=multifile.main_html_path(multi) or sorted(multi)[0]
        if multi_web: lang=languages.get("html")
    ctx=(f"Target file: {path} ({lang['name']}). "
         +("Browser mein chalne wali cheez hai — index.html hi bane, Python nahi." if lang["id"]=="html" else ""))
    if multi:
        ctx=(f"Multi-file project hai — files: {', '.join(sorted(multi))}. "
             +("Website hai: index.html dhaancha, style.css design, script.js harkat." if multi_web else ""))
    # Roz ke runs IST raat 12 baje reset — boundary Python se, CURRENT_DATE nahi
    count_sql=("SELECT COUNT(*) n FROM agent_runs WHERE user_id=? AND created_at>=?::timestamptz"
               if db.is_pg() else
               "SELECT COUNT(*) n FROM agent_runs WHERE user_id=? AND created_at>=?")
    clean_path=workspace._guard(path)
    try: workspace.list_files(user_id)  # starter seed pehle, taaki base sahi rahe
    except Exception: pass
    reads=db.execute_many([
        (count_sql,(user_id,db.day_start_param())),
        ("SELECT provider,model,base_url,api_key_enc FROM model_settings WHERE user_id=?",(user_id,)),
        ("SELECT content FROM workspace_files WHERE user_id=? AND path=?",(user_id,clean_path))])
    settings=False
    if reads[1]:
        from . import providers
        r=reads[1][0]
        settings={"provider":r["provider"],"model":r["model"],"base_url":r["base_url"],
                  "api_key":providers.decrypt_secret(r["api_key_enc"])}
    # Credit niyam: paid plan + apni key nahi = humari key, 1 credit.
    # Apni key/local model ya Free = credit kabhi nahi kat-ta.
    plan_key=credits.plan_of({"plan":plan})
    credit_balance=None; cloud_charge_id=None
    if plan_key in credits.PAID_PLANS and cloud.is_desktop() and settings:
        pass  # desktop par apna local model/key lagaya hai: credit nahi katega, offline bhi chalega
    elif plan_key in credits.PAID_PLANS and cloud.is_desktop():
        # Ek account: credit website par katega, model website par chalega.
        try:
            cloud_charge_id,credit_balance=cloud.charge(user_id,"pipeline")
        except cloud.CloudError as e:
            raise credits.CreditError(e.code,e.msg,e.extra)
        settings={"provider":"druscodar-cloud","model":credits.MODEL_INFO["name"],
                  "base_url":"","api_key":"","charge_id":cloud_charge_id}
    elif plan_key in credits.PAID_PLANS:  # humari key, model hum set karte hain
        credits.require_hosted_or_message(plan_key)
        credit_balance=credits.charge(user_id,plan_key,"pipeline")
        settings=credits.hosted_settings("coder")
    elif plan_key in credits.BYO_PLANS and not settings:
        raise credits.CreditError(
            400, "🔑 Tumhara plan apni-key wala hai — pehle Model Setup mein "
                 "apna local model (Ollama) ya apni API key lagao, fir pipeline chalegi. "
                 "Credit limit nahi hai, kharcha tumhari key ka hoga.",
            {"reason": "byo_key_missing", "plan": plan_key})
    elif plan_key=="free" and not settings and credits.free_key() and not cloud.is_desktop():
        # Teesra raasta: Druscodar Free API (Dhruv ki free Gemini key).
        # Apni key/local lagaya ho to upar settings hota, yahan nahi
        # aate — free quota sirf Free API par kat-ta hai.
        credits.reserve_free(user_id)
        settings=credits.free_settings()
    elif runs_per_day is not None and plan_key in ("free",)+credits.BYO_PLANS \
            and security.reserve_daily(user_id,"agent_run",runs_per_day,
                                       reads[0][0]["n"] if reads[0] else 0) is None:
        raise RateLimited(f"Aaj ke {runs_per_day} agent runs khatm — kal raat 12 baje (IST) "
                          "renew honge"
                          + (", ya Standard (Rs.149/month, bina API key) le lo"
                             if plan_key=="free" else " (fair-use cap hai)"))
    old=reads[2][0]["content"] if reads[2] else ""
    if not old:
        try: old=workspace.read_file(user_id,clean_path)
        except Exception: old=""
    old_files={}
    if multi:
        try:
            existing=workspace.all_files(user_id)
            old_files={p:existing.get(p,"") for p in multi}
        except Exception:
            old_files={p:"" for p in multi}
        have={p:c for p,c in old_files.items() if c}
        coder_ctx=ctx+("\nFiles ka abhi ka content (inhi ko sudhaar kar har file ka poora naya content do):\n"
                       +multifile.files_to_text({p:c[:2500] for p,c in have.items()})
                       if have else "\nFiles abhi nayi hain.")
    else:
        coder_ctx=ctx+(f"\nFile ka abhi ka content (isi ko sudhaar kar poora naya content do):\n{old[:4000]}" if old else "\nFile abhi khaali/nayi hai.")
    steps=[None]*len(AGENTS)
    _progress_reset(user_id,progress_key)
    if not settings and models.route()=="demo":
        for i,a in enumerate(AGENTS):
            steps[i]={"agent":a,"provider":"demo","output":_demo(a,prompt,ctx,path,lang["id"],multi)}
            _progress(user_id,progress_key,a,"done")
    else:
        ex=ThreadPoolExecutor(max_workers=len(AGENTS))
        try:
            futs={ex.submit(run_agent,a,prompt,coder_ctx if a=="coder" else ctx,
                            user_id,settings,path,lang["id"],multi):i for i,a in enumerate(AGENTS)}
            # Jo agent pehle khatm, uska tick pehle — asal completion order.
            try:
                for fut in as_completed(futs,timeout=35):
                    i=futs[fut]
                    try: text,provider=fut.result()
                    except Exception: text,provider=_demo(AGENTS[i],prompt,ctx,path,lang["id"],multi),"demo-fallback"
                    steps[i]={"agent":AGENTS[i],"provider":provider,"output":text}
                    _progress(user_id,progress_key,AGENTS[i],"done")
            except FutTimeout:
                pass
            for fut,i in futs.items():
                if steps[i] is None:
                    steps[i]={"agent":AGENTS[i],"provider":"demo-fallback",
                              "output":_demo(AGENTS[i],prompt,ctx,path,lang["id"],multi)}
                    _progress(user_id,progress_key,AGENTS[i],"done")
        finally:
            ex.shutdown(wait=False,cancel_futures=True)
    # Coder ka code asal mein file patch bane — sirf chat text nahi.
    coder=steps[AGENTS.index("coder")]
    files=None
    if multi:
        files,err=_parse_multi_output(coder["output"],multi,multi_base,multi_web)
        if err and coder["provider"] not in ("demo","demo-fallback"):
            retry_ctx=coder_ctx+(f"\nPichhla output galat tha: {err}. Ab har file '### FILE: <path>' + fenced block mein do, "
                                 f"sirf ye files: {', '.join(sorted(multi))}. Kuch aur mat likho.")
            text,provider=run_agent("coder",prompt,retry_ctx,user_id,_retry_settings(settings),path,lang["id"],multi)
            files2,err2=_parse_multi_output(text,multi,multi_base,multi_web)
            if not err2: files,err,coder["provider"]=files2,None,provider
            else: err=err2
        code=None
    else:
        code=extract_code(coder["output"],lang["id"])
        err=sanity_check(code,lang["id"]) if code else "coder ne code block diya hi nahi, sirf text diya"
        if err and coder["provider"] not in ("demo","demo-fallback"):
            retry_ctx=coder_ctx+f"\nPichhla code galat tha: {err}. Ab sirf ek fenced code block mein poora sahi code do, kuch aur nahi."
            text,provider=run_agent("coder",prompt,retry_ctx,user_id,_retry_settings(settings),path,lang["id"])
            code2=extract_code(text,lang["id"])
            err2=sanity_check(code2,lang["id"]) if code2 else "coder ne code block diya hi nahi, sirf text diya"
            if not err2:
                code,err,coder["provider"]=code2,None,provider
            else:
                err=err2
    for s in steps:
        if s["agent"]!="coder": s["output"]=_shorten(s["agent"],s["output"])
    if err:
        _progress(user_id,progress_key,"explainer","failed")
        # Humari key par code na bane to credit wapas — paisa barbaad nahi.
        if cloud_charge_id:
            credit_balance=cloud.refund(user_id,cloud_charge_id) or credit_balance
        elif credit_balance is not None:
            credit_balance=credits.refund(user_id,plan_key,"pipeline")
        if settings and settings.get("_free_api"):
            credits.release_free(user_id)  # code na bane to free quota wapas
        coder["output"]=f"⚠️ Code file mein nahi lagaya gaya: {err}. Dobara try karo."
        result={"patch":None,"error":f"Coder ka code sahi nahi aaya ({err}) — file mein kuch nahi badla. Dobara pipeline chalao."}
        rid=_save_run(user_id,prompt,steps,result,status="failed")
        return {"run_id":rid,"steps":steps,"patch":None,"error":result["error"],
                "language":lang["name"],"path":path,"credits":credit_balance,
                "preview":{"path":path,"kind":"html"} if lang["id"]=="html" else None}
    if multi:
        main=multifile.main_html_path(files) or path
        path=main
        explain_src=multifile.bundle_html(files,main) if multi_web else files[main]
        coder["output"]=(f"✅ Multi-file project taiyaar hai: {', '.join(sorted(files))} "
                         f"({sum(len(c.splitlines()) for c in files.values())} lines kul) — "
                         "neeche diff dekho, approve karne par saari files lagengi.")
        _progress(user_id,progress_key,"explainer","running")
        explanation,exp_provider=make_explanation(user_id,prompt,path,lang,explain_src,
                                                  settings,coder["provider"],files=files)
        _progress(user_id,progress_key,"explainer","done")
        steps.insert(AGENTS.index("coder")+1,
                     {"agent":"explainer","provider":exp_provider,"output":explanation})
        diff="\n\n".join(d for d in ("\n".join(difflib.unified_diff(
            old_files.get(p,"").splitlines(),files[p].splitlines(),
            fromfile=p,tofile=p,lineterm="")) for p in sorted(files)) if d) or NO_CHANGE_DIFF
        new_content=json.dumps({"__multifile__":1,"files":files})
        patch_extra={"files":sorted(files),"multifile":True}
    else:
        new_content=code if code.endswith("\n") else code+"\n"
        coder["output"]=(f"✅ Code taiyaar hai: {path} ({len(new_content.splitlines())} lines) — "
                         "neeche diff dekho, approve karne par file mein lagega.")
        # Kahani ki jagah asal code ki hissa-dar-hissa samjhais (code banne ke baad hi).
        _progress(user_id,progress_key,"explainer","running")
        explanation,exp_provider=make_explanation(user_id,prompt,path,lang,new_content,settings,coder["provider"])
        _progress(user_id,progress_key,"explainer","done")
        steps.insert(AGENTS.index("coder")+1,
                     {"agent":"explainer","provider":exp_provider,"output":explanation})
        diff=_make_diff(old,new_content,path)
        patch_extra={}
    base_hash=_base_hash(json.dumps(old_files,sort_keys=True) if multi else old)
    if db.is_pg():
        rows=db.execute_many([(
            "WITH p AS (INSERT INTO patches(user_id,path,diff,new_content,base_hash) VALUES(?,?,?,?,?) RETURNING id),"
            "r AS (INSERT INTO agent_runs(user_id,prompt,status,steps,result) "
            "SELECT ?,?::text,'awaiting_approval',?::text,"
            "jsonb_build_object('id',p.id,'path',?::text,'diff',?::text,'status','pending')::text FROM p RETURNING id),"
            "a AS (INSERT INTO audit_log(user_id,action,detail) VALUES(?,'agent_run',?)) "
            "SELECT p.id AS patch_id, r.id AS id FROM p,r",
            (user_id,path,diff,new_content,base_hash,user_id,prompt,json.dumps(steps),path,diff,
             user_id,prompt[:200]))])[0]
        pid,rid=rows[0]["patch_id"],rows[0]["id"]
    else:
        pid=db.execute("INSERT INTO patches(user_id,path,diff,new_content,base_hash) VALUES(?,?,?,?,?)",
                       (user_id,path,diff,new_content,base_hash))
        patch_tmp={"id":pid,"path":path,"diff":diff,"status":"pending",**patch_extra}
        rid=_save_run(user_id,prompt,steps,patch_tmp)
    patch={"id":pid,"path":path,"diff":diff,"status":"pending",**patch_extra}
    warnings=[]
    if path!=orig_path:
        warnings.append(f"⚠️ File badal gayi hai: tum {orig_path} par the, "
                        f"code {path} ke liye bana hai — approve karne par "
                        f"{path} mein lagega, {orig_path} waisi hi rahegi.")
    if settings and settings.get("_paid_fallback"):
        warnings.append("ℹ️ Tumhara paid plan abhi humari API (Gemini "
                        "Flash-Lite) par chal raha hai — credits wahi "
                        "kat rahe hain, koi rukawat nahi hai.")
    warning=None
    if coder["provider"] in ("demo","demo-fallback") and settings:
        # Model fail hua, demo code bana — user ko saaf batao, aur
        # credit kata tha to wapas karo (demo ke paise nahi).
        warning=("Model se jawab nahi aaya, isliye ye code demo mode mein bana hai. "
                 "API key/model check karke dobara chalao.")
        if cloud_charge_id:
            credit_balance=cloud.refund(user_id,cloud_charge_id) or credit_balance
            warning+=" Kata hua credit wapas kar diya gaya hai."
        elif credit_balance is not None:
            credit_balance=credits.refund(user_id,plan_key,"pipeline")
        if settings and settings.get("_free_api"):
            credits.release_free(user_id)  # code na bane to free quota wapas
            warning+=" Kata hua credit wapas kar diya gaya hai."
    if warning: warnings.append(warning)
    if explicit_language and _is_web_request(prompt) and lang["id"] not in ("html","javascript"):
        warnings.append(f"Tumne {lang['name']} chuna hai, isliye website/game ki jagah {lang['name']} code bana hai. "
                 "Browser wali cheez chahiye to language HTML karo ya file index.html kholo.")
    warning=" ".join(warnings) or None
    return {"run_id":rid,"steps":steps,"patch":patch,"language":lang["name"],"path":path,"warning":warning,
            "explanation":explanation,"credits":credit_balance,
            "preview":{"path":path,"kind":"html"} if lang["id"]=="html" else None}
def _save_run(user_id,prompt,steps,patch,status="awaiting_approval"):
    rows=db.execute_many([
        ("INSERT INTO agent_runs(user_id,prompt,status,steps,result) VALUES(?,?,?,?,?) RETURNING id",
         (user_id,prompt,status,json.dumps(steps),json.dumps(patch))),
        ("INSERT INTO audit_log(user_id,action,detail) VALUES(?,?,?)",
         (user_id,"agent_run",prompt[:200]))])[0]
    return rows[0]["id"] if rows else None
def apply_patch(user_id,patch_id):
    # Atomic claim pehle: parallel approve mein sirf ek jeetega,
    # doosra saaf error lega (patch do baar nahi lagega).
    claimed=db.execute_returning(
        "UPDATE patches SET status='applying' WHERE id=? AND user_id=? AND status='pending' RETURNING id",
        (patch_id,user_id))
    p=db.one("SELECT * FROM patches WHERE id=? AND user_id=?",(patch_id,user_id))
    if not p: raise ValueError("Patch nahi mila — dobara pipeline chalao")
    if not claimed:
        raise ValueError("Ye patch pehle hi "+("lag chuka hai" if p["status"] in ("applied","applying") else "reject ho chuka hai")+" — dobara pipeline chalao")
    try:
        return _apply_claimed_patch(user_id,patch_id,p)
    except Exception:
        # Fail ho to patch wapas pending (dobara try ho sake)
        try: db.execute("UPDATE patches SET status='pending' WHERE id=? AND status='applying'",(patch_id,))
        except Exception: pass
        raise
def _apply_claimed_patch(user_id,patch_id,p):
    files=None
    raw=str(p["new_content"] or "")
    if raw.startswith('{"__multifile__"'):
        try:
            data=json.loads(raw)
            if isinstance(data,dict) and data.get("__multifile__")==1 \
                    and isinstance(data.get("files"),dict):
                files={str(k):str(v) for k,v in data["files"].items()}
        except Exception:
            files=None
        if not files or multifile.validate_files(files):
            raise ValueError("multi-file patch kharab hai — dobara pipeline chalao")
    # Stale patch rok: file beech mein badli ho (manual edit / naya patch
    # lag gaya) to purana patch naya kaam nahi udayega.
    base=p.get("base_hash") if isinstance(p,dict) else None
    if base:
        try: existing=workspace.all_files(user_id)
        except Exception: existing={}
        if files:
            cur=_base_hash(json.dumps({k:existing.get(k,"") for k in files},sort_keys=True))
            already=all(existing.get(k)==v for k,v in files.items())
        else:
            cur=_base_hash(existing.get(p["path"],""))
            already=existing.get(p["path"],"")==p["new_content"]
        if cur!=base and not already:
            raise ValueError("File beech mein badal gayi hai (tumne khud edit kiya ya naya code lag gaya) — "
                             "ye purana patch lagane se naya kaam ud jayega, isliye roka. Dobara pipeline chalao.")
    commit=workspace.checkpoint(user_id,f"before patch {patch_id}")
    if files:
        for fpath in sorted(files):
            workspace.write_file(user_id,workspace._guard(fpath),files[fpath])
    else:
        workspace.write_file(user_id,p["path"],p["new_content"])
    db.execute("UPDATE patches SET status='applied',checkpoint=? WHERE id=? AND status='applying'",(commit,patch_id))
    db.audit(user_id,"patch_applied",patch_id)
    out={"status":"applied","checkpoint":commit,"path":p["path"]}
    if files: out["files"]=sorted(files)
    return out
def reject_patch(user_id,patch_id):
    p=db.one("SELECT status FROM patches WHERE id=? AND user_id=?",(patch_id,user_id))
    if not p: raise ValueError("Patch nahi mila")
    if p["status"]!="pending":
        raise ValueError("Ye patch pehle hi "+("lag chuka hai, reject nahi ho sakta" if p["status"]=="applied" else "reject ho chuka hai"))
    rows=db.execute_returning(
        "UPDATE patches SET status='rejected' WHERE id=? AND user_id=? AND status='pending' RETURNING id",
        (patch_id,user_id))
    if not rows: raise ValueError("Ye patch pehle hi lag/reject ho chuka hai")
    return {"status":"rejected"}
