"""Stage 3: project share link (Free), zip download (Pro),
assignment report PDF (Pro).

Suraksha ke niyam (kabhi kam nahi):
- Share token 256-bit random hai, DB mein sirf uska SHA-256 hash
  rehta hai — DB leak ho jaye tab bhi link nahi banta.
- Share mein sirf wahi file/project ka snapshot jata hai jo malik
  ne chuna; email, API key, dusri files kabhi nahi.
- Share page par har text HTML-escape hota hai (XSS nahi), preview
  alag route par CSP sandbox + iframe sandbox="allow-scripts" mein
  chalta hai (allow-same-origin kabhi nahi).
- Malik kabhi bhi share band (revoke) kar sakta hai; band link
  turant 404 deta hai (no-store cache).
- Zip/PDF ki Pro seema server par hai — plan user record se aata
  hai, client ke bheje plan par bharosa nahi.
- Zip entry naam guard se guzarte hain: ../, absolute path, drive
  letter wala naam zip mein ghus hi nahi sakta.
"""
import datetime, hashlib, html, io, json, re, secrets, zipfile
from . import agents, db, languages, multifile, pdfmini, workspace
from .features import FeatureError, _plan

SHARE_MAX_FILES = 50
SHARE_MAX_BYTES = 512_000
SHARE_MAX_ACTIVE = 20
ZIP_MAX_FILES = 200
ZIP_MAX_BYTES = 5_000_000
REPORT_MAX_CODE_LINES = 800
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{32,64}")

def _require_pro(user, feature):
    # Zip/PDF sirf Pro/Team tier mein (humari key ya apni key, dono).
    # Standard/Free mein share + Live link khula hai.
    if _plan(user) not in ("pro", "team"):
        raise FeatureError(
            403, f"{feature} Pro plan feature hai — Pro (Rs.399/month, API hum denge) "
                 "ya Pro Apni Key (Rs.99/month) mein khulega. "
                 "Share link aur Live link abhi bhi bana sakte ho.",
            {"upgrade": True, "plan": _plan(user)})

_SENSITIVE_RE=re.compile(r"(secret|private|password|passwd|api[-_]?key|token|credential|\.env)",re.I)
_SECRET_CONTENT_RE=re.compile(r"(sk-[A-Za-z0-9_-]{16,}|AIza[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16})")
def _drop_sensitive(files):
    """Poore-project share mein private/secret naam ya key-jaisi cheez
    wali file kabhi nahi jayegi. (excluded list wapas)"""
    kept,excluded={},{}
    for pth,c in files.items():
        if _SENSITIVE_RE.search(pth) or _SECRET_CONTENT_RE.search(str(c)):
            excluded[pth]=c
        else: kept[pth]=c
    return kept,sorted(excluded)
def _select_files(user_id, path):
    """path khaali = poora project; file = sirf woh; folder = uske
    andar ki files. Hamesha sirf isi user ki files."""
    allf = workspace.all_files(user_id)
    if not allf:
        raise FeatureError(404, "Workspace khaali hai — pehle kuch banao")
    path = str(path or "").strip().strip("/")
    if not path or path == ".":
        return allf
    clean = workspace._guard(path)          # traversal -> ValueError
    if clean in allf:
        return {clean: allf[clean]}
    prefix = clean + "/"
    sub = {p: c for p, c in allf.items() if p.startswith(prefix)}
    if not sub:
        raise FeatureError(404, "File/project nahi mila: " + clean)
    return sub

def _main_path(files, chosen=""):
    if chosen and chosen in files:
        return chosen
    for cand in ("index.html", "main.py", "main.html", "app.py"):
        hits = [p for p in files if p.rsplit("/", 1)[-1] == cand]
        if hits:
            return sorted(hits, key=lambda p: (p.count("/"), p))[0]
    return sorted(files)[0]

def _clean_title(title, main_path):
    t = re.sub(r"\s+", " ", str(title or "")).strip()[:120]
    if t:
        return t
    base = main_path.rsplit("/", 1)[-1]
    stem = base.rsplit(".", 1)[0].replace("-", " ").replace("_", " ")
    return (stem.strip().title() or "Mera Project") + " Project"

# Samjhais agent-panel ke liye likhi hai ("approve karo"); share/report
# padhne wale ke liye wohi baat seedhi bhasha mein.
_REWORD = [
    ("approve karte hi preview mein dikhega", "preview mein dikhta hai"),
    ("approve karte hi preview mein khel sakte ho", "preview mein khel sakte ho"),
    ("**Approve Patch** dabao, phir upar **▶ Run** dabao",
     "Druscodar AI mein file kholo aur **▶ Run** dabao"),
    ("**Approve Patch** dabao — code file mein lag jayega, phir run/preview karke dekho.",
     "Druscodar AI mein file kholkar run/preview karke dekho."),
    ("agent ko bolo", "Druscodar AI ko bolo"),
    ("agent ko saaf bolo", "Druscodar AI ko saaf bolo"),
    ("agent ko dobara bolo", "Druscodar AI ko dobara bolo"),
]
def _explanation(title, main_path, code, files=None):
    lang = languages.detect(main_path)["id"]
    if files and len(files) > 1 and main_path.lower().endswith((".html", ".htm")):
        code = multifile.bundle_html(files, main_path)
        text = agents.explain_code(title, main_path, lang, code, files=files)
    else:
        text = agents.explain_code(title, main_path, lang, code)
    for a, b in _REWORD:
        text = text.replace(a, b)
    # "tumhari maang: <title>" share/report padhne wale ke liye ajnabee hai
    text = re.sub(r"\s*—\s*tumhari maang:[^.]*", "", text)
    return text[:16000]

# =====================================================================
# 1) Share link (Free)
# =====================================================================
def _insert_share(user, files, main, title, action="share_create"):
    if len(files) > SHARE_MAX_FILES:
        raise FeatureError(413, f"Share mein zyada se zyada {SHARE_MAX_FILES} "
                                "files — ek file ya chhota folder chuno")
    total = sum(len(c.encode()) for c in files.values())
    if total > SHARE_MAX_BYTES:
        raise FeatureError(413, "Share ke liye project bahut bada hai — "
                                "ek file chuno ya files chhoti karo")
    title = _clean_title(title, main)
    token = secrets.token_urlsafe(32)       # 256-bit, guess nahi hoga
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    # Atomic cap: INSERT tabhi jab active shares limit se kam hon —
    # parallel create bhi cap nahi tod sakta.
    rows = db.execute_returning(
        "INSERT INTO shares(user_id,token_hash,title,main_path,files,explanation) "
        "SELECT ?,?,?,?,?,? WHERE (SELECT COUNT(*) FROM shares "
        "WHERE user_id=? AND revoked=0) < ? RETURNING id",
        (user["id"], token_hash, title, main,
         json.dumps(files), _explanation(title, main, files[main], files),
         user["id"], SHARE_MAX_ACTIVE))
    if not rows:
        raise FeatureError(409, f"{SHARE_MAX_ACTIVE} share link pehle se "
                                "chalu hain — purana band karke naya banao")
    sid = rows[0]["id"]
    db.audit(user["id"], action, main)
    return {"id": sid, "url": "/s/" + token, "title": title,
            "main_path": main, "files": sorted(files),
            "note": "Ye link abhi copy kar lo — suraksha ke liye server "
                    "par sirf iska hash rehta hai, link dobara nahi dikhega."}

def create_share(user, path="", title=""):
    files = _select_files(user["id"], path)
    chosen = workspace._guard(str(path or "").strip().strip("/")) \
        if str(path or "").strip() not in ("", ".") else ""
    if chosen and chosen in files and chosen.lower().endswith((".html",".htm")):
        files=multifile.website_files(workspace.all_files(user["id"]),chosen)
    # Private/secret file kisi bhi share mein nahi — poora project ho,
    # folder ho ya ek file khud chuni ho.
    files,excluded=_drop_sensitive(files)
    if not files:
        raise FeatureError(400,"Share karne layak file nahi mili — private/secret files share nahi hoti")
    main = _main_path(files, chosen)
    if not str(files.get(main,"")).strip():
        raise FeatureError(400,"Ye file khaali hai — pehle kuch code banao, phir share karo")
    out=_insert_share(user, files, main, title)
    if excluded:
        out["excluded_files"]=excluded
        out["note"]+=" Private/secret lagne wali files link mein nahi gayi: "+", ".join(excluded)
    return out

# =====================================================================
# 1b) Ek-click Live link (Free) — share preview hi website ka live roop
# =====================================================================
def create_live(user, path="", title=""):
    """Bani website ka live link ek click mein. Alag hosting nahi:
    share wala preview hi live website hai — multi-file ho to
    index.html+style.css+script.js jod kar chalti hai. Sirf website
    ki files jati hain, private note/dusri file kabhi nahi. Link
    kabhi bhi band (revoke) ho sakta hai."""
    allf = workspace.all_files(user["id"])
    if str(path or "").strip() not in ("","."):
        clean=workspace._guard(str(path).strip().strip("/"))
        if clean in allf and not clean.lower().endswith((".html",".htm",".css",".js")):
            raise FeatureError(400,f"'{clean}' website file nahi hai — Live ke liye index.html chuno")
    main = multifile.resolve_main(allf, path)
    if not main:
        raise FeatureError(400, "Live karne ke liye website (index.html) "
                                "chahiye — pehle agent/template se website "
                                "banao, phir 🌐 Live karo dabao")
    files = multifile.website_files(allf, main)
    files, _excluded = _drop_sensitive(files)
    if main not in files:
        raise FeatureError(400,"Ye file private/secret lagti hai — Live nahi ho sakti")
    out = _insert_share(user, files, main, title, action="live_create")
    out["live_url"] = out["url"] + "/preview/"
    out["note"] = ("Ye tumhari website ka live preview link hai — jiske paas "
                   "link hai, woh bina login poori website chala kar dekh "
                   "sakta hai. Ye alag hosting nahi hai, Druscodar par hi "
                   "chalta hai aur kabhi bhi band kar sakte ho. Dhyaan: "
                   "link se /preview/ hata kar code + samjhais wala page "
                   "bhi khul sakta hai, isliye private cheez website mein "
                   "mat daalo. Link abhi copy kar lo — server par sirf "
                   "iska hash rehta hai, dobara nahi dikhega.")
    return out

def list_shares(user):
    rows = db.query(
        "SELECT id,title,main_path,revoked,views,created_at FROM shares "
        "WHERE user_id=? ORDER BY id DESC LIMIT 50", (user["id"],))
    return {"shares": [{"id": r["id"], "title": r["title"],
                        "main_path": r["main_path"],
                        "revoked": bool(int(r["revoked"] or 0)),
                        "views": int(r["views"] or 0),
                        "created_at": str(r["created_at"])} for r in rows]}

def revoke_share(user, share_id):
    row = db.one("SELECT id FROM shares WHERE id=? AND user_id=?",
                 (share_id, user["id"]))
    if not row:      # dusre ka share = hai hi nahi (oracle nahi)
        raise FeatureError(404, "Share nahi mila")
    db.execute("UPDATE shares SET revoked=1 WHERE id=?", (share_id,))
    db.audit(user["id"], "share_revoke", str(share_id))
    return {"ok": True, "revoked": True}

def get_share(token):
    """Public lookup: sahi token + band nahi = share; warna None.
    Galat/band dono par ek jaisa jawab (kaun sa hai, pata nahi)."""
    if not token or not _TOKEN_RE.fullmatch(str(token)):
        return None
    row = db.one("SELECT * FROM shares WHERE token_hash=?",
                 (hashlib.sha256(str(token).encode()).hexdigest(),))
    if not row or int(row["revoked"] or 0):
        return None
    try:
        files = json.loads(row["files"])
    except Exception:
        return None
    if not isinstance(files, dict) or row["main_path"] not in files:
        return None
    return {"id": row["id"], "title": row["title"] or "Mera Project",
            "main_path": row["main_path"], "files": files,
            "explanation": row["explanation"] or ""}

def count_view(share_id):
    try:
        db.execute("UPDATE shares SET views=views+1 WHERE id=?", (share_id,))
    except Exception:
        pass

# ---- share page (server-rendered, har text escape) ----
def _md_html(text):
    """Samjhais ka halka markdown -> HTML. Pehle poora escape, phir
    sirf **bold**/`code`/heading/bullet ke nishaan — user ka HTML
    kabhi page ka hissa nahi banta."""
    out, in_list = [], False
    def inline(s):
        s = html.escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        return re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    for raw in str(text or "").split("\n"):
        line = raw.strip()
        if not line:
            if in_list:
                out.append("</ul>"); in_list = False
            continue
        if "**Lesson" in line or re.match(r"^[^\w]*\*\*(Kaise|Badalna|Present)",
                                          line):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append("<h3>" + inline(line) + "</h3>")
        elif re.match(r"^\*\*Topic\s*\d+", line):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append("<h4>" + inline(line) + "</h4>")
        elif line.startswith("- "):
            if not in_list:
                out.append("<ul>"); in_list = True
            out.append("<li>" + inline(line[2:]) + "</li>")
        else:
            if in_list:
                out.append("</ul>"); in_list = False
            out.append("<p>" + inline(line) + "</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)

_SHARE_CSS = """*{box-sizing:border-box}body{font-family:system-ui,sans-serif;
margin:0;background:#0b1020;color:#eef2ff;line-height:1.55}
.wrap{max-width:880px;margin:0 auto;padding:24px 16px 48px}
.brand{display:flex;justify-content:space-between;align-items:center;gap:12px;
flex-wrap:wrap}.brand b{font-size:20px}.cta{background:linear-gradient(135deg,
#5b5bd6,#22d3ee);color:#fff;text-decoration:none;padding:10px 16px;
border-radius:10px;font-weight:700}
h1{margin:18px 0 4px}.muted{color:#aab3d6}
.card{background:#171d38;border:1px solid #2c3766;border-radius:16px;
padding:18px;margin:16px 0}pre{background:#0f1430;border:1px solid #2c3766;
border-radius:12px;padding:14px;overflow:auto;font-size:13px;line-height:1.5}
code{background:#0f1430;padding:1px 5px;border-radius:5px}
pre code{background:none;padding:0}
iframe{width:100%;height:480px;border:1px solid #2c3766;border-radius:12px;
background:#fff}h3{margin-top:22px}h4{margin:16px 0 4px}li{margin:5px 0}
.filetag{display:inline-block;background:#232b52;border-radius:999px;
padding:2px 10px;margin:2px;font-size:13px}
footer{text-align:center;color:#aab3d6;margin-top:28px}"""

def render_share_page(share, token):
    e = html.escape
    files = share["files"]
    main = share["main_path"]
    is_html = main.lower().endswith((".html", ".htm"))
    preview = ""
    if is_html:
        # sandbox="allow-scripts" hi hai — allow-same-origin KABHI nahi,
        # preview ka code is page/visitor ke data ko chhu nahi sakta.
        preview = ('<div class="card"><h2>👁️ Live Preview</h2>'
                   f'<iframe sandbox="allow-scripts" '
                   f'src="/s/{e(token, quote=True)}/preview" '
                   f'title="Project preview"></iframe></div>')
    code_blocks = []
    for path in sorted(files, key=lambda p: (p != main, p)):
        code_blocks.append(
            f'<h3>💻 {e(path)}</h3><pre><code>{e(files[path])}</code></pre>')
    tags = "".join(f'<span class="filetag">{e(p)}</span>' for p in sorted(files))
    multi_note = (f" Ye website {len(files)} alag files se bani hai — "
                  "preview mein sab jod kar chalti hai."
                  if len(files) > 1 and is_html else "")
    return f"""<!doctype html>
<html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{e(share['title'])} — Druscodar AI</title>
<style>{_SHARE_CSS}</style></head>
<body><div class="wrap">
<div class="brand"><b>🚀 Druscodar AI</b>
<a class="cta" href="/">Apna project banao — free hai →</a></div>
<h1>{e(share['title'])}</h1>
<p class="muted">Ye project Druscodar AI se banaya gaya hai.
Neeche live preview, poora code aur teacher jaisi samjhais hai —
bina login, sabke liye khula.{multi_note}</p>
<p>{tags}</p>
{preview}
<div class="card"><h2>📖 Code samjho — teacher ki class</h2>
{_md_html(share['explanation'])}</div>
<div class="card"><h2>🧾 Poora code</h2>{''.join(code_blocks)}</div>
<footer><p>Pasand aaya? <a href="/" style="color:#22d3ee">Druscodar AI</a>
par apna project banao — coding teacher jaisi samjhais ke saath, free mein
shuru karo.</p></footer>
</div></body></html>"""

def render_share_missing():
    return f"""<!doctype html>
<html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Link nahi mila — Druscodar AI</title>
<style>{_SHARE_CSS}</style></head>
<body><div class="wrap">
<div class="brand"><b>🚀 Druscodar AI</b>
<a class="cta" href="/">Apna project banao — free hai →</a></div>
<h1>Ye link nahi mila</h1>
<p class="muted">Link galat hai ya malik ne share band kar diya hai.
Jisne bheja tha, usse naya link maango — ya khud apna project banao.</p>
</div></body></html>"""

# =====================================================================
# 2) Zip download (Pro)
# =====================================================================
def _safe_zip_name(path):
    """Zip entry naam: traversal/absolute/drive/backslash sab band.
    Galat naam None (zip mein ghusega hi nahi)."""
    s = str(path or "")
    if "\\" in s or s.startswith("/") or re.match(r"^[A-Za-z]:", s):
        return None
    try:
        clean = workspace._guard(s)
    except ValueError:
        return None
    if not clean or clean != s.strip("/"):
        return None
    return clean

def _download_name(title, ext):
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", str(title or "druscodar-project"))
    stem = stem.strip("-")[:60] or "druscodar-project"
    return f"{stem}.{ext}"

def make_zip(user, path="", title=""):
    _require_pro(user, "Zip download")
    files = _select_files(user["id"], path)
    files, _excluded = _drop_sensitive(files)  # .env/secret zip mein bhi nahi
    if len(files) > ZIP_MAX_FILES:
        raise FeatureError(413, f"Zip mein zyada se zyada {ZIP_MAX_FILES} files")
    total = sum(len(c.encode()) for c in files.values())
    if total > ZIP_MAX_BYTES:
        raise FeatureError(413, "Project zip ke liye bahut bada hai (5 MB seema)")
    buf = io.BytesIO()
    added = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(files):
            name = _safe_zip_name(path)
            if name is None:
                continue
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, files[path].encode())
            added += 1
    if not added:
        raise FeatureError(404, "Zip mein daalne layak file nahi mili")
    db.audit(user["id"], "zip_download", f"{added} files")
    return buf.getvalue(), _download_name(title or "druscodar-project", "zip")

# =====================================================================
# 3) Assignment report PDF (Pro)
# =====================================================================
def _report_sections(explanation):
    """Samjhais se Aim / Flow / Explanation / Conclusion ke hisse."""
    aim, flow, rest, present = "", [], [], []
    section = ""
    for raw in str(explanation or "").split("\n"):
        line = raw.strip()
        if "**Lesson 1" in line:
            section = "lesson1"; continue
        if "**Lesson 2" in line or "**Lesson 3" in line:
            section = "explain"; rest.append(line); continue
        if "**Kaise chalega" in line:
            section = "run"; rest.append(line); continue
        if "**Badalna ho to" in line:
            section = "tips"; continue
        if "**Present karte waqt" in line:
            section = "present"; continue
        if section == "lesson1" and line.startswith("- "):
            body = line[2:]
            if "Kya banaya" in body:
                aim = re.sub(r"^\S*\s*\*\*Kya banaya:\*\*\s*", "", body)
            else:
                flow.append(re.sub(r"^\*\*Step \d+:\*\*\s*", "", body))
        elif section == "present" and line.startswith("- "):
            present.append(line[2:])
        elif section in ("explain", "run") and line:
            rest.append(line)
    return aim, flow, rest, present

def make_report(user, path="", title="", student="", college="",
                subject=""):
    _require_pro(user, "Assignment report PDF")
    files = _select_files(user["id"], path)
    chosen = workspace._guard(str(path or "").strip().strip("/")) \
        if str(path or "").strip() not in ("", ".") else ""
    main = _main_path(files, chosen)
    title = _clean_title(title, main)
    student = re.sub(r"\s+", " ", str(student or "")).strip()[:80]
    college = re.sub(r"\s+", " ", str(college or "")).strip()[:120]
    subject = re.sub(r"\s+", " ", str(subject or "")).strip()[:80]
    lang = languages.detect(main)
    explanation = _explanation(title, main, files[main], files)
    aim, flow, rest, present = _report_sections(explanation)
    today = datetime.date.today().strftime("%d %B %Y")

    pdf = pdfmini.Pdf(title + " - Assignment Report")
    # ---- Title page (college format) ----
    pdf.spacer(90)
    pdf.center("ASSIGNMENT REPORT", 15, bold=True).spacer(26)
    pdf.center(title, 26, bold=True).spacer(14)
    if subject:
        pdf.center("Subject: " + subject, 13)
    pdf.center("Language: " + lang["name"], 12).spacer(46)
    pdf.center("Submitted by", 12).spacer(8)
    pdf.center(student or "Student Name: ____________________", 15, bold=True)
    pdf.spacer(6)
    pdf.center("Roll No.: ____________________", 12).spacer(30)
    pdf.center(college or "College / School: ____________________", 13)
    pdf.spacer(46)
    pdf.center("Date: " + today, 12).spacer(10)
    pdf.center("Druscodar AI se banaya gaya project", 11)
    pdf.pagebreak()
    # ---- 1. Aim ----
    pdf.heading("1. Aim (Uddeshya)")
    pdf.para(aim or f"Is assignment ka aim '{title}' banana hai — "
                    f"{lang['name']} mein likha ek chalta hua project, "
                    "jise padhkar code ka flow aur har concept samajh aaye.")
    pdf.para("Project files: " + ", ".join(sorted(files)) + ".")
    # ---- 2. Flow ----
    pdf.heading("2. Flow (Code kaise chalta hai)")
    if flow:
        pdf.bullets(flow)
    else:
        pdf.para("Code upar se neeche chalta hai; har hissa apna kaam "
                 "karke agle hisse ko raasta deta hai.")
    # ---- 3. Code ----
    pdf.heading("3. Code")
    lines_left = REPORT_MAX_CODE_LINES
    for path in sorted(files, key=lambda p: (p != main, p)):
        pdf.heading(path, level=2)
        code_lines = files[path].split("\n")
        if len(code_lines) > lines_left:
            code_lines = code_lines[:lines_left]
            pdf.code("\n".join(code_lines))
            pdf.para("(Code bahut lamba hai — report mein pehli "
                     f"{REPORT_MAX_CODE_LINES} lines hi di gayi hain.)")
            lines_left = 0
            break
        pdf.code(files[path])
        lines_left -= len(code_lines)
        if lines_left <= 0:
            break
    # ---- 4. Explanation ----
    pdf.heading("4. Explanation (Samjhais)")
    for line in rest:
        if "**Lesson" in line or "**Kaise chalega" in line:
            pdf.heading(re.sub(r"^[^\w]*\*\*(.+?)\*\*$", r"\1", line), level=2)
        elif re.match(r"^\*\*Topic\s*\d+", line):
            pdf.heading(line, level=2)
        elif line.startswith("- "):
            pdf.bullets([line[2:]])
        else:
            pdf.para(line)
    # ---- 5. Conclusion ----
    pdf.heading("5. Conclusion (Natija)")
    pdf.para(f"'{title}' safaltapurvak banaya gaya. Is project se "
             f"{lang['name']} ke asal concepts — code ka flow, hisso "
             "mein baantna aur natija dikhana — haath se karke samajh "
             "aaye. Neeche viva/present karte waqt bolne layak baatein "
             "di gayi hain.")
    if present:
        pdf.bullets(present)
    db.audit(user["id"], "report_pdf", main)
    return pdf.build(), _download_name(title + "-report", "pdf")
