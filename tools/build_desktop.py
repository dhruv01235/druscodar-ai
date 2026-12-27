#!/usr/bin/env python3
"""Druscodar AI Windows desktop package builder.

Package = app code + official Python embeddable runtime (python.org),
taaki laptop par Python alag se install na karna pade. Ek double-click
(START-Druscodar.bat) se local server start hota hai aur browser mein
http://127.0.0.1:8765 khulta hai.

Suraksha: data/, .env*, tests/, __pycache__, .secret package mein
kabhi nahi jate. Embedded Python ka sha256 pinned hai — hash match
na ho to build ruk jata hai.

Use:
    python3 tools/build_desktop.py [--embed-zip PATH] [--out PATH]
Embed zip na diya ho to python.org se download hota hai.
"""
import argparse, hashlib, os, sys, urllib.request, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EMBED_URL = "https://www.python.org/ftp/python/3.12.7/python-3.12.7-embed-amd64.zip"
EMBED_SHA256 = "0d57bb6cb078b74d23dbfe91f77d6780d45bed328911609f1f7ee2ba1606bf44"
DEFAULT_OUT = os.path.join(ROOT, "download", "DruscodarAI-Windows.zip")
TOP = "DruscodarAI"

# Package mein sirf ye jata hai. Kuch aur add karna ho to yahan soch
# samajh kar add karo — galti se data/secret kabhi na jaye.
APP_FILES = ["app.py", "logo.ico"]
APP_DIRS = ["dhruvcoder", "static"]
FORBIDDEN = (".env", ".secret", "__pycache__", ".pyc", ".db", ".sqlite",
             ".pem", ".key", "credential", "token", "password")


def _check_name(name):
    low = name.lower()
    if any(f in low for f in FORBIDDEN) or "/data/" in low or low.endswith("/data"):
        raise SystemExit(f"BUILD RUKA: package mein nahi jana chahiye: {name}")


def _crlf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def fetch_embed(path, expected_sha=EMBED_SHA256):
    if path and os.path.isfile(path):
        data = open(path, "rb").read()
    else:
        print(f"Embedded Python download: {EMBED_URL}")
        with urllib.request.urlopen(EMBED_URL, timeout=120) as r:
            data = r.read()
        if path:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            open(path, "wb").write(data)
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_sha:
        raise SystemExit(f"BUILD RUKA: embedded Python sha256 match nahi "
                         f"({digest} != {expected_sha})")
    print(f"Embedded Python OK: {len(data)/1e6:.1f} MB, sha256 verified")
    return data


def build(embed_zip=None, out=DEFAULT_OUT, expected_sha=EMBED_SHA256):
    embed_data = fetch_embed(embed_zip, expected_sha)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    names = []
    tmp_out = out + ".tmp"
    with zipfile.ZipFile(tmp_out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        def add(arcname, data):
            _check_name(arcname)
            z.writestr(arcname, data)
            names.append(arcname)

        # Launcher + guide (Windows ke liye CRLF)
        for f in ("START-Druscodar.bat", "START-HERE.txt"):
            add(f"{TOP}/{f}", _crlf(open(os.path.join(ROOT, f), "rb").read()))

        # App code
        for f in APP_FILES:
            add(f"{TOP}/app/{f}", open(os.path.join(ROOT, f), "rb").read())
        for d in APP_DIRS:
            base = os.path.join(ROOT, d)
            for dirpath, dirs, files in os.walk(base):
                dirs[:] = [x for x in dirs if x != "__pycache__"]
                for f in sorted(files):
                    if f.endswith((".pyc", ".pyo")):
                        continue
                    fp = os.path.join(dirpath, f)
                    if os.path.islink(fp):
                        continue  # symlink ka target package mein nahi jayega
                    rel = os.path.relpath(fp, ROOT).replace(os.sep, "/")
                    add(f"{TOP}/app/{rel}", open(fp, "rb").read())

        # Embedded Python runtime (official python.org zip jaisa hai waisa)
        import io
        with zipfile.ZipFile(io.BytesIO(embed_data)) as ez:
            for info in ez.infolist():
                if info.is_dir():
                    continue
                # Runtime ke andar bhi koi ajeeb path na ho
                if ".." in info.filename or info.filename.startswith("/"):
                    raise SystemExit(f"BUILD RUKA: runtime path ajeeb hai: {info.filename}")
                add(f"{TOP}/runtime/{info.filename}", ez.read(info.filename))

    os.replace(tmp_out, out)  # aadha zip kabhi asal jagah nahi aayega
    size = os.path.getsize(out)
    digest = hashlib.sha256(open(out, "rb").read()).hexdigest()
    print(f"Package taiyaar: {out}")
    print(f"Files: {len(names)}  Size: {size} bytes ({size/1e6:.2f} MB)")
    print(f"SHA256: {digest}")
    return {"path": out, "size": size, "sha256": digest, "files": names}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--embed-zip", default=None,
                    help="pehle se download kiya embedded Python zip")
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args()
    build(a.embed_zip, a.out)
