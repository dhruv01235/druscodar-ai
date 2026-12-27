import os,sys,tempfile,unittest
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
os.environ.setdefault("DHRUVCODER_DB",os.path.join(tempfile.mkdtemp(),"shararat.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES",tempfile.mkdtemp())
from dhruvcoder import agents,billing,db,features,multifile,providers,sharing,workspace
db.init_db()
def new_user(email):
    return db.execute("INSERT INTO users(email,password_hash) VALUES(?,?)",(email,"x"))
class Shararat(unittest.TestCase):
    def test_demo_real_apps(self):
        self.assertIn("keys",agents._demo_code("calculator bana do jaldi","index.html","html"))
        self.assertIn("calculate",agents._demo_code("bhai python me calculator","main.py","python"))
        self.assertIn("snake",agents._demo_code("snake wala game","index.html","html"))
        self.assertIn("Jodo",agents._demo_code("todo app banao","index.html","html"))
        self.assertIn("Demo mode",agents._demo_code("kuch ajeeb banao","main.py","python"))
    def test_routing(self):
        self.assertEqual(agents.choose_target("todo app banao")[0],"index.html")
        self.assertEqual(agents.choose_target("bhai python me calculator","index.html")[0],"main.py")
        self.assertEqual(agents.choose_target("hello","main.py","java",True)[0],"Main.java")
    def test_stale_and_reject(self):
        uid=new_user("stale@x.y"); workspace.list_files(uid)
        p1=agents.propose_patch(uid,"calculator python","main.py","python")
        workspace.write_file(uid,"main.py","print('mera kaam')\n")
        with self.assertRaises(ValueError): agents.apply_patch(uid,p1["id"])
        self.assertIn("mera kaam",workspace.read_file(uid,"main.py"))
        with self.assertRaises(ValueError): agents.reject_patch(uid,999999)
        p2=agents.propose_patch(uid,"calculator python","main.py","python")
        agents.reject_patch(uid,p2["id"])
        with self.assertRaises(ValueError): agents.reject_patch(uid,p2["id"])
    def test_deleted_starter_stays_deleted(self):
        uid=new_user("del@x.y"); workspace.list_files(uid)
        workspace.delete_file(uid,"README.md"); workspace.delete_file(uid,"main.py")
        names=[f["path"] for f in workspace.list_files(uid)]
        self.assertNotIn("README.md",names); self.assertNotIn("main.py",names)
    def test_odd_names_rejected(self):
        uid=new_user("odd@x.y")
        for bad in ["x"*300+".py","CON.py","a<b.py","folder/","...","main.py "]:
            with self.assertRaises(ValueError,msg=bad): workspace.write_file(uid,bad,"x")
    def test_choose_free_no_500(self):
        uid=new_user("free@x.y")
        r=billing.checkout({"id":uid,"plan":"free"},"free")
        self.assertEqual(r["mode"],"free")
    def test_quiz_no_dup_and_short(self):
        code="x = 0\ny = 5\ndef f():\n    return x\nfor i in range(3):\n    print(i)\n"
        for _ in range(10):
            qs=features.start_quiz({"id":new_user("q"+str(_)+"@x.y"),"plan":"free"},"main.py",code)["questions"]
            self.assertTrue(any(q["type"]=="short" for q in qs))
            for q in qs:
                if q["type"]=="mcq": self.assertEqual(len(q["options"]),len(set(q["options"])))
    def test_errorfix_nonsense_no_quota(self):
        uid=new_user("ef@x.y")
        r=features.fix_error({"id":uid,"plan":"free"},"asdfgh","")
        self.assertEqual(r["used_today"],0)
    def test_live_only_referenced(self):
        files={"index.html":"<link href='style.css'><h1>hi</h1>","style.css":"h1{}",
               "secret.html":"gupt","config.js":"key"}
        out=multifile.website_files(files,"index.html")
        self.assertEqual(set(out),{"index.html","style.css"})
    def test_share_excludes_private(self):
        uid=new_user("sh@x.y"); workspace.list_files(uid)
        workspace.write_file(uid,"private.txt","mera email aur sk-1234567890abcdefghij")
        workspace.write_file(uid,"index.html","<h1>hi</h1>")
        r=sharing.create_share({"id":uid,"plan":"free"},"")
        self.assertNotIn("private.txt",r["files"])
        self.assertIn("private.txt",r["excluded_files"])
    def test_provider_types(self):
        uid=new_user("pv@x.y")
        with self.assertRaises(ValueError):
            providers.save_settings(uid,"gemini",123,"","x")
        with self.assertRaises(ValueError):
            providers.save_settings(uid,"gemini","m","",123)
if __name__=="__main__": unittest.main()
