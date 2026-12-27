import os, shlex, subprocess, sys
from . import security
def _exec_allowed():
    # Hosted multi-tenant par user code = RCE. Sirf local ya explicit opt-in.
    # Vercel (hosted) par ye flag bhi kaam nahi karega — RCE ka raasta band
    if security.is_hosted(): return False
    return os.environ.get("DHRUVCODER_ALLOW_EXEC")=="1" or True
def _clean_env():
    env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"HOME":"/tmp","LANG":"C.UTF-8",
         "PYTHONUTF8":"1"}
    # Windows par subprocess/Python ko ye system vars chahiye hote hain;
    # sirf yehi aage badhao, baaki environment (keys aadi) kabhi nahi.
    for k in ("SystemRoot","WINDIR","TEMP","TMP","USERPROFILE","APPDATA",
              "LOCALAPPDATA","ComSpec","PATHEXT","NUMBER_OF_PROCESSORS"):
        if os.environ.get(k): env[k]=os.environ[k]
    if os.name=="nt": env["HOME"]=os.environ.get("USERPROFILE","C:\\")
    return env
_HOSTED_MSG="Hosted version par terminal/run band hai (security). Local version mein ye chalta hai." 
from . import db, workspace, languages
from .security import safe_join
ALLOW={"ls","dir","pwd","echo","cat","python3","python","git","wc","head","tail"}
# Windows par ls/cat/python3 system mein nahi hote — ye commands app khud
# workspace ke andar surakshit tareeke se chalata hai (shell kabhi nahi).
_BUILTINS={"ls","dir","pwd","echo","cat","head","tail","wc"}
BLOCK={"rm","sudo","curl","wget","ssh","chmod","chown","mv","cp","dd","mkfs","shutdown"}
def classify(command):
    parts=shlex.split(command)
    if not parts: return "blocked"
    if any(tok in BLOCK for tok in parts): return "blocked"
    if any(c in command for c in [";","&&","||","|",">","<","`","$("]): return "approval"
    if parts[0] in BLOCK: return "blocked"
    if parts[0] in ("cat","head","tail","wc","ls"):
        for a in parts[1:]:
            if a.startswith("/") or a==".." or a.startswith("../") or "/../" in a or a.startswith("~"): return "blocked"
    if any(a.startswith("--output") or a in ("-o","--ext-diff","--textconv") for a in parts):
        return "blocked"
    if parts[0] in ALLOW:
        if parts[0] in ("python3","python") and len(parts)>1 and parts[1] not in ("--version","-V"): return "approval"
        if parts[0]=="git" and len(parts)>1 and parts[1] not in ("status","diff","log"): return "approval"
        return "allowed"
    return "approval"
def _builtin(user_id,parts):
    """ls/dir/pwd/echo/cat/head/tail/wc — bina shell, sirf workspace ke
    andar. Path guard wahi hai jo file API ka hai; bahar ki file kabhi nahi."""
    root=workspace.user_root(user_id); cmd,args=parts[0],parts[1:]
    plain=[]; skip=False
    for a in args:  # -n 5 jaisi value file ka naam nahi hai
        if skip: skip=False; continue
        if a=="-n": skip=True; continue
        if not a.startswith("-"): plain.append(a)
    def _path(rel):
        clean=workspace._guard(rel or ".")
        return safe_join(root,clean) if clean else root
    try:
        if cmd=="pwd": return "done",root
        if cmd=="echo": return "done"," ".join(args)
        if cmd in ("ls","dir"):
            target=_path(plain[0] if plain else ".")
            if not os.path.isdir(target): return "failed",f"{plain[0] if plain else '.'} folder nahi mila."
            names=sorted(os.listdir(target))
            lines=[n+("/" if os.path.isdir(os.path.join(target,n)) else "") for n in names
                   if n!=".git"]
            return "done","\n".join(lines) if lines else "(khaali folder)"
        if cmd in ("cat","head","tail","wc"):
            if not plain: return "failed",f"{cmd} ke saath file ka naam do, jaise {cmd} main.py"
            fp=_path(plain[0])
            if not os.path.isfile(fp): return "failed",f"{plain[0]} file nahi mili."
            if os.path.getsize(fp)>1_000_000: return "failed","File bahut badi hai (1 MB se zyada)."
            text=open(fp,encoding="utf-8",errors="replace").read()
            if cmd=="cat": return "done",text[:8000]
            lines=text.splitlines()
            n=10
            for i,a in enumerate(args):
                if a=="-n" and i+1<len(args) and args[i+1].isdigit(): n=min(int(args[i+1]),500)
                elif a.startswith("-") and a[1:].isdigit(): n=min(int(a[1:]),500)
            if cmd=="head": return "done","\n".join(lines[:n])
            if cmd=="tail": return "done","\n".join(lines[-n:]) if n else ""
            return "done",f"{len(lines)} lines, {len(text.split())} words, {len(text)} chars  {plain[0]}"
    except ValueError:
        return "blocked","Ye path allowed nahi hai — sirf apne workspace ki files."
    except Exception as e:
        return "failed",str(e)
    return "failed","command nahi chala"

def _run_capped(argv,cwd,timeout=15):
    """Output memory mein phule nahi: 64KB se zyada padha hi nahi jata,
    process band kar diya jata hai."""
    proc=subprocess.Popen(argv,cwd=cwd,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,text=True,env=_clean_env())
    try:
        out=proc.stdout.read(65536) if proc.stdout else ""
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait()
            return out+"\nTimeout.",124
        if len(out)>=65536:
            proc.kill()
            return out+"\n(output bahut bada tha, kaat diya)",proc.returncode or 0
        return out,proc.returncode or 0
    finally:
        try:
            if proc.stdout: proc.stdout.close()
        except Exception: pass
def run(user_id,command,approved=False):
    if not _exec_allowed():
        return {"id":None,"status":"blocked","output":_HOSTED_MSG}
    kind=classify(command)
    if kind=="blocked":
        cid=db.execute("INSERT INTO commands(user_id,command,status,output) VALUES(?,?,?,?)",(user_id,command,"blocked","blocked command"))
        return {"id":cid,"status":"blocked","output":"Ye command blocked hai."}
    if kind=="approval" and not approved:
        cid=db.execute("INSERT INTO commands(user_id,command,status,output) VALUES(?,?,?,?)",(user_id,command,"pending_approval",""))
        return {"id":cid,"status":"pending_approval","output":"Approval chahiye — Approve dabao."}
    parts=shlex.split(command)
    if parts[0] in _BUILTINS:
        status,out=_builtin(user_id,parts)
        cid=db.execute("INSERT INTO commands(user_id,command,status,output) VALUES(?,?,?,?)",(user_id,command,status,out[:8000]))
        db.audit(user_id,"command",command[:200])
        return {"id":cid,"status":status,"output":out[:8000]}
    if parts[0] in ("python3","python"):
        # Desktop package ka apna embedded Python hi chale — laptop par
        # alag Python ho ya na ho, farak nahi padta.
        parts=[sys.executable]+parts[1:]
    try:
        out,rc=_run_capped(parts,workspace.user_root(user_id),timeout=15)
        out=out[:8000]; status="done" if rc==0 else "failed"
    except FileNotFoundError:
        out=f"{parts[0]} is machine par installed nahi hai."; status="failed"
    except Exception as e: out=str(e); status="failed"
    workspace.sync_from_fs(user_id)
    cid=db.execute("INSERT INTO commands(user_id,command,status,output) VALUES(?,?,?,?)",(user_id,command,status,out))
    db.audit(user_id,"command",command[:200])
    return {"id":cid,"status":status,"output":out}
def approve(user_id,command_id):
    row=db.one("SELECT * FROM commands WHERE id=? AND user_id=? AND status='pending_approval'",(command_id,user_id))
    if not row: raise ValueError("command not pending")
    claimed=db.execute_returning(
        "UPDATE commands SET status='approved' WHERE id=? AND user_id=? AND status='pending_approval' RETURNING id",
        (command_id,user_id))
    if not claimed: raise ValueError("command not pending")
    return run(user_id,row["command"],approved=True)

def run_file(user_id,path,lang_id=None):
    """Run current file with its language toolchain. Approval rules unchanged:
    running code always needs approval first (pending_approval flow)."""
    if not _exec_allowed():
        return {"status":"blocked","output":_HOSTED_MSG}
    workspace._guard(path); safe_join(workspace.user_root(user_id),path)
    lang=languages.get(lang_id) or languages.detect(path)
    steps,err=languages.run_command(lang["id"],path)
    if err:
        return {"status":"failed","output":err,"language":lang["name"]}
    # Represent as a shell-free multi-step command string for the approval flow;
    # execution below re-derives steps, never shell-parses user input.
    label=" && ".join(" ".join(s) for s in steps)
    cid=db.execute("INSERT INTO commands(user_id,command,status,output) VALUES(?,?,?,?)",
                   (user_id,"RUNFILE:"+path+"|"+lang["id"],"pending_approval",""))
    return {"id":cid,"status":"pending_approval","language":lang["name"],
            "output":f"Approval chahiye — {lang['name']} run: {label}"}
def approve_run_file(user_id,command_id):
    row=db.one("SELECT * FROM commands WHERE id=? AND user_id=? AND status='pending_approval'",(command_id,user_id))
    if not row or not row["command"].startswith("RUNFILE:"): raise ValueError("command not pending")
    claimed=db.execute_returning(
        "UPDATE commands SET status='approved' WHERE id=? AND user_id=? AND status='pending_approval' RETURNING id",
        (command_id,user_id))
    if not claimed: raise ValueError("command not pending")
    path,lang_id=row["command"][8:].rsplit("|",1)
    workspace._guard(path); safe_join(workspace.user_root(user_id),path)
    steps,err=languages.run_command(lang_id,path)
    if err:
        db.execute("UPDATE commands SET status='failed',output=? WHERE id=?",(err,command_id))
        return {"id":command_id,"status":"failed","output":err}
    out=""; status="done"
    for argv in steps:
        try:
            step_out,rc=_run_capped(argv,workspace.user_root(user_id),timeout=20)
        except FileNotFoundError:
            out+=f"{argv[0]} is machine par installed nahi hai.\n"; status="failed"; break
        out+=step_out
        if rc!=0: status="failed"; break
    out=out[:8000]; workspace.sync_from_fs(user_id)
    db.execute("UPDATE commands SET status=?,output=? WHERE id=?",(status,out,command_id))
    db.audit(user_id,"run_file",path[:200])
    return {"id":command_id,"status":status,"output":out}
