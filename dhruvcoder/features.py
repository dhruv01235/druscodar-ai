"""Stage 2 features: templates gallery, viva/quiz mode, error-fix.

Teeno ki seema (Free/Pro) server par lagti hai — client jo bhi bheje,
plan DB/token se aata hai aur yahi module faisla karta hai.
Demo mode (bina model) mein bhi sab asal chalta hai: template code
ready-made working hai, quiz code scan se banta hai, error-fix aam
errors ko rule se pehchanta hai. Model ho to quiz/error ke liye model
se madad li jaati hai, lekin har jawab validate hota hai — galat ya
kahani wala jawab reject karke template/rule fallback lagta hai.
"""
import difflib, hashlib, json, re, threading
from . import agents, credits, db, languages, models, multifile, security, workspace, cloud

# ---------- plan seemaayein (server-side, ek hi jagah) ----------
# Tier ke hisaab se: pro_byo ko Pro features, team_byo ko Team features.
QUIZ_LIMITS = {"free": 5, "standard": 12, "pro": 12, "team": 12}
ERROR_FIX_LIMITS = {"free": 10, "standard": 60, "pro": 160, "team": 480}
# Apni-key plan: credit nahi, sirf fair-use roz cap (server abuse rokne ko)
ERROR_FIX_LIMITS_BYO = {"pro_byo": 200, "team_byo": 1000}

def _plan(user):
    """Feature tier (pro_byo -> pro, team_byo -> team)."""
    return credits.tier_of(user)

def _plan_key(user):
    return credits.plan_of(user)

class FeatureError(Exception):
    def __init__(self, code, msg, extra=None):
        self.code = code; self.msg = msg; self.extra = extra or {}

# =====================================================================
# 1) Project templates gallery
# =====================================================================
_CSS = """body{font-family:system-ui,sans-serif;margin:0;background:#0b1020;color:#eef2ff;
display:flex;flex-direction:column;align-items:center;padding:28px 16px}
h1{margin:.2em 0}.card{background:#171d38;border:1px solid #2c3766;border-radius:16px;
padding:20px;max-width:520px;width:100%;box-shadow:0 18px 40px -18px rgba(0,0,0,.7)}
button{background:linear-gradient(135deg,#5b5bd6,#22d3ee);color:#fff;border:0;
padding:10px 16px;border-radius:10px;cursor:pointer;font-weight:700;margin:3px}
input,select{padding:10px;border-radius:10px;border:1px solid #2c3766;
background:#0f1430;color:#eef2ff;margin:3px}
li{margin:6px 0}.muted{color:#aab3d6}"""

def _page(title, body, script):
    return ("<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>{title}</title><style>{_CSS}</style></head>\n"
            f"<body>{body}\n<script>\n{script}\n</script></body></html>\n")

_GAME = _page("Snake Game — Druscodar Template",
"""<h1>🐍 Snake Game</h1><p class="muted">Arrow keys ya WASD se snake ghumao. Score: <b id="score">0</b></p>
<canvas id="board" width="400" height="400" style="background:#0f1430;border:2px solid #22d3ee;border-radius:12px"></canvas>
<p><button id="restart">↻ Dobara shuru</button></p>""",
"""const cv=document.getElementById('board'),ctx=cv.getContext('2d');
const cell=20,cols=20;let snake,dir,food,score,timer;
function placeFood(){food={x:Math.floor(Math.random()*cols),y:Math.floor(Math.random()*cols)}}
function start(){snake=[{x:10,y:10}];dir={x:1,y:0};score=0;
 document.getElementById('score').textContent=score;placeFood();
 clearInterval(timer);timer=setInterval(step,140)}
function step(){const head={x:snake[0].x+dir.x,y:snake[0].y+dir.y};
 if(head.x<0||head.y<0||head.x>=cols||head.y>=cols||
    snake.some(s=>s.x===head.x&&s.y===head.y)){clearInterval(timer);
  ctx.fillStyle='#fff';ctx.font='bold 26px system-ui';
  ctx.fillText('Game Over! Score '+score,80,200);return}
 snake.unshift(head);
 if(head.x===food.x&&head.y===food.y){score+=10;
  document.getElementById('score').textContent=score;placeFood()}
 else snake.pop();
 ctx.clearRect(0,0,400,400);ctx.fillStyle='#f43f5e';
 ctx.fillRect(food.x*cell+2,food.y*cell+2,cell-4,cell-4);
 ctx.fillStyle='#22d3ee';
 for(const s of snake)ctx.fillRect(s.x*cell+1,s.y*cell+1,cell-2,cell-2)}
addEventListener('keydown',e=>{const k=e.key.toLowerCase();
 if((k==='arrowup'||k==='w')&&dir.y!==1)dir={x:0,y:-1};
 if((k==='arrowdown'||k==='s')&&dir.y!==-1)dir={x:0,y:1};
 if((k==='arrowleft'||k==='a')&&dir.x!==1)dir={x:-1,y:0};
 if((k==='arrowright'||k==='d')&&dir.x!==-1)dir={x:1,y:0}});
document.getElementById('restart').onclick=start;start();""")

_CALC = _page("Calculator — Druscodar Template",
"""<h1>🧮 Calculator</h1><div class="card">
<input id="display" readonly value="0" style="width:92%;font-size:28px;text-align:right">
<div id="keys"></div></div>""",
"""const display=document.getElementById('display');let expr='';
function press(k){if(k==='C'){expr='';display.value='0';return}
 if(k==='='){try{const parts=expr.match(/\\d+(\\.\\d+)?|[+\\-*/]/g)||[];
   let total=parseFloat(parts[0]||'0');
   for(let i=1;i<parts.length;i+=2){const n=parseFloat(parts[i+1]);
    if(parts[i]==='+')total+=n;else if(parts[i]==='-')total-=n;
    else if(parts[i]==='*')total*=n;else if(parts[i]==='/')total=n===0?NaN:total/n}
   expr=String(Math.round(total*1e10)/1e10);display.value=expr}
  catch(e){display.value='Error';expr=''}return}
 expr+=k;display.value=expr}
const keys=['7','8','9','/','4','5','6','*','1','2','3','-','0','.','C','+','='];
const box=document.getElementById('keys');
for(const k of keys){const b=document.createElement('button');b.textContent=k;
 b.style.width='21%';b.style.fontSize='18px';b.onclick=()=>press(k);box.appendChild(b)}""")

_TODO = _page("To-Do App — Druscodar Template",
"""<h1>✅ Meri To-Do List</h1><div class="card">
<input id="task" placeholder="Naya kaam likho…" style="width:65%">
<button id="add">＋ Jodo</button><ul id="list"></ul>
<p class="muted" id="count"></p></div>""",
"""let tasks=JSON.parse(localStorage.getItem('druscodar-todo')||'[]');
const list=document.getElementById('list'),input=document.getElementById('task');
function render(){list.textContent='';
 tasks.forEach((t,i)=>{const li=document.createElement('li');
  const box=document.createElement('input');box.type='checkbox';box.checked=t.done;
  box.onchange=()=>{t.done=box.checked;save()};
  const span=document.createElement('span');span.textContent=' '+t.text+' ';
  if(t.done)span.style.textDecoration='line-through';
  const del=document.createElement('button');del.textContent='🗑️';
  del.onclick=()=>{tasks.splice(i,1);save()};
  li.append(box,span,del);list.appendChild(li)});
 const left=tasks.filter(t=>!t.done).length;
 document.getElementById('count').textContent=
  tasks.length?left+' kaam baaki hai, '+(tasks.length-left)+' ho gaya':'Abhi koi kaam nahi hai'}
function save(){localStorage.setItem('druscodar-todo',JSON.stringify(tasks));render()}
function addTask(){const text=input.value.trim();if(!text)return;
 tasks.push({text:text,done:false});input.value='';save()}
document.getElementById('add').onclick=addTask;
input.addEventListener('keydown',e=>{if(e.key==='Enter')addTask()});render();""")

_MARKS = _page("Marks / Grade Calculator — Druscodar Template",
"""<h1>🎓 Marks &amp; Grade Calculator</h1><div class="card">
<div id="subjects"></div>
<button id="add">＋ Subject jodo</button>
<button id="calc">Result nikalo</button>
<h2 id="result"></h2><p class="muted" id="detail"></p></div>""",
"""const box=document.getElementById('subjects');
function addSubject(name){const row=document.createElement('div');
 const n=document.createElement('input');n.placeholder='Subject';n.value=name||'';
 const m=document.createElement('input');m.type='number';m.placeholder='Marks';
 m.min=0;m.max=100;m.style.width='90px';row.append(n,m);box.appendChild(row)}
['Maths','Science','English','Hindi','Social Science'].forEach(addSubject);
document.getElementById('add').onclick=()=>addSubject('');
function gradeOf(p){if(p>=90)return'A+';if(p>=80)return'A';if(p>=70)return'B';
 if(p>=60)return'C';if(p>=50)return'D';if(p>=33)return'E';return'F (Fail)'}
document.getElementById('calc').onclick=()=>{
 const marks=[...box.querySelectorAll('input[type=number]')]
  .map(i=>parseFloat(i.value)).filter(n=>!isNaN(n)&&n>=0&&n<=100);
 const res=document.getElementById('result'),det=document.getElementById('detail');
 if(!marks.length){res.textContent='Pehle marks daalo (0-100)';det.textContent='';return}
 const total=marks.reduce((a,b)=>a+b,0),pct=total/marks.length;
 res.textContent='Percentage: '+pct.toFixed(1)+'% · Grade: '+gradeOf(pct);
 det.textContent='Total '+total+' / '+(marks.length*100)+' · '+
  (pct>=33?'Pass ho gaye, badhai ho! 🎉':'Is baar nahi hua — agle baar pakka, mehnat jaari rakho 💪')};""")

_PORTFOLIO = _page("Mera Portfolio — Druscodar Template",
"""<h1>👋 Namaste, main <span id="name">Tumhara Naam</span></h1>
<p class="muted">Student · Coding seekh raha/rahi hoon · Apne projects yahan dikhao</p>
<div class="card"><h2>🛠️ Mere Projects</h2><ul id="projects"></ul></div>
<div class="card" style="margin-top:14px"><h2>📬 Sampark</h2>
<p>Email: <a href="mailto:you@example.com" style="color:#22d3ee">you@example.com</a></p>
<button id="theme">🌙 / ☀️ Theme badlo</button></div>""",
"""const projects=[
 {title:'Snake Game',about:'Canvas + keyboard controls wala browser game'},
 {title:'Calculator',about:'Button dabao, hisaab turant'},
 {title:'To-Do App',about:'Kaam ki list, browser mein save hoti hai'}];
const ul=document.getElementById('projects');
for(const p of projects){const li=document.createElement('li');
 const b=document.createElement('b');b.textContent=p.title;
 li.append(b,document.createTextNode(' — '+p.about));ul.appendChild(li)}
let dark=true;
document.getElementById('theme').onclick=()=>{dark=!dark;
 document.body.style.background=dark?'#0b1020':'#f4f6ff';
 document.body.style.color=dark?'#eef2ff':'#141a33'};""")

_QUIZAPP = _page("Quiz App — Druscodar Template",
"""<h1>🧠 Quiz App</h1><div class="card">
<p class="muted" id="progress"></p><h2 id="question"></h2>
<div id="options"></div><p id="feedback"></p>
<button id="next" hidden>Agla sawal →</button></div>""",
"""const questions=[
 {q:'Python mein list banane ke liye kaun se bracket lagte hain?',
  options:['( )','[ ]','{ }','< >'],answer:1},
 {q:'HTML ka poora naam kya hai?',
  options:['Hyper Text Markup Language','High Text Machine Language',
   'Hyperlink Text Mode Language','Home Tool Markup Language'],answer:0},
 {q:'Loop ka kaam kya hai?',
  options:['Code ko rokna','Ek kaam baar-baar karwana','File delete karna',
   'Rang badalna'],answer:1},
 {q:'JavaScript mein variable banane ka sahi tareeka?',
  options:['let score = 0','score := 0','var: score','int score'],answer:0}];
let at=0,score=0;
const qEl=document.getElementById('question'),oEl=document.getElementById('options'),
 fEl=document.getElementById('feedback'),nEl=document.getElementById('next');
function show(){if(at>=questions.length){qEl.textContent=
   'Quiz khatm! Score: '+score+' / '+questions.length;
  oEl.textContent='';fEl.textContent=score===questions.length?'Perfect! 🏆':'Bahut badhiya koshish!';
  nEl.hidden=true;document.getElementById('progress').textContent='';return}
 const item=questions[at];
 document.getElementById('progress').textContent='Sawal '+(at+1)+' / '+questions.length;
 qEl.textContent=item.q;oEl.textContent='';fEl.textContent='';nEl.hidden=true;
 item.options.forEach((opt,i)=>{const b=document.createElement('button');
  b.textContent=opt;b.style.display='block';b.style.width='95%';b.style.textAlign='left';
  b.onclick=()=>{const sahi=i===item.answer;if(sahi)score++;
   fEl.textContent=sahi?'✅ Sahi jawab!':'❌ Galat — sahi jawab: '+item.options[item.answer];
   [...oEl.children].forEach(x=>x.disabled=true);nEl.hidden=false};
  oEl.appendChild(b)})}
nEl.onclick=()=>{at++;show()};show();""")

_WEATHER = _page("Weather UI (Mock) — Druscodar Template",
"""<h1>🌤️ Weather App <small class="muted">(demo data)</small></h1><div class="card">
<input id="city" placeholder="Sheher ka naam (jaise Agra, Delhi, Mumbai)" style="width:65%">
<button id="search">Dekho</button>
<h2 id="place"></h2><p style="font-size:44px;margin:.1em 0" id="temp"></p>
<p id="desc"></p><div id="week"></div>
<p class="muted">Ye mock hai — asal data ke liye weather API jodna hoga (agent se bolo).</p></div>""",
"""const demo={'agra':{t:31,d:'☀️ Dhoop, halki hawa'},'delhi':{t:33,d:'🌤️ Saaf aasmaan'},
 'mumbai':{t:29,d:'🌧️ Halki baarish'},'jaipur':{t:35,d:'☀️ Tez dhoop'},
 'lucknow':{t:32,d:'⛅ Badal chhaye hain'}};
function show(city){const key=city.trim().toLowerCase();
 const data=demo[key]||{t:28+((key.length*7)%9),d:'⛅ Aam mausam (demo andaaza)'};
 document.getElementById('place').textContent=city||'Agra';
 document.getElementById('temp').textContent=data.t+'°C';
 document.getElementById('desc').textContent=data.d;
 const week=document.getElementById('week');week.textContent='';
 ['Kal','Parso','Uske baad'].forEach((day,i)=>{const p=document.createElement('p');
  p.textContent=day+': '+(data.t+i-1)+'°C';week.appendChild(p)})}
document.getElementById('search').onclick=()=>
 show(document.getElementById('city').value||'Agra');show('Agra');""")

_EXPENSE = _page("Expense Tracker — Druscodar Template",
"""<h1>💰 Expense Tracker</h1><div class="card">
<input id="what" placeholder="Kis par kharch? (chai, bus…)" style="width:45%">
<input id="amount" type="number" placeholder="₹" style="width:90px">
<button id="add">＋ Jodo</button>
<ul id="list"></ul><h2 id="total"></h2></div>""",
"""let items=JSON.parse(localStorage.getItem('druscodar-expense')||'[]');
const list=document.getElementById('list');
function render(){list.textContent='';let total=0;
 items.forEach((it,i)=>{total+=it.amount;const li=document.createElement('li');
  li.textContent=it.what+' — ₹'+it.amount+' ';
  const del=document.createElement('button');del.textContent='🗑️';
  del.onclick=()=>{items.splice(i,1);save()};li.appendChild(del);
  list.appendChild(li)});
 document.getElementById('total').textContent='Kul kharch: ₹'+total}
function save(){localStorage.setItem('druscodar-expense',JSON.stringify(items));render()}
document.getElementById('add').onclick=()=>{
 const what=document.getElementById('what').value.trim();
 const amount=parseFloat(document.getElementById('amount').value);
 if(!what||isNaN(amount)||amount<=0)return;
 items.push({what:what,amount:amount});
 document.getElementById('what').value='';document.getElementById('amount').value='';save()};
render();""")

_POMODORO = _page("Pomodoro Study Timer — Druscodar Template",
"""<h1>🍅 Pomodoro Study Timer</h1><div class="card" style="text-align:center">
<p class="muted" id="phase">Padhai ka samay — 25 minute focus</p>
<p id="clock" style="font-size:64px;margin:.1em 0">25:00</p>
<button id="toggle">▶ Shuru karo</button>
<button id="reset">↻ Reset</button>
<p class="muted">25 minute padho, 5 minute break — yahi Pomodoro technique hai.</p></div>""",
"""let seconds=25*60,running=false,timer=null,onBreak=false;
const clock=document.getElementById('clock'),phase=document.getElementById('phase'),
 btn=document.getElementById('toggle');
function draw(){const m=String(Math.floor(seconds/60)).padStart(2,'0');
 const s=String(seconds%60).padStart(2,'0');clock.textContent=m+':'+s}
function tick(){if(seconds>0){seconds--;draw();return}
 clearInterval(timer);running=false;btn.textContent='▶ Shuru karo';
 onBreak=!onBreak;seconds=onBreak?5*60:25*60;
 phase.textContent=onBreak?'☕ Break ka samay — 5 minute aaram':'📚 Padhai ka samay — 25 minute focus';
 draw()}
btn.onclick=()=>{running=!running;btn.textContent=running?'⏸️ Roko':'▶ Shuru karo';
 if(running)timer=setInterval(tick,1000);else clearInterval(timer)};
document.getElementById('reset').onclick=()=>{clearInterval(timer);running=false;
 onBreak=false;seconds=25*60;btn.textContent='▶ Shuru karo';
 phase.textContent='📚 Padhai ka samay — 25 minute focus';draw()};
draw();""")

_GUESS_PY = '''# Number Guessing Game — Druscodar AI template
# Computer 1 se 100 ke beech ek number sochta hai, tum guess karo.
import random


def play():
    secret = random.randint(1, 100)
    tries = 0
    print("Maine 1 se 100 ke beech ek number socha hai. Guess karo!")
    while True:
        guess = int(input("Tumhara guess: "))
        tries += 1
        if guess < secret:
            print("Thoda bada number socho ⬆️")
        elif guess > secret:
            print("Thoda chhota number socho ⬇️")
        else:
            print(f"🎉 Sahi! {tries} koshish mein pakad liya.")
            break


if __name__ == "__main__":
    play()
'''

_TRIO = multifile.demo_website_files("Meri Website")

TEMPLATES = [
    {"id": "browser-game", "name": "Browser Game (Snake)", "emoji": "🐍",
     "plan": "free", "desc": "Canvas par chalne wala Snake game — keyboard se khelo, score bhi banta hai.",
     "learn": ["Canvas drawing", "Game loop", "Keyboard event", "Array"],
     "files": {"index.html": _GAME}},
    {"id": "calculator", "name": "Calculator", "emoji": "🧮",
     "plan": "free", "desc": "Button wala calculator — jod, ghata, guna, bhaag sab chalta hai.",
     "learn": ["Button event", "Function", "Condition"],
     "files": {"index.html": _CALC}},
    {"id": "todo-app", "name": "To-Do App", "emoji": "✅",
     "plan": "free", "desc": "Kaam ki list banao, tick karo, delete karo — browser mein save rehti hai.",
     "learn": ["Array", "localStorage", "DOM", "Event"],
     "files": {"index.html": _TODO}},
    {"id": "marks-grade", "name": "Marks / Grade Calculator", "emoji": "🎓",
     "plan": "free", "desc": "Subject-wise marks daalo, percentage aur grade turant niklega.",
     "learn": ["Input lena", "Function", "Condition (if-else)"],
     "files": {"index.html": _MARKS}},
    {"id": "portfolio", "name": "Portfolio Website", "emoji": "👋",
     "plan": "pro", "desc": "Apna naam, projects aur sampark — present karne layak personal website.",
     "learn": ["HTML structure", "CSS design", "Array se list banana"],
     "files": {"index.html": _PORTFOLIO}},
    {"id": "quiz-app", "name": "Quiz App", "emoji": "🧠",
     "plan": "pro", "desc": "Sawal, options, turant sahi/galat aur aakhir mein score.",
     "learn": ["Object", "Array", "Score ginna", "Condition"],
     "files": {"index.html": _QUIZAPP}},
    {"id": "weather-ui", "name": "Weather App UI (Mock)", "emoji": "🌤️",
     "plan": "pro", "desc": "Sheher likho, mausam ka sundar card dikhe (demo data ke saath).",
     "learn": ["Object (data rakhna)", "Search", "DOM update"],
     "files": {"index.html": _WEATHER}},
    {"id": "expense-tracker", "name": "Expense Tracker", "emoji": "💰",
     "plan": "pro", "desc": "Roz ka kharch jodo, kul jod apne aap — paisa kahan gaya, saaf dikhega.",
     "learn": ["Array", "localStorage", "Total ginna (loop)"],
     "files": {"index.html": _EXPENSE}},
    {"id": "pomodoro", "name": "Pomodoro Study Timer", "emoji": "🍅",
     "plan": "pro", "desc": "25 minute padhai, 5 minute break — exam ki taiyaari wala timer.",
     "learn": ["setInterval (timer)", "Variable", "Condition"],
     "files": {"index.html": _POMODORO}},
    {"id": "website-trio", "name": "Multi-file Website (HTML+CSS+JS)",
     "emoji": "🌐", "plan": "pro",
     "desc": "Asal website jaise 3 alag files — index.html, style.css, script.js. "
             "Preview mein teeno jud kar chalti hain, 🌐 Live karo se live link bhi banta hai.",
     "learn": ["HTML dhaancha", "CSS design alag file mein",
               "JavaScript harkat alag file mein", "link/script se files jodna"],
     "files": dict(_TRIO)},
    {"id": "python-guessing", "name": "Python Number Guessing Game", "emoji": "🐍",
     "plan": "pro", "desc": "Python ka khel — computer number sochta hai, tum guess karte ho.",
     "learn": ["while loop", "input/print", "if-elif-else", "random module"],
     "files": {"guess_game.py": _GUESS_PY}},
]
TEMPLATES_BY_ID = {t["id"]: t for t in TEMPLATES}

def template_gallery(user):
    """Gallery ki jaankari — code NAHI bhejte, warna Free user Pro
    template ka code yahi se utha lega. Lock server par hai."""
    plan = _plan(user)
    out = []
    for t in TEMPLATES:
        locked = t["plan"] == "pro" and plan == "free"
        main = next(iter(t["files"]))
        out.append({"id": t["id"], "name": t["name"], "emoji": t["emoji"],
                    "plan": t["plan"], "locked": locked, "desc": t["desc"],
                    "learn": t["learn"], "files": list(t["files"]),
                    "preview": main.endswith((".html", ".htm"))})
    return {"templates": out, "plan": plan,
            "free_count": sum(1 for t in TEMPLATES if t["plan"] == "free"),
            "pro_count": sum(1 for t in TEMPLATES if t["plan"] == "pro")}

def apply_template(user, template_id):
    t = TEMPLATES_BY_ID.get(str(template_id or ""))
    if not t:
        raise FeatureError(404, "Template nahi mila — gallery se chuno")
    plan = _plan(user)
    if t["plan"] == "pro" and plan == "free":
        raise FeatureError(403,
            f"🔒 '{t['name']}' paid template hai. Free mein "
            f"{sum(1 for x in TEMPLATES if x['plan']=='free')} templates khule hain — "
            "poori gallery Standard (₹149/mo, API hum denge) se khulti hai.",
            {"upgrade": True, "template": t["id"]})
    uid = user["id"]
    # Har template apne folder mein — user ki purani file kabhi
    # chup-chaap overwrite nahi hoti. Dobara apply par naya folder.
    base = f"projects/{t['id']}"
    folder, n = base, 1
    while True:
        clash = False
        for name, content in t["files"].items():
            try:
                old = workspace.read_file(uid, f"{folder}/{name}")
            except Exception:
                old = None
            if old is not None and old != content:
                clash = True
        if not clash:
            break
        n += 1
        folder = f"{base}-{n}"
        if n > 50:
            raise FeatureError(409, "Bahut saari copies ban gayi hain — purani saaf karo")
    written = []
    for name, content in t["files"].items():
        path = f"{folder}/{name}"
        workspace.write_file(uid, path, content, audit_action="template_apply")
        written.append(path)
    if not db.is_pg():
        db.audit(uid, "template_apply", t["id"])
    main_name = next(iter(t["files"]))
    main_path = f"{folder}/{main_name}"
    lang = languages.detect(main_name)
    if len(t["files"]) > 1 and main_name.endswith((".html", ".htm")):
        full = {f"{folder}/{n}": c for n, c in t["files"].items()}
        explanation = agents.explain_code(
            f"{t['name']} template", main_path, lang["id"],
            multifile.bundle_html(full, main_path), files=full)
    else:
        explanation = agents.explain_code(
            f"{t['name']} template", main_path, lang["id"],
            t["files"][main_name])
    return {"template": t["id"], "name": t["name"], "files": written,
            "main_path": main_path, "learn": t["learn"],
            "preview": ({"path": main_path, "kind": "html"}
                        if main_name.endswith((".html", ".htm")) else None),
            "explanation": explanation}

# =====================================================================
# 2) Viva / Exam quiz mode — bane hue code se sawal
# =====================================================================
_CONCEPT_QUIZ = {
    "variable": ("Variable ka matlab kya hota hai?",
        "Naam wala khaana jisme value rakhi jaati hai, jo badli bhi ja sakti hai",
        ["Ek aisi line jo kabhi nahi badalti", "Screen par drawing banane ka board",
         "Galti pakadne wali jaali"]),
    "function": ("Function kyun banate hain?",
        "Ek kaam ko naam dekar baar-baar bulane ke liye, bina code dobara likhe",
        ["Code ko lamba karne ke liye", "File ka naam badalne ke liye",
         "Internet se data laane ke liye"]),
    "loop": ("Loop ka kaam kya hai?",
        "Ek hi kaam ko shart poori hone tak baar-baar karwana",
        ["Program ko turant band karna", "Do number jodna",
         "User se naam poochhna"]),
    "array": ("Array/List kis kaam aati hai?",
        "Kai cheezein ek hi naam ke neeche kataar mein rakhne ke liye",
        ["Ek hi value ko hamesha ke liye band karne ke liye",
         "Page ka rang badalne ke liye", "Error chhupane ke liye"]),
    "condition": ("Condition (if) program mein kya karti hai?",
        "Shart sach ho to andar wala kaam, warna use chhod kar aage badhti hai",
        ["Har line ko do baar chalati hai", "Code ko file mein save karti hai",
         "Naya variable banati hai"]),
    "event": ("Event ka matlab kya hai?",
        "User ke action (click, key dabana) ka intezaar — hote hi code react karta hai",
        ["Code ki sabse pehli line", "Ek khaas type ka number",
         "File delete hone ki khabar"]),
    "object": ("Object mein data kaise rakha jata hai?",
        "Ek cheez ki saari values naam ke saath ek dabbe mein",
        ["Sirf number ki kataar mein", "Alag-alag files mein",
         "Bina naam ke, sirf order se"]),
    "dictionary": ("Dictionary mein value kaise milti hai?",
        "Naam (key) bolne se uski value mil jaati hai",
        ["Sirf number wale order se", "Random tareeke se",
         "Value milti hi nahi, sirf naam rehte hain"]),
    "class": ("Class kya hoti hai?",
        "Cheez banane ka saancha — ek saancha, usse kai cheezein",
        ["Ek taiyaar cheez khud", "Galti ka doosra naam",
         "Screen ka hissa"]),
    "dom": ("DOM/Canvas JavaScript ko kya karne deta hai?",
        "Page ki cheezein pakadna, badalna aur board par drawing banana",
        ["Database mein data rakhna", "Password chhupana",
         "Doosri website kholna"]),
    "import": ("Import line kyun likhte hain?",
        "Bahar ki ready-made madad (library) bulane ke liye",
        ["Code ko chhota dikhane ke liye", "File band karne ke liye",
         "Comment likhne ke liye"]),
    "api": ("API/fetch ka kaam kya hai?",
        "Internet par dusre computer se data mangwana",
        ["Page ka rang badalna", "Loop chalana", "File save karna"]),
    "exception": ("Try/Except kyun lagate hain?",
        "Galti aaye to program gire nahi, sambhal kar aage badhe",
        ["Code tez chalane ke liye", "Zyada line likhne ke liye",
         "User ko rokne ke liye"]),
    "io": ("Input/Output ka matlab kya hai?",
        "Input = user se lena, Output = jawab screen par dikhana",
        ["Input = file, Output = folder", "Dono ka matlab ek hi hai",
         "Input = error, Output = fix"]),
}

def _shuffle_options(options, correct_idx, seed_text):
    """Options ko code-se-bandhe seed se ghumao — sahi jawab hamesha
    pehle number par na rahe, lekin ek hi code par hamesha wahi order."""
    order = list(range(len(options)))
    h = int(hashlib.sha256(seed_text.encode()).hexdigest()[:8], 16)
    for i in range(len(order) - 1, 0, -1):
        h = (h * 1103515245 + 12345) % (2 ** 31)
        j = h % (i + 1)
        order[i], order[j] = order[j], order[i]
    return [options[i] for i in order], order.index(correct_idx)

def _mcq(question, correct, distractors, explanation, seed):
    wrong=[]
    for d in distractors:
        if str(d)!=str(correct) and str(d) not in [str(x) for x in wrong]: wrong.append(d)
    # Duplicate option kabhi nahi (0 par 1,10,1 ban jata tha)
    extra=2
    while len(wrong)<3:
        cand=str(extra); extra+=1
        if cand!=str(correct) and cand not in [str(x) for x in wrong]: wrong.append(cand)
    opts, ans = _shuffle_options([correct] + wrong[:3], 0, seed + question)
    return {"type": "mcq", "question": question, "options": opts,
            "answer": ans, "explanation": explanation}

def scan_quiz_questions(code, lang_id, path=""):
    """Demo mode: code scan se asal sawal — har sawal isi code ki kisi
    asal cheez (function, variable, line, concept) par bandha hai."""
    code = str(code or "")
    py = lang_id == "python"
    src = code if py else agents._js_part(code, lang_id)
    clean = agents._strip_strings_comments(src) if not py else re.sub(r"#[^\n]*", "", src)
    seed = hashlib.sha256(code.encode()).hexdigest()[:12]
    qs = []
    fns = list(dict.fromkeys(agents._func_names(src, "python" if py else "html")))
    concepts = agents.scan_concepts(code, lang_id)
    # 1) Concept sawal (teacher samjhais ke saath)
    for key, name, what, where, example in concepts:
        bank = _CONCEPT_QUIZ.get(key)
        if not bank:
            continue
        q, correct, wrong = bank
        qs.append(_mcq(q, correct, wrong,
                       f"✅ Sahi jawab yahi hai. {what} {where} Example: {example}",
                       seed + key))
    facts = []
    # 2) Function par sawal — naam aur ginati, code se pakki
    if fns:
        others = [f for f in ("main", "start", "render", "update", "init")
                  if f not in fns]
        facts.append(_mcq(
            f"Is code mein pehla function kaun sa banaya gaya hai?",
            f"{fns[0]}()",
            [f"{o}()" for o in others[:3]],
            f"✅ Code mein sabse pehle `{fns[0]}()` banta hai. Function matlab "
            "kaam ka naam wala dabba — naam lekar bulate hi andar wala kaam chal padta hai.",
            seed + "fn0"))
        if len(fns) >= 2:
            n = len(fns)
            facts.append(_mcq(
                "Is code mein kul kitne function bane hain?",
                str(n), [str(n + 1), str(n - 1) if n>1 else str(n+4), str(n + 3)],
                f"✅ Kul {n} function hain: " +
                ", ".join(f"`{f}()`" for f in fns[:6]) +
                ". Bade kaam ko chhote dabbon mein baantna achhi coding hai.",
                seed + "fncount"))
    # 3) Variable ki shuru value — code se padhi hui
    m = (re.search(r"^\s*([A-Za-z_]\w*)\s*=\s*(\d+(?:\.\d+)?)\s*$", clean, re.M) if py
         else re.search(r"\b(?:let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(\d+(?:\.\d+)?)\b", clean))
    if m:
        var, val = m.group(1), m.group(2)
        num = float(val)
        wrong = [str(int(num + 1)) if num == int(num) else str(num + 1),
                 str(int(num + 10)) if num == int(num) else str(num + 10),
                 "0" if num != 0 else "2"]
        facts.append(_mcq(
            f"`{var}` variable ki shuru ki value kya rakhi gayi hai?",
            val, wrong,
            f"✅ Code mein `{var} = {val}` likha hai. Variable naam wala khaana hai — "
            "shuru mein ye value rakhi, program chalte waqt ye badal sakti hai.",
            seed + "var"))
    # 4) "Ye line kyun hai" — asal line utha kar
    line_q = None
    ev = re.search(r"addEventListener\(\s*['\"](\w+)['\"]", src)
    if ev and not py:
        line_q = (f"Code mein `addEventListener('{ev.group(1)}', ...)` wali line kyun hai?",
                  f"User ke {ev.group(1)} action ko sunne ke liye — hote hi bandha code chale",
                  ["Page ka rang badalne ke liye", "File save karne ke liye",
                   "Loop ko rokne ke liye"],
                  f"✅ Ye event wali line hai: jaise hi user {ev.group(1)} karta hai, "
                  "bandha hua code turant chal padta hai. Isi se page/game tumhare "
                  "ishaare par chalta hai.")
    elif py and re.search(r"^\s*import\s+\w+", clean, re.M):
        mod = re.search(r"^\s*import\s+([\w.]+)", clean, re.M).group(1)
        line_q = (f"Code ki shuruaat mein `import {mod}` wali line kyun hai?",
                  f"`{mod}` ki ready-made taakat bulane ke liye, taaki woh kaam khud na likhna pade",
                  ["Code ko lamba karne ke liye", "Program band karne ke liye",
                   "Screen par kuch dikhane ke liye"],
                  f"✅ Import matlab bahar ki madad bulana. `import {mod}` ke bina "
                  f"`{mod}` ke auzaar code mein milenge hi nahi.")
    elif re.search(r"\breturn\b", clean):
        line_q = ("Code mein `return` wali line kya karti hai?",
                  "Function ka jawab wapas bhejti hai jahan se use bulaya gaya tha",
                  ["Program ko dobara shuru karti hai", "Nayi file banati hai",
                   "Screen saaf karti hai"],
                  "✅ `return` function ka jawab hai — jaise dukaan par paise diye, "
                  "samaan wapas mila. Bulane wala usi jawab ko aage use karta hai.")
    if line_q:
        facts.append(_mcq(line_q[0], line_q[1], line_q[2], line_q[3], seed + "line"))
    # 4b) Aur code-fact sawal: loop ginati, shart, event ka naam
    loops = len(re.findall(r"\bfor\s*\(|\bwhile\s*\(|\.forEach\s*\(", clean)) if not py \
        else len(re.findall(r"^\s*(?:for\s+\w+\s+in|while\s+)\b", clean, re.M))
    if loops:
        facts.append(_mcq(
            "Is code mein kul kitne loop lage hain?",
            str(loops), [str(loops + 1), str(max(0, loops - 1)) if loops > 1 else "3",
                         str(loops + 2)],
            f"✅ Kul {loops} loop hain. Loop matlab ek kaam baar-baar karwana "
            "bina wahi line dobara likhe.",
            seed + "loops"))
    cond = re.search(r"\bif\s*\(([^)]{1,40})\)", clean) if not py else \
        re.search(r"^\s*(?:if|elif)\s+([^\n:]{1,40}):", clean, re.M)
    if cond:
        facts.append(_mcq(
            f"`if {cond.group(1).strip()}` wali shart jhooth (false) ho jaye to kya hoga?",
            "Andar wala kaam nahi hoga, program use chhod kar aage badh jayega",
            ["Program band ho jayega", "Andar wala kaam do baar hoga",
             "File delete ho jayegi"],
            "✅ Condition ka yahi kaam hai: shart sach to andar wala kaam, "
            "jhooth to use chhod kar aage. Jaise 'baarish hui to chhata'.",
            seed + "cond"))
    evm = re.search(r"addEventListener\(\s*['\"](\w+)['\"]", src)
    if evm and not py:
        others = [e for e in ("click", "scroll", "submit", "mouseover")
                  if e != evm.group(1)]
        facts.append(_mcq(
            "Is code mein user ka kaun sa action suna ja raha hai?",
            evm.group(1), others[:3],
            f"✅ `{evm.group(1)}` event suna ja raha hai — jaise hi user woh "
            "action karta hai, bandha code chal padta hai.",
            seed + "eventname"))
    if py and "print(" in clean:
        facts.append(_mcq(
            "Is code mein `print()` ka kaam kya hai?",
            "Natija screen par dikhana",
            ["User se jawab lena", "File mein save karna", "Loop chalana"],
            "✅ print() program ki awaaz hai — jo jawab banta hai woh screen "
            "par likh kar dikhata hai.",
            seed + "print"))
    arr = re.search(r"([A-Za-z_]\w*)\s*=\s*\[", clean)
    if arr:
        facts.append(_mcq(
            f"`{arr.group(1)}` is code mein kya hai?",
            "Ek list/array — kai cheezein ek naam ke neeche",
            ["Ek function", "Ek error", "Ek file ka naam"],
            f"✅ `{arr.group(1)} = [...]` ek list hai. List matlab cheezon ki "
            "kataar ek hi naam ke neeche, har dabbe ka number 0, 1, 2...",
            seed + "arrname"))
    gid = re.search(r"getElementById\(['\"]([\w-]+)['\"]\)", src)
    if gid and not py:
        facts.append(_mcq(
            f"`getElementById('{gid.group(1)}')` kya karta hai?",
            f"Page mein `{gid.group(1)}` naam (id) wali cheez ko pakadta hai",
            ["Nayi file banata hai", "Internet se data laata hai",
             "Loop chalata hai"],
            f"✅ Ye DOM se baat hai: JavaScript page mein `{gid.group(1)}` id "
            "wali cheez pakad kar use badal sakta hai.",
            seed + "gid"))
    if lang_id == "html":
        facts.append(_mcq(
            "Is ek file mein kaun-kaun si bhasha lagi hai?",
            "HTML (dhaancha) + CSS (design) + JavaScript (harkat/dimaag)",
            ["Sirf Python", "Sirf Java", "HTML aur Python"],
            "✅ Browser wali cheez HTML/CSS/JavaScript se banti hai — HTML "
            "dhaancha, CSS rang-roop, JavaScript dimaag.",
            seed + "langs"))
    # 5) Short-answer: pehle function ka naam khud likho
    if fns:
        # Short-answer beech mein aaye, aakhir mein dab na jaye.
        facts.insert(min(1, len(facts)), {"type": "short",
                   "question": "Is code ke pehle function ka naam likho (bina bracket ke):",
                   "options": [], "answer_text": fns[0],
                   "explanation": f"✅ Sahi naam `{fns[0]}` hai. Viva mein function ka naam "
                                  "aur uska kaam — ye do cheezein sabse pehle poochhi jaati hain."})
    # Dohrate sawal hatao, kram: concept + code-fact mile-jule rahein
    # Concept aur code-fact mile-jule: Free ke 5 mein bhi dono aayein.
    mixed = []
    for i in range(max(len(qs), len(facts))):
        if i < len(facts):
            mixed.append(facts[i])
        if i < len(qs):
            mixed.append(qs[i])
    seen, out = set(), []
    for q in mixed:
        if q["question"] in seen:
            continue
        seen.add(q["question"]); out.append(q)
    return out

def validate_model_questions(text, code, lang_id):
    """Model ke sawal tabhi manzoor jab: sahi JSON, 4 alag options,
    jawab ka number sahi, samjhais ho, aur sawal asal code ki kisi
    cheez (identifier/concept) se bandha ho. Kahani wala sawal reject."""
    t = str(text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        data = json.loads(t)
    except Exception:
        return []
    if isinstance(data, dict):
        data = data.get("questions") or []
    if not isinstance(data, list):
        return []
    identifiers = set(re.findall(r"[A-Za-z_][\w$]{2,}", str(code or "")))
    concept_words = {w for words in agents._CONCEPT_KEYWORDS.values() for w in words}
    out = []
    for item in data[:16]:
        if not isinstance(item, dict):
            continue
        q = str(item.get("question") or "").strip()
        opts = item.get("options")
        ans = item.get("answer")
        exp = str(item.get("explanation") or "").strip()
        if not (10 <= len(q) <= 300 and 10 <= len(exp) <= 600):
            continue
        if not isinstance(opts, list) or len(opts) != 4:
            continue
        opts = [str(o).strip() for o in opts]
        if any(not (1 <= len(o) <= 160) for o in opts) or len(set(opts)) != 4:
            continue
        if not isinstance(ans, int) or not (0 <= ans <= 3):
            continue
        if any("<" in s or "```" in s for s in [q, exp] + opts):
            continue
        words = set(re.findall(r"[A-Za-z_][\w$]{2,}", q + " " + " ".join(opts)))
        if not (words & identifiers) and not (words & concept_words):
            continue  # code se bandha hi nahi — kahani wala sawal
        out.append({"type": "mcq", "question": q, "options": opts,
                    "answer": ans, "explanation": "✅ " + exp})
    return out

def _hosted_or_own(user, action):
    """(settings, charged_plan) — apni key ho to wahi, credit nahi.
    Paid plan + apni key nahi + humari key hai to 0.25 credit kaat kar
    humari key. Humari key setup na ho to (None, None): caller apna
    rule/scan fallback chalaye aur service note dikhaye."""
    plan = _plan_key(user)
    if plan in credits.PAID_PLANS and cloud.is_desktop():
        # Desktop: apna local/key ho to wahi (credit nahi), warna
        # website ke credits se model website par chalega.
        try:
            from . import providers
            own = providers._settings_with_key(user["id"])
        except Exception:
            own = None
        if own:
            return own, None
        return {"provider": "druscodar-cloud", "model": credits.MODEL_INFO["name"],
                "base_url": "", "api_key": "", "charge_id": None}, plan
    if plan in credits.PAID_PLANS:
        # Humari-key plan: model hum set karte hain, purani saved key ignore.
        # DeepSeek/Qwen na hon to free Gemini fallback (credit katega).
        if credits.hosted_key() or credits.free_key():
            return credits.hosted_settings("debugger"), plan
        return None, None
    try:
        from . import providers
        own = providers._settings_with_key(user["id"])
    except Exception:
        own = None
    if own:
        return own, None
    if plan == "free" and credits.free_key() and not cloud.is_desktop():
        # Free API: quota reserve karke Gemini Flash-Lite chalao.
        # Quota khatm ho to rule/scan fallback (None) — kaam ruke nahi.
        try:
            credits.reserve_free(user["id"])
        except credits.CreditError:
            return None, None
        return credits.free_settings(), None
    return None, None

_cloud_local = threading.local()
def _charge_ids():
    if not hasattr(_cloud_local,'ids'): _cloud_local.ids={}
    return _cloud_local.ids
def _charge_or_raise(user, action):
    """Paid + humari key + apni key nahi -> credit kaato, warna None.
    Humari key setup na ho to katauti nahi (rule/scan fallback chalega).
    Desktop par credit website par kat-ta hai, charge_id yaad rakho
    taaki model call usi se ho aur fail par refund ho sake."""
    plan = _plan_key(user)
    if plan not in credits.PAID_PLANS:
        return None
    if cloud.is_desktop():
        try:
            from . import providers
            if providers._settings_with_key(user["id"]):
                return None  # apna local/key: credit nahi
        except Exception:
            pass
        try:
            cid, _bal = cloud.charge(user["id"], action)
        except cloud.CloudError as e:
            if e.extra.get("offline"):
                return None  # offline: rule/scan fallback local chalega, credit nahi
            raise FeatureError(e.code, e.msg, e.extra)
        _charge_ids()[(user["id"], action)] = cid
        return plan
    if not credits.hosted_key() and not credits.free_key():
        return None
    try:
        credits.charge(user["id"], plan, action)
    except credits.CreditError as e:
        raise FeatureError(e.code, e.msg, e.extra)
    return plan

def _refund_charge(user, plan, action):
    if cloud.is_desktop():
        cid = _charge_ids().pop((user["id"], action), None)
        if cid:
            cloud.refund(user["id"], cid)
            return
    credits.refund(user["id"], plan, action)

def _model_questions(user, code, lang_id, path, want):
    """Model ho to usse sawal, validate karke. Na ho/fail ho to []."""
    user_id = user["id"]
    settings, charged = _hosted_or_own(user, "quiz")
    if settings and settings.get("provider") == "druscodar-cloud":
        settings = dict(settings)
        settings["charge_id"] = _charge_ids().get((user_id, "quiz"))
    if not settings and models.route() == "demo":
        return [], "demo"
    ask = ("Tum viva/exam lene wale coding teacher ho. Neeche diye code par "
           f"{want} MCQ sawal Hinglish (Roman) mein banao — concepts, code ka flow, "
           "'ye line kyun hai' jaise sawal. Har sawal isi code ki asal cheez "
           "(function/variable/line/concept) par ho, hawa mein sawal bilkul nahi.\n"
           "Sirf JSON list do, iske bahar kuch nahi:\n"
           '[{"question":"...","options":["...","...","...","..."],'
           '"answer":0,"explanation":"sahi jawab ki teacher samjhais, 1-2 lines"}]\n'
           f"File: {path}\nCode:\n{str(code)[:8000]}")
    try:
        text, provider = models.complete(ask, "debugger", user_id,
                                         settings=settings or "fetch")
    except Exception:
        return [], "demo-fallback"
    if not text or str(text).startswith(("[model error]", "[provider error")):
        return [], "demo-fallback"
    valid = validate_model_questions(text, code, lang_id)
    return valid, (provider if valid else "demo-fallback")

def start_quiz(user, path="", code=None, want=None):
    plan = _plan(user)
    limit = QUIZ_LIMITS[plan]
    if code is not None and str(code).strip() == "":
        raise FeatureError(400, "Code khaali hai — pehle kuch code banao, phir quiz khelo")
    if code is None:
        if not path:
            raise FeatureError(400, "Quiz ke liye file chuno ya code chipkao")
        code = workspace.read_file(user["id"], path)  # guard andar hai
    code = str(code)
    if len(code) > 30000:
        raise FeatureError(400, "Code bahut bada hai — chhoti file chuno")
    if len(code.strip()) < 40:
        raise FeatureError(400, "Code bahut chhota hai — pehle kuch code banao, phir quiz khelo")
    lang = languages.detect(path) if path else (
        languages.get("html") if "<html" in code.lower() or "<script" in code.lower()
        else languages.get("python"))
    lang_id = lang["id"]
    # Client kitne bhi maange, seema server ki: Free 5, paid poora 12.
    capped = bool(want and isinstance(want, int) and want > limit)
    charged = _charge_or_raise(user, "quiz")
    model_qs, provider = _model_questions(user, code, lang_id, path or "code", limit)
    if charged and provider in ("demo", "demo-fallback"):
        _refund_charge(user, charged, "quiz"); charged = None
    questions = model_qs[:limit]
    if len(questions) < limit:
        have = {q["question"] for q in questions}
        for q in scan_quiz_questions(code, lang_id, path):
            if len(questions) >= limit:
                break
            if q["question"] not in have:
                questions.append(q)
    # Har baar sawal/options ka kram badlo — ratta na lage. Short-answer
    # pehle limit ke andar pakka rakho.
    import random as _random
    _rng=_random.Random()
    shorts=[q for q in questions if q.get("type")=="short"]
    rest=[q for q in questions if q.get("type")!="short"]
    _rng.shuffle(rest)
    questions=(rest[:max(0,limit-len(shorts[:1]))]+shorts[:1]) if shorts else rest
    _rng.shuffle(questions)
    for q in questions:
        if q.get("type")=="mcq" and q.get("options"):
            correct=q["options"][q["answer"]]
            opts=list(q["options"]); _rng.shuffle(opts)
            q["options"]=opts; q["answer"]=opts.index(correct)
    if len(questions) < 3:
        if charged: _refund_charge(user, charged, "quiz")
        raise FeatureError(400, "Is code se sawal nahi ban paaye — thoda bada code chuno")
    qid = db.execute(
        "INSERT INTO quiz_sessions(user_id,path,questions,answers) VALUES(?,?,?,?)",
        (user["id"], path or "", json.dumps(questions), "{}"))
    db.audit(user["id"], "quiz_start", f"{path or 'pasted'}:{len(questions)}")
    public = [{"type": q["type"], "question": q["question"],
               "options": q.get("options") or []} for q in questions]
    return {"quiz_id": qid, "path": path, "plan": plan, "limit": limit,
            "total": len(questions), "questions": public, "provider": provider,
            "credits": credits.balance(user["id"], _plan_key(user)),
            "quota_note": ("Quiz model se bana hai — Free API ka roz wala "
                           "1 quota kata hai (roz 5 milte hain). Apni key/"
                           "local model par quota nahi kat-ta."
                           if plan == "free" and provider not in
                           ("demo", "demo-fallback") else
                           "Quiz par 0.25 credit kata hai."
                           if charged else None),
            "upgrade_note": (f"Free plan mein {limit} sawal milte hain — "
                             "poora viva (12 sawal) Standard (₹149/mo) se milta hai."
                             if plan == "free" else None)}

def answer_quiz(user, quiz_id, index, choice=None, answer_text=None):
    row = db.one("SELECT * FROM quiz_sessions WHERE id=? AND user_id=?",
                 (quiz_id, user["id"]))
    if not row:
        raise FeatureError(404, "Quiz nahi mila — naya quiz shuru karo")
    questions = json.loads(row["questions"])
    answers = json.loads(row["answers"] or "{}")
    if not isinstance(index, int) or not (0 <= index < len(questions)):
        raise FeatureError(400, "Sawal ka number galat hai")
    q = questions[index]
    already = str(index) in answers
    if already:
        correct = bool(answers[str(index)])
    elif q["type"] == "short":
        given = re.sub(r"[^a-z0-9_]", "", str(answer_text or "").strip().lower())
        correct = bool(given) and given == q["answer_text"].lower()
        answers[str(index)] = correct
    else:
        if not isinstance(choice, int) or not (0 <= choice < len(q["options"])):
            raise FeatureError(400, "Ek option chuno")
        correct = choice == q["answer"]
        answers[str(index)] = correct
    if not already:
        db.execute("UPDATE quiz_sessions SET answers=? WHERE id=? AND user_id=?",
                   (json.dumps(answers), quiz_id, user["id"]))
    score = sum(1 for v in answers.values() if v)
    return {"index": index, "correct": correct, "already_answered": already,
            "correct_answer": (q["answer_text"] if q["type"] == "short"
                               else q["options"][q["answer"]]),
            "explanation": q["explanation"],
            "score": score, "answered": len(answers), "total": len(questions),
            "finished": len(answers) >= len(questions)}

# =====================================================================
# 3) Error paste karke fix — wajah + fix + teacher samjhais
# =====================================================================
_ERROR_TEACHER = {
    "SyntaxError": ("Syntax matlab bhasha ke niyam. Jaise Hindi mein vakya ka "
        "kram galat ho to baat samajh nahi aati, waise hi code ke niyam toote "
        "to computer line padh hi nahi pata.",
        "Dobara na ho: bracket/quote jodi mein band karo, if/for/def ke baad "
        "colon (:) yaad rakho, aur ek line likh kar turant chala kar dekho."),
    "IndentationError": ("Python mein line ke aage ki khaali jagah (indent) hi "
        "batati hai ki kaun si line kis hisse ke andar hai. Jagah idhar-udhar "
        "hui to computer confuse ho jata hai.",
        "Dobara na ho: hamesha 4 space ka ek jaisa indent rakho, Tab aur "
        "space kabhi mix mat karo."),
    "NameError": ("Computer ko woh naam mila hi nahi jo tumne bulaya — ya to "
        "variable banaya hi nahi, ya naam ki spelling alag likh di.",
        "Dobara na ho: variable pehle banao, phir use karo; naam ki spelling "
        "har jagah ek jaisi rakho (score aur Score alag-alag hain)."),
    "TypeError": ("Do alag type ki cheezon ko aise jodne ki koshish hui jo "
        "banta hi nahi — jaise shabd (text) aur number ko seedha jodna.",
        "Dobara na ho: number chahiye to int()/float() se badlo, text chahiye "
        "to str() se. input() hamesha text deta hai, ye yaad rakho."),
    "ValueError": ("Cheez ka type sahi tha lekin uski value galat thi — jaise "
        "int('abc') bolna, 'abc' number ban hi nahi sakta.",
        "Dobara na ho: badalne se pehle check karo ki value sahi type ki hai; "
        "user input par try/except ki jaali lagao."),
    "ZeroDivisionError": ("Ganit ka niyam hai: kisi number ko 0 se bhaag "
        "nahi de sakte. Computer bhi wahi kehta hai.",
        "Dobara na ho: bhaag dene se pehle check karo ki neeche wala number "
        "0 to nahi (if divisor != 0)."),
    "IndexError": ("List mein utne dabbe hain hi nahi jitne number par tum "
        "haath daal rahe ho — jaise 3 dabbon wali train mein 5th dabba dhoondhna.",
        "Dobara na ho: pehle len(list) se ginati check karo; yaad rakho "
        "ginati 0 se shuru hoti hai, aakhri dabba len-1 hota hai."),
    "KeyError": ("Dictionary mein woh naam (key) hai hi nahi jo tum maang "
        "rahe ho.",
        "Dobara na ho: .get('naam') use karo — key na ho to error ki jagah "
        "None milega, program girega nahi."),
    "AttributeError": ("Us cheez ke paas woh kaam/auzaar hai hi nahi jo tum "
        "bula rahe ho — jaise number se .append() bolna, append list ka kaam hai.",
        "Dobara na ho: pehle dekho cheez kis type ki hai, phir usi ke auzaar bulao."),
    "ModuleNotFoundError": ("Jo library tum bula rahe ho woh is machine par "
        "hai hi nahi, ya naam galat likha hai.",
        "Dobara na ho: naam ki spelling check karo; library chahiye to pehle "
        "install karo (pip install naam)."),
    "ReferenceError": ("JavaScript ko woh naam mila hi nahi — variable banaya "
        "hi nahi ya spelling alag hai. Python ke NameError ka bhai hai ye.",
        "Dobara na ho: let/const se variable pehle banao, spelling har jagah "
        "ek jaisi rakho."),
}
_ERROR_ALIASES = {"ImportError": "ModuleNotFoundError"}

def _detect_error(error_text, code):
    """(type, line_no, naam) — error text se, aur Python code diya ho to
    compile karke asal jagah pakdo (chalate nahi, sirf padhte hain)."""
    text = str(error_text or "")
    m = re.search(r"\b(SyntaxError|IndentationError|NameError|TypeError|"
                  r"ValueError|ZeroDivisionError|IndexError|KeyError|"
                  r"AttributeError|ModuleNotFoundError|ImportError|"
                  r"ReferenceError)\b", text)
    etype = m.group(1) if m else None
    if etype is None and re.search(r"is not defined", text):
        etype = "ReferenceError"
    if etype is None and re.search(r"Unexpected token|Unexpected end of input", text):
        etype = "SyntaxError"
    if etype is None and re.search(r"is not a function|Cannot read propert", text):
        etype = "TypeError"
    line_no = None
    lm = (re.search(r"line\s+(\d+)", text, re.I)
          or re.search(r":(\d+):\d+", text))
    if lm:
        line_no = int(lm.group(1))
    name = None
    nm = (re.search(r"name '([^']+)' is not defined", text)
          or re.search(r"(\w+) is not defined", text)
          or re.search(r"No module named '([^']+)'", text))
    if nm:
        name = nm.group(1)
    # Python code diya hai aur syntax ki galti hai to compile se pakki jagah
    if code and etype in ("SyntaxError", "IndentationError", None):
        try:
            compile(str(code), "<error-fix>", "exec")
        except SyntaxError as e:
            etype = "IndentationError" if isinstance(e, IndentationError) else "SyntaxError"
            line_no = e.lineno or line_no
        except Exception:
            pass
    return _ERROR_ALIASES.get(etype, etype), line_no, name

def _defined_names(code, py):
    if py:
        names = re.findall(r"^\s*([A-Za-z_]\w*)\s*=(?!=)", code, re.M)
        names += re.findall(r"^\s*(?:def|class)\s+(\w+)", code, re.M)
        names += re.findall(r"\bfor\s+(\w+)\s+in\b", code)
    else:
        names = []
        for seg in re.findall(r"\b(?:let|const|var)\s+([^;\n]+)", code):
            names += re.findall(r"([A-Za-z_$][\w$]*)\s*(?:=|,|$)", seg)
        names += re.findall(r"function\s+(\w+)\s*\(", code)
    return list(dict.fromkeys(names))

def _suggest_fix(etype, line_no, name, code, py):
    """(wajah, fix_steps, nayi_line ya None, badli_line_no ya None).
    Nayi line tabhi jab pakka sudhaar bane — andaza patch nahi banta."""
    lines = str(code or "").splitlines()
    if not line_no and name and lines:
        # Error mein line number nahi aaya to code mein woh naam dhoondo.
        for i, ln in enumerate(lines, 1):
            if re.search(r"\b" + re.escape(name) + r"\b", ln):
                line_no = i
                break
    bad = lines[line_no - 1] if line_no and 1 <= line_no <= len(lines) else ""
    if etype == "SyntaxError" and py and bad:
        stripped = bad.rstrip()
        if re.match(r"\s*(if|elif|else|for|while|def|class|try|except|finally|with)\b",
                    stripped) and not stripped.endswith(":"):
            return (f"Line {line_no} par `{stripped.strip()}` ke baad colon (:) "
                    "lagana bhool gaye. Python mein if/for/def wali line colon "
                    "se khatm hoti hai — wahi batata hai 'ab andar wala hissa shuru'.",
                    [f"Line {line_no} ke aakhir mein colon (:) lagao.",
                     "Uske neeche wali lines ko 4 space andar (indent) rakho."],
                    stripped + ":", line_no)
        if stripped.count("(") > stripped.count(")"):
            return (f"Line {line_no} mein khula bracket band nahi hua — "
                    f"`{stripped.strip()}`. Bracket jodi mein chalte hain.",
                    ["Line ke aakhir mein band bracket ) lagao.",
                     "Har khule bracket ke saamne band bracket gin kar check karo."],
                    stripped + ")", line_no)
        if stripped.count('"') % 2 == 1 or stripped.count("'") % 2 == 1:
            q = '"' if stripped.count('"') % 2 == 1 else "'"
            return (f"Line {line_no} mein quote ({q}) band nahi hua — text "
                    "shuru hua, khatm hi nahi hua.",
                    [f"Line ke aakhir mein {q} laga kar text band karo."],
                    stripped + q, line_no)
    if etype == "IndentationError" and bad:
        fixed = bad.expandtabs(4)
        if fixed != bad:
            return (f"Line {line_no} mein Tab aur space mix ho gaye hain — "
                    "Python ko indent samajh nahi aaya.",
                    ["Us line ka indent 4 space se ek jaisa karo.",
                     "Poori file mein ya to sirf space rakho, Tab bilkul nahi."],
                    fixed, line_no)
        return ("Kisi line ka indent (aage ki khaali jagah) apne hisse se "
                "mel nahi kha raha" + (f" — line {line_no}: `{bad.strip()}`" if bad else "") + ".",
                ["if/for/def ke neeche wali lines ko 4 space andar rakho.",
                 "Ek hi hisse ki saari lines ka indent barabar rakho."],
                None, None)
    if etype in ("NameError", "ReferenceError") and name:
        defined = _defined_names(str(code or ""), py) if code else []
        close = difflib.get_close_matches(name, defined, n=1, cutoff=0.6)
        if close and bad and re.search(r"\b" + re.escape(name) + r"\b", bad):
            fixed = re.sub(r"\b" + re.escape(name) + r"\b", close[0], bad, count=1)
            return (f"`{name}` naam ka variable code mein hai hi nahi — lagta hai "
                    f"tum `{close[0]}` likhna chahte the, spelling idhar-udhar ho gayi.",
                    [f"Line {line_no} mein `{name}` ki jagah `{close[0]}` likho."],
                    fixed, line_no)
        return (f"`{name}` naam pehle banaya hi nahi gaya, lekin use kar liya. "
                "Computer bina bane khaane se value nahi nikaal sakta.",
                [f"Use karne se pehle `{name}` banao, jaise "
                 + (f"`{name} = 0`" if py else f"`let {name} = 0;`") + ".",
                 "Ya spelling check karo — kahin naam alag to nahi likha."],
                None, None)
    if etype == "TypeError":
        return ("Do alag type ki cheezein jodne ki koshish hui — aksar text "
                "(str) aur number (int) seedha jodne par ye hota hai. "
                "Yaad rakho: input() se aayi cheez hamesha text hoti hai.",
                ["Number chahiye to int(...) ya float(...) se badlo, "
                 "jaise `age = int(input('Umar: '))`.",
                 "Text jodna hai to number ko str(...) bana lo."],
                None, None)
    if etype == "ValueError":
        return ("Value us type mein badli hi nahi ja sakti — jaise 'abc' ko "
                "number banana, ya khaali text ko int() karna.",
                ["Badalne se pehle check karo ki value sahi hai.",
                 "try/except lagao taaki galat value par program gire nahi, "
                 "saaf message de."],
                None, None)
    if etype == "ZeroDivisionError":
        return ("Kisi number ko 0 se bhaag diya gaya hai, jo ganit mein "
                "hota hi nahi.",
                ["Bhaag se pehle check: `if divisor != 0:` tabhi bhaag do.",
                 "0 aaye to user ko saaf message do."],
                None, None)
    if etype == "IndexError":
        return ("List ke us dabbe ko maanga gaya jo hai hi nahi — ginati "
                "0 se shuru hoti hai, 3 cheezon wali list ke dabbe 0, 1, 2 hain.",
                ["Pehle len(list) se ginati dekho.",
                 "Aakhri cheez ke liye list[-1] sabse surakshit hai."],
                None, None)
    if etype == "KeyError":
        return ("Dictionary mein woh key (naam) hai hi nahi jo maangi gayi.",
                ["dict['naam'] ki jagah dict.get('naam') use karo.",
                 "Key ke naam ki spelling check karo."],
                None, None)
    if etype == "AttributeError":
        return ("Us cheez ke paas woh auzaar (method) hai hi nahi jo bulaya "
                "gaya — har type ke apne auzaar hote hain.",
                ["Pehle type dekho: list ka append, text ka upper, number ka koi nahi.",
                 "Naam ki spelling bhi check karo."],
                None, None)
    if etype == "ModuleNotFoundError":
        return (f"`{name or 'woh library'}` is machine par mili hi nahi — "
                "ya install nahi hai, ya naam galat likha hai.",
                ["Naam ki spelling check karo (jaise numpy, pandas).",
                 "Install karna ho to terminal mein: pip install " + (name or "library-ka-naam")],
                None, None)
    if etype == "SyntaxError":
        return ("Code ke niyam (syntax) kahin toote hain" +
                (f" — line {line_no} ke aas-paas dekho: `{bad.strip()}`" if bad else "") + ".",
                ["Bracket aur quote jodi mein band hain ya nahi, check karo.",
                 "if/for/def ke baad colon (:) hai ya nahi (Python).",
                 "Galti aksar error wali line se ek line upar hoti hai — woh bhi dekho."],
                None, None)
    return (None, [], None, None)

def _model_error_help(user, error_text, code):
    """Aam rule se na pehchana gaya error + model ho to model se madad,
    validate karke. Patch model se kabhi nahi banta."""
    user_id = user["id"]
    settings, _hosted = _hosted_or_own(user, "error_fix")
    if settings and settings.get("provider") == "druscodar-cloud":
        settings = dict(settings)
        settings["charge_id"] = _charge_ids().get((user_id, "error_fix"))
    if not settings and models.route() == "demo":
        return None
    ask = ("Tum coding teacher ho. Student ko ye error aaya hai. Hinglish "
           "(Roman) mein sirf JSON do, bahar kuch nahi:\n"
           '{"cause":"wajah aasan bhasha mein 1-2 lines",'
           '"fix":["fix ka step 1","step 2"],'
           '"teacher":"ye error hota kyun hai aur dobara na ho to kya karein, 2 lines"}\n'
           f"Error:\n{str(error_text)[:2000]}\nCode:\n{str(code or '')[:4000]}")
    try:
        text, _p = models.complete(ask, "debugger", user_id,
                                   settings=settings or "fetch")
    except Exception:
        return None
    if not text or str(text).startswith(("[model error]", "[provider error")):
        return None
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(text).strip())
    try:
        data = json.loads(t)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    cause = str(data.get("cause") or "").strip()
    teacher = str(data.get("teacher") or "").strip()
    fix = data.get("fix")
    if not (10 <= len(cause) <= 600 and 10 <= len(teacher) <= 600):
        return None
    if not isinstance(fix, list) or not (1 <= len(fix) <= 5):
        return None
    fix = [str(f).strip() for f in fix]
    if any(not (3 <= len(f) <= 300) or "<" in f for f in fix):
        return None
    if "<" in cause or "<" in teacher or "```" in cause + teacher:
        return None
    return {"cause": cause, "fix_steps": fix, "teacher": teacher}

def _today_count(user_id, action):
    # Roz ki limit IST raat 12 baje reset — boundary Python se, CURRENT_DATE nahi
    sql = ("SELECT COUNT(*) n FROM audit_log WHERE user_id=? AND action=? "
           "AND created_at>=?::timestamptz" if db.is_pg() else
           "SELECT COUNT(*) n FROM audit_log WHERE user_id=? AND action=? "
           "AND created_at>=?")
    row = db.one(sql, (user_id, action, db.day_start_param()))
    return int(row["n"]) if row else 0

def fix_error(user, error_text, code=None, path=""):
    plan = _plan(user)
    plan_key = _plan_key(user)
    limit = ERROR_FIX_LIMITS_BYO.get(plan_key, ERROR_FIX_LIMITS[plan])
    used = _today_count(user["id"], "error_fix")
    error_text = str(error_text or "").strip()
    if not error_text:
        raise FeatureError(400, "Error message chipkao pehle")
    if len(error_text) > 8000:
        raise FeatureError(400, "Error message bahut bada hai — sirf error wali lines chipkao")
    file_code = None
    if path:
        try:
            file_code = workspace.read_file(user["id"], path)
        except Exception:
            file_code = None
    if code is None or str(code).strip() == "":
        code = file_code or ""
    code = str(code)
    if len(code) > 30000:
        raise FeatureError(400, "Code bahut bada hai — error wali file ka hissa chipkao")
    charged = None
    reserved = False
    py = not (path.endswith((".html", ".htm", ".js"))
              or "<script" in code.lower() or "ReferenceError" in error_text)
    etype, line_no, name = _detect_error(error_text, code if py else "")
    cause, steps, fixed_line, fixed_no = _suggest_fix(etype, line_no, name, code, py)
    provider = "demo"
    # Quota + credit PEHLE reserve/charge (atomic) — model call baad mein.
    # Error pehchana hi na jaye to dono wapas (quota/credit nahi katega).
    if security.reserve_daily(user["id"], "error_fix", limit, used) is None:
        raise FeatureError(429,
            f"🔒 Aaj ke {limit} error-fix khatm ho gaye. "
            "Kal raat 12 baje (IST) ke baad fir milega"
            + (" — ya Standard (₹149/mo, API hum denge) mein zyada milta hai."
               if plan == "free" else "."),
            {"upgrade": plan == "free", "limit": limit, "used": used})
    reserved = True
    if cause is None:
        # Model lagega tabhi credit katega; rule se pehchana error muft hai
        try:
            charged = _charge_or_raise(user, "error_fix")
        except Exception:
            security.release_daily(user["id"], "error_fix"); raise
    if cause is None:
        help_ = _model_error_help(user, error_text, code)
        if help_:
            cause, steps = help_["cause"], help_["fix_steps"]
            teacher = help_["teacher"]; provider = "model"
        else:
            cause = ("Ye error aam list se pehchana nahi gaya. Ghabrao mat — "
                     "error ki aakhri line sabse zaroori hoti hai, wahi asal "
                     "wajah batati hai.")
            steps = ["Error ki aakhri line padho — error ka naam wahi hai.",
                     "Uske upar wali line mein file aur line number hai, "
                     "seedha wahi line kholo.",
                     "Woh line aur error agent ko bhejo, woh sudhaar dega."]
            teacher = ("Error padhna bhi coding ka hissa hai: pehle naam, phir "
                       "line number, phir woh line. Ye teen cheezein mil jayein "
                       "to aadhi galti wahi pakdi jaati hai.")
    else:
        why, avoid = _ERROR_TEACHER.get(etype, ("", ""))
        teacher = (why + " " + avoid).strip()
    recognized = bool(etype) or provider == "model"
    if not recognized:
        # Bakwaas/unpehchana error: reservation + credit dono wapas
        if reserved: security.release_daily(user["id"], "error_fix")
        if charged: _refund_charge(user, charged, "error_fix")
        charged = None
    if not recognized:
        cause = ("Ye asal error message lag nahi raha, isliye tumhara roz ka "
                 "error-fix kharch nahi kiya. Screen par jo laal/error wala "
                 "message dikha, wohi poora chipkao — ya apna code chipkao.")
        steps = ["Jahan error aaya, wahan ka poora message copy karo.",
                 "Usmein error ka naam (jaise NameError) aur line number hota hai.",
                 "Woh message yahan chipkao, main wajah aur fix dunga."]
    # Patch tabhi jab: pakka sudhaar hai + file mili + chipkaya code file
    # se mel khata hai (warna kisi aur code ka patch galat file par lagega).
    patch = None
    if fixed_line is not None and fixed_no and path and file_code is not None \
            and file_code.strip() == code.strip():
        old_lines = file_code.splitlines()
        if 1 <= fixed_no <= len(old_lines) and old_lines[fixed_no - 1] != fixed_line:
            new_lines = list(old_lines)
            new_lines[fixed_no - 1] = fixed_line
            new_content = "\n".join(new_lines) + "\n"
            ok = True
            if py:
                try:
                    compile(new_content, "<error-fix>", "exec")
                except SyntaxError:
                    ok = False  # sudhaar ke baad bhi syntax galat = patch nahi
            if ok:
                diff = "\n".join(difflib.unified_diff(
                    old_lines, new_lines, fromfile=path, tofile=path, lineterm=""))
                pid = db.execute(
                    "INSERT INTO patches(user_id,path,diff,new_content,base_hash) VALUES(?,?,?,?,?)",
                    (user["id"], path, diff, new_content, hashlib.sha256(str(code or "").encode()).hexdigest()))
                patch = {"id": pid, "path": path, "diff": diff, "status": "pending"}
    if recognized:
        db.audit(user["id"], "error_fix", etype or "model")
    return {"error_type": etype or "Unknown", "line": line_no,
            "cause": cause, "fix_steps": steps, "teacher": teacher,
            "suggested_line": fixed_line, "patch": patch,
            "provider": provider, "plan": plan,
            "used_today": used + (1 if recognized else 0), "limit": limit,
            "remaining_today": max(0, limit - used - (1 if recognized else 0)),
            "credits": credits.balance(user["id"], plan_key)}
