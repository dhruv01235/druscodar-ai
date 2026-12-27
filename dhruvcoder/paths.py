"""Runtime data hamesha project folder se BAHAR.

Pehle data/ project ke andar banta tha (db, .secret, workspaces ke
nested .git/hooks, __pycache__) — har scan par security risk check
fail hota tha. Ab:
- Vercel: /tmp/dhruvcoder
- Windows desktop: %LOCALAPPDATA%\\Druscodar
- Baaki: ~/.druscodar
- DHRUVCODER_DATA_DIR env se badla ja sakta hai.
Purana project/data mile aur nayi jagah khaali ho to ek baar
migrate (move) ho jata hai, taaki desktop user ka data na khoye.
"""
import os, shutil, sys

def data_dir():
    env = os.environ.get("DHRUVCODER_DATA_DIR")
    if env:
        return os.path.abspath(env)
    if os.environ.get("VERCEL"):
        return os.path.join("/tmp", "dhruvcoder")
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "Druscodar")
    return os.path.join(os.path.expanduser("~"), ".druscodar")

def _legacy_dir():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")

_done=False
def ensure_data_dir():
    global _done
    if _done: return data_dir()
    _done=True
    """Data dir banao; purana project/data ho to ek baar migrate karo."""
    target = data_dir()
    os.makedirs(target, exist_ok=True)
    legacy = os.path.abspath(_legacy_dir())
    if os.path.abspath(target) == legacy or not os.path.isdir(legacy):
        return target
    try:
        for name in os.listdir(legacy):
            src = os.path.join(legacy, name)
            dst = os.path.join(target, name)
            if not os.path.exists(dst):
                shutil.move(src, dst)
        if not os.listdir(legacy):
            os.rmdir(legacy)
    except Exception:
        pass  # migrate fail ho to app ruke nahi; naya data nayi jagah banega
    return target
