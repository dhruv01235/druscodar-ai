"""Chhota asal PDF writer — sirf stdlib, koi bahari library/service nahi.

Assignment report ke liye: A4, Helvetica/Courier (PDF ke standard
fonts, embed karne ki zaroorat nahi), WinAnsi encoding. Hinglish
Roman text bilkul sahi aata hai; emoji/Devanagari jaise WinAnsi se
bahar ke akshar report mein ghusne se pehle saaf ho jate hain
(emoji hat jata hai, baaki '?' ban jata hai — PDF kabhi tootta nahi).
"""
import re, zlib

PAGE_W, PAGE_H = 595.28, 841.89   # A4 points
MARGIN = 56
CONTENT_W = PAGE_W - 2 * MARGIN
TOP = PAGE_H - 64
BOTTOM = 64

_REPLACE = {
    "₹": "Rs. ", "→": "->", "←": "<-", "✓": "", "✔": "", "★": "",
    "▶": "", "●": "-", "·": "-", "×": "x", "−": "-", "–": "-",
    "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...",
    "\t": "    ", "\r": "",
}
_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u20E3]")

def clean(text):
    """PDF mein jaane layak text: markdown nishaan + emoji saaf,
    WinAnsi (cp1252) se bahar ka akshar '?' — kabhi crash nahi."""
    s = str(text or "")
    s = s.replace("**", "").replace("`", "")
    s = _EMOJI.sub("", s)
    for k, v in _REPLACE.items():
        s = s.replace(k, v)
    s = "".join(ch if (ord(ch) >= 32 or ch == "\n") else " " for ch in s)
    return s.encode("cp1252", "replace").decode("cp1252")

def _char_w(ch, font, size):
    if font == "F3":            # Courier: har akshar 600/1000 em, pakka
        return 0.6 * size
    if ch in "iljtf.,:;'!|()[] ":
        f = 0.30
    elif ch in "mwMW@%":
        f = 0.88
    elif ch.isupper() or ch.isdigit():
        f = 0.68
    elif ch in "-_/\\":
        f = 0.40
    else:
        f = 0.54
    if font == "F2":            # bold thoda chauda
        f *= 1.05
    return f * size

def text_w(s, font, size):
    return sum(_char_w(ch, font, size) for ch in s)

def wrap(text, font, size, width):
    """Shabd-dar-shabd wrap; ek shabd line se lamba ho to tod do."""
    lines = []
    for para in str(text).split("\n"):
        words = para.split()
        if not words:
            lines.append("")
            continue
        cur = ""
        for w in words:
            while text_w(w, font, size) > width and len(w) > 1:
                cut = max(1, int(len(w) * width / text_w(w, font, size)))
                if cur:
                    lines.append(cur); cur = ""
                lines.append(w[:cut]); w = w[cut:]
            trial = (cur + " " + w).strip()
            if cur and text_w(trial, font, size) > width:
                lines.append(cur); cur = w
            else:
                cur = trial
        if cur:
            lines.append(cur)
    return lines

def _esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

class Pdf:
    """Block jodo, build() asal PDF bytes dega.
    heading/para/bullets/code/center/spacer/rule/pagebreak."""
    def __init__(self, title="Druscodar AI Report"):
        self.title = clean(title)[:120]
        self.blocks = []

    def heading(self, text, level=1):
        self.blocks.append(("heading", clean(text), level)); return self
    def para(self, text):
        self.blocks.append(("para", clean(text), 0)); return self
    def bullets(self, items):
        self.blocks.append(("bullets", [clean(i) for i in items], 0)); return self
    def code(self, text):
        self.blocks.append(("code", clean(text), 0)); return self
    def center(self, text, size=12, bold=False):
        self.blocks.append(("center", clean(text), (size, bold))); return self
    def spacer(self, pts=10):
        self.blocks.append(("spacer", "", pts)); return self
    def rule(self):
        self.blocks.append(("rule", "", 0)); return self
    def pagebreak(self):
        self.blocks.append(("pagebreak", "", 0)); return self

    def _layout(self):
        """Blocks -> pages; har page = [(x, y, font, size, text)] + rules."""
        pages, ops, y = [], [], TOP
        def new_page():
            nonlocal ops, y
            pages.append(ops); ops = []; y = TOP
        def need(h):
            if y - h < BOTTOM:
                new_page()
        def line(text, font, size, x=MARGIN, leading=None):
            nonlocal y
            leading = leading or size * 1.45
            need(leading)
            ops.append((x, y, font, size, text)); y -= leading
        for kind, val, extra in self.blocks:
            if kind == "pagebreak":
                if ops:
                    new_page()
            elif kind == "spacer":
                y -= extra
                if y < BOTTOM:
                    new_page()
            elif kind == "rule":
                need(14); y -= 4
                ops.append(("rule", y)); y -= 10
            elif kind == "center":
                size, bold = extra
                font = "F2" if bold else "F1"
                for ln in wrap(val, font, size, CONTENT_W):
                    x = (PAGE_W - text_w(ln, font, size)) / 2
                    line(ln, font, size, x=max(MARGIN, x), leading=size * 1.5)
            elif kind == "heading":
                size = 16 if extra == 1 else 12.5
                y -= 8 if ops else 0
                need(size * 2.2)          # heading akeli page-end par nahi
                for ln in wrap(val, "F2", size, CONTENT_W):
                    line(ln, "F2", size, leading=size * 1.4)
                y -= 2
            elif kind == "para":
                for ln in wrap(val, "F1", 11, CONTENT_W):
                    if ln:
                        line(ln, "F1", 11)
                y -= 4
            elif kind == "bullets":
                for item in val:
                    wrapped = wrap(item, "F1", 11, CONTENT_W - 18)
                    for i, ln in enumerate(wrapped):
                        if i == 0:
                            line("-  " + ln, "F1", 11, x=MARGIN + 2)
                        else:
                            line(ln, "F1", 11, x=MARGIN + 18)
                    y -= 2
                y -= 2
            elif kind == "code":
                size = 9
                max_chars = int(CONTENT_W / (0.6 * size))
                for raw in val.split("\n"):
                    chunks = [raw[i:i + max_chars]
                              for i in range(0, max(len(raw), 1), max_chars)]
                    for ch in chunks:
                        line(ch if ch else " ", "F3", size,
                             leading=size * 1.35)
                y -= 4
        if ops or not pages:
            pages.append(ops)
        return pages

    def build(self):
        pages = self._layout()
        objects = []          # (num, bytes) — num 1-based, kram pakka
        # 1 Catalog, 2 Pages, 3-5 fonts, phir har page: page+content
        font_objs = {
            "F1": b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                  b"/Encoding /WinAnsiEncoding >>",
            "F2": b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
                  b"/Encoding /WinAnsiEncoding >>",
            "F3": b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier "
                  b"/Encoding /WinAnsiEncoding >>",
        }
        first_page_obj = 6
        kids = " ".join(f"{first_page_obj + 2 * i} 0 R"
                        for i in range(len(pages)))
        objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        objects.append(f"<< /Type /Pages /Kids [{kids}] "
                       f"/Count {len(pages)} >>".encode())
        for name in ("F1", "F2", "F3"):
            objects.append(font_objs[name])
        for i, ops in enumerate(pages):
            content_obj = first_page_obj + 2 * i + 1
            objects.append(
                f"<< /Type /Page /Parent 2 0 R "
                f"/MediaBox [0 0 {PAGE_W:.2f} {PAGE_H:.2f}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
                f"/Contents {content_obj} 0 R >>".encode())
            stream = []
            for op in ops:
                if op[0] == "rule":
                    stream.append(f"0.6 g 0.7 w {MARGIN} {op[1]:.1f} m "
                                  f"{PAGE_W - MARGIN} {op[1]:.1f} l S 0 g")
                else:
                    x, yy, font, size, text = op
                    stream.append(
                        f"BT /{font} {size} Tf {x:.1f} {yy:.1f} Td "
                        f"({_esc(text)}) Tj ET")
            foot = f"Druscodar AI - Assignment Report"
            stream.append(f"0.45 g BT /F1 8.5 Tf {MARGIN} 40 Td "
                          f"({_esc(foot)}) Tj ET")
            pg = f"Page {i + 1} / {len(pages)}"
            stream.append(f"BT /F1 8.5 Tf "
                          f"{PAGE_W - MARGIN - text_w(pg, 'F1', 8.5):.1f} 40 Td "
                          f"({_esc(pg)}) Tj ET 0 g")
            raw = "\n".join(stream).encode("cp1252", "replace")
            comp = zlib.compress(raw, 9)
            objects.append(b"<< /Length " + str(len(comp)).encode() +
                           b" /Filter /FlateDecode >>\nstream\n" + comp +
                           b"\nendstream")
        info_obj = len(objects) + 1
        objects.append(f"<< /Title ({_esc(self.title)}) "
                       f"/Producer (Druscodar AI) >>".encode("cp1252", "replace"))
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for num, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += f"{num} 0 obj\n".encode() + body + b"\nendobj\n"
        xref_at = len(out)
        out += f"xref\n0 {len(objects) + 1}\n".encode()
        out += b"0000000000 65535 f \n"
        for off in offsets:
            out += f"{off:010d} 00000 n \n".encode()
        out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R "
                f"/Info {info_obj} 0 R >>\nstartxref\n{xref_at}\n%%EOF\n"
                ).encode()
        return bytes(out)
