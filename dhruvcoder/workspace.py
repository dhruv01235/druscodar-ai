import os, subprocess, shutil, hashlib, time, json
from .security import safe_join
from . import db
BASE=os.environ.get("DHRUVCODER_WORKSPACES",
    os.path.join("/tmp","dhruvcoder","workspaces") if os.environ.get("VERCEL")
    else os.path.join(os.path.dirname(__file__),"..","data","workspaces"))
def user_root(user_id):
    if db.is_pg(): return materialize(user_id)
    root=os.path.join(BASE,f"user-{user_id}"); os.makedirs(root,exist_ok=True)
    if not os.listdir(root):
        open(os.path.join(root,"README.md"),"w").write("# My Project\nDruscodar AI workspace.\n")
        open(os.path.join(root,"main.py"),"w").write("def main():\n    print('Hello from Druscodar AI')\n\nif __name__=='__main__':\n    main()\n")
    if shutil.which("git") and not os.path.isdir(os.path.join(root,".git")):
        subprocess.run(["git","init","-q"],cwd=root); subprocess.run(["git","config","user.email","agent@druscodar.local"],cwd=root)
        subprocess.run(["git","config","user.name","Druscodar AI"],cwd=root)
        subprocess.run(["git","add","-A"],cwd=root); subprocess.run(["git","commit","-q","--allow-empty","-m","initial"],cwd=root)
    return root
def _guard(rel):
    parts=[x for x in str(rel or '').replace('\\','/').split('/') if x not in ('','.') ]
    if '.git' in parts: raise ValueError(".git access blocked")

STARTER={"README.md":"# My Project\nDruscodar AI workspace.\n",
 "main.py":"def main():\n    print('Hello from Druscodar AI')\n\nif __name__=='__main__':\n    main()\n"}
def _db_seed(user_id):
    if not db.one("SELECT path FROM workspace_files WHERE user_id=? LIMIT 1",(user_id,)):
        for path,content in STARTER.items():
            db.execute("INSERT INTO workspace_files(user_id,path,content) VALUES(?,?,?)",(user_id,path,content))
def _db_files(user_id):
    _db_seed(user_id)
    return {r["path"]:r["content"] for r in db.query(
        "SELECT path,content FROM workspace_files WHERE user_id=? ORDER BY path",(user_id,))}
def materialize(user_id):
    """DB files -> ephemeral fs (terminal/run ke liye)."""
    root=os.path.join(BASE,f"user-{user_id}"); os.makedirs(root,exist_ok=True)
    for path,content in _db_files(user_id).items():
        fp=safe_join(root,path); os.makedirs(os.path.dirname(fp),exist_ok=True)
        open(fp,"w",encoding="utf-8").write(content)
    return root
def sync_from_fs(user_id):
    if not db.is_pg(): return
    root=os.path.join(BASE,f"user-{user_id}")
    seen=set()
    for dirpath,dirs,files in os.walk(root):
        if ".git" in dirs: dirs.remove(".git")
        for name in files:
            fp=os.path.join(dirpath,name); rel=os.path.relpath(fp,root)
            if os.path.getsize(fp)>1_000_000: continue
            seen.add(rel)
            db.execute("INSERT INTO workspace_files(user_id,path,content) VALUES(?,?,?) "
                       "ON CONFLICT(user_id,path) DO UPDATE SET content=EXCLUDED.content",
                       (user_id,rel,open(fp,encoding="utf-8",errors="replace").read()))
    for path in list(_db_files(user_id)):
        if path not in seen:
            db.execute("DELETE FROM workspace_files WHERE user_id=? AND path=?",(user_id,path))

def list_files(user_id,rel="."):
    _guard(rel)
    if db.is_pg():
        files=_db_files(user_id); prefix="" if rel in (".","") else rel.strip("/")+"/"
        out=[]; dirs=set()
        for path,content in sorted(files.items()):
            if prefix and not path.startswith(prefix): continue
            rest=path[len(prefix):]
            if "/" in rest:
                d=rest.split("/")[0]
                if d not in dirs: dirs.add(d); out.append({"name":d,"path":prefix+d,"dir":True,"size":0})
            else: out.append({"name":rest,"path":path,"dir":False,"size":len(content.encode())})
        return sorted(out,key=lambda x:x["name"])
    root=user_root(user_id); path=safe_join(root,rel); out=[]
    for name in sorted(os.listdir(path)):
        if name==".git": continue
        p=os.path.join(path,name)
        out.append({"name":name,"path":os.path.relpath(p,root),"dir":os.path.isdir(p),"size":os.path.getsize(p) if os.path.isfile(p) else 0})
    return out
def read_file(user_id,rel):
    _guard(rel)
    if db.is_pg():
        row=db.one("SELECT content FROM workspace_files WHERE user_id=? AND path=?",(user_id,rel))
        if not row: _db_seed(user_id); row=db.one("SELECT content FROM workspace_files WHERE user_id=? AND path=?",(user_id,rel))
        if not row: raise FileNotFoundError("file not found: "+str(rel))
        return row["content"]
    p=safe_join(user_root(user_id),rel)
    if not os.path.isfile(p): raise FileNotFoundError("file not found: "+str(rel))
    if os.path.getsize(p)>1_000_000: raise ValueError("file too large")
    return open(p,encoding='utf-8',errors='replace').read()
def write_file(user_id,rel,content):
    _guard(rel)
    if db.is_pg():
        if len(content.encode())>1_000_000: raise ValueError("file too large")
        db.execute("INSERT INTO workspace_files(user_id,path,content) VALUES(?,?,?) "
                   "ON CONFLICT(user_id,path) DO UPDATE SET content=EXCLUDED.content",(user_id,rel,content))
        return rel
    p=safe_join(user_root(user_id),rel); os.makedirs(os.path.dirname(p),exist_ok=True)
    open(p,'w',encoding='utf-8').write(content); return os.path.relpath(p,user_root(user_id))
def delete_file(user_id,rel):
    _guard(rel)
    if db.is_pg():
        if not db.one("SELECT path FROM workspace_files WHERE user_id=? AND path=?",(user_id,rel)):
            raise FileNotFoundError("file not found: "+str(rel))
        db.execute("DELETE FROM workspace_files WHERE user_id=? AND path=?",(user_id,rel)); return
    p=safe_join(user_root(user_id),rel)
    if not os.path.isfile(p): raise FileNotFoundError("file not found: "+str(rel))
    if os.path.isdir(p): raise ValueError("directory delete not allowed")
    os.remove(p)
def git(user_id,*args):
    root=user_root(user_id)
    if shutil.which("git") and not os.path.isdir(os.path.join(root,".git")):
        subprocess.run(["git","init","-q"],cwd=root); subprocess.run(["git","config","user.email","agent@druscodar.local"],cwd=root)
        subprocess.run(["git","config","user.name","Druscodar AI"],cwd=root)
    r=subprocess.run(["git",*args],cwd=root,capture_output=True,text=True,timeout=20)
    return r.stdout.strip()
def _snap_dir(user_id): return os.path.join(BASE,".snapshots",f"user-{user_id}")
def checkpoint(user_id,label="checkpoint"):
    if db.is_pg():
        sid=db.execute("INSERT INTO workspace_snapshots(user_id,label,files) VALUES(?,?,?)",
                       (user_id,label,json.dumps(_db_files(user_id))))
        return f"snap-{sid}"
    if shutil.which("git"):
        git(user_id,"add","-A"); git(user_id,"commit","-q","--allow-empty","-m",label)
        head=git(user_id,"rev-parse","HEAD")
        if len(head)>=7: return head
    root=user_root(user_id); sid=hashlib.sha256(f"{user_id}-{time.time()}".encode()).hexdigest()[:16]
    dest=os.path.join(_snap_dir(user_id),sid); os.makedirs(os.path.dirname(dest),exist_ok=True)
    shutil.copytree(root,dest,ignore=shutil.ignore_patterns(".git"))
    return "snap-"+sid
def rollback(user_id,commit):
    if not commit or (len(commit)<7 and not str(commit).startswith("snap-")): raise ValueError("invalid checkpoint")
    if str(commit).startswith("snap-") and db.is_pg():
        row=db.one("SELECT files FROM workspace_snapshots WHERE id=? AND user_id=?",
                   (int(str(commit)[5:]),user_id))
        if not row: raise ValueError("checkpoint not found")
        files=json.loads(row["files"])
        db.execute("DELETE FROM workspace_files WHERE user_id=?",(user_id,))
        for path,content in files.items():
            db.execute("INSERT INTO workspace_files(user_id,path,content) VALUES(?,?,?)",(user_id,path,content))
        return commit
    if str(commit).startswith("snap-"):
        src=os.path.join(_snap_dir(user_id),str(commit)[5:])
        if not os.path.isdir(src): raise ValueError("checkpoint not found")
        root=user_root(user_id)
        for name in os.listdir(root):
            if name==".git": continue
            p=os.path.join(root,name); shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        for name in os.listdir(src):
            s2=os.path.join(src,name); d2=os.path.join(root,name)
            shutil.copytree(s2,d2) if os.path.isdir(s2) else shutil.copy2(s2,d2)
        return commit
    ok=git(user_id,"rev-parse","--verify",commit+"^{commit}")
    if len(ok)<7: raise ValueError("checkpoint not found")
    git(user_id,"reset","--hard",ok); return git(user_id,"rev-parse","HEAD")
