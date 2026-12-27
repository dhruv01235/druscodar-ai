import os, pathlib, sys, tempfile, unittest
from unittest import mock
os.environ.setdefault("DHRUVCODER_DB",os.path.join(tempfile.mkdtemp(),"explain.db"))
os.environ.setdefault("DHRUVCODER_WORKSPACES",tempfile.mkdtemp())
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from dhruvcoder import db, agents, terminal
db.init_db()
ROOT=pathlib.Path(__file__).resolve().parent.parent
HEADS=("📖 **Lesson 1: Project kya hai aur code ka flow**",
       "📚 **Lesson 2: Concepts ek-ek karke**",
       "🧩 **Lesson 3: Code ke hisse step-by-step**",
       "▶️ **Kaise chalega**","🔧 **Badalna ho to**","🎤 **Present karte waqt ye bolo**")
GAME="""<!doctype html>
<html><head><title>Game</title><style>body{background:#0b1020}</style></head>
<body><canvas id="c"></canvas><script>
const cv=document.getElementById('c');let px=0,score=0,obs=[],keys={};
addEventListener('keydown',e=>keys[e.key]=1);
function proj(wx,wz){return 300/(wz+4)}
function cube(x,z){return proj(x,z)}
function frame(){if(keys.a)px-=.08;if(keys.d)px+=.08;
 for(const o of obs)o.z-=.22;requestAnimationFrame(frame)}
frame();</script></body></html>"""
def new_user(email):
    return db.execute("INSERT INTO users(email,password_hash) VALUES(?,'x')",(email,))
def explainer_step(r):
    return [s for s in r["steps"] if s["agent"]=="explainer"][0]
class DemoExplanation(unittest.TestCase):
    def test_demo_browser_game_explanation(self):
        uid=new_user("exp-demo@b.c")
        r=agents.orchestrate(uid,"ek 3 d browser game banana hai","main.py","python")
        exp=r["explanation"]
        self.assertEqual(exp,explainer_step(r)["output"])
        for h in HEADS: self.assertIn(h,exp)
        # asal code ke hisse, hawa mein baat nahi
        for token in ("proj()","cube()","frame()","obs","canvas","A/D"):
            self.assertIn(token,exp)
        # lesson kram sahi: pehle project/flow, phir concepts, phir hisse
        self.assertLess(exp.index("Lesson 1"),exp.index("Lesson 2"))
        self.assertLess(exp.index("Lesson 2"),exp.index("Lesson 3"))
        # coding-teacher concepts topic-wise: asal code wale hi, hawa wale nahi
        for token in ("**Topic 1: Variable**","Function**","Loop**","Array/List**",
                      "Condition (if)**","Event**","`obs`","keydown"):
            self.assertIn(token,exp)
        concepts_sec=exp.split("Lesson 2")[1].split("Lesson 3")[0]
        self.assertNotIn(": Class**",concepts_sec)   # code mein class hai hi nahi
        self.assertNotIn(": API",concepts_sec)
        # har topic ke saath teen baatein: kya hai / is code mein / example
        topics=concepts_sec.split("**Topic ")[1:]
        self.assertGreaterEqual(len(topics),6)
        for t in topics:
            self.assertIn("**Ye hota kya hai:**",t)
            self.assertIn("**Is code mein:**",t)
            self.assertIn("**Chhota example:**",t)
        # presentation lines
        present=exp.split("Present karte waqt ye bolo")[1]
        self.assertGreaterEqual(len([l for l in present.splitlines() if l.strip().startswith("-")]),3)
        self.assertIn("browser game",present)
        self.assertNotIn("```",exp)
        # detail wali class hai, chhoti 3-4 line wali nahi; lambai code ke hisaab se
        self.assertGreater(len(exp),2800)
        code=agents._demo_code("ek 3 d browser game banana hai","index.html","html")
        self.assertLessEqual(len(exp),agents._explain_cap(code))
        # explainer coder ke turant baad, baaki agents chhote hi rahe
        names=[s["agent"] for s in r["steps"]]
        self.assertEqual(names.index("explainer"),names.index("coder")+1)
        planner=[s for s in r["steps"] if s["agent"]=="planner"][0]
        self.assertLessEqual(len(planner["output"].splitlines()),8)
    def test_python_explanation(self):
        code="import math\ndef area(r):\n    return math.pi*r*r\ndef main():\n    print(area(2))\nif __name__=='__main__':\n    main()\n"
        exp=agents.explain_code("circle area nikalo","main.py","python",code)
        for h in HEADS: self.assertIn(h,exp)
        for token in ("main()","area()","print","Run"):
            self.assertIn(token,exp)
        for token in ("Function**","Import/Module**","Present karte waqt",
                      "**Ye hota kya hai:**","**Chhota example:**"):
            self.assertIn(token,exp)
        self.assertNotIn(": Loop**",exp)    # is code mein loop hai hi nahi
        self.assertNotIn(": Event**",exp)
        self.assertLess(len(exp),agents._explain_cap(code))
class ModelExplanation(unittest.TestCase):
    def run_with(self,email,explainer_out):
        uid=new_user(email)
        def complete(prompt,task="code",user_id=None,settings="fetch"):
            if task=="coder": return "```html\n"+GAME+"\n```","mock:mock"
            if task=="explainer": return explainer_out,"mock:mock"
            return "chhoti line","mock:mock"
        with mock.patch.object(agents.models,"route",return_value="mock"), \
             mock.patch.object(agents.models,"complete",side_effect=complete):
            return agents.orchestrate(uid,"ek 3 d browser game banana hai","main.py","python")
    GOOD=("📖 **Lesson 1: Project kya hai aur code ka flow**\n"
          "- 🎯 **Kya banaya:** Ek 3D browser game `index.html` mein, jo seedha browser mein chalta hai.\n"
          "- **Step 1:** Page khulta hai, canvas board dikhta hai.\n"
          "- **Step 2:** `frame()` engine har pal screen dobara banata hai.\n"
          "📚 **Lesson 2: Concepts ek-ek karke**\n"
          "**Topic 1: Loop**\n"
          "- **Ye hota kya hai:** Ek kaam baar-baar karwana, bina line dobara likhe.\n"
          "- **Is code mein:** Har block ko aage badhane ke liye loop chalta hai.\n"
          "- **Chhota example:** `for(let i=0;i<3;i++)` teen baar chalega.\n"
          "**Topic 2: Array/List**\n"
          "- **Ye hota kya hai:** Cheezon ki list ek hi naam ke neeche.\n"
          "- **Is code mein:** `obs` blocks ki list hai.\n"
          "- **Chhota example:** `obs=[]` khaali list, `obs.push(x)` se cheez judi.\n"
          "**Topic 3: Function**\n"
          "- **Ye hota kya hai:** Kaam ka naam wala dabba, naam lekar bula lo.\n"
          "- **Is code mein:** `frame()` engine ka dabba hai, `proj()` 3D ka.\n"
          "- **Chhota example:** `frame()` likhte hi engine chal padta hai.\n"
          "**Topic 4: Event**\n"
          "- **Ye hota kya hai:** User ke action ka intezaar, jaise ghanti bajna.\n"
          "- **Is code mein:** `keydown` se cube left-right hota hai.\n"
          "- **Chhota example:** Key dabate hi code turant react karta hai.\n"
          "🧩 **Lesson 3: Code ke hisse step-by-step**\n"
          "- **Step 1 — Engine (`frame()`)**: har pal screen dobara banata hai, film ke frames jaise.\n"
          "- **Step 2 — 3D (`proj()`)**: door ki cheez chhoti dikhata hai.\n"
          "▶️ **Kaise chalega**\n- Approve karo, preview mein **A/D** dabao.\n"
          "🔧 **Badalna ho to**\n- **Speed:** `o.z-=.22` ka number badlo.\n"
          "🎤 **Present karte waqt ye bolo**\n"
          "- \"Maine ek 3D browser game banaya hai.\"\n"
          "- \"Loop har pal game update karta hai, event se control hota hai.\"\n"
          "- \"Khaas baat `proj()` se 3D feel aata hai.\"")
    def test_valid_model_explanation_used(self):
        r=self.run_with("exp-model@b.c",self.GOOD)
        self.assertEqual(r["explanation"],self.GOOD)
        self.assertEqual(explainer_step(r)["provider"],"mock:mock")
    def test_boring_kahani_falls_back_to_template(self):
        kahani="\n".join("Bahut hi shaandaar idea hai, aaiye vistaar se samjhte hain." for _ in range(60))
        r=self.run_with("exp-kahani@b.c",kahani)
        exp=r["explanation"]
        for h in HEADS: self.assertIn(h,exp)
        self.assertIn("frame()",exp)
        self.assertGreater(len(exp),2800)
        self.assertEqual(explainer_step(r)["provider"],"demo-fallback")
    def test_wrong_concept_falls_back_to_template(self):
        # lesson format sahi lekin Class topic jo code mein hai hi nahi -> reject
        bad=self.GOOD.replace("**Topic 1: Loop**","**Topic 1: Class**")
        r=self.run_with("exp-wrongconcept@b.c",bad)
        self.assertEqual(explainer_step(r)["provider"],"demo-fallback")
        self.assertNotIn(": Class**",r["explanation"])
        self.assertIn("Loop**",r["explanation"])
    def test_topic_without_example_falls_back(self):
        bad=self.GOOD.replace("- **Chhota example:** `for(let i=0;i<3;i++)` teen baar chalega.\n","")
        r=self.run_with("exp-noexample@b.c",bad)
        self.assertEqual(explainer_step(r)["provider"],"demo-fallback")
        self.assertIn("**Chhota example:**",r["explanation"])
    def test_no_explanation_when_code_fails(self):
        uid=new_user("exp-fail@b.c")
        def complete(prompt,task="code",user_id=None,settings="fetch"):
            return "sirf kahani, code nahi","mock:mock"
        with mock.patch.object(agents.models,"route",return_value="mock"), \
             mock.patch.object(agents.models,"complete",side_effect=complete):
            r=agents.orchestrate(uid,"kuch banao","main.py","python")
        self.assertIsNone(r["patch"])
        self.assertNotIn("explainer",[s["agent"] for s in r["steps"]])
class UiAndSecurity(unittest.TestCase):
    def test_explanation_renders_pretty_and_escaped(self):
        js=(ROOT/"static/app.js").read_text(); css=(ROOT/"static/style.css").read_text()
        self.assertIn("function mdLite",js)
        self.assertIn("esc(s).replace",js)  # pehle escape, phir bold/code
        self.assertIn("card explain",js); self.assertIn("📖 Code samjho",js)
        self.assertIn(".exphead",css); self.assertIn(".explist",css)
        # attractive lesson design: collapsible lesson cards (pehla khula),
        # concept chip/badge, example highlighted box
        self.assertIn('details class="lesson"',js)
        self.assertIn("sectionNo===1?' open':''",js)
        self.assertIn('class="topichead"',js)
        self.assertIn('class="example"',js)
        self.assertIn("details.lesson",css); self.assertIn(".topichead",css)
        self.assertIn("li.example",css); self.assertIn("nth-of-type",css)
    def test_hosted_terminal_still_blocked(self):
        with mock.patch.dict(os.environ,{"VERCEL":"1"},clear=False):
            os.environ.pop("DHRUVCODER_ALLOW_EXEC",None)
            self.assertEqual(terminal.run(1,"ls")["status"],"blocked")
            self.assertEqual(terminal.run_file(1,"index.html")["status"],"blocked")
if __name__=="__main__": unittest.main()
