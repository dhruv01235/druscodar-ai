import os, sys, tempfile, unittest
os.environ.setdefault("DHRUVCODER_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dhruvcoder import db, languages, terminal, agents, workspace
db.init_db()

class TestRegistry(unittest.TestCase):
    def test_count_50_plus(self): self.assertGreaterEqual(len(languages.LANGUAGES), 50)
    def test_required_languages(self):
        for lid in ["c","cpp","java","python","javascript","typescript","go","rust",
                    "csharp","php","ruby","swift","kotlin","dart","html","css","sql",
                    "bash","powershell","r","matlab","scala","perl","lua","haskell",
                    "elixir","erlang","clojure","fsharp","vbnet","objc","assembly",
                    "solidity","move","zig","nim","crystal","julia","groovy",
                    "dockerfile","yaml","json","xml","markdown"]:
            self.assertIsNotNone(languages.get(lid), lid)
    def test_unique_ids(self):
        ids=[l["id"] for l in languages.LANGUAGES]
        self.assertEqual(len(ids), len(set(ids)))
    def test_every_language_fields(self):
        for l in languages.LANGUAGES:
            self.assertTrue(l["name"] and l["extensions"] and l["mode"] and l["mime"] and l["template"], l["id"])
    def test_templates_real(self):
        self.assertIn("#include", languages.get("c")["template"])
        self.assertIn("public class", languages.get("java")["template"])
        self.assertIn("fn main", languages.get("rust")["template"])

class TestSearch(unittest.TestCase):
    def test_search_c(self):
        names=[l["name"] for l in languages.search("c")]
        self.assertIn("C", names); self.assertIn("C++", names); self.assertIn("C#", names)
    def test_search_java(self):
        self.assertEqual(languages.search("java")[0]["id"], "java")
    def test_search_extension(self):
        self.assertTrue(any(l["id"]=="rust" for l in languages.search(".rs")))
    def test_search_empty_all(self):
        self.assertEqual(len(languages.search("")), len(languages.LANGUAGES))
    def test_search_none(self): self.assertEqual(languages.search("zzzznope"), [])

class TestDetect(unittest.TestCase):
    def test_detect(self):
        cases={"main.c":"c","app.cpp":"cpp","Main.java":"java","x.py":"python",
               "a.js":"javascript","b.ts":"typescript","main.go":"go","lib.rs":"rust",
               "Program.cs":"csharp","index.php":"php","s.rb":"ruby","a.swift":"swift",
               "Main.kt":"kotlin","main.dart":"dart","i.html":"html","s.css":"css",
               "q.sql":"sql","run.sh":"bash","Dockerfile":"dockerfile","c.yaml":"yaml",
               "d.json":"json","README.md":"markdown","Comp.tsx":"tsx","App.vue":"vue"}
        for path,lid in cases.items():
            self.assertEqual(languages.detect(path)["id"], lid, path)
    def test_detect_unknown_text(self):
        self.assertEqual(languages.detect("weird.xyz123")["id"], "text")

class TestRunCommand(unittest.TestCase):
    def test_python(self):
        # Stage 5: Python hamesha app ke apne Python (sys.executable) se
        # chalta hai, taaki desktop package mein alag Python na chahiye.
        steps,err=languages.run_command("python","main.py")
        self.assertIsNone(err); self.assertEqual(steps,[[sys.executable,"main.py"]])
    def test_c_compile_run(self):
        steps,err=languages.run_command("c","main.c")
        if err: self.skipTest(err)
        self.assertEqual(steps[0][0],"gcc"); self.assertEqual(steps[1],["./main.out"])
    def test_java(self):
        steps,err=languages.run_command("java","Main.java")
        if err:  # javac missing -> clear message
            self.assertIn("installed nahi", err)
        else:
            self.assertEqual(steps,[["javac","Main.java"],["java","Main"]])
    def test_no_run_language(self):
        steps,err=languages.run_command("html","index.html")
        self.assertIsNone(steps); self.assertIn("run command nahi", err)
    def test_missing_toolchain_message(self):
        steps,err=languages.run_command("zig","main.zig")
        if steps is None: self.assertIn("installed nahi", err)

class TestRunFileFlow(unittest.TestCase):
    def test_run_python_approval_then_done(self):
        workspace.write_file(777,"hello.py","print('namaste')\n")
        d=terminal.run_file(777,"hello.py","python")
        self.assertEqual(d["status"],"pending_approval")
        a=terminal.approve_run_file(777,d["id"])
        self.assertEqual(a["status"],"done"); self.assertIn("namaste",a["output"])
    def test_run_c(self):
        workspace.write_file(778,"main.c",'#include <stdio.h>\nint main(){printf("c-ok\\n");return 0;}\n')
        d=terminal.run_file(778,"main.c","c")
        if d["status"]=="failed": self.skipTest(d["output"])
        a=terminal.approve_run_file(778,d["id"])
        self.assertEqual(a["status"],"done"); self.assertIn("c-ok",a["output"])
    def test_run_js(self):
        workspace.write_file(779,"app.js","console.log('js-ok')\n")
        d=terminal.run_file(779,"app.js","javascript")
        if d["status"]=="failed": self.skipTest(d["output"])
        a=terminal.approve_run_file(779,d["id"])
        self.assertIn("js-ok",a["output"])
    def test_run_traversal_blocked(self):
        with self.assertRaises(Exception):
            terminal.run_file(777,"../etc/passwd","python")
    def test_run_git_blocked(self):
        with self.assertRaises(Exception):
            terminal.run_file(777,".git/config","python")
    def test_double_approve_rejected(self):
        workspace.write_file(780,"x.py","print(1)\n")
        d=terminal.run_file(780,"x.py","python")
        terminal.approve_run_file(780,d["id"])
        with self.assertRaises(ValueError):
            terminal.approve_run_file(780,d["id"])

class TestAgentLanguage(unittest.TestCase):
    def test_patch_comment_java(self):
        workspace.write_file(781,"Main.java","public class Main {}\n")
        p=agents.propose_patch(781,"greeting add karo","Main.java","java")
        self.assertIn("// Druscodar AI:", p["diff"])
    def test_patch_comment_sql(self):
        workspace.write_file(782,"q.sql","SELECT 1;\n")
        p=agents.propose_patch(782,"filter add karo","q.sql","sql")
        self.assertIn("-- Druscodar AI:", p["diff"])
    def test_orchestrate_language(self):
        workspace.write_file(783,"main.cpp","int main(){return 0;}\n")
        r=agents.orchestrate(783,"improve karo","main.cpp","cpp")
        self.assertEqual(r["language"],"C++"); self.assertEqual(len(r["steps"]),7)
    def test_comment_stamp_html(self):
        self.assertTrue(languages.comment_stamp("html","x").startswith("<!--"))

if __name__=="__main__":
    unittest.main()
