"""Language registry: 60+ coding languages with extensions, CodeMirror mode,
starter template, comment style and safe run command."""
import os, shutil, sys

# id, name, extensions, codemirror mode file, mime, comment prefix, run argv template ({file},{base},{out})
_RAW = [
 ("c","C",[".c",".h"],"clike","text/x-csrc","//",["gcc","{file}","-o","{out}","&&","./{out}"]),
 ("cpp","C++",[".cpp",".cc",".cxx",".hpp",".hh"],"clike","text/x-c++src","//",["g++","{file}","-o","{out}","&&","./{out}"]),
 ("java","Java",[".java"],"clike","text/x-java","//",["javac","{file}","&&","java","{base}"]),
 ("python","Python",[".py",".pyw"],"python","text/x-python","#",["python3","{file}"]),
 ("javascript","JavaScript",[".js",".mjs",".cjs"],"javascript","text/javascript","//",["node","{file}"]),
 ("typescript","TypeScript",[".ts",".mts"],"javascript","text/typescript","//",None),
 ("go","Go",[".go"],"go","text/x-go","//",["go","run","{file}"]),
 ("rust","Rust",[".rs"],"rust","text/x-rustsrc","//",["rustc","{file}","-o","{out}","&&","./{out}"]),
 ("csharp","C#",[".cs"],"clike","text/x-csharp","//",None),
 ("php","PHP",[".php"],"php","application/x-httpd-php","//",["php","{file}"]),
 ("ruby","Ruby",[".rb"],"ruby","text/x-ruby","#",["ruby","{file}"]),
 ("swift","Swift",[".swift"],"swift","text/x-swift","//",None),
 ("kotlin","Kotlin",[".kt",".kts"],"clike","text/x-kotlin","//",None),
 ("dart","Dart",[".dart"],"dart","application/dart","//",None),
 ("html","HTML",[".html",".htm"],"htmlmixed","text/html","<!--",None),
 ("css","CSS",[".css"],"css","text/css","/*",None),
 ("scss","SCSS / Sass",[".scss",".sass"],"css","text/x-scss","//",None),
 ("sql","SQL",[".sql"],"sql","text/x-sql","--",None),
 ("bash","Bash / Shell",[".sh",".bash"],"shell","text/x-sh","#",["bash","{file}"]),
 ("powershell","PowerShell",[".ps1"],"powershell","application/x-powershell","#",None),
 ("r","R",[".r"],"r","text/x-rsrc","#",["Rscript","{file}"]),
 ("matlab","MATLAB",[".m"],"octave","text/x-octave","%",None),
 ("scala","Scala",[".scala",".sc"],"clike","text/x-scala","//",None),
 ("perl","Perl",[".pl",".pm"],"perl","text/x-perl","#",["perl","{file}"]),
 ("lua","Lua",[".lua"],"lua","text/x-lua","--",["lua","{file}"]),
 ("haskell","Haskell",[".hs"],"haskell","text/x-haskell","--",None),
 ("elixir","Elixir",[".ex",".exs"],"erlang","text/x-elixir","#",None),
 ("erlang","Erlang",[".erl",".hrl"],"erlang","text/x-erlang","%",None),
 ("clojure","Clojure",[".clj",".cljs"],"clojure","text/x-clojure",";",None),
 ("fsharp","F#",[".fs",".fsx"],"mllike","text/x-fsharp","//",None),
 ("vbnet","VB.NET",[".vb"],"vb","text/x-vb","'",None),
 ("objc","Objective-C",[".m",".mm"],"clike","text/x-objectivec","//",None),
 ("assembly","Assembly",[".asm",".s"],"gas","text/x-gas",";",None),
 ("solidity","Solidity",[".sol"],"javascript","text/x-solidity","//",None),
 ("move","Move",[".move"],"rust","text/x-move","//",None),
 ("zig","Zig",[".zig"],"rust","text/x-zig","//",["zig","run","{file}"]),
 ("nim","Nim",[".nim"],"python","text/x-nim","#",None),
 ("crystal","Crystal",[".cr"],"ruby","text/x-crystal","#",None),
 ("julia","Julia",[".jl"],"julia","text/x-julia","#",["julia","{file}"]),
 ("groovy","Groovy",[".groovy",".gradle"],"groovy","text/x-groovy","//",None),
 ("dockerfile","Dockerfile",[".dockerfile"],"dockerfile","text/x-dockerfile","#",None),
 ("yaml","YAML",[".yaml",".yml"],"yaml","text/x-yaml","#",None),
 ("json","JSON",[".json"],"javascript","application/json","",None),
 ("xml","XML",[".xml",".svg"],"xml","application/xml","<!--",None),
 ("markdown","Markdown",[".md",".markdown"],"markdown","text/x-markdown","<!--",None),
 ("vue","Vue",[".vue"],"vue","text/x-vue","<!--",None),
 ("jsx","React JSX",[".jsx"],"jsx","text/jsx","//",None),
 ("tsx","React TSX",[".tsx"],"jsx","text/typescript-jsx","//",None),
 ("svelte","Svelte",[".svelte"],"htmlmixed","text/x-svelte","<!--",None),
 ("toml","TOML",[".toml"],"toml","text/x-toml","#",None),
 ("ini","INI / Config",[".ini",".cfg",".conf"],"properties","text/x-ini",";",None),
 ("diff","Diff / Patch",[".diff",".patch"],"diff","text/x-diff","",None),
 ("regex","Regex",[".regex"],"javascript","text/x-regex","",None),
 ("graphql","GraphQL",[".graphql",".gql"],"javascript","application/graphql","#",None),
 ("proto","Protocol Buffers",[".proto"],"protobuf","text/x-protobuf","//",None),
 ("terraform","Terraform",[".tf",".tfvars"],"ruby","text/x-terraform","#",None),
 ("verilog","Verilog",[".v",".sv"],"verilog","text/x-verilog","//",None),
 ("vhdl","VHDL",[".vhdl",".vhd"],"vhdl","text/x-vhdl","--",None),
 ("fortran","Fortran",[".f90",".f95",".f"],"fortran","text/x-fortran","!",None),
 ("cobol","COBOL",[".cob",".cbl"],"cobol","text/x-cobol","*>",None),
 ("pascal","Pascal",[".pas",".pp"],"pascal","text/x-pascal","//",None),
 ("lisp","Lisp / Scheme",[".lisp",".cl",".scm"],"commonlisp","text/x-common-lisp",";",None),
 ("ocaml","OCaml",[".ml",".mli"],"mllike","text/x-ocaml","(*",None),
 ("d","D",[".d"],"d","text/x-d","//",None),
 ("ada","Ada",[".adb",".ads"],"ada","text/x-ada","--",None),
 ("text","Plain Text",[".txt"],"null","text/plain","",None),
]

_TEMPLATES = {
 "c": '#include <stdio.h>\nint main() {\n    printf("Hello from Druscodar AI\\n");\n    return 0;\n}\n',
 "cpp": '#include <iostream>\nint main() {\n    std::cout << "Hello from Druscodar AI\\n";\n    return 0;\n}\n',
 "java": 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello from Druscodar AI");\n    }\n}\n',
 "python": 'def main():\n    print("Hello from Druscodar AI")\n\nif __name__ == "__main__":\n    main()\n',
 "javascript": 'console.log("Hello from Druscodar AI");\n',
 "typescript": 'const msg: string = "Hello from Druscodar AI";\nconsole.log(msg);\n',
 "go": 'package main\n\nimport "fmt"\n\nfunc main() {\n    fmt.Println("Hello from Druscodar AI")\n}\n',
 "rust": 'fn main() {\n    println!("Hello from Druscodar AI");\n}\n',
 "csharp": 'using System;\nclass Program {\n    static void Main() {\n        Console.WriteLine("Hello from Druscodar AI");\n    }\n}\n',
 "php": '<?php\necho "Hello from Druscodar AI\\n";\n',
 "ruby": 'puts "Hello from Druscodar AI"\n',
 "swift": 'print("Hello from Druscodar AI")\n',
 "kotlin": 'fun main() {\n    println("Hello from Druscodar AI")\n}\n',
 "dart": 'void main() {\n  print("Hello from Druscodar AI");\n}\n',
 "html": '<!doctype html>\n<html><head><title>My Page</title></head>\n<body><h1>Hello from Druscodar AI</h1></body></html>\n',
 "css": 'body {\n  font-family: system-ui;\n  margin: 0;\n}\n',
 "sql": 'SELECT * FROM users;\n',
 "bash": '#!/bin/bash\necho "Hello from Druscodar AI"\n',
 "r": 'print("Hello from Druscodar AI")\n',
 "scala": 'object Main extends App {\n  println("Hello from Druscodar AI")\n}\n',
 "perl": 'print "Hello from Druscodar AI\\n";\n',
 "lua": 'print("Hello from Druscodar AI")\n',
 "haskell": 'main :: IO ()\nmain = putStrLn "Hello from Druscodar AI"\n',
 "solidity": '// SPDX-License-Identifier: MIT\npragma solidity ^0.8.0;\n\ncontract Hello {\n    string public message = "Hello from Druscodar AI";\n}\n',
 "zig": 'const std = @import("std");\npub fn main() void {\n    std.debug.print("Hello from Druscodar AI\\n", .{});\n}\n',
 "julia": 'println("Hello from Druscodar AI")\n',
 "dockerfile": 'FROM python:3.12-slim\nWORKDIR /app\nCOPY . .\nCMD ["python3", "main.py"]\n',
 "yaml": 'name: my-project\nversion: 1\n',
 "json": '{\n  "name": "my-project"\n}\n',
 "markdown": '# My Project\n\nHello from Druscodar AI.\n',
 "jsx": 'export default function App() {\n  return <h1>Hello from Druscodar AI</h1>;\n}\n',
 "tsx": 'export default function App(): JSX.Element {\n  return <h1>Hello from Druscodar AI</h1>;\n}\n',
 "vue": '<template>\n  <h1>{{ msg }}</h1>\n</template>\n<script>\nexport default { data: () => ({ msg: "Hello from Druscodar AI" }) }\n</script>\n',
 "assembly": 'section .text\nglobal _start\n_start:\n    mov rax, 60\n    xor rdi, rdi\n    syscall\n',
}
_DEFAULT = "{c} Hello from Druscodar AI — {name}\n"

LANGUAGES = []
_BY_ID = {}
_BY_EXT = {}
for _id, _name, _exts, _mode, _mime, _comment, _run in _RAW:
    _lang = {"id": _id, "name": _name, "extensions": _exts, "mode": _mode,
             "mime": _mime, "comment": _comment,
             "template": _TEMPLATES.get(_id, _DEFAULT.format(c=_comment or "#", name=_name)),
             "run": _run}
    LANGUAGES.append(_lang); _BY_ID[_id] = _lang
    for _e in _exts:
        _BY_EXT.setdefault(_e, _lang)
# special filenames
_BY_NAME = {"dockerfile": _BY_ID["dockerfile"], "makefile": _BY_ID["bash"],
            ".gitignore": _BY_ID["text"], "cmakelists.txt": _BY_ID["text"]}

def all_languages():
    return [{k: v for k, v in l.items() if k != "run"} | {"runnable": bool(l["run"])}
            for l in LANGUAGES]

def get(lang_id):
    return _BY_ID.get(str(lang_id or "").lower())

def detect(path):
    base = os.path.basename(str(path or "")).lower()
    if base in _BY_NAME:
        return _BY_NAME[base]
    _, ext = os.path.splitext(base)
    return _BY_EXT.get(ext, _BY_ID["text"])

def search(query):
    q = str(query or "").strip().lower()
    if not q:
        return all_languages()
    return [l for l in all_languages()
            if q in l["name"].lower() or q in l["id"]
            or any(q in e for e in l["extensions"])]

def run_command(lang_id, path):
    """Return (argv_steps, error). Steps = list of argv lists to run in order."""
    lang = get(lang_id) or detect(path)
    if not lang["run"]:
        return None, f"{lang['name']} ke liye run command nahi hai — ye editor/highlighting ke liye hai."
    base = os.path.splitext(os.path.basename(path))[0]
    out = base + ".out"
    steps, cur = [], []
    for tok in lang["run"]:
        if tok == "&&":
            steps.append(cur); cur = []
        else:
            cur.append(tok.format(file=path, base=base, out=out))
    steps.append(cur)
    tool = steps[0][0]
    if tool in ("python3", "python"):
        # Desktop package ka embedded Python hi use karo — laptop par
        # alag Python installed ho ya na ho, Python file hamesha chalegi.
        steps[0][0] = sys.executable
        return steps, None
    if not shutil.which(tool):
        return None, f"{tool} is machine par installed nahi hai — {lang['name']} run nahi ho sakta. Install karke phir try karo."
    return steps, None

def comment_stamp(lang_id, text):
    lang = get(lang_id)
    c = lang["comment"] if lang else "#"
    if not c:
        return ""
    if c == "<!--":
        return f"<!-- Druscodar AI: {text} -->\n"
    if c == "/*":
        return f"/* Druscodar AI: {text} */\n"
    if c == "(*":
        return f"(* Druscodar AI: {text} *)\n"
    return f"{c} Druscodar AI: {text}\n"
