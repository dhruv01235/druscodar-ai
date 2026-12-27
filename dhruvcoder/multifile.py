"""Stage 4: multi-file project (Pro) + ek-click Live link ki neev.

Multi-file website = index.html + style.css + script.js alag files.
Preview/share/live mein teeno ko EK band dabbe (sandboxed iframe /
CSP sandbox) ke andar jod kar chalaya jata hai:
- Local style.css <style> mein, script.js <script> mein inline hota hai.
- Bahari network kabhi nahi: http(s) wale script/link/img hata diye
  jate hain (CSP default-src 'none' uske upar dusri deewaar hai).
- CSS/JS ke andar `</style>` / `</script>` band-tag ghusakar dabba
  todna mumkin nahi — woh escape ho jata hai.
- File path hamesha guard se: ../, absolute, drive letter band.
"""
import html as _html
import posixpath
import re
import urllib.parse

MAX_FILES = 10
MAX_FILE_BYTES = 300_000
MAX_TOTAL_BYTES = 600_000
_ALLOWED_EXT = (".html", ".htm", ".css", ".js", ".py", ".json", ".md",
                ".txt", ".ts", ".java", ".c", ".cpp", ".php", ".rb",
                ".go", ".rs")
_CSS_NAMES = ("style.css", "styles.css", "main.css")
_JS_NAMES = ("script.js", "main.js", "app.js")

# ---------- maang pehchanna ----------
_MULTI_RE = re.compile(
    r"multi[-\s]?file|alag[-\s]?alag\s+files?|alag\s+files?|"
    r"separate\s+files?|html\s*,?\s*css\s+(?:aur|and|\+)\s*(?:js|javascript)"
    r"\s+alag|(?:3|teen|three)\s+files?|index\.html.*style\.css|"
    r"style\.css.*script\.js|files?\s+mein\s+baant|har\s+file\s+alag",
    re.I)
_SINGLE_RE = re.compile(
    r"ek\s+hi\s+file|single\s+file|one\s+file|sab\s+ek\s+file|"
    r"ek\s+file\s+mein\s+(?:sab|poora)", re.I)
_WEBSITE_RE = re.compile(
    r"website|web\s*site|web\s*app|webapp|webpage|web\s*page|"
    r"landing\s*page|portfolio|वेबसाइट", re.I)

def is_explicit_multifile(prompt):
    return bool(_MULTI_RE.search(str(prompt or "")))

def is_single_file_request(prompt):
    return bool(_SINGLE_RE.search(str(prompt or "")))

def is_website_request(prompt):
    """Website/landing/portfolio wali maang (game nahi — game ek file
    mein hi tez aur saaf rehta hai, jab tak user alag files na maange)."""
    p = str(prompt or "")
    if re.search(r"\bgame\b", p, re.I) and not _WEBSITE_RE.search(p):
        return False
    return bool(_WEBSITE_RE.search(p)) and not re.search(r"\bgame\b", p, re.I)

# ---------- path suraksha ----------
def safe_path(path):
    """Saaf relative path ya None. Traversal/absolute/drive/.git band."""
    s = str(path or "").strip().replace("\\", "/")
    if not s or s.startswith("/") or re.match(r"^[A-Za-z]:", s):
        return None
    parts = [x for x in s.split("/") if x not in ("", ".")]
    if not parts or ".." in parts or ".git" in parts:
        return None
    clean = "/".join(parts)
    if len(clean) > 160 or not re.fullmatch(r"[\w./-]+", clean):
        return None
    return clean

def _is_external(ref):
    r = str(ref or "").strip()
    return bool(re.match(r"(?i)^(https?:)?//", r)
                or re.match(r"(?i)^[a-z][a-z0-9+.-]*:", r))

def _resolve(ref, from_dir, files):
    """HTML ke andar ka local ref -> files dict ki asal key, ya None."""
    r = urllib.parse.unquote(str(ref or "").strip())
    r = r.split("#")[0].split("?")[0].strip()
    if not r or _is_external(r) or r.startswith("/"):
        return None
    joined = posixpath.normpath(posixpath.join(from_dir, r)) \
        if from_dir else posixpath.normpath(r)
    if joined.startswith("../") or joined == "..":
        return None
    return joined if joined in files else None

def _rel(target, from_dir):
    return posixpath.relpath(target, from_dir) if from_dir else target

# ---------- CSS/JS ko dabbe ke andar band karna ----------
def _css_for_inline(css, files, css_path, depth=0):
    css = str(css or "")
    css_dir = posixpath.dirname(css_path)
    def imp(m):
        ref = m.group(1) or m.group(2) or ""
        target = _resolve(ref, css_dir, files) if depth < 3 else None
        if target and target.lower().endswith(".css"):
            return _css_for_inline(files[target], files, target, depth + 1)
        return ""          # bahari/missing @import = network band
    css = re.sub(r"@import\s+(?:url\(\s*['\"]?([^'\")]+)['\"]?\s*\)|"
                 r"['\"]([^'\"]+)['\"])\s*;", imp, css, flags=re.I)
    # Bahari url(...) (font/image) band — data: wala chalega.
    css = re.sub(r"url\(\s*['\"]?(?:https?:)?//[^)]*\)", "url(data:,)",
                 css, flags=re.I)
    return re.sub(r"</style", r"<\\/style", css, flags=re.I)

def _js_for_inline(js):
    js = str(js or "")
    js = re.sub(r"</script", r"<\\/script", js, flags=re.I)
    js = re.sub(r"<script", r"<\\script", js, flags=re.I)
    return js.replace("<!--", "<\\!--")

_ATTR_RE = re.compile(r"""([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")

def _attrs(tag):
    return {m.group(1).lower(): (m.group(2) or m.group(3) or m.group(4) or "")
            for m in _ATTR_RE.finditer(tag)}

def bundle_html(files, main_path, page_link_prefix=None):
    """index.html + uski local CSS/JS jod kar ek self-contained HTML.
    Bahari resource hata diye jate hain; dusri local page ka link
    page_link_prefix ho to wahan jata hai, warna '#' (IDE preview)."""
    files = {p: c for p, c in (files or {}).items() if safe_path(p) == p}
    html = str(files.get(main_path) or "")
    main_dir = posixpath.dirname(main_path)

    html = re.sub(r"<base\b[^>]*>", "", html, flags=re.I)
    html = re.sub(r"""<meta\b[^>]*http-equiv\s*=\s*['"]?refresh[^>]*>""",
                  "", html, flags=re.I)

    def link_sub(m):
        tag = m.group(0)
        a = _attrs(tag)
        href = a.get("href", "")
        if "stylesheet" in a.get("rel", "").lower():
            target = _resolve(href, main_dir, files)
            if target:
                return ("<style>\n" + _css_for_inline(files[target], files,
                                                      target) + "\n</style>")
            return ""      # bahari/missing stylesheet = band
        if _is_external(href) and not href.lower().startswith("data:"):
            return ""
        return tag
    html = re.sub(r"<link\b[^>]*>", link_sub, html, flags=re.I)

    def script_sub(m):
        a = _attrs(m.group(1))
        src = a.get("src", "")
        if not src:
            return m.group(0)          # inline script jaisa hai waisa
        target = _resolve(src, main_dir, files)
        if target:
            return "<script>\n" + _js_for_inline(files[target]) + "\n</script>"
        return ""                      # bahari/missing script = band
    html = re.sub(r"(<script\b[^>]*>)(.*?)</script\s*>", script_sub,
                  html, flags=re.I | re.S)

    def media_sub(m):
        tag, a = m.group(0), _attrs(m.group(0))
        src = a.get("src", "")
        if src and not src.lower().startswith("data:") \
                and _resolve(src, main_dir, files) is None:
            return re.sub(r"""src\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
                          'src="data:,"', tag, flags=re.I)
        return tag
    html = re.sub(r"<(?:img|iframe|video|audio|source|embed)\b[^>]*>",
                  media_sub, html, flags=re.I)

    def anchor_sub(m):
        tag, a = m.group(0), _attrs(m.group(0))
        href = a.get("href", "").strip()
        if re.match(r"(?i)^(javascript|data|vbscript):", href):
            return re.sub(r"""href\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
                          'href="#"', tag, flags=re.I)
        if href and not href.startswith("#") and not _is_external(href):
            target = _resolve(href, main_dir, files)
            if target and target.lower().endswith((".html", ".htm")) \
                    and page_link_prefix:
                frag = ("#" + href.split("#", 1)[1]) if "#" in href else ""
                return re.sub(r"""href\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
                              'href="' + page_link_prefix + target + frag + '"',
                              tag, flags=re.I)
            if target is None or not target.lower().endswith((".html", ".htm")):
                return re.sub(r"""href\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
                              'href="#"', tag, flags=re.I)
            # local page, prefix nahi (IDE preview): dabbe ke andar raho
            return re.sub(r"""href\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
                          'href="#"', tag, flags=re.I)
        return tag
    html = re.sub(r"<a\b[^>]*>", anchor_sub, html, flags=re.I)

    # Inline <style> ke andar bahari @import/url bhi band.
    def style_sub(m):
        return "<style>" + _css_for_inline(m.group(1), files, main_path) \
            + "</style>"
    html = re.sub(r"<style\b[^>]*>(.*?)</style\s*>", style_sub, html,
                  flags=re.I | re.S)
    html = re.sub(r"""style\s*=\s*"[^"]*url\(\s*['"]?(?:https?:)?//[^"]*\"""",
                  'style=""', html, flags=re.I)

    # Sibling style.css/script.js hai lekin HTML ne joda hi nahi
    # (model bhool gaya) to apne aap jod do — tabhi jab page mein
    # pehle se koi style/script na ho, warna purani file ka design
    # chup-chaap nahi badlega.
    low = html.lower()
    if "<style" not in low:
        for name in _CSS_NAMES:
            cand = posixpath.join(main_dir, name) if main_dir else name
            if cand in files:
                inject = ("<style>\n" + _css_for_inline(files[cand], files,
                                                        cand) + "\n</style>\n")
                html = re.sub(r"</head\s*>", inject + "</head>", html,
                              count=1, flags=re.I) \
                    if "</head" in low else inject + html
                break
    if "<script" not in html.lower():
        for name in _JS_NAMES:
            cand = posixpath.join(main_dir, name) if main_dir else name
            if cand in files:
                inject = ("<script>\n" + _js_for_inline(files[cand])
                          + "\n</script>\n")
                html = re.sub(r"</body\s*>", inject + "</body>", html,
                              count=1, flags=re.I) \
                    if "</body" in html.lower() else html + inject
                break
    return html

# ---------- coder output se kai files nikaalna ----------
def extract_files(text):
    """`### FILE: index.html` + fenced block wale format se files.
    Info-string wala (```html:index.html) bhi chalega. Galat path
    wali file chup-chaap gir jati hai, andar ghusti nahi."""
    text = str(text or "")
    out = {}
    pos = 0
    for m in re.finditer(r"```([^\n`]*)\n(.*?)```", text, re.S):
        before = text[pos:m.start()]
        pos = m.end()
        info = m.group(1).strip()
        cand = None
        hm = re.findall(r"(?:FILE|File|file)\s*:\s*`?([\w./-]+)`?", before)
        if hm:
            cand = hm[-1]
        if not cand and ":" in info:
            cand = info.rsplit(":", 1)[1].strip()
        if not cand and re.fullmatch(r"[\w./-]+\.\w+", info):
            cand = info
        if not cand:
            bm = re.findall(r"\*\*`?([\w./-]+\.\w+)`?\*\*", before)
            if bm:
                cand = bm[-1]
        path = safe_path(cand) if cand else None
        if not path or not path.lower().endswith(_ALLOWED_EXT):
            continue
        code = m.group(2).strip("\n")
        if code.strip():
            out[path] = code if code.endswith("\n") else code + "\n"
    return out

def _balanced(code):
    code = re.sub(r"/\*.*?\*/", "", str(code), flags=re.S)
    code = re.sub(r"//[^\n]*", "", code)
    code = re.sub(r"'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|"
                  r"`(?:\\.|[^`\\])*`", "''", code)
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    for ch in code:
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack or stack.pop() != pairs[ch]:
                return False
    return not stack

def validate_files(files):
    """Error string ya None. Multi-file patch tabhi bane jab har file
    saaf ho — kata hua code file mein nahi lagega."""
    if not files or len(files) < 2:
        return "multi-file output mein kam se kam 2 files chahiye"
    if len(files) > MAX_FILES:
        return f"zyada se zyada {MAX_FILES} files ban sakti hain"
    total = 0
    for path, content in files.items():
        if safe_path(path) != path:
            return f"file ka path galat hai: {path}"
        size = len(str(content).encode())
        total += size
        if size > MAX_FILE_BYTES:
            return f"{path} bahut badi hai"
        low = path.lower()
        if low.endswith((".html", ".htm")):
            c = str(content).lower()
            if "<html" not in c and "<!doctype" not in c:
                return f"{path} mein HTML document nahi hai"
            if "</html>" not in c:
                return f"{path} adhoori hai (</html> nahi mila)"
            if c.count("<script") != c.count("</script>"):
                return f"{path} mein script tag adhoora hai"
            if c.count("<style") != c.count("</style>"):
                return f"{path} mein style tag adhoora hai"
        elif low.endswith(".js"):
            if not _balanced(content):
                return f"{path} mein bracket band nahi hua (kata/error wala code)"
        elif low.endswith(".css"):
            stripped = re.sub(r"/\*.*?\*/", "", str(content), flags=re.S)
            if stripped.count("{") != stripped.count("}"):
                return f"{path} mein CSS ka bracket band nahi hua"
        elif low.endswith(".py"):
            try:
                compile(str(content), path, "exec")
            except SyntaxError as e:
                return f"{path} mein Python syntax error (line {e.lineno}): {e.msg}"
    if total > MAX_TOTAL_BYTES:
        return "poora project bahut bada hai"
    return None

def main_html_path(files):
    htmls = [p for p in files if p.lower().endswith((".html", ".htm"))]
    if not htmls:
        return None
    for cand in ("index.html", "main.html"):
        hits = [p for p in htmls if posixpath.basename(p) == cand]
        if hits:
            return sorted(hits, key=lambda p: (p.count("/"), p))[0]
    return sorted(htmls, key=lambda p: (p.count("/"), p))[0]

def normalize_web_files(files, base=""):
    """Website trio pakka karo: index.html + style.css + script.js,
    HTML mein dono ka link/tag sahi relative path se. Model ne ref
    galat jagah likha ho to basename se sudhaar do."""
    files = dict(files)
    main = main_html_path(files)
    if not main:
        return files
    main_dir = posixpath.dirname(main)
    css = next((p for p in sorted(files) if p.lower().endswith(".css")), None)
    js = next((p for p in sorted(files) if p.lower().endswith(".js")), None)
    if not css:
        css = posixpath.join(main_dir, "style.css") if main_dir else "style.css"
        files[css] = ("/* Website ka design yahan badlo */\n"
                      "body{font-family:system-ui,sans-serif;margin:40px}\n")
    if not js:
        js = posixpath.join(main_dir, "script.js") if main_dir else "script.js"
        files[js] = ("// Website ki harkat (JavaScript) yahan likho\n"
                     "console.log('Website live hai!');\n")
    html = files[main]
    # Galat ref (jaise css/style.css jab file style.css hai) sudhaaro.
    def fix_ref(m):
        attr, ref = m.group(1), m.group(2)
        if _is_external(ref) or _resolve(ref, main_dir, files):
            return m.group(0)
        base_name = posixpath.basename(ref.split("?")[0].split("#")[0])
        hits = [p for p in files if posixpath.basename(p) == base_name]
        if len(hits) == 1:
            return f'{attr}="{_rel(hits[0], main_dir)}"'
        return m.group(0)
    html = re.sub(r"""\b(href|src)\s*=\s*"([^"]+)\"""", fix_ref, html,
                  flags=re.I)
    if not re.search(r"<link\b[^>]*stylesheet", html, re.I):
        tag = f'<link rel="stylesheet" href="{_rel(css, main_dir)}">\n'
        html = re.sub(r"</head\s*>", tag + "</head>", html, count=1,
                      flags=re.I) if "</head" in html.lower() else tag + html
    if not re.search(r"<script\b[^>]*\bsrc\s*=", html, re.I):
        tag = f'<script src="{_rel(js, main_dir)}"></script>\n'
        html = re.sub(r"</body\s*>", tag + "</body>", html, count=1,
                      flags=re.I) if "</body" in html.lower() else html + tag
    files[main] = html if html.endswith("\n") else html + "\n"
    return files

def split_single_html(html, base=""):
    """Ek-file HTML ko asal 3 files mein baanto: <style> -> style.css,
    inline <script> -> script.js. Model ek file de de tab bhi
    multi-file project sach mein multi-file banta hai."""
    html = str(html or "")
    styles = re.findall(r"<style\b[^>]*>(.*?)</style\s*>", html,
                        flags=re.I | re.S)
    scripts = [body for attrs, body in
               re.findall(r"<script\b([^>]*)>(.*?)</script\s*>", html,
                          flags=re.I | re.S)
               if "src=" not in attrs.lower()]
    out = re.sub(r"<style\b[^>]*>.*?</style\s*>", "", html,
                 flags=re.I | re.S)
    out = re.sub(r"<script\b(?![^>]*\bsrc\s*=)[^>]*>.*?</script\s*>", "",
                 out, flags=re.I | re.S)
    prefix = (base.rstrip("/") + "/") if base else ""
    files = {prefix + "index.html": out,
             prefix + "style.css": ("\n".join(s.strip() for s in styles)
                                    + "\n") if styles else
             "body{font-family:system-ui,sans-serif;margin:40px}\n",
             prefix + "script.js": ("\n".join(s.strip() for s in scripts)
                                    + "\n") if scripts else
             "console.log('Website live hai!');\n"}
    return normalize_web_files(files)

# ---------- demo mode: asal chalne wala 3-file project ----------
def demo_website_files(prompt, base=""):
    title = _html.escape(re.sub(r"\s+", " ", str(prompt or "")).strip()[:70]
                         or "Meri Website")
    prefix = (base.rstrip("/") + "/") if base else ""
    index = f"""<!doctype html>
<html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="style.css"></head>
<body>
<header class="hero">
<h1>{title}</h1>
<p>Ye website 3 alag files se bani hai — <b>index.html</b> (dhaancha),
<b>style.css</b> (design) aur <b>script.js</b> (harkat).</p>
<button id="livebtn">🌐 Live check karo</button>
<p id="status">Button dabao, JavaScript chalega.</p>
</header>
<main class="cards">
<section class="card"><h2>📄 index.html</h2>
<p>Page par kya dikhega — heading, text, button — ye file tay karti hai.</p></section>
<section class="card"><h2>🎨 style.css</h2>
<p>Rang, sajawat aur layout is file se aata hai. Rang badalna ho to yahi kholo.</p></section>
<section class="card"><h2>⚙️ script.js</h2>
<p>Button dabane par kya hoga, ye JavaScript file tay karti hai.</p></section>
</main>
<footer>Druscodar AI se banayi gayi website</footer>
<script src="script.js"></script>
</body></html>
"""
    css = """/* style.css — website ka design */
*{box-sizing:border-box}
body{font-family:system-ui,sans-serif;margin:0;background:#0b1020;
color:#eef2ff;line-height:1.6}
.hero{text-align:center;padding:56px 18px 34px;
background:linear-gradient(135deg,#312e81,#0e7490)}
.hero h1{margin:.1em 0;font-size:clamp(28px,5vw,46px)}
button{background:linear-gradient(135deg,#5b5bd6,#22d3ee);color:#fff;
border:0;padding:12px 22px;border-radius:12px;font-weight:700;
cursor:pointer;font-size:16px}
#status{font-weight:700;color:#67e8f9;min-height:1.6em}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));
gap:16px;max-width:960px;margin:0 auto;padding:28px 18px}
.card{background:#171d38;border:1px solid #2c3766;border-radius:16px;
padding:20px}
footer{text-align:center;color:#aab3d6;padding:22px}
"""
    js = """// script.js — website ki harkat
let clicks = 0;
const statusEl = document.getElementById('status');
document.getElementById('livebtn').addEventListener('click', function () {
  clicks = clicks + 1;
  statusEl.textContent = '✅ Website live hai! JavaScript chal raha hai — ' +
    clicks + ' baar button dabaya.';
});
"""
    return {prefix + "index.html": index, prefix + "style.css": css,
            prefix + "script.js": js}

def demo_python_files(prompt, base=""):
    stamp = re.sub(r"\s+", " ", str(prompt or ""))[:80]
    prefix = (base.rstrip("/") + "/") if base else ""
    return {
        prefix + "main.py": (
            f"# Druscodar AI multi-file project: {stamp}\n"
            "from helper import greet\n\n\n"
            "def main():\n    print(greet('dost'))\n\n\n"
            "if __name__ == '__main__':\n    main()\n"),
        prefix + "helper.py": (
            "# helper.py — madad wala hissa, main.py ise bulata hai\n"
            "def greet(name):\n"
            "    return f'Namaste {name}! Multi-file project chal gaya.'\n"),
    }

def files_to_text(files):
    """Coder output jaisa roop — demo mode aur context ke liye."""
    lang = {".html": "html", ".css": "css", ".js": "javascript",
            ".py": "python"}
    parts = []
    for path in sorted(files):
        ext = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
        parts.append(f"### FILE: {path}\n```{lang.get(ext, '')}\n"
                     f"{files[path].rstrip()}\n```")
    return "\n\n".join(parts)

# ---------- IDE preview: apni files, jod kar ----------
def resolve_main(files, path):
    """path (html/css/js/folder/khaali) -> main html path ya None."""
    path = str(path or "").strip().strip("/")
    if path and path != ".":
        clean = safe_path(path)
        if not clean:
            return None
        if clean in files and clean.lower().endswith((".html", ".htm")):
            return clean
        folder = clean if clean not in files else posixpath.dirname(clean)
        for name in ("index.html", "main.html"):
            cand = posixpath.join(folder, name) if folder else name
            if cand in files:
                return cand
        siblings = [p for p in files
                    if posixpath.dirname(p) == folder
                    and p.lower().endswith((".html", ".htm"))]
        return sorted(siblings)[0] if siblings else None
    return main_html_path(files)

def website_files(files, main_path):
    """Live/share ke liye sirf main page + usse referenced files.
    Same folder ki bina-reference wali secret.html/config.js kabhi nahi."""
    chosen={main_path:files[main_path]}
    queue=[main_path]
    while queue:
        cur=queue.pop()
        if not cur.lower().endswith((".html",".htm",".css")): continue
        refs=re.findall(r"""(?:href|src)\s*=\s*"([^"]+)"|(?:href|src)\s*=\s*'([^']+)'|url\(\s*['"]?([^'")]+)""",chosen[cur],flags=re.I)
        for tup in refs:
            ref=next((x for x in tup if x),"")
            target=_resolve(ref,posixpath.dirname(cur),files)
            if target and target not in chosen and target.lower().endswith((".html",".htm",".css",".js")):
                chosen[target]=files[target]; queue.append(target)
    return chosen

def preview_for_user(user_id, path):
    from . import workspace
    files = workspace.all_files(user_id)
    main = resolve_main(files, path)
    if not main:
        raise ValueError("Preview ke liye website (index.html) nahi mili — "
                         "pehle website banao ya HTML file kholo")
    site = website_files(files, main)
    if sum(len(c.encode()) for c in site.values()) > MAX_TOTAL_BYTES:
        raise ValueError("Website preview ke liye bahut badi hai")
    return {"path": main, "files": sorted(site),
            "html": bundle_html(site, main)}
