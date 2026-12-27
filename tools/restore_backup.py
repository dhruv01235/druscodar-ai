#!/usr/bin/env python3
"""Druscodar backup restore — pehle jaanch, fir lagao.

Istemaal:
  python3 tools/restore_backup.py backup.json            # sirf jaanch (dry-run)
  DHRUVCODER_DB=/path/app.db python3 tools/restore_backup.py backup.json --apply

Suraksha niyam:
- Manifest ka row-count aur sha256 pehle verify hota hai; mel na khaye
  to kuch nahi lagta.
- Sirf jaani-pehchani tables lagti hain, backup file ke naam par
  bharosa nahi (SQL injection ka raasta band).
- --apply ke bina database chhua hi nahi jata.
- Restore ke baad purane login token tabhi chalenge jab server par
  wahi DHRUVCODER_SECRET ho jo backup ke samay tha.
"""
import hashlib, json, os, sqlite3, sys

TABLES = ["users", "subscriptions", "payments", "credit_accounts",
          "workspace_files", "workspace_snapshots", "shares",
          "model_settings", "user_prefs", "audit_log", "agent_runs",
          "support_tickets", "app_settings"]


def verify(data):
    if data.get("service") != "druscodar-ai":
        raise SystemExit("Ye Druscodar backup file nahi lagti — ruk gaya")
    tables = data.get("tables") or {}
    manifest = data.get("manifest") or {}
    for name, rows in tables.items():
        if name not in TABLES:
            raise SystemExit(f"Ajaan table {name!r} backup mein hai — ruk gaya")
        info = manifest.get(name)
        if info:
            digest = hashlib.sha256(json.dumps(
                rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            if info.get("rows") != len(rows) or info.get("sha256") != digest:
                raise SystemExit(f"{name}: manifest mel nahi khaya — file kharab/badli hui hai, ruk gaya")
    return tables


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    tables = verify(data)
    for name in TABLES:
        if name in tables:
            print(f"{name}: {len(tables[name])} rows — jaanch theek")
    if "--apply" not in sys.argv:
        print("\nDry-run poora. Asal restore ke liye --apply lagao "
              "(DHRUVCODER_DB mein sahi database ka path do).")
        return
    db_path = os.environ.get("DHRUVCODER_DB")
    if not db_path:
        raise SystemExit("DHRUVCODER_DB env mein database ka path do — ruk gaya")
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    os.environ["DHRUVCODER_DB"] = db_path
    from dhruvcoder import db
    db.init_db()  # schema pakka bane, fir data lage
    con = sqlite3.connect(db_path)
    try:
        with con:
            for name in TABLES:
                rows = tables.get(name) or []
                if not rows:
                    continue
                cols = [r[1] for r in con.execute(f"PRAGMA table_info({name})")]
                use = [c for c in rows[0] if c in cols]
                if not use:
                    continue
                sql = (f"INSERT OR REPLACE INTO {name}({','.join(use)}) "
                       f"VALUES({','.join('?' * len(use))})")
                con.executemany(sql, [[r.get(c) for c in use] for r in rows])
                print(f"{name}: {len(rows)} rows lag gaye")
    finally:
        con.close()
    print("Restore poora. Server chala kar login aur admin panel check karo.")


if __name__ == "__main__":
    main()
