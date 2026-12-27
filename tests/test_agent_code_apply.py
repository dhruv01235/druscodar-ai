import os, pathlib, sys, tempfile, unittest
from unittest import mock
os.environ.setdefault("DHRUVCODER_DB",os.path.join(tempfile.mkdtemp(),"apply.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES",tempfile.mkdtemp())
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from dhruvcoder import db, agents, workspace, terminal
db.init_db()
ROOT=pathlib.Path(__file__).resolve().parent.parent
GAME="""<!doctype html>
<html><head><title>Game</title></head><body><canvas id="c"></canvas>
<script>const x=1;function f(){return x+1} f();</script></body></html>"""
def fake_model(coder_outputs):
    state={"n":0}
    def complete(prompt,task="code",user_id=None,settings="fetch"):
        if task=="coder":
            i=min(state["n"],len(coder_outputs)-1); state["n"]+=1
            return coder_outputs[i],"mock:mock"
        return "\n".join(f"line {i}" for i in range(30)),"mock:mock"
    return complete
def new_user(email):
    return db.execute("INSERT INTO users(email,password_hash) VALUES(?,'x')",(email,))
class TargetChoice(unittest.TestCase):
    def test_browser_game_is_html(self):
        path,lang=agents.choose_target("ek 3 d browser game banana hai","main.py","python")
        self.assertEqual(path,"index.html"); self.assertEqual(lang["id"],"html")
    def test_browser_me_2d_game_is_html(self):
        # Dhruv ka live bug: "browser me 2 d game banao" main.py mein gaya tha
        for q in ("browser me 2 d game banao","browser mein 2d game banao",
                  "game browser par chalana hai","browser ke andar game banao",
                  "ब्राउज़र में 2डी गेम बनाओ","2 d game banao","3d game banana hai"):
            path,lang=agents.choose_target(q,"main.py","python")
            self.assertEqual((path,lang["id"]),("index.html","html"),q)
    def test_website_is_html(self):
        self.assertEqual(agents.choose_target("meri dukaan ki website banao")[0],"index.html")
    def test_explicit_language_respected(self):
        path,lang=agents.choose_target("browser game banana hai","main.py","python",explicit_language=True)
        self.assertEqual((path,lang["id"]),("main.py","python"))
    def test_named_language_respected(self):
        path,lang=agents.choose_target("python mein browser game banao","main.py","python")
        self.assertEqual(lang["id"],"python")
    def test_named_file_respected(self):
        self.assertEqual(agents.choose_target("game.py mein snake banao")[0],"game.py")
class ExtractAndSanity(unittest.TestCase):
    def test_extract_fenced(self):
        self.assertIn("<canvas",agents.extract_code("ye lo:\n```html\n"+GAME+"\n```\nho gaya","html"))
    def test_chat_text_is_not_code(self):
        self.assertIsNone(agents.extract_code("Bahut badhiya idea hai, Ursina use karo.","python"))
    def test_python_syntax_error_caught(self):
        bad="player = Entity(collider='box' }\n"
        self.assertIn("syntax error",agents.sanity_check(bad,"python"))
    def test_truncated_html_caught(self):
        self.assertIsNotNone(agents.sanity_check(GAME[:80],"html"))
    def test_valid_html_ok(self):
        self.assertIsNone(agents.sanity_check(GAME,"html"))
class PipelineAppliesCode(unittest.TestCase):
    def test_browser_game_patch_is_index_html_and_applies(self):
        uid=new_user("game@b.c")
        with mock.patch.object(agents.models,"route",return_value="mock"), \
             mock.patch.object(agents.models,"complete",side_effect=fake_model(["```html\n"+GAME+"\n```"])):
            r=agents.orchestrate(uid,"ek 3 d browser game banana hai","main.py","python")
        self.assertEqual(r["patch"]["path"],"index.html")
        self.assertEqual(r["preview"],{"path":"index.html","kind":"html"})
        self.assertIn("<canvas",r["patch"]["diff"])
        coder=[s for s in r["steps"] if s["agent"]=="coder"][0]
        self.assertNotIn("```",coder["output"]); self.assertLess(len(coder["output"]),200)
        planner=[s for s in r["steps"] if s["agent"]=="planner"][0]
        self.assertLessEqual(len(planner["output"].splitlines()),8)
        agents.apply_patch(uid,r["patch"]["id"])
        self.assertIn("<canvas",workspace.read_file(uid,"index.html"))
        self.assertIn("Hello from Druscodar AI",workspace.read_file(uid,"main.py"))
    def test_bad_code_retried_then_applies(self):
        uid=new_user("retry@b.c")
        bad="```python\nx = Entity(collider='box' }\n```"
        good="```python\ndef main():\n    print('game ready')\n\nif __name__=='__main__':\n    main()\n```"
        with mock.patch.object(agents.models,"route",return_value="mock"), \
             mock.patch.object(agents.models,"complete",side_effect=fake_model([bad,good])):
            r=agents.orchestrate(uid,"main.py sudharo","main.py","python")
        self.assertIsNotNone(r["patch"])
        agents.apply_patch(uid,r["patch"]["id"])
        self.assertIn("game ready",workspace.read_file(uid,"main.py"))
    def test_text_only_coder_makes_no_patch(self):
        uid=new_user("text@b.c"); before=workspace.read_file(uid,"main.py")
        with mock.patch.object(agents.models,"route",return_value="mock"), \
             mock.patch.object(agents.models,"complete",
                               side_effect=fake_model(["Ursina install karo, bahut asaan hai."])):
            r=agents.orchestrate(uid,"kuch banao","main.py","python")
        self.assertIsNone(r["patch"]); self.assertIn("error",r)
        self.assertEqual(workspace.read_file(uid,"main.py"),before)
    def test_demo_browser_game_playable(self):
        uid=new_user("demo@b.c")
        r=agents.orchestrate(uid,"ek 3 d browser game banana hai","main.py","python")
        self.assertEqual(r["patch"]["path"],"index.html")
        agents.apply_patch(uid,r["patch"]["id"])
        content=workspace.read_file(uid,"index.html")
        self.assertIn("<canvas",content); self.assertIn("requestAnimationFrame",content)
        self.assertIsNone(agents.sanity_check(content,"html"))
    def test_demo_2d_browser_game_playable_and_explained(self):
        uid=new_user("demo2d@b.c")
        r=agents.orchestrate(uid,"browser me 2 d game banao","main.py","python")
        self.assertEqual(r["patch"]["path"],"index.html")
        self.assertEqual(r["preview"],{"path":"index.html","kind":"html"})
        agents.apply_patch(uid,r["patch"]["id"])
        content=workspace.read_file(uid,"index.html")
        self.assertIn("<canvas",content); self.assertIn("requestAnimationFrame",content)
        self.assertIn("spawnStar",content); self.assertIn("ArrowUp",content)
        self.assertNotIn("print(",content); self.assertNotIn("function proj",content)
        self.assertIsNone(agents.sanity_check(content,"html"))
        self.assertIn("Hello from Druscodar AI",workspace.read_file(uid,"main.py"))
        expl=[s for s in r["steps"] if s["agent"]=="explainer"][0]["output"]
        self.assertIn("2D browser game",expl); self.assertIn("stars",expl)
        self.assertNotIn("3D browser game",expl); self.assertNotIn("laal blocks",expl)
class PreviewAndSecurity(unittest.TestCase):
    def test_preview_ui_sandboxed(self):
        html=(ROOT/"static/index.html").read_text(); js=(ROOT/"static/app.js").read_text()
        self.assertIn('id="previewbtn"',html); self.assertIn('sandbox="allow-scripts"',html)
        self.assertNotIn("allow-same-origin",html)
        self.assertIn("srcdoc",js); self.assertIn("language_explicit",js)
    def test_csp_allows_srcdoc_frame_only(self):
        server=(ROOT/"dhruvcoder/server.py").read_text()
        self.assertIn("frame-src 'self'",server); self.assertIn("frame-ancestors 'none'",server)
    def test_hosted_terminal_still_blocked(self):
        with mock.patch.dict(os.environ,{"VERCEL":"1"},clear=False):
            os.environ.pop("DHRUVCODER_ALLOW_EXEC",None)
            self.assertEqual(terminal.run(1,"ls")["status"],"blocked")
            self.assertEqual(terminal.run_file(1,"index.html")["status"],"blocked")
if __name__=="__main__": unittest.main()
