# Druscodar AI

Powerful, sellable AI coding-agent product — inspired by
[dhruv01235/dhruvcoder-ai](https://github.com/dhruv01235/dhruvcoder-ai),
rebuilt clean: quality over breadth, no junk files, tested core.

## Features
- **6 agents**: planner, coder, reviewer, debugger, security, test — orchestrated pipeline
- **Patch safety**: diff view, approve/reject, git checkpoint before apply, rollback
- **IDE**: file explorer, CodeMirror editor, sandboxed terminal (allowlist + approval, blocked commands)
- **Model router**: OpenAI / Anthropic / Ollama via env keys, graceful demo mode without keys
- **Auth**: hashed passwords (PBKDF2), sessions, optional TOTP MFA, persistent rate limiting
- **Security**: path-traversal protection, command approval, audit log, security headers
- **Sellable**: landing page, Free/Pro/Team pricing, Razorpay-ready billing hook (demo mode without keys), admin metrics
- **DB**: SQLite local fallback; `DATABASE_URL` (Neon Postgres) set ho to persistent DB + workspace files DB mein (serverless/Vercel ke liye zaroori)

## Run
```bash
python3 app.py            # http://127.0.0.1:8765
PORT=9000 python3 app.py
```
No dependencies — Python 3.10+ standard library only. First registered user becomes admin.

## Env (optional)
Copy `.env.example` values into your shell: `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`,
`OLLAMA_HOST`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`. Never commit real keys.

## Tests
```bash
python3 -m unittest discover tests -v
```

## Roadmap
Team workspaces + invites, SSO, VS Code extension, desktop app, marketplace,
real Razorpay checkout + webhooks, streaming agent output.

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
- **Free** — ₹0: demo mode, core IDE, 6-agent pipeline
- **Pro** — ₹499/month: apna model/API key, zyada agent runs
- **Team** — ₹1,499/month: team workspace features (roadmap)

## Screenshots
Landing page par hero + pricing cards, IDE mein file explorer + editor +
agent panel + patch diff, Model Setup wizard mein local/cloud model cards,
Mood Theme page mein 12 premium theme preview cards dikhte hain.

## Windows par chalana
Zip/folder extract karke `START-Druscodar.bat` par double-click karo —
browser apne aap `http://127.0.0.1:8765` kholega. Python na ho to launcher
download page khol dega; install karte time "Add Python to PATH" tick karo.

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
