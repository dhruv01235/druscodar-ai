import os, sys
sys.dont_write_bytecode=True  # __pycache__ project mein na bane
# Desktop package mein embedded Python isolated mode mein chalta hai
# (python312._pth) — script ka folder sys.path mein apne aap nahi aata.
# Isliye app ka folder khud jodo, taaki dhruvcoder package mile.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dhruvcoder.server import serve
if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    try:
        serve(port)
    except OSError:
        print(f"\nPort {port} pehle se use ho raha hai — Druscodar AI shayad "
              f"pehle se chal raha hai.\nBrowser mein kholo: http://127.0.0.1:{port}")
