"""Admin Panel "internal error" regression (2026-12-27).

Live Postgres mein users table purani thi — plan_expires_at column
tha hi nahi, kyunki CREATE TABLE IF NOT EXISTS purani table mein naya
column nahi jodta aur PG migration mein uska ALTER tha hi nahi.
Admin users query usi column ko maangti thi -> 500 internal error.
"""
import os, sqlite3, subprocess, sys, tempfile, textwrap, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import db


class PgColumnMigration(unittest.TestCase):
    def test_every_table_column_has_add_column(self):
        stmts = db._pg_add_column_statements()
        joined = "\n".join(stmts)
        for table, col, _ in db._table_columns():
            self.assertIn(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} ",
                          joined)
        # Wahi column jo live par gayab tha
        self.assertIn("ALTER TABLE users ADD COLUMN IF NOT EXISTS "
                      "plan_expires_at DOUBLE PRECISION", joined)
        self.assertIn("ALTER TABLE patches ADD COLUMN IF NOT EXISTS "
                      "base_hash TEXT", joined)

    def test_statements_are_clean_pg(self):
        for s in db._pg_add_column_statements():
            for bad in ("{pk}", "{ts}", "UNIQUE", "NOT NULL", "PRIMARY KEY",
                        "{{", "}}"):
                self.assertNotIn(bad, s, s)


class OldSqliteUpgrade(unittest.TestCase):
    def test_old_users_table_gains_plan_expires_at(self):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "old.db")
        c = sqlite3.connect(path)
        # Live purani users table jaisi: totp columns hain,
        # plan_expires_at nahi hai.
        c.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT "
                  "UNIQUE NOT NULL, password_hash TEXT NOT NULL, "
                  "plan TEXT DEFAULT 'free', is_admin INTEGER DEFAULT 0, "
                  "totp_secret TEXT, totp_pending TEXT, "
                  "created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        c.execute("INSERT INTO users(email,password_hash,is_admin) "
                  "VALUES('admin@test.in','x',1)")
        c.commit(); c.close()
        code = textwrap.dedent("""
            import os, sys
            sys.path.insert(0, os.environ["REPO"])
            from dhruvcoder import db
            db.init_db()
            rows = db.query("SELECT id,email,plan,is_admin,plan_expires_at,"
                            "created_at FROM users ORDER BY id")
            assert len(rows) == 1 and rows[0]["is_admin"] == 1, rows
            print("OK")
        """)
        env = dict(os.environ, DHRUVCODER_DB=path,
                   REPO=os.path.abspath(os.path.join(
                       os.path.dirname(__file__), "..")))
        env.pop("DATABASE_URL", None)
        r = subprocess.run([sys.executable, "-c", code], env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OK", r.stdout)


if __name__ == "__main__":
    unittest.main()
