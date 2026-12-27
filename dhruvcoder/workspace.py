import os, subprocess, shutil, hashlib, time, json
from .security import safe_join
from . import db
from . import paths as _paths
BASE=os.environ.get("DHRUVCODER_WORKSPACES",
    os.path.join(_paths.data_dir(),"workspaces"))
def user_root(user_id):
    if db.is_pg(): return materialize(user_id)
    root=os.path.join(BASE,f"user-{user_id}"); os.makedirs(root,exist_ok=True)
    marker=os.path.join(root,".druscodar-seeded")
    if not os.path.exists(marker):
        # Starter sirf EK baar: marker ke baad user sab delete kare to
        # workspace khaali rahega, files zinda nahi hongi.
        if not os.listdir(root):
            open(os.path.join(root,"README.md"),"w").write("# My Project\nDruscodar AI workspace.\n")
            open(os.path.join(root,"main.py"),"w").write("def main():\n    print('Hello from Druscodar AI')\n\nif __name__=='__main__':\n    main()\n")
        open(marker,"w").write("seeded\n")
    if shutil.which("git") and not os.path.isdir(os.path.join(root,".git")):
        subprocess.run(["git","init","-q","--template="],cwd=root); subprocess.run(["git","config","user.email","agent@druscodar.local"],cwd=root)
        subprocess.run(["git","config","user.name","Druscodar AI"],cwd=root)
        subprocess.run(["git","add","-A"],cwd=root); subprocess.run(["git","commit","-q","--allow-empty","-m","initial"],cwd=root)
    return root
def _guard(rel):
    s=str(rel or '').replace('\\','/')
    if s.startswith('/') or (len(s)>1 and s[1]==':'):
        raise ValueError("path traversal blocked")
    parts=[x for x in s.split('/') if x not in ('','.') ]
    if '..' in parts: raise ValueError("path traversal blocked")
    if '.git' in parts: raise ValueError(".git access blocked")
    return '/'.join(parts)

STARTER={"README.md":"# My Project\nDruscodar AI workspace.\n",
 "main.py":"def main():\n    print('Hello from Druscodar AI')\n\nif __name__=='__main__':\n    main()\n"}
def _db_seed(user_id):
    """Starter sirf pehli baar. Audit marker se pata chalta hai ki seed
    ho chuka hai — user sab files delete kar de to bhi wapas nahi aayengi.
    Purane user (files hain, marker nahi) ko bhi seeded maan lo."""
    if db.one("SELECT id FROM audit_log WHERE user_id=? AND action='workspace_seeded' LIMIT 1",(user_id,)):
        return
    has=db.one("SELECT path FROM workspace_files WHERE user_id=? LIMIT 1",(user_id,))
    if not has:
        for path,content in STARTER.items():
            db.execute("INSERT OR IGNORE INTO workspace_files(user_id,path,content) VALUES(?,?,?)",(user_id,path,content))
    db.audit(user_id,"workspace_seeded","starter")
def _db_files(user_id):
    _db_seed(user_id)
    rows=db.query("SELECT path,content FROM workspace_files WHERE user_id=? ORDER BY path",(user_id,))
    return {r["path"]:r["content"] for r in rows}
def materialize(user_id):
    """DB files -> ephemeral fs (terminal/run ke liye)."""
    root=os.path.join(BASE,f"user-{user_id}"); os.makedirs(root,exist_ok=True)
    files=_db_files(user_id)
    # DB se delete hui file fs par padi reh gayi to sync use zinda kar
    # dega — pehle purani saaf karo.
    for dirpath,dirs,names in os.walk(root):
        if ".git" in dirs: dirs.remove(".git")
        for name in names:
            rel=os.path.relpath(os.path.join(dirpath,name),root).replace(os.sep,"/")
            if rel not in files and name!=".druscodar-seeded":
                try: os.remove(os.path.join(dirpath,name))
                except OSError: pass
    for path,content in files.items():
        try: clean=_guard(path)
        except ValueError: continue
        fp=safe_join(root,clean); os.makedirs(os.path.dirname(fp),exist_ok=True)
        open(fp,"w",encoding="utf-8").write(content)
    return root
def sync_from_fs(user_id):
    if not db.is_pg(): return
    root=os.path.join(BASE,f"user-{user_id}")
    seen=set()
    for dirpath,dirs,files in os.walk(root):
        if ".git" in dirs: dirs.remove(".git")
        for name in files:
            if name==".druscodar-seeded": continue
            fp=os.path.join(dirpath,name); rel=os.path.relpath(fp,root)
            seen.add(rel.replace(os.sep,"/"))
            if os.path.getsize(fp)>1_000_000: continue  # badi file DB se delete nahi hogi
            db.execute("INSERT INTO workspace_files(user_id,path,content) VALUES(?,?,?) "
                       "ON CONFLICT(user_id,path) DO UPDATE SET content=EXCLUDED.content",
                       (user_id,rel,open(fp,encoding="utf-8",errors="replace").read()))
    for path in list(_db_files(user_id)):
        if path not in seen:
            db.execute("DELETE FROM workspace_files WHERE user_id=? AND path=?",(user_id,path))

def all_files(user_id):
    """User ki saari files {path: content} — sirf usi user ki, .git
    kabhi nahi, har path guard se guzra hua. Share/zip/report ke liye."""
    if db.is_pg():
        return {p:c for p,c in _db_files(user_id).items()
                if _safe_rel(p)}
    root=user_root(user_id); out={}
    for dirpath,dirs,files in os.walk(root):
        if ".git" in dirs: dirs.remove(".git")
        for name in files:
            if name==".druscodar-seeded": continue
            fp=os.path.join(dirpath,name)
            rel=os.path.relpath(fp,root).replace(os.sep,"/")
            if not _safe_rel(rel) or os.path.getsize(fp)>1_000_000: continue
            out[rel]=open(fp,encoding="utf-8",errors="replace").read()
    return out
def _safe_rel(path):
    try: return bool(_guard(path)) and _guard(path)==path
    except ValueError: return False
def list_files(user_id,rel="."):
    _guard(rel)
    if db.is_pg():
        # Sirf path+size lao, poora content nahi (pehle har list par saari
        # files ka content DB se aata tha).
        _db_seed(user_id)
        rows=db.query("SELECT path,octet_length(content) AS size FROM workspace_files "
                      "WHERE user_id=? ORDER BY path",(user_id,))
        prefix="" if rel in (".","") else rel.strip("/")+"/"
        out=[]; dirs=set()
        for r in rows:
            path=r["path"]
            if prefix and not path.startswith(prefix): continue
            rest=path[len(prefix):]
            if "/" in rest:
                d=rest.split("/")[0]
                if d not in dirs: dirs.add(d); out.append({"name":d,"path":prefix+d,"dir":True,"size":0})
            else: out.append({"name":rest,"path":path,"dir":False,"size":int(r["size"])})
        return sorted(out,key=lambda x:x["name"])
    root=user_root(user_id); path=safe_join(root,rel); out=[]
    if not os.path.isdir(path): raise FileNotFoundError("file nahi mili: "+str(rel))
    for name in sorted(os.listdir(path)):
        if name in (".git",".druscodar-seeded"): continue
        p=os.path.join(path,name)
        out.append({"name":name,"path":os.path.relpath(p,root),"dir":os.path.isdir(p),"size":os.path.getsize(p) if os.path.isfile(p) else 0})
    return out
def read_file(user_id,rel):
    rel=_guard(rel)
    if db.is_pg():
        _db_seed(user_id)
        row=db.one("SELECT content FROM workspace_files WHERE user_id=? AND path=?",(user_id,rel))
        if not row: raise FileNotFoundError("file not found: "+str(rel))
        return row["content"]
    p=safe_join(user_root(user_id),rel)
    if not os.path.isfile(p): raise FileNotFoundError("file not found: "+str(rel))
    if os.path.getsize(p)>1_000_000: raise ValueError("file too large")
    return open(p,encoding='utf-8',errors='replace').read()
_RESERVED={"con","prn","aux","nul"}|{f"com{i}" for i in range(1,10)}|{f"lpt{i}" for i in range(1,10)}
def validate_name(rel):
    """Shararati naam roko: bahut lamba, newline, aage-peeche space,
    Windows reserved, < > : " | ? * — ye files zip/desktop par khulti nahi."""
    if len(rel)>200: raise ValueError("File ka naam bahut lamba hai — chhota naam rakho (200 akshar se kam)")
    for seg in rel.split("/"):
        if len(seg)>100: raise ValueError("File/folder ka naam bahut lamba hai — 100 akshar se chhota rakho")
        if seg!=seg.strip() or seg.endswith(".") or not seg.strip(". "):
            raise ValueError("File ke naam ke aage-peeche space ya sirf dot nahi chalega — saaf naam rakho, jaise mera-game.py")
        if any(ord(ch)<32 or ch in '<>:"|?*' for ch in seg):
            raise ValueError('File ke naam mein < > : " | ? * ya enter/tab nahi chalega — saaf naam rakho')
        if seg.split(".")[0].lower() in _RESERVED:
            raise ValueError("Ye naam Windows par reserved hai (CON/PRN/AUX/NUL) — doosra naam rakho")
    return rel
MAX_FILES=200
MAX_TOTAL_BYTES=10_000_000
MAX_FILE_BYTES=1_000_000
def _check_quota(user_id,rel,content):
    """Storage quota: files ki ginti + kul size bandha hai, warna
    ek account DB bhar sakta tha."""
    if len(content.encode())>MAX_FILE_BYTES: raise ValueError("file too large (1 MB se chhoti rakho)")
    if db.is_pg():
        row=db.one("SELECT COUNT(*) n,COALESCE(SUM(octet_length(content)),0) total,"
                   "COALESCE(MAX(CASE WHEN path=? THEN octet_length(content) ELSE 0 END),0) old "
                   "FROM workspace_files WHERE user_id=?",(rel,user_id))
        n,total,old=int(row["n"]),int(row["total"]),int(row["old"])
        is_new=old==0 and not db.one("SELECT path FROM workspace_files WHERE user_id=? AND path=?",(user_id,rel))
    else:
        files=all_files(user_id)
        n=len(files); total=sum(len(c.encode()) for c in files.values())
        old=len(files.get(rel,"").encode()); is_new=rel not in files
    if is_new and n>=MAX_FILES:
        raise ValueError(f"Workspace mein zyada se zyada {MAX_FILES} files — purani files delete karo")
    if total-old+len(content.encode())>MAX_TOTAL_BYTES:
        raise ValueError("Workspace bhar gaya hai (10 MB) — purani files delete karo")
def write_file(user_id,rel,content,audit_action=None):
    if isinstance(rel,str) and rel.rstrip().endswith("/"):
        raise ValueError("Ye folder jaisa naam hai — file ka poora naam likho, jaise folder/index.html")
    rel=validate_name(_guard(rel))
    if not rel: raise ValueError("path chahiye")
    if db.is_pg(): _db_seed(user_id)  # pehla kaam write ho to bhi starter mile
    if not isinstance(content,str): raise ValueError("content text hona chahiye")
    _check_quota(user_id,rel,content)
    if db.is_pg():
        stmts=[("INSERT INTO workspace_files(user_id,path,content) VALUES(?,?,?) "
                "ON CONFLICT(user_id,path) DO UPDATE SET content=EXCLUDED.content",(user_id,rel,content))]
        if audit_action:  # audit bhi usi ek DB call mein
            stmts.append(("INSERT INTO audit_log(user_id,action,detail) VALUES(?,?,?)",
                          (user_id,audit_action,rel[:500])))
        db.execute_many(stmts)
        return rel
    p=safe_join(user_root(user_id),rel); os.makedirs(os.path.dirname(p),exist_ok=True)
    open(p,'w',encoding='utf-8').write(content); return os.path.relpath(p,user_root(user_id))
def delete_file(user_id,rel):
    rel=_guard(rel)
    if db.is_pg():
        if not db.one("SELECT path FROM workspace_files WHERE user_id=? AND path=?",(user_id,rel)):
            raise FileNotFoundError("file not found: "+str(rel))
        db.execute("DELETE FROM workspace_files WHERE user_id=? AND path=?",(user_id,rel)); return
    p=safe_join(user_root(user_id),rel)
    if os.path.isdir(p): raise ValueError("directory delete not allowed")
    if not os.path.isfile(p): raise FileNotFoundError("file not found: "+str(rel))
    os.remove(p)
def git(user_id,*args):
    root=user_root(user_id)
    if shutil.which("git") and not os.path.isdir(os.path.join(root,".git")):
        subprocess.run(["git","init","-q","--template="],cwd=root); subprocess.run(["git","config","user.email","agent@druscodar.local"],cwd=root)
        subprocess.run(["git","config","user.name","Druscodar AI"],cwd=root)
    r=subprocess.run(["git",*args],cwd=root,capture_output=True,text=True,timeout=20)
    return r.stdout.strip()
def _snap_dir(user_id): return os.path.join(BASE,".snapshots",f"user-{user_id}")
def checkpoint(user_id,label="checkpoint"):
    if db.is_pg():
        sid=db.execute("INSERT INTO workspace_snapshots(user_id,label,files) VALUES(?,?,?)",
                       (user_id,label,json.dumps(_db_files(user_id))))
        # Sirf aakhri 20 snapshot rakho — storage phule nahi
        try: db.execute("DELETE FROM workspace_snapshots WHERE user_id=? AND id NOT IN "
                        "(SELECT id FROM workspace_snapshots WHERE user_id=? ORDER BY id DESC LIMIT 20)",
                        (user_id,user_id))
        except Exception: pass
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
        sid=str(commit)[5:]
        if not sid.isalnum() or len(sid)>64: raise ValueError("checkpoint not found")
        src=safe_join(_snap_dir(user_id),sid)
        if not os.path.isdir(src): raise ValueError("checkpoint not found")
        root=user_root(user_id)
        for name in os.listdir(root):
            if name in (".git",".druscodar-seeded"): continue
            p=os.path.join(root,name); shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        for name in os.listdir(src):
            s2=os.path.join(src,name); d2=safe_join(root,name)
            if os.path.islink(s2): continue
            shutil.copytree(s2,d2) if os.path.isdir(s2) else shutil.copy2(s2,d2)
        return commit
    ok=git(user_id,"rev-parse","--verify",commit+"^{commit}")
    if len(ok)<7: raise ValueError("checkpoint not found")
    git(user_id,"reset","--hard",ok); return git(user_id,"rev-parse","HEAD")
