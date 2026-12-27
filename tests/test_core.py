import os, sys, tempfile, unittest
os.environ["DHRUVCODER_DB"]=os.path.join(tempfile.mkdtemp(),"test.db")
os.environ["DHRUVCODER_WORKSPACES"]=tempfile.mkdtemp()
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from dhruvcoder import db, security, workspace, agents, terminal, billing, models
db.init_db()
class TestSecurity(unittest.TestCase):
    def test_hash_roundtrip(self): self.assertTrue(security.verify_password("secret123",security.hash_password("secret123")))
    def test_hash_wrong(self): self.assertFalse(security.verify_password("wrong",security.hash_password("secret123")))
    def test_hash_salted(self): self.assertNotEqual(security.hash_password("x1234567"),security.hash_password("x1234567"))
    def test_no_mfa(self):  # Dhruv ka order: MFA hata diya, login sirf email/password
        self.assertFalse(hasattr(security,"verify_totp"))
    def test_safe_join_ok(self): self.assertTrue(security.safe_join("/tmp/a","b.txt").endswith("b.txt"))
    def test_safe_join_traversal(self):
        with self.assertRaises(ValueError): security.safe_join("/tmp/a","../etc/passwd")
    def test_safe_join_abs(self):
        with self.assertRaises(ValueError): security.safe_join("/tmp/a","/etc/passwd")
    def test_rate_limit(self):
        for _ in range(3): self.assertTrue(security.rate_limit("k1",3,60))
        self.assertFalse(security.rate_limit("k1",3,60))
    def test_session(self):
        uid=db.execute("INSERT INTO users(email,password_hash) VALUES('a@b.c','x')")
        t=security.new_session(uid); self.assertEqual(security.user_for_token(t)["email"],"a@b.c")
    def test_session_bad(self): self.assertIsNone(security.user_for_token("nope"))
class TestWorkspace(unittest.TestCase):
    def test_seed_files(self):
        names=[f["name"] for f in workspace.list_files(101)]
        self.assertIn("main.py",names); self.assertIn("README.md",names)
    def test_read_write(self):
        workspace.write_file(102,"x.py","print(1)\n"); self.assertEqual(workspace.read_file(102,"x.py"),"print(1)\n")
    def test_nested_write(self):
        workspace.write_file(103,"a/b/c.txt","hi"); self.assertEqual(workspace.read_file(103,"a/b/c.txt"),"hi")
    def test_traversal_write(self):
        with self.assertRaises(ValueError): workspace.write_file(104,"../evil.txt","x")
    def test_traversal_read(self):
        with self.assertRaises(ValueError): workspace.read_file(104,"../../etc/passwd")
    def test_delete(self):
        workspace.write_file(105,"del.txt","x"); workspace.delete_file(105,"del.txt")
        self.assertNotIn("del.txt",[f["name"] for f in workspace.list_files(105)])
    def test_user_isolation(self):
        workspace.write_file(106,"only.txt","secret")
        self.assertNotIn("only.txt",[f["name"] for f in workspace.list_files(107)])
    def test_checkpoint_rollback(self):
        workspace.write_file(108,"f.txt","v1"); c=workspace.checkpoint(108,"v1")
        workspace.write_file(108,"f.txt","v2"); workspace.rollback(108,c)
        self.assertEqual(workspace.read_file(108,"f.txt"),"v1")
class TestTerminal(unittest.TestCase):
    def test_allow_ls(self): self.assertEqual(terminal.classify("ls"),"allowed")
    def test_allow_echo(self): self.assertEqual(terminal.classify("echo hi"),"allowed")
    def test_block_rm(self): self.assertEqual(terminal.classify("rm -rf /"),"blocked")
    def test_block_sudo(self): self.assertEqual(terminal.classify("sudo ls"),"blocked")
    def test_approval_pipe(self): self.assertEqual(terminal.classify("ls | grep x"),"approval")
    def test_approval_unknown(self): self.assertEqual(terminal.classify("make build"),"approval")
    def test_approval_python_script(self): self.assertEqual(terminal.classify("python3 main.py"),"approval")
    def test_allow_python_version(self): self.assertEqual(terminal.classify("python3 --version"),"allowed")
    def test_run_echo(self):
        r=terminal.run(201,"echo hello"); self.assertEqual(r["status"],"done"); self.assertIn("hello",r["output"])
    def test_run_blocked(self): self.assertEqual(terminal.run(201,"rm x")["status"],"blocked")
    def test_run_pending(self): self.assertEqual(terminal.run(201,"make build")["status"],"pending_approval")
    def test_approve_flow(self):
        r=terminal.run(202,"echo approved-test"); self.assertEqual(r["status"],"done")
class TestAgents(unittest.TestCase):
    def test_agent_count(self): self.assertEqual(len(agents.AGENTS),6)
    def test_each_agent_demo(self):
        for a in agents.AGENTS:
            text,p=agents.run_agent(a,"test task"); self.assertTrue(text); self.assertEqual(p,"demo")
    def test_orchestrate_steps(self):
        uid=db.execute("INSERT INTO users(email,password_hash) VALUES('o@b.c','x')")
        r=agents.orchestrate(uid,"greeting improve karo")
        self.assertEqual(len(r["steps"]),7); self.assertEqual(r["patch"]["status"],"pending")
    def test_patch_diff(self):
        uid=db.execute("INSERT INTO users(email,password_hash) VALUES('p@b.c','x')")
        p=agents.propose_patch(uid,"add comment"); self.assertIn("Druscodar AI",p["diff"])
    def test_patch_apply(self):
        uid=db.execute("INSERT INTO users(email,password_hash) VALUES('q@b.c','x')")
        p=agents.propose_patch(uid,"apply test"); r=agents.apply_patch(uid,p["id"])
        self.assertEqual(r["status"],"applied"); self.assertTrue(r["checkpoint"])
        self.assertIn("Druscodar AI",workspace.read_file(uid,"main.py"))
    def test_patch_reject(self):
        uid=db.execute("INSERT INTO users(email,password_hash) VALUES('r@b.c','x')")
        p=agents.propose_patch(uid,"reject test"); self.assertEqual(agents.reject_patch(uid,p["id"])["status"],"rejected")
    def test_patch_double_apply(self):
        uid=db.execute("INSERT INTO users(email,password_hash) VALUES('s@b.c','x')")
        p=agents.propose_patch(uid,"double"); agents.apply_patch(uid,p["id"])
        with self.assertRaises(ValueError): agents.apply_patch(uid,p["id"])
class TestBillingModels(unittest.TestCase):
    def test_plans(self): self.assertEqual(set(billing.PLANS),{"free","standard","pro","team","pro_byo","team_byo"})
    def test_plan_prices(self):
        self.assertEqual(billing.PLANS["standard"]["price_inr"],149)
        self.assertEqual(billing.PLANS["pro"]["price_inr"],399)
        self.assertEqual(billing.PLANS["team"]["price_inr"],1199)
        self.assertEqual(billing.PLANS["pro_byo"]["price_inr"],99)
        self.assertEqual(billing.PLANS["team_byo"]["price_inr"],399)
    def test_checkout_demo(self):
        # Security fix ke baad: bina payment Pro activate nahi hota
        uid=db.execute("INSERT INTO users(email,password_hash) VALUES('b@b.c','x')")
        r=billing.checkout(uid,"pro"); self.assertEqual(r["mode"],"unpaid")
        self.assertEqual(db.one("SELECT plan FROM users WHERE id=?",(uid,))["plan"],"free")
    def test_checkout_invalid(self):
        with self.assertRaises(ValueError): billing.checkout(1,"enterprise")
    def test_router_demo(self): self.assertEqual(models.route(),"demo")
    def test_providers_shape(self): self.assertEqual(set(models.available()),{"openai","anthropic","ollama"})
    def test_complete_demo(self):
        text,p=models.complete("hi"); self.assertIsNone(text); self.assertEqual(p,"demo")
class TestDb(unittest.TestCase):
    def test_migration(self): self.assertEqual(db.one("SELECT version FROM schema_migrations")["version"],1)
    def test_audit(self):
        db.audit(1,"test_action","detail")
        self.assertTrue(db.one("SELECT * FROM audit_log WHERE action='test_action'"))
    def test_tables(self):
        names={r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"users","sessions","patches","agent_runs","subscriptions"}<=names)
if __name__=="__main__": unittest.main()
