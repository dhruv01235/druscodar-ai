# Druscodar AI

**Live try karo: https://druscodar-ai.vercel.app** — roz 5 project bilkul free, bina API key.
Coding project banao aur har line teacher ki tarah samjho — viva/exam quiz, error-fix samjhais, share link aur live preview ke saath. Students aur beginners ke liye.

Plans: Free ₹0 (roz 5 project) · Standard ₹149 · Pro ₹399 · Team ₹1,199 (API hum denge) · Pro Apni Key ₹99 · Team Apni Key ₹399.

## Features
- **6 agents**: planner, coder, reviewer, debugger, security, test — orchestrated pipeline
- **Patch safety**: diff view, approve/reject, git checkpoint before apply, rollback
- **IDE**: file explorer, CodeMirror editor, sandboxed terminal (allowlist + approval, blocked commands)
- **Model router**: OpenAI / Anthropic / Ollama via env keys, graceful demo mode without keys
- **Auth**: hashed passwords (PBKDF2), sessions, persistent rate limiting
- **Security**: path-traversal protection, command approval, audit log, security headers
- **Seekhne wale features**: 11 project templates (4 Free), viva quiz, error-fix teacher samjhais ke saath
- **Share + Live**: project share link (bina login, code+samjhais+preview), ek-click 🌐 Live link (website ka live preview, WhatsApp par bhejo, kabhi bhi band karo); zip + assignment report PDF Pro mein
- **Multi-file project (Pro)**: website = index.html + style.css + script.js alag files; preview/share/live mein teeno jod kar sandboxed dabbe mein chalti hain, bahari network band
- **Sellable**: landing page, Free/Pro/Team pricing, Razorpay-ready billing hook (demo mode without keys), admin metrics
- **DB**: SQLite local fallback; `DATABASE_URL` (Neon Postgres) set ho to persistent DB + workspace files DB mein (serverless/Vercel ke liye zaroori)

## Run
```bash
python3 app.py            # http://127.0.0.1:8765
PORT=9000 python3 app.py
```
No dependencies — Python 3.10+ standard library only. Admin sirf tab banta hai jab `DHRUVCODER_FIRST_ADMIN=1` set ho aur pehla account bane.

## Env (optional)
Copy `.env.example` values into your shell. Zaroori production env:
`DHRUVCODER_SECRET`, `DATABASE_URL` (Neon), `DEEPSEEK_API_KEY`, `QWEN_API_KEY`
(API-hum-denge plans ke liye), `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`,
`RAZORPAY_WEBHOOK_SECRET`. Khatarnak env kabhi production mein mat rakho:
`DHRUVCODER_DEMO_BILLING`, `DHRUVCODER_FIRST_ADMIN`, `DHRUVCODER_ALLOW_EXEC`.
Never commit real keys.

## Tests
```bash
python3 -m unittest discover tests -v
```

## Roadmap
Team workspaces + invites, SSO, VS Code extension, marketplace,
streaming agent output. (Desktop app, Razorpay checkout + webhook,
ek-account website+desktop ban chuke hain.)

## Languages (66)
IDE mein language search + dropdown se switch karo — C, C++, Java, Python,
JavaScript, TypeScript, Go, Rust, C#, PHP, Ruby, Swift, Kotlin, Dart, HTML,
CSS, SQL, Bash, aur 45+ aur. File extension se language apne aap pehchani
jaati hai, syntax highlighting har language ki, New File dialog mein language
search + starter template, ▶ Run button se code chalta hai (approval ke saath;
toolchain installed na ho to saaf message).

## Model Setup Wizard (har model compatible)
Pehli baar login par wizard khulta hai:
- **Local model hai?** Ollama / LM Studio / llama.cpp / Jan / GPT4All /
  TextGen mein download kiye saare models apne aap fetch hote hain — ek click
  select, test, save. API key nahi chahiye.
- **Local nahi hai?** Provider select karo (OpenAI, Anthropic, Gemini, Groq,
  OpenRouter, Together, Mistral, DeepSeek, xAI, Azure, Custom), API key
  daalo, model list apne aap aayegi — ya koi bhi model naam khud likho.
- API key encrypted save hoti hai, browser mein wapas kabhi nahi dikhti.
- ⚙️ Model Setup se kabhi bhi provider/model badlo.

## Auth + deploy persistence (zaroori)
- Session token **stateless HMAC-signed** hai — register/login ka token kisi bhi
  server instance/process par valid hai, session row DB mein ho ya na ho.
  Cold-start instance par bhi API "login required" nahi bolega.
- Production/serverless par **`DHRUVCODER_SECRET` env zaroor set karo** (lambi
  random value) — bina iske har instance ka secret alag hoga aur token reject hoga.
- Password se dobara login, files, patches, settings ke liye **persistent DB**
  chahiye: `DHRUVCODER_DB` ko persistent volume par rakho, ya Postgres adapter
  (schema `migrations/001_postgres.sql`) lagao. Vercel `/tmp` SQLite ephemeral
  hai — instance badalte hi data ja sakta hai; token phir bhi chalega, lekin
  password login ke liye account dobara banana pad sakta hai. Sellable deploy
  = persistent DB + `DHRUVCODER_SECRET`.
- Hosted site se local models: browser khud laptop ke `127.0.0.1:11434`
  (Ollama) aadi ko fetch karta hai. Ollama CORS roke to
  `OLLAMA_ORIGINS=* ollama serve` chalao (Windows: env var set karke restart).

## Pricing
- **Free** — ₹0: apna local model/API key ya demo, roz 20 runs
- **Standard** — ₹149/month: ✅ API hum denge, 100 credits (roz max 15)
- **Pro** — ₹399/month: ✅ API hum denge, 300 credits (roz max 40), zip/PDF/multi-file
- **Team** — ₹1,199/month: ✅ API hum denge, 1000 credits (roz max 120)
- **Pro (Apni Key)** — ₹99/month, **Team (Apni Key)** — ₹399/month: apna model/key, credit limit nahi
- 1 credit = 1 pipeline, error-fix/quiz = 0.25 credit, 30 din par renew

## Screenshots
Landing page par hero + pricing cards, IDE mein file explorer + editor +
agent panel + patch diff, Model Setup wizard mein local/cloud model cards,
Mood Theme page mein 12 premium theme preview cards dikhte hain.

## Windows par chalana (desktop download)
Site par **⬇️ Download (Windows)** button se `DruscodarAI-Windows.zip`
(~11 MB) download karo. Zip extract karke `START-Druscodar.bat` par
double-click karo — browser apne aap `http://127.0.0.1:8765` kholega.
**Python alag se install karne ki zaroorat nahi** — package ke andar
official embedded Python 3.12 runtime hai. Local version mein
terminal/run chalta hai (hosted par security ke kaaran band rehta hai),
Ollama models khud detect hote hain, data laptop par hi rehta hai
(Windows: `%LOCALAPPDATA%\Druscodar`, baaki: `~/.druscodar`). Package dobara banana ho to:
`python3 tools/build_desktop.py` (embedded Python python.org se aata
hai, sha256 pinned/verified; data/.env/tests package mein kabhi nahi).

## Phone par chalana
Phone ke browser mein website kholo, login karo, Model Setup mein
Google Gemini (ya koi bhi provider) chuno aur apni API key laga do —
prompt, approve, preview, samjhais, quiz sab phone se chalega
(mobile tabs: Files / Code / Agent).

## Linux / macOS par chalana
```bash
python3 app.py
# browser: http://127.0.0.1:8765
```

## Ollama setup
1. Ollama install karke model download karo: `ollama pull llama3.1`
2. Druscodar AI local chalao — Setup Wizard download kiye saare models
   apne aap fetch karke dikhayega, ek click select + save.
3. Hosted (HTTPS) site se laptop ka Ollama Chrome rok sakta hai; tab
   `OLLAMA_ORIGINS=*` set karke Ollama restart karo aur Chrome mein
   Local network access allow karo. Local run recommended hai.

## Backup aur recovery (admin ke liye)

1. Hafte mein ek baar Admin Panel se backup JSON download karke alag
   surakshit jagah rakho (usmein password hash hai — kisi ko mat bhejo).
2. Restore se pehle jaanch: `python3 tools/restore_backup.py backup.json`
   (manifest count + sha256 verify hota hai, database chhua nahi jata).
3. Asal restore: `DHRUVCODER_DB=/path/app.db python3 tools/restore_backup.py backup.json --apply`
4. Purane login token tabhi chalenge jab server par wahi
   `DHRUVCODER_SECRET` ho — secret ko password manager mein alag rakho.
5. Code ka backup: har deploy se pehle private GitHub repo mein
   commit + push karo. Sirf ek machine par code rakhna sabse bada risk hai.
