import shlex, subprocess
from . import db, workspace, languages
from .security import safe_join
ALLOW={"ls","pwd","echo","cat","python3","git","wc","head","tail"}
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
    if parts[0] in ALLOW:
        if parts[0]=="python3" and len(parts)>1 and parts[1] not in ("--version",): return "approval"
        if parts[0]=="git" and len(parts)>1 and parts[1] not in ("status","diff","log"): return "approval"
        return "allowed"
    return "approval"
def run(user_id,command,approved=False):
    kind=classify(command)
    if kind=="blocked":
        cid=db.execute("INSERT INTO commands(user_id,command,status,output) VALUES(?,?,?,?)",(user_id,command,"blocked","blocked command"))
        return {"id":cid,"status":"blocked","output":"Ye command blocked hai."}
    if kind=="approval" and not approved:
        cid=db.execute("INSERT INTO commands(user_id,command,status,output) VALUES(?,?,?,?)",(user_id,command,"pending_approval",""))
        return {"id":cid,"status":"pending_approval","output":"Approval chahiye — Approve dabao."}
    parts=shlex.split(command)
    try:
        r=subprocess.run(parts,cwd=workspace.user_root(user_id),capture_output=True,text=True,timeout=15)
        out=(r.stdout+r.stderr)[:8000]; status="done" if r.returncode==0 else "failed"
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
    db.execute("UPDATE commands SET status='approved' WHERE id=?",(command_id,))
    return run(user_id,row["command"],approved=True)

def run_file(user_id,path,lang_id=None):
    """Run current file with its language toolchain. Approval rules unchanged:
    running code always needs approval first (pending_approval flow)."""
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
    path,lang_id=row["command"][8:].rsplit("|",1)
    workspace._guard(path); safe_join(workspace.user_root(user_id),path)
    steps,err=languages.run_command(lang_id,path)
    if err:
        db.execute("UPDATE commands SET status='failed',output=? WHERE id=?",(err,command_id))
        return {"id":command_id,"status":"failed","output":err}
    out=""; status="done"
    for argv in steps:
        try:
            r=subprocess.run(argv,cwd=workspace.user_root(user_id),capture_output=True,text=True,timeout=20)
        except FileNotFoundError:
            out+=f"{argv[0]} is machine par installed nahi hai.\n"; status="failed"; break
        except subprocess.TimeoutExpired:
            out+="Timeout (20s).\n"; status="failed"; break
        out+=(r.stdout+r.stderr)
        if r.returncode!=0: status="failed"; break
    out=out[:8000]; workspace.sync_from_fs(user_id)
    db.execute("UPDATE commands SET status=?,output=? WHERE id=?",(status,out,command_id))
    db.audit(user_id,"run_file",path[:200])
    return {"id":command_id,"status":status,"output":out}
