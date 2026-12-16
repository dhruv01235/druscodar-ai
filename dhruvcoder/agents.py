import difflib, json, re
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
from . import db, models, workspace, languages
AGENTS=["planner","coder","reviewer","debugger","security","test"]
def _demo(agent,prompt,context=""):
    p=prompt.lower()
    if agent=="planner": return f"Plan: 1) Samjho task: {prompt[:120]} 2) Files check karo 3) Chhota patch banao 4) Tests chalao 5) Review ke baad approve karo."
    if agent=="coder": return "Coder: patch proposal taiyaar hai — diff dekho, approve karne par hi apply hoga."
    if agent=="reviewer": return "Reviewer: patch chhota hai, rollback checkpoint ke saath safe hai. Edge cases test karo."
    if agent=="debugger": return "Debugger: error reproduce karo, stack trace ka pehla apna frame dekho, phir minimal fix."
    if agent=="security": return "Security: secrets env mein rakho, path traversal aur command approval check pass."
    if agent=="test": return "Test: unit tests + smoke test chalao, fail ho to patch reject karo."
    return "OK"
def run_agent(agent,prompt,context="",user_id=None):
    try:
        text,provider=models.complete(f"You are {agent} agent. Task: {prompt}\nContext:{context[:2000]}",agent,user_id)
    except Exception as e:
        return _demo(agent,prompt,context)+f" [model error, demo fallback: {e}]","demo-fallback"
    if not text: return _demo(agent,prompt,context),"demo"
    if str(text).startswith("[model error]") or str(text).startswith("[provider error"):
        return _demo(agent,prompt,context)+f" [{text}]","demo-fallback"
    return text,provider
def propose_patch(user_id,prompt,path="main.py",lang_id=None):
    try: old=workspace.read_file(user_id,path)
    except Exception: old=""
    lang=languages.get(lang_id) or languages.detect(path)
    stamp=languages.comment_stamp(lang["id"],re.sub(r'\s+',' ',prompt)[:80])
    new=old if stamp in old else stamp+old
    diff="\n".join(difflib.unified_diff(old.splitlines(),new.splitlines(),fromfile=path,tofile=path,lineterm=""))
    pid=db.execute("INSERT INTO patches(user_id,path,diff,new_content) VALUES(?,?,?,?)",(user_id,path,diff,new))
    return {"id":pid,"path":path,"diff":diff,"status":"pending"}
def orchestrate(user_id,prompt,path="main.py",lang_id=None):
    lang=languages.get(lang_id) or languages.detect(path)
    ctx=f"Language: {lang['name']} ({lang['id']}), file: {path}. Code {lang['name']} idioms mein likho."
    steps=[None]*len(AGENTS)
    with ThreadPoolExecutor(max_workers=len(AGENTS)) as ex:
        futs={ex.submit(run_agent,a,prompt,ctx,user_id):i for i,a in enumerate(AGENTS)}
        for fut,i in futs.items():
            try: text,provider=fut.result(timeout=30)
            except Exception as e: text,provider=_demo(AGENTS[i],prompt,ctx)+f" [timeout, demo fallback]","demo-fallback"
            steps[i]={"agent":AGENTS[i],"provider":provider,"output":text}
    patch=propose_patch(user_id,prompt,path,lang["id"])
    rid=db.execute("INSERT INTO agent_runs(user_id,prompt,status,steps,result) VALUES(?,?,?,?,?)",
                   (user_id,prompt,"awaiting_approval",json.dumps(steps),json.dumps(patch)))
    db.audit(user_id,"agent_run",prompt[:200])
    return {"run_id":rid,"steps":steps,"patch":patch,"language":lang["name"]}
def apply_patch(user_id,patch_id):
    p=db.one("SELECT * FROM patches WHERE id=? AND user_id=?",(patch_id,user_id))
    if not p or p["status"]!="pending": raise ValueError("patch not pending")
    commit=workspace.checkpoint(user_id,f"before patch {patch_id}")
    workspace.write_file(user_id,p["path"],p["new_content"])
    db.execute("UPDATE patches SET status='applied',checkpoint=? WHERE id=?",(commit,patch_id))
    db.audit(user_id,"patch_applied",patch_id)
    return {"status":"applied","checkpoint":commit}
def reject_patch(user_id,patch_id):
    db.execute("UPDATE patches SET status='rejected' WHERE id=? AND user_id=? AND status='pending'",(patch_id,user_id))
    return {"status":"rejected"}
