// Session token ab httpOnly cookie mein hai (JS padh hi nahi sakta,
// XSS se chori nahi hoga). 'token' sirf login hai ya nahi, ye batata hai.
let token='',cur='main.py',patchId=null,patchPath=null,lastCheckpoint=null,editor=null,busy=false,langExplicit=false;
let isAdmin=false,authMode='login',savedContent=null,loadedPath=null;
function authUI(){const on=!!token;
 document.documentElement.classList.toggle('loggedin',on);
 const box=document.getElementById('authbox');if(box)box.hidden=on;
 ['logoutbtn','setupbtn'].forEach(id=>{const b=document.getElementById(id);if(b)b.style.display=on?'':'none'});
 const lb=document.getElementById('loginbtn');if(lb)lb.style.display=on?'none':'';
 const ab=document.getElementById('adminbtn');if(ab)ab.hidden=!(on&&isAdmin);const acb=document.getElementById('accountbtn');if(acb)acb.hidden=!on}
function renderCredits(c,plan){const el=document.getElementById('creditbalance');if(!el)return;
 if(c){el.hidden=false;
  el.textContent='🪙 Credits: '+c.credits_remaining+' / '+c.credits_total+' bache hain'
   +' · aaj '+c.remaining_today+' / '+c.credits_per_day+' · renew '+c.renews_on}
 else if(plan==='pro_byo'||plan==='team_byo'){el.hidden=false;
  el.textContent='🔑 Apni key wala plan — credit limit nahi, kharcha tumhari key ka'}
 else el.hidden=true}
function setUser(u){isAdmin=!!(u&&u.is_admin);
 who.textContent=u?(u.email+' ('+u.plan+')'):'';authUI();
 renderCredits(u?u.credits:null,u?u.plan:null)}
// ---- App ke andar ke dialog (browser wale popup band) ----
// Message hamesha textContent se lagta hai, isliye koi HTML/script
// dialog mein ghus nahi sakta. Esc/backdrop = cancel, focus dialog
// mein rehta hai aur band hone par wapas wahi jata hai jahan tha.
let dlgResolve=null,dlgPrevFocus=null,dlgHasInput=false;
function showDialog(opts){return new Promise(resolve=>{
 const box=document.getElementById('appdlg');
 dlgResolve=resolve;dlgPrevFocus=document.activeElement;dlgHasInput=!!opts.input;
 document.getElementById('dlgtitle').textContent=opts.title||'Druscodar AI';
 document.getElementById('dlgbody').textContent=opts.message||'';
 const code=document.getElementById('dlgcode');
 code.hidden=!opts.code;code.textContent=opts.code||'';
 const inp=document.getElementById('dlginput');
 inp.hidden=!opts.input;inp.value='';
 inp.placeholder=opts.input?(opts.input.placeholder||''):'';
 inp.type=opts.input?(opts.input.type||'text'):'text';
 inp.inputMode=opts.input?(opts.input.inputMode||''):'';
 const ok=document.getElementById('dlgok'),cancel=document.getElementById('dlgcancel');
 ok.textContent=opts.okText||'OK';
 ok.classList.toggle('dangerbtn',!!opts.danger);
 cancel.textContent=opts.cancelText||'Cancel';
 cancel.hidden=!!opts.hideCancel;
 box.hidden=false;
 // Khatarnak kaam (delete/rollback) par focus Cancel par, taaki
 // galti se Enter dabne se kaam na ho jaye.
 (opts.input?inp:(opts.danger?cancel:ok)).focus();
 if(opts.input)inp.select()})}
function closeDialog(value){const box=document.getElementById('appdlg');
 if(box.hidden)return;box.hidden=true;
 const r=dlgResolve;dlgResolve=null;
 if(dlgPrevFocus&&dlgPrevFocus.focus)dlgPrevFocus.focus();
 if(r)r(value)}
function dlgOk(){closeDialog(dlgHasInput?document.getElementById('dlginput').value:true)}
function dlgCancel(){closeDialog(dlgHasInput?null:false)}
document.getElementById('dlgok').addEventListener('click',dlgOk);
document.getElementById('dlgcancel').addEventListener('click',dlgCancel);
document.getElementById('appdlg').addEventListener('click',e=>{
 if(e.target.id==='appdlg')dlgCancel()});
document.getElementById('appdlg').addEventListener('keydown',e=>{
 if(e.key==='Escape'){e.preventDefault();dlgCancel()}
 else if(e.key==='Enter'&&dlgHasInput){e.preventDefault();dlgOk()}
 else if(e.key==='Tab'){ // focus dialog ke andar hi ghume
  const els=[...document.querySelectorAll('#appdlg input:not([hidden]),#appdlg button:not([hidden])')];
  if(!els.length)return;
  const first=els[0],last=els[els.length-1];
  if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus()}
  else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus()}}});
const alertDlg=(message,title)=>showDialog({title:title||'Druscodar AI',message,okText:'Theek hai',hideCancel:true});
const confirmDlg=(message,opts={})=>showDialog({title:opts.title||'Pakka?',message,
 okText:opts.okText||'Haan, karo',cancelText:opts.cancelText||'Nahi',danger:opts.danger});
// ---- Settings menu ----
function toggleSettings(ev){ev.stopPropagation();
 const m=document.getElementById('settingsmenu');
 const open=m.hidden;m.hidden=!open;
 document.getElementById('settingsbtn').setAttribute('aria-expanded',String(open));
 if(open){const first=m.querySelector('button:not([style*="none"])');if(first)first.focus()}}
function closeSettings(){const m=document.getElementById('settingsmenu');if(!m||m.hidden)return;
 m.hidden=true;document.getElementById('settingsbtn').setAttribute('aria-expanded','false')}
document.addEventListener('click',e=>{if(!e.target.closest('.menuwrap'))closeSettings()});
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeSettings()});
// ---- Login/Register tabs ----
function authTab(mode){authMode=mode;
 document.getElementById('tab-login').classList.toggle('sel',mode==='login');
 document.getElementById('tab-register').classList.toggle('sel',mode==='register');
 document.getElementById('tab-login').setAttribute('aria-selected',String(mode==='login'));
 document.getElementById('tab-register').setAttribute('aria-selected',String(mode==='register'));
 document.getElementById('authtitle').textContent=mode==='login'?'Wapas swagat hai 👋':'Naya account banao 🚀';
 document.getElementById('authsubmit').textContent=mode==='login'?'Login karo':'Register karo — free hai';
 document.getElementById('password').autocomplete=mode==='login'?'current-password':'new-password';
 const hint=document.getElementById('pwhint');if(hint)hint.hidden=mode!=='register'}
function authSubmit(ev){ev.preventDefault();auth(authMode)}
function toggleSecret(id,btn,name){const f=document.getElementById(id);
 const shown=f.type==='password';f.type=shown?'text':'password';
 btn.setAttribute('aria-pressed',String(shown));
 btn.setAttribute('aria-label',name+(shown?' chhupao':' dikhao'));
 btn.title=name+(shown?' chhupao':' dikhao');
 btn.querySelector('.eyeon').hidden=shown;
 btn.querySelector('.eyeoff').hidden=!shown}
function goAuth(mode){if(token){show('ide');return}show('landing');if(mode)authTab(mode);
 const box=document.getElementById('authbox');
 box.scrollIntoView({behavior:'smooth',block:'center'});
 setTimeout(()=>document.getElementById('email').focus(),250)}
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function csrfTok(){const m=document.cookie.match(/(?:^|; )dc_csrf=([^;]*)/);return m?decodeURIComponent(m[1]):''}
function authHeaders(){const c=csrfTok();return c?{'X-Druscodar-CSRF':c}:{}}
async function api(path,opts={}){opts.credentials='same-origin';
 opts.headers={'Content-Type':'application/json',...authHeaders()};
 const r=await fetch(path,opts);const d=await r.json().catch(()=>({}));
 if(!r.ok){if(r.status===401&&!path.startsWith('/api/auth/')){token='';setUser(null);
   show('landing');authmsg.textContent='⚠️ Session khatm ho gaya — dobara login karo';const e=document.getElementById('email');if(e)e.focus()}
  throw new Error(d.error||r.status)}return d}
function show(id){
 if(id==='admin'&&!isAdmin){ // nav mein chhupa hai; server bhi 403 deta hai
  show('landing');authmsg.textContent='⚠️ Admin page sirf admin user ke liye hai';return}
 ['landing','ide','pricing','admin','setup','themes','templates','account'].forEach(x=>document.getElementById(x).hidden=x!==id);
 document.querySelectorAll('[data-nav]').forEach(b=>{
  const on=b.dataset.nav===id;b.classList.toggle('sel',on);
  if(on)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
 if(id==='ide'){if(!token){show('landing');authmsg.textContent='⚠️ IDE ke liye pehle login/register karo';document.getElementById('email').focus();return}
  if(!editor){editor=CodeMirror.fromTextArea(document.getElementById('editor'),{mode:'python',theme:'dracula',lineNumbers:true});
   editor.on('change',markDirty)}
  loadLangs();loadFiles();
  // Unsaved changes hain to file dobara load karke unhe mat mitao.
  if(!(loadedPath===cur&&isDirty()))openFile(cur,{force:true});
  setTimeout(()=>editor.refresh(),30)}
 if(id==='pricing')loadPlans();if(id==='admin')loadAdmin();if(id==='account')loadAccount();trackView(id);if(id==='themes')loadThemes();
 if(id==='templates'){if(!token){show('landing');authmsg.textContent='⚠️ Templates ke liye pehle login/register karo';document.getElementById('email').focus();return}loadTemplates()}if(id==='setup'){if(!token){show('landing');authmsg.textContent='⚠️ Model Setup ke liye pehle login/register karo';document.getElementById('email').focus();return}loadSetup()}}
// ---- Mobile IDE tabs (chhoti screen par ek panel ek samay mein) ----
function ideTab(name){const grid=document.getElementById('idegrid');
 if(grid)grid.dataset.mobileTab=name;
 document.querySelectorAll('[data-idetab]').forEach(b=>
  b.classList.toggle('sel',b.dataset.idetab===name));
 if(name==='code'&&editor)setTimeout(()=>editor.refresh(),30)}
async function auth(kind){if(busy)return;busy=true;try{
 // Password policy sirf naye Register par. Login par purana password
 // (chahe 9 character ka ho) bina policy check ke server ko jayega.
 if(kind==='register'){
  if(!email.value.trim()||password.value.length<10||!/[A-Za-z]/.test(password.value)||!/[0-9]/.test(password.value))
   throw new Error('Email aur 10+ character password chahiye (akshar + number)');
 }else if(!email.value.trim()||!password.value){
  throw new Error('Email aur password daalo');
 }
 const d=await api('/api/auth/'+kind,{method:'POST',body:JSON.stringify({email:email.value,password:password.value})});
 if(!d.token)throw new Error('Server ne token nahi diya');
 token='cookie';
 const me=await api('/api/me');setUser(me);
 authmsg.textContent='✅ Login ho gaya';show('ide');checkSetup()}
 catch(e){authmsg.textContent='❌ '+e.message}finally{busy=false}}
async function logout(){try{await api('/api/auth/logout',{method:'POST',body:'{}'})}catch(e){}
 token='';setUser(null);show('landing');authmsg.textContent='Logout ho gaya'}
// ---- File tree: folder khulta hai, andar ki files dikhti hain ----
const expandedFolders=new Set();
async function fetchFiles(path){const d=await api('/api/files'+(path?'?path='+encodeURIComponent(path):''));
 return d.files}
function fileItemHtml(f,depth){
 const pad=8+depth*16;
 if(f.dir){const open=expandedFolders.has(f.path);
  return `<li class="folder" style="padding-left:${pad}px" data-p="${esc(f.path)}" data-dir="true" tabindex="0" aria-expanded="${open}">${open?'📂':'📁'} ${esc(f.name)} <small>${open?'▾':'▸'}</small></li>`
   +(open?`<li class="folderkids" data-kids="${esc(f.path)}"></li>`:'')}
 const dirty=f.path===cur&&isDirty();
 return `<li class="fileitem${f.path===cur?' curfileitem':''}" style="padding-left:${pad}px" data-p="${esc(f.path)}" data-dir="false" tabindex="0">📄 ${esc(f.name)}${dirty?' <span class="dirtydot" title="Unsaved changes">●</span>':''}</li>`}
async function renderFolderInto(ul,path,depth){
 const items=await fetchFiles(path);
 ul.innerHTML=items.length?items.map(f=>fileItemHtml(f,depth)).join('')
  :`<li class="emptyfolder" style="padding-left:${8+depth*16}px">khaali folder</li>`;
 bindFileItems(ul,depth);
 for(const f of items){if(f.dir&&expandedFolders.has(f.path)){
  const holder=ul.querySelector(`[data-kids="${CSS.escape(f.path)}"]`);
  if(holder){const sub=document.createElement('ul');sub.className='subfiles';
   holder.appendChild(sub);await renderFolderInto(sub,f.path,depth+1)}}}}
function bindFileItems(ul,depth){
 ul.querySelectorAll(':scope > li[data-p]').forEach(li=>{
  const act=async()=>{
   if(li.dataset.dir==='true'){
    const p=li.dataset.p;
    if(expandedFolders.has(p))expandedFolders.delete(p);else expandedFolders.add(p);
    loadFiles()}
   else{await openFile(li.dataset.p);ideTab('code')}};
  li.onclick=act;
  li.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();act()}}})}
async function loadFiles(){try{await renderFolderInto(files,'',0)}
 catch(e){files.textContent=e.message}}
// ---- Unsaved changes ka ishara ----
function isDirty(){return !!(editor&&savedContent!==null&&editor.getValue()!==savedContent)}
let lastDirty=false;
function markDirty(){const dirty=isDirty();
 const dot=document.getElementById('dirtydot');if(dot)dot.hidden=!dirty;
 const sb=document.getElementById('savebtn');if(sb)sb.classList.toggle('dirtybtn',dirty);
 document.title=(dirty?'● ':'')+'Druscodar AI — AI Coding Agent jo code samjhata bhi hai';
 if(dirty!==lastDirty){lastDirty=dirty;loadFiles()}}
async function openFile(p,opts={}){
 if(!opts.force&&p===cur&&loadedPath===p&&isDirty())return; // wahi file, changes mat mitao
 if(!opts.force&&p!==cur&&isDirty()){
  const ok=await confirmDlg(cur+' mein unsaved changes hain. Bina save kiye '+p+' kholein? Changes hat jayenge.',
   {title:'💾 Unsaved changes',okText:'Haan, bina save kholo',cancelText:'Nahi, yahi raho',danger:true});
  if(!ok)return}
 try{const d=await api('/api/file?path='+encodeURIComponent(p));cur=p;loadedPath=p;
  curfile.textContent=p;savedContent=d.content;editor.setValue(d.content);markDirty();loadFiles();detectLang(p);
  document.getElementById('previewbtn').hidden=!/\.(html?|css|js)$/i.test(p);
  if(!document.getElementById('previewpanel').hidden)refreshPreview()}
 catch(e){agentmsg.textContent='❌ '+e.message}}
async function refreshPreview(){const f=document.getElementById('previewframe');
 document.getElementById('previewfile').textContent=cur;
 // Multi-file website: server index.html+style.css+script.js jod kar
 // deta hai, preview sandboxed iframe ke andar hi chalta hai.
 try{if(isDirty())await saveFile();
  const d=await api('/api/preview?path='+encodeURIComponent(cur));
  document.getElementById('previewfile').textContent=
   d.path+(d.files.length>1?' ('+d.files.length+' files jod kar)':'');
  f.srcdoc=d.html}
 catch(e){if(/\.html?$/i.test(cur))f.srcdoc=editor?editor.getValue():'';
  agentmsg.textContent='👁️ Preview: '+e.message}}
function togglePreview(force){const panel=document.getElementById('previewpanel');
 panel.hidden=force!==undefined?!force:!panel.hidden;
 if(!panel.hidden)refreshPreview();if(editor)setTimeout(()=>editor.refresh(),30)}
async function saveFile(){try{const content=editor.getValue();
  await api('/api/file',{method:'PUT',body:JSON.stringify({path:cur,content})});
  savedContent=content;markDirty();agentmsg.textContent='✅ Saved '+cur}
 catch(e){agentmsg.textContent='❌ '+e.message}}
document.addEventListener('keydown',e=>{
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'&&editor&&!document.getElementById('ide').hidden){
  e.preventDefault();saveFile()}});
async function deleteFile(){
 const ok=await confirmDlg(cur+' delete karein? Ye file wapas nahi aayegi.',
  {title:'🗑️ File delete karein?',okText:'Haan, delete karo',cancelText:'Nahi',danger:true});
 if(!ok)return;
 try{await api('/api/file?path='+encodeURIComponent(cur),{method:'DELETE'});agentmsg.textContent='🗑️ Deleted '+cur;loadFiles();openFile('main.py',{force:true})}
 catch(e){alertDlg('❌ '+e.message,'🗑️ Delete fail')}}
async function runCmd(){if(!cmd.value.trim())return termout.textContent='Command likho pehle';
 try{const d=await api('/api/terminal',{method:'POST',body:JSON.stringify({command:cmd.value})});
  termout.textContent=d.status+': '+d.output;
  if(d.status==='pending_approval'){
   const ok=await confirmDlg('Ye command chalegi:\n'+cmd.value+'\n\nApprove karein?',
    {title:'⚠️ Command approval',okText:'✅ Approve — chalao',cancelText:'❌ Mat chalao',danger:true});
   if(ok){const a=await api('/api/terminal/'+d.id+'/approve',{method:'POST',body:'{}'});termout.textContent=a.status+': '+a.output}}}
 catch(e){termout.textContent='❌ '+e.message}}
// Agent output ka halka markdown render: headings/bullets/bold/code khoobsurat
// dikhein, lekin pehle esc() se HTML hamesha band (XSS nahi ghusega).
// Explainer ki samjhais class ke notes jaisi: har Lesson/section ek alag
// collapsible card (pehla khula, baaki band), har concept Topic apna block.
function mdLite(text){
 const inline=s=>esc(s).replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>')
  .replace(/`([^`]+)`/g,'<code>$1</code>');
 let html='',inList=false,inSection=false,sectionNo=0;
 const closeList=()=>{if(inList){html+='</ul>';inList=false}};
 const closeSection=()=>{closeList();if(inSection){html+='</details>';inSection=false}};
 for(const raw of String(text||'').split('\n')){
  const line=raw.trim();if(!line){closeList();continue}
  if(/^(📖|📚|🧩|▶️|🔧|🎤)/.test(line)&&line.includes('**')){
   closeSection();sectionNo++;inSection=true;
   html+='<details class="lesson"'+(sectionNo===1?' open':'')+'><summary class="exphead">'+inline(line)+'</summary>';
   continue}
  if(/^\*\*Topic\s*\d+\s*[:.]/.test(line)){
   closeList();
   html+='<h5 class="topichead">'+inline(line)+'</h5>';continue}
  const bullet=line.match(/^[-•]\s+(.*)$/)||line.match(/^\d+[.)]\s+(.*)$/);
  if(bullet){if(!inList){html+='<ul class="explist">';inList=true}
   const cls=/^\*\*Chhota example:/.test(bullet[1])?' class="example"'
    :/^\*\*(Ye hota kya hai|Is code mein):/.test(bullet[1])?' class="conceptline"':'';
   html+='<li'+cls+'>'+inline(bullet[1])+'</li>';continue}
  closeList();
  html+='<p>'+inline(line)+'</p>'}
 closeSection();
 return html}
// ---- Rang wala diff: hari = jodi gayi, laal = hati hui line ----
// Har line pehle esc() se guzarti hai, isliye code mein likha HTML
// kabhi page ka hissa nahi banta.
function renderDiff(text){
 const box=document.getElementById('diff');
 const summary=document.getElementById('diffsummary');
 if(!text||!text.trim()){box.innerHTML='<div class="diffline diffctx">File mein pehle se yahi code hai — koi badlaav nahi</div>';
  if(summary)summary.textContent='';return}
 let added=0,removed=0;
 box.innerHTML=text.split('\n').map(line=>{
  let cls='diffctx';
  if(line.startsWith('+++')||line.startsWith('---'))cls='diffhead';
  else if(line.startsWith('@@'))cls='diffhunk';
  else if(line.startsWith('+')){cls='diffadd';added++}
  else if(line.startsWith('-')){cls='diffdel';removed++}
  return `<div class="diffline ${cls}">${esc(line)||' '}</div>`}).join('');
 if(summary)summary.textContent='(+'+added+' jodi, −'+removed+' hati)'}
// ---- Pipeline progress: server se asal tick ----
// 6 agents saath-saath (parallel) chalte hain, Explainer code banne
// ke baad. Jo agent asal mein khatm hota hai, usi ka ✓ lagta hai —
// server /api/agent/progress par wahi batata hai.
const STAGES=[['planner','🧭 Planner','plan banata hai'],['coder','💻 Coder','code likhta hai'],
 ['explainer','📖 Explainer','code samjhata hai'],['reviewer','🔍 Reviewer','code jaanchta hai'],
 ['debugger','🐞 Debugger','galti dhoondhta hai'],['security','🛡️ Security','suraksha jaanch'],
 ['test','🧪 Test','test sujhata hai']];
function renderPipeline(states,elapsed){
 const box=document.getElementById('pipeline');box.hidden=false;
 const icon=s=>s==='done'?'✓':s==='running'?'⏳':s==='failed'?'✗':'○';
 const word=s=>s==='done'?'ho gaya':s==='running'?'chal raha hai…':s==='failed'?'fail':'intezaar';
 const allDone=STAGES.every(([id])=>states[id]==='done');
 const anyFailed=STAGES.some(([id])=>states[id]==='failed');
 box.innerHTML='<div class="pipetitle">'
  +(allDone?'✅ Pipeline poora ho gaya':anyFailed?'⚠️ Pipeline ruk gaya':'Pipeline chal raha hai')
  +(elapsed!=null?' · '+elapsed+'s':'')
  +' <small>(6 agents saath-saath, Explainer code ke baad)</small></div>'
  +STAGES.map(([id,name,what])=>{const s=states[id]||'waiting';
   return `<div class="pipestage ${esc(s)}"><span class="pipeicon">${icon(s)}</span> <b>${esc(name)}</b> <small>${esc(what)} — ${word(s)}</small></div>`}).join('')}
async function runAgent(){if(busy)return;const tp=document.getElementById('taskprompt');if(!tp.value.trim())return agentmsg.textContent='❌ Task likho pehle';
 busy=true;const btn=document.getElementById('runagentbtn');btn.disabled=true;const t0=Date.now();
 ideTab('agent');
 if(isDirty()){await saveFile(); // patch editor wale content par bane
  if(isDirty()){busy=false;btn.disabled=false;
   agentmsg.textContent='❌ Save nahi hua — pehle file save karo, phir pipeline chalao';return}}
 const runKey=(window.crypto&&crypto.randomUUID?crypto.randomUUID().replace(/-/g,'')
  :'run'+Date.now()+Math.random().toString(36).slice(2,12));
 const states={};STAGES.forEach(([id])=>states[id]=id==='explainer'?'waiting':'running');
 renderPipeline(states,0);
 btn.textContent='⏳ Agents chal rahe hain…';
 const timer=setInterval(async()=>{
  renderPipeline(states,Math.round((Date.now()-t0)/1000));
  try{const p=await api('/api/agent/progress?key='+encodeURIComponent(runKey));
   p.agents.forEach(a=>states[a.agent]=a.status);
   renderPipeline(states,Math.round((Date.now()-t0)/1000))}catch(e){/* poll fail = tick ruke, run nahi */}
 },800);
 try{const d=await api('/api/agent/run',{method:'POST',body:JSON.stringify({prompt:tp.value,path:cur,language:curLang?curLang.id:null,language_explicit:langExplicit,progress_key:runKey})});
  if(d.credits)renderCredits(d.credits);
  d.steps.forEach(s=>states[s.agent]='done');
  if(!d.patch&&states.explainer!=='done')states.explainer='failed';
  renderPipeline(states,Math.round((Date.now()-t0)/1000));
  steps.innerHTML=d.steps.map(s=>s.agent==='explainer'
   ?`<div class="card explain"><b>📖 Code samjho</b> <small>${esc(s.provider)}</small>${mdLite(s.output)}</div>`
   :`<div class="card"><b>${esc(s.agent)}</b> <small>${esc(s.provider)}</small>${mdLite(s.output)}</div>`).join('');
  if(!d.patch){patchId=null;patchPath=null;renderDiff('');approve.disabled=reject.disabled=true;
   agentmsg.textContent='⚠️ '+(d.error||'Code nahi bana — dobara try karo');return}
  patchId=d.patch.id;patchPath=d.patch.path;renderDiff(d.patch.diff);approve.disabled=reject.disabled=false;
  agentmsg.textContent=(d.warning?'⚠️ '+d.warning+' ':'')+'✅ Patch taiyaar hai '+(d.patch.files&&d.patch.files.length>1
   ?d.patch.files.length+' files ('+d.patch.files.join(', ')+') ke liye':patchPath+' ke liye')
   +' ('+Math.round((Date.now()-t0)/1000)+'s) — diff dekhkar approve/reject karo'}
 catch(e){STAGES.forEach(([id])=>{if(states[id]==='running')states[id]='failed'});
  renderPipeline(states,Math.round((Date.now()-t0)/1000));
  steps.textContent='';agentmsg.textContent='❌ Agent run fail: '+e.message+' — dobara try karo ya Model Setup check karo'}
 finally{clearInterval(timer);busy=false;btn.disabled=false;btn.textContent='▶ 6-Agent Pipeline Chalao'}}
async function patchAction(a){if(approve.disabled)return;approve.disabled=reject.disabled=true;
 try{const d=await api(`/api/patches/${patchId}/${a}`,{method:'POST',body:'{}'});
 lastCheckpoint=d.checkpoint||lastCheckpoint;
 const target=d.path||patchPath||cur;
 agentmsg.textContent=a==='approve'?('✅ Patch apply ho gaya '+target+' mein, checkpoint ban gaya'):'❌ Patch reject ho gaya';
 approve.disabled=reject.disabled=true;await loadFiles();await openFile(target,{force:true});
 if(a==='approve'&&/\.html?$/i.test(target))togglePreview(true)}
 catch(e){agentmsg.textContent='❌ '+e.message;approve.disabled=reject.disabled=false}}
async function checkpoint(){try{const d=await api('/api/checkpoint',{method:'POST',body:'{}'});
 lastCheckpoint=d.checkpoint;agentmsg.textContent='✅ Checkpoint '+d.checkpoint.slice(0,8)}catch(e){agentmsg.textContent='❌ '+e.message}}
async function rollback(){if(!lastCheckpoint)return alertDlg('Pehle checkpoint banao ya patch approve karo','↩️ Rollback');
 const ok=await confirmDlg('Rollback se checkpoint ke baad ke saare changes hat jayenge. Pakka?',
  {title:'↩️ Rollback karein?',okText:'Haan, rollback karo',cancelText:'Nahi',danger:true});
 if(!ok)return;
 try{const d=await api('/api/rollback',{method:'POST',body:JSON.stringify({checkpoint:lastCheckpoint})});
 agentmsg.textContent='↩️ Rollback '+d.head.slice(0,8);openFile(cur,{force:true})}catch(e){agentmsg.textContent='❌ '+e.message}}
function togglePlan(k){const card=document.getElementById('plan-'+k);
 const det=document.getElementById('plandetails-'+k);
 const open=det.hidden;
 document.querySelectorAll('.plandetails').forEach(x=>x.hidden=true);
 document.querySelectorAll('.plancard').forEach(x=>{x.classList.remove('sel');
  x.querySelector('.plandetailbtn').setAttribute('aria-expanded','false');
  x.querySelector('.plandetailbtn').textContent='Saari details dekho ▾'});
 if(open){det.hidden=false;card.classList.add('sel');
  const btn=card.querySelector('.plandetailbtn');
  btn.setAttribute('aria-expanded','true');btn.textContent='Details band karo ▴';
  setTimeout(()=>det.scrollIntoView({behavior:'smooth',block:'nearest'}),60)}}
async function loadPlans(){try{if(token){try{window._myPlan=(await api('/api/me')).plan}catch(e){}}const d=await api('/api/plans');
 const order=['free','standard','pro','team','pro_byo','team_byo'];
 const entries=order.filter(k=>d.plans[k]).map(k=>[k,d.plans[k]]);
 plans.innerHTML=entries.map(([k,p])=>{
  const ours=!!p.api_key_included;
  const hint=ours?('Mahine ke '+p.credits_per_month+' credits · roz max '+p.credits_per_day+' credits ('+p.runs_per_day+' runs · error-fix roz '+p.error_fix_per_day+')')
   :(k==='free'?('Roz '+p.runs_per_day+' agent runs · Error-fix roz '+p.error_fix_per_day)
    :('Credit limit nahi · fair-use roz '+p.runs_per_day+' runs'));
  const details=ours?`
 <li>🔑 <b>API hum denge</b> — key daalne ka jhanjhat nahi, seedha code banao</li>
 <li>🧠 Model hum set karte hain — model chunne ka jhanjhat nahi, bina key seedha code banao</li>
 <li>👤 <b>Kiske liye:</b> jiske paas API key nahi hai ya key ka jhanjhat nahi chahiye</li>
 <li>🪙 <b>Example:</b> ${p.credits_per_month} credits = ${p.credits_per_month} project pipeline, ya ${p.credits_per_month*4} error-fix/quiz, ya mila-jula (jaise ${Math.round(p.credits_per_month*0.8)} project + ${Math.round(p.credits_per_month*0.8)} quiz)</li>
 <li>🪙 Credits: <b>mahine ke ${p.credits_per_month}</b>, roz zyada se zyada <b>${p.credits_per_day}</b></li>
 <li>1 credit = ek poori code pipeline (6 agents + lesson samjhais)</li>
 <li>🛠️ Error-fix = <b>0.25 credit</b> · 🎤 Viva quiz = <b>0.25 credit</b></li>
 <li>🔄 Credits har <b>30 din</b> par renew hote hain; bache hue credits aage nahi judte</li>
 <li>Roz ka cap raat 12 baje (IST) reset hota hai</li>
 <li>Plan chalte hue Model Setup band rahega; plan khatm ho ya apni-key plan lo to khul jayega</li>
 <li>🎤 Viva quiz: <b>${p.quiz_questions} sawal</b></li>
 <li>🤖 Roz ki seema: <b>${p.runs_per_day} pipeline runs</b> · 🛠️ error-fix roz <b>${p.error_fix_per_day}</b></li>`
  :(k==='free'?`
 <li>🎁 <b>Bina key roz 5 project free</b> — Druscodar Free API, kuch lagana nahi</li>
 <li>🔑 Apna local model ya apni API key lagao to roz ${p.runs_per_day} runs (free quota nahi katega)</li>
 <li>🤖 Agent runs: <b>roz ${p.runs_per_day}</b> (${p.agents} agents har run mein)</li>
 <li>🛠️ Error-fix: <b>roz ${p.error_fix_per_day}</b></li>
 <li>🎤 Viva quiz: <b>${p.quiz_questions} sawal</b></li>
 <li>🌙 Roz wali limit har roz <b>raat 12 baje (IST)</b> renew hoti hai</li>`
  :`
 <li>🔑 <b>Apna local model ya apni API key lagao</b> — model ka kharcha tumhara, isliye ye plan sasta hai</li>
 <li>👤 <b>Kiske liye:</b> jiske paas pehle se apni API key ya Ollama hai aur zyada chalana hai</li>
 <li>⚠️ <b>Key nahi hai to ye mat lo</b> — Standard ₹149 (✅ API hum denge) sahi rahega, bina key code banega</li>
 <li>🪙 <b>Credit limit nahi</b> — jitna chalao, kharcha tumhari key par</li>
 <li>Fair-use cap: roz <b>${p.runs_per_day} runs</b>, error-fix roz <b>${p.error_fix_per_day}</b> (server abuse rokne ko)</li>
 <li>🎤 Viva quiz: <b>${p.quiz_questions} sawal</b></li>
 <li>🌙 Fair-use cap har roz <b>raat 12 baje (IST)</b> reset hota hai</li>`);
  return `<div class="card plancard${ours?' ours':''}${k==='standard'?' featured':''}" id="plan-${k}" data-act="togglePlan" data-arg="${k}">
 <h3>${esc(p.name)}${ours?' <span class="apibadge">✅ API hum denge</span>':''}</h3>
 <p class="apiline">${esc(p.api_line||'')}</p>
 ${p.highlight?'<p class="planhighlight">⭐ '+esc(p.highlight)+'</p>':''}
 <h2>₹${p.price_inr}/mo</h2>
 <p class="planhint">${esc(hint)}</p>
 <button type="button" class="plandetailbtn" aria-expanded="false" aria-controls="plandetails-${k}" data-act="togglePlan" data-arg="${k}" data-stop="1">Saari details dekho ▾</button>
 <div class="plandetails" id="plandetails-${k}" hidden>
 <h4>${esc(p.name)} plan ki saari details</h4>
 <ul class="plancredits">${details}
 </ul>
 <ul>${p.features.map(f=>'<li>✅ '+esc(f)+'</li>').join('')}</ul>
 </div>
 ${window._myPlan===k?'<button disabled>✅ Tumhara current plan</button>':`<button data-act="buy" data-arg="${k}" data-stop="1">Choose ${esc(p.name)}</button>`}</div>`}).join('')}
 catch(e){plans.textContent=e.message}}
async function buy(plan){if(busy)return;busy=true;let keepBusy=false;
 try{const ar=document.getElementById('autorenew');const d=await api('/api/billing/checkout',{method:'POST',body:JSON.stringify({plan,auto_renew:!!(ar&&ar.checked)})});
  if(d.mode==='razorpay'||d.mode==='razorpay_subscription'){
   await loadRazorpay();
   const rz=new Razorpay({key:d.key_id,...(d.subscription_id?{subscription_id:d.subscription_id}:{order_id:d.order_id}),amount:d.amount_inr*100,
    currency:'INR',name:'Druscodar AI',description:plan+' plan (30 din)',
    handler:async resp=>{try{
      const v=await api('/api/billing/verify',{method:'POST',body:JSON.stringify(resp)});
      await alertDlg('✅ Payment ho gaya — '+v.plan+' plan activate ho gaya, credits mil gaye!','💳 Plan');
      const u=await api('/api/me');setUser(u);busy=false}
     catch(e){busy=false;alertDlg('❌ '+e.message+'\nPayment kata ho to plan webhook se apne aap activate ho jayega.','💳 Plan')}},
    modal:{ondismiss:()=>{busy=false}}});
   keepBusy=true;rz.open();return}
  await alertDlg(d.note,'💳 Plan');
  const u=await api('/api/me');setUser(u)}
 catch(e){alertDlg(token?'❌ '+e.message:'Pehle login karo','💳 Plan')}finally{if(!keepBusy)busy=false}}
function loadRazorpay(){return new Promise((res,rej)=>{
 if(window.Razorpay)return res();
 const sc=document.createElement('script');
 sc.src='https://checkout.razorpay.com/v1/checkout.js';
 sc.onload=res;sc.onerror=()=>rej(new Error('Razorpay load nahi hua — internet check karo'));
 document.head.appendChild(sc)})}
async function loadAdmin(){try{
  const [m,uu,pp,tk,st]=await Promise.all([api('/api/admin/metrics'),
   api('/api/admin/users'),api('/api/admin/payments'),
   api('/api/admin/tickets').catch(()=>({tickets:[]})),
   api('/api/admin/setup-status').catch(()=>({}))]);
  const an=m.analytics||{};
  document.getElementById('adminanalytics').innerHTML='<div class="cards">'
   +[['👀 Visitors',an.visitors],['📄 Pageviews',an.pageviews],
     ['🆕 Naye users (7 din)',an.new_users_7d],['✅ Email verified',an.verified_users],
     ['💳 Paid users',an.paid_users],['📈 Conversion',(an.conversion_pct??0)+'%'],
     ['🤖 Runs (7 din)',an.agent_runs_7d],['🆘 Khule tickets',an.open_tickets],
     ['↩️ Refund','₹'+(an.refunded_inr||0)+' ('+(an.refunds||0)+')']]
     .map(x=>'<div class="card"><h3>'+x[0]+'</h3><h2>'+(x[1]??0)+'</h2></div>').join('')
   +'</div><p class="muted">Funnel: visitors '+(an.funnel?an.funnel.visitors:0)
   +' → register '+(an.funnel?an.funnel.registered:0)+' → paid '+(an.funnel?an.funnel.paid:0)
   +((an.top_paths&&an.top_paths.length)?' · Zyada khule page: '+an.top_paths.map(x=>esc(x.path)+' ('+x.n+')').join(', '):'')+'</p>';
  const setupRows=[['DeepSeek key (paid coding)',st.deepseek_key],['Qwen key (baaki agents)',st.qwen_key],
   ['Free Gemini key',st.free_gemini_key],['Razorpay keys',st.razorpay_keys],
   ['Razorpay webhook secret',st.razorpay_webhook],['Email (reset/verify)',st.email],
   ['Support email',st.support_email],['GSTIN (bill par)',st.gstin]];
  document.getElementById('adminsetup').innerHTML='<table class="admintable">'
   +setupRows.map(x=>'<tr><td>'+x[0]+'</td><td>'+(x[1]?'✅ laga hai':'⏳ bacha hai')+'</td></tr>').join('')+'</table>';
  document.getElementById('admintickets').innerHTML=tk.tickets&&tk.tickets.length
   ?'<table class="admintable"><tr><th>#</th><th>Email</th><th>Vishay</th><th>Sawaal</th><th>Status</th><th></th></tr>'
    +tk.tickets.map(t=>'<tr><td>'+t.id+'</td><td>'+esc(t.email||'')+'</td><td>'+esc(t.subject||'')+'</td><td>'+esc(String(t.message||'').slice(0,160))+'</td><td>'+esc(t.status)+'</td>'
     +'<td><button data-act="ticketStatus" data-num="'+t.id+'" data-arg="answered">Jawab diya</button> <button data-act="ticketStatus" data-num="'+t.id+'" data-arg="closed">Band karo</button></td></tr>').join('')+'</table>'
   :'<p class="muted">Abhi koi support ticket nahi.</p>';
  document.getElementById('adminsummary').innerHTML=
   '<div class="card"><h3>👥 Kul users</h3><h2>'+m.users+'</h2></div>'
   +'<div class="card"><h3>💰 Kul kamai</h3><h2>₹'+m.revenue_inr+'</h2>'
   +'<p class="muted">'+m.paid_payments+' paid payments</p></div>'
   +'<div class="card"><h3>🤖 Agent runs</h3><h2>'+m.agent_runs+'</h2></div>';
  const plans=['free','standard','pro','team','pro_byo','team_byo'];
  document.getElementById('adminusers').innerHTML='<table class="admintable"><tr>'
   +'<th>Email</th><th>Plan</th><th>Credits</th><th>Plan khatm</th><th>Plan badlo</th><th>Credits +/-</th><th>Madad</th></tr>'
   +uu.users.map(u=>'<tr><td>'+esc(u.email)+(u.is_admin?' 🛡️':'')+'</td>'
    +'<td>'+esc(u.plan)+(u.email_verified?'':' <small>(email verify nahi)</small>')+'</td>'
    +'<td>'+(u.credits_remaining==null?'—':u.credits_remaining+' / '+u.credits_total)+'</td>'
    +'<td>'+(u.plan_expires_at?new Date(u.plan_expires_at*1000).toLocaleDateString('en-IN'):'—')+'</td>'
    +'<td><select id="admplan-'+u.id+'">'+plans.map(pl=>'<option'+(pl===u.plan?' selected':'')+'>'+pl+'</option>').join('')
    +'</select> <button data-act="adminSetPlan" data-num="'+u.id+'">Lagao</button></td>'
    +'<td><input id="admcr-'+u.id+'" type="number" style="width:70px" placeholder="+10"> '
    +'<button data-act="adminCredits" data-num="'+u.id+'">Karo</button></td>'
    +'<td><button data-act="adminResetLink" data-num="'+u.id+'">Reset link</button>'
    +(u.email_verified?'':' <button data-act="adminVerify" data-num="'+u.id+'">Verify karo</button>')+'</td></tr>').join('')
   +'</table>';
  document.getElementById('adminpayments').innerHTML=pp.payments.length
   ?'<table class="admintable"><tr><th>Email</th><th>Plan</th><th>₹</th><th>Status</th><th>Bill</th><th>Order</th><th></th></tr>'
    +pp.payments.map(x=>'<tr><td>'+esc(x.email)+'</td><td>'+esc(x.plan)+'</td><td>₹'
     +x.amount_inr+'</td><td>'+esc(x.status)+'</td><td>'+esc(x.invoice_no||'—')+'</td><td><small>'
     +esc(x.razorpay_order_id||'')+'</small></td><td>'
     +((x.status==='paid'||x.status==='refunded')?'<button data-act="downloadInvoice" data-num="'+x.id+'">Bill PDF</button> ':'')
     +(x.status==='paid'?'<button class="dangerbtn" data-act="adminRefund" data-num="'+x.id+'">Refund</button>':'')
     +'</td></tr>').join('')+'</table>'
   :'<p class="muted">Abhi koi payment nahi hua.</p>';
 }catch(e){document.getElementById('adminsummary').textContent='❌ '+e.message}}
async function adminSetPlan(uid){try{
  const plan=document.getElementById('admplan-'+uid).value;
  await api('/api/admin/users/'+uid+'/plan',{method:'POST',body:JSON.stringify({plan,days:30})});
  loadAdmin()}catch(e){alertDlg('❌ '+e.message,'Admin')}}
async function adminCredits(uid){try{
  const delta=Number(document.getElementById('admcr-'+uid).value);
  await api('/api/admin/users/'+uid+'/credits',{method:'POST',body:JSON.stringify({delta})});
  loadAdmin()}catch(e){alertDlg('❌ '+e.message,'Admin')}}
authUI();authTab('login');loadCloudNote();
async function loadCloudNote(){try{const h=await api('/api/health');
 if(h.desktop){window._desktop=true;const n=document.getElementById('cloudnote');n.hidden=false;
  n.innerHTML='💻 <b>Desktop app:</b> yahan wahi email-password chalega jo website par hai — ek hi account, plan aur credits website se aayenge. Pehle sirf desktop par account banaya tha? Wahi email se yahan Register karo ya website wala password use karo; tumhari local files yahi rahengi.';
  const card=document.getElementById('cloudcard');card.hidden=false;
  document.getElementById('cloudurl').value=h.cloud_url||'';
  document.getElementById('cloudcardnote').textContent='Login website ('+(h.cloud_url||'')+') se verify hota hai. Website par liya plan/credits yahan bhi chalega. Local model, terminal aur apni API key yahi laptop par chalte hain — internet na ho to paid credits nahi chalenge, local model chalega.'}
 }catch(e){}}
async function saveCloudUrl(){try{const d=await api('/api/cloud/config',{method:'POST',
 body:JSON.stringify({url:document.getElementById('cloudurl').value})});
 document.getElementById('cloudmsg').textContent='✅ '+d.note}catch(e){
 document.getElementById('cloudmsg').textContent='❌ '+e.message}}api('/api/me').then(u=>{token='cookie';setUser(u)}).catch(()=>{token='';setUser(null)});
// ---- Languages: search + dropdown switcher ----
let LANGS=[],curLang=null,langIdx=0,nfLang=null,nfIdx=0;
async function loadLangs(){if(LANGS.length)return LANGS;
 const d=await api('/api/languages');LANGS=d.languages;return LANGS}
function langMatches(q){q=(q||'').trim().toLowerCase();
 if(!q)return LANGS;
 return LANGS.filter(l=>l.name.toLowerCase().includes(q)||l.id.includes(q)||l.extensions.some(e=>e.includes(q)))}
function renderDrop(el,items,idx,pick){el.hidden=!items.length;
 el.innerHTML=items.slice(0,30).map((l,i)=>`<div class="langitem${i===idx?' sel':''}" data-id="${esc(l.id)}">${esc(l.name)} <small>${esc(l.extensions.join(' '))}${l.runnable?' · ▶ run':''}</small></div>`).join('')
  ||'<div class="langitem">Koi language nahi mili</div>';
 el.querySelectorAll('.langitem[data-id]').forEach(d=>d.onmousedown=ev=>{ev.preventDefault();pick(d.dataset.id)})}
async function filterLangs(){await loadLangs();langIdx=0;
 renderDrop(langdrop,langMatches(langsearch.value),langIdx,switchLang)}
function langKey(ev){const items=langMatches(langsearch.value);
 if(ev.key==='ArrowDown'){ev.preventDefault();langIdx=Math.min(langIdx+1,items.length-1)}
 else if(ev.key==='ArrowUp'){ev.preventDefault();langIdx=Math.max(langIdx-1,0)}
 else if(ev.key==='Enter'){ev.preventDefault();if(items[langIdx])return switchLang(items[langIdx].id)}
 else if(ev.key==='Escape'){langdrop.hidden=true;return}
 else return;
 renderDrop(langdrop,items,langIdx,switchLang)}
function applyLang(lang){curLang=lang;curlang.textContent=lang.name+(lang.runnable?' ▶':'');
 langsearch.value='';langdrop.hidden=true;
 if(editor){editor.setOption('mode',lang.mime);
  if(CodeMirror.autoLoadMode)CodeMirror.autoLoadMode(editor,lang.mode)}}
async function switchLang(id){await loadLangs();
 const lang=LANGS.find(l=>l.id===id);if(!lang)return;
 langExplicit=true;applyLang(lang);
 agentmsg.textContent='🌐 Language: '+lang.name+' ('+lang.extensions.join(' ')+')'
  +(lang.runnable?' — ▶ Run chalega':' — run command nahi, sirf highlighting')}
async function detectLang(path){langExplicit=false;await loadLangs();
 try{const d=await api('/api/languages/detect?path='+encodeURIComponent(path));
  applyLang(d.language)}catch(e){}}
async function runFile(){try{await saveFile();
 const d=await api('/api/run-file',{method:'POST',body:JSON.stringify({path:cur,language:curLang?curLang.id:null})});
 termout.textContent=d.status+': '+d.output;
 if(d.status==='pending_approval'){
  const ok=await confirmDlg(d.output+'\n\nRun approve karein?',
   {title:'▶ Run approval',okText:'✅ Approve — chalao',cancelText:'❌ Mat chalao',danger:true});
  if(ok){const a=await api('/api/run-file/'+d.id+'/approve',{method:'POST',body:'{}'});
   termout.textContent=a.status+': '+a.output}}}
 catch(e){termout.textContent='❌ '+e.message}}
// ---- New file dialog with language search+dropdown ----
let nfPrevFocus=null;
async function showNewFile(){await loadLangs();nfLang=curLang||LANGS.find(l=>l.id==='python');
 nflangsearch.value=nfLang?nfLang.name:'';nfname.value='';nfPreview();
 nfPrevFocus=document.activeElement;
 newfiledlg.hidden=false;nfname.focus()}
function hideNewFile(){newfiledlg.hidden=true;
 if(nfPrevFocus&&nfPrevFocus.focus)nfPrevFocus.focus()}
document.getElementById('newfiledlg').addEventListener('click',e=>{
 if(e.target.id==='newfiledlg')hideNewFile()});
document.getElementById('newfiledlg').addEventListener('keydown',e=>{
 if(e.key==='Escape'){e.preventDefault();hideNewFile()}
 else if(e.key==='Enter'&&e.target.id==='nfname'){e.preventDefault();createNewFile()}});
async function filterNfLangs(){await loadLangs();nfIdx=0;
 renderDrop(nflangdrop,langMatches(nflangsearch.value),nfIdx,pickNfLang)}
function nfLangKey(ev){const items=langMatches(nflangsearch.value);
 if(ev.key==='ArrowDown'){ev.preventDefault();nfIdx=Math.min(nfIdx+1,items.length-1)}
 else if(ev.key==='ArrowUp'){ev.preventDefault();nfIdx=Math.max(nfIdx-1,0)}
 else if(ev.key==='Enter'){ev.preventDefault();if(items[nfIdx])return pickNfLang(items[nfIdx].id)}
 else if(ev.key==='Escape'){nflangdrop.hidden=true;return}
 else return;
 renderDrop(nflangdrop,items,nfIdx,pickNfLang)}
function pickNfLang(id){nfLang=LANGS.find(l=>l.id===id);
 nflangsearch.value=nfLang?nfLang.name:'';nflangdrop.hidden=true;nfPreview()}
function nfPath(){let n=nfname.value.trim();if(!n||!nfLang)return '';
 const ext=nfLang.extensions[0];
 if(nfLang.id==='dockerfile')return 'Dockerfile';
 if(!n.toLowerCase().endsWith(ext))n+=ext;
 return n}
function nfPreview(){const p=nfPath();
 nfpreview.textContent=p?('File banegi: '+p):'Naam likho, extension apne aap lagega'}
document.addEventListener('input',e=>{if(e.target.id==='nfname')nfPreview()});
async function createNewFile(){const p=nfPath();
 if(!p)return alertDlg('File name likho','📄 New File');
 try{await api('/api/file',{method:'PUT',body:JSON.stringify({path:p,
   content:nftemplate.checked&&nfLang?nfLang.template:''})});
  hideNewFile();loadFiles();openFile(p,{force:true});ideTab('code')}
 catch(e){alertDlg('❌ '+e.message,'📄 New File')}}
document.addEventListener('click',e=>{
 if(!e.target.closest('.langpick')){langdrop.hidden=true;nflangdrop.hidden=true}});
// ---- Setup wizard: local detect + cloud provider/model ----
let PROVS=[],selProv=null,modelList=[],provIdx=0,modelIdx=0,selLocal=null,curSettings=null,localBusy=false;
async function checkSetup(){try{const d=await api('/api/setup/current');
 if(d.locked)return;  // humari-key plan: model hum set karte hain
 if(!d.settings&&!(d.free_api&&d.free_api.available)){show('setup');setupmsg.textContent='👋 Pehle model setup kar lo — local model hai to ek click, nahi to API key.'}}
 catch(e){}}
async function loadSetup(){try{
 const cur=await api('/api/setup/current');curSettings=cur.settings;
 const lockedBox=document.getElementById('setuplocked');
 if(cur.locked){  // humari-key plan: setup band, sirf model + credits
  document.querySelectorAll('.setupform').forEach(x=>x.hidden=true);
  lockedBox.hidden=false;
  const c=cur.credits;
  lockedBox.innerHTML='<h3>✅ API hum denge — model set hai</h3>'
   +'<p>Model humari taraf se set hai: <b>'+esc(cur.model.name)+'</b><br>'
   +esc(cur.model.detail)+'</p>'
   +'<p>🪙 Credits bache hain: <b>'+c.credits_remaining+' / '+c.credits_total+'</b>'
   +' · aaj '+c.remaining_today+' / '+c.credits_per_day
   +' · renew '+esc(c.renews_on)+'</p>'
   +'<p class="muted">Jab tak ye plan chalega, API key daalna/model chunna band rahega. '
   +'Plan khatm ho ya apni-key plan lo to Model Setup wapas khul jayega.</p>';
  setupcurrent.textContent='';
  renderCredits(c,cur.plan);
  return}
 lockedBox.hidden=true;
 document.querySelectorAll('.setupform').forEach(x=>x.hidden=false);
 const d=await api('/api/providers');PROVS=d.cloud;
 const fc=document.getElementById('freecard');
 if(fc&&cur.free_api){fc.hidden=false;
  document.getElementById('freenote').textContent=cur.free_api.available
   ?('🎁 Bina key lagaye chalao — roz '+cur.free_api.daily_per_user+' pipeline free (Gemini Flash-Lite). Aaj bache hain: '+cur.free_api.remaining_today+'. Apna local model ya apni API key lagao to free quota nahi katega.')
   :'Free API abhi setup ho rahi hai — tab tak local model ya apni API key lagao.'}
 setupcurrent.textContent=cur.settings
  ?('Abhi chal raha hai: '+cur.settings.provider_name+' · '+cur.settings.model
    +(cur.settings.is_local?' (local, free)':' (key: '+cur.settings.api_key_masked+')'))
  :(cur.free_api&&cur.free_api.available?'Abhi Druscodar Free API chal rahi hai — bina key ke roz 5 pipeline free.':'Abhi koi model set nahi hai — demo mode chal raha hai.');
 detectLocal()}catch(e){setupmsg.textContent='❌ '+e.message}}
function localMsg(t){localmsg.textContent=t;setupmsg.textContent=t}
function markSelectedLocal(){document.querySelectorAll('.localcard').forEach(c=>{
 const on=selLocal&&c.dataset.provider===selLocal.provider&&c.dataset.model===selLocal.model;
 c.classList.toggle('sel',!!on);
 const b=c.querySelector('.picklocal');
 if(b){b.textContent=on?'✅ Selected — ye wala chalega':'Ye wala use karo';b.disabled=!!on||localBusy}})}
const LOCAL_ENDPOINTS=[
 {provider:'ollama',name:'Ollama (local)',base_url:'http://127.0.0.1:11434',kind:'ollama',
  hosts:['http://127.0.0.1:11434','http://localhost:11434'],paths:['/api/tags','/v1/models']},
 {provider:'lmstudio',name:'LM Studio (local)',base_url:'http://127.0.0.1:1234/v1',kind:'openai'},
 {provider:'llamacpp',name:'llama.cpp server (local)',base_url:'http://127.0.0.1:8080/v1',kind:'openai'},
 {provider:'jan',name:'Jan (local)',base_url:'http://127.0.0.1:1337/v1',kind:'openai'},
 {provider:'gpt4all',name:'GPT4All (local)',base_url:'http://127.0.0.1:4891/v1',kind:'openai'},
 {provider:'textgen',name:'Text Generation WebUI (local)',base_url:'http://127.0.0.1:5000/v1',kind:'openai'}];
const LOCAL_HELP='<div class="card" style="margin:8px 0"><b>😕 Is computer par koi local model nahi mila.</b>'
 +'<p style="text-align:left;line-height:1.7"><b>Ollama lagana hai to (free hai):</b><br>'
 +'1. <a href="https://ollama.com/download" target="_blank" rel="noopener">ollama.com/download</a> se Windows ke liye Ollama download karke install karo.<br>'
 +'2. Command Prompt (cmd) kholo aur model download karo: <code>ollama pull llama3.2</code> <small>(chhota model, jaldi aayega; bada chahiye to <code>ollama pull llama3.1</code>)</small><br>'
 +'3. Phir yahan wapas aakar <b>🔍 Local models dhoondo</b> dobara dabao — model apne aap dikhega, ek click mein select ho jayega. API key nahi lagegi.</p>'
 +'<p style="text-align:left">📱 Phone par local model nahi chalta — phone ke liye neeche Step 2 mein Gemini API key lagao.</p>'
 +'<b>Ollama pehle se chal raha hai phir bhi model nahi dikha? Step-by-step ye karo:</b>'
 +'<ol style="text-align:left;line-height:1.7">'
 +'<li><b>Confirm karo Ollama chal raha hai:</b> browser mein <code>http://127.0.0.1:11434/api/tags</code> kholo — model list dikhni chahiye. Nahi dikhe to Ollama app kholo.</li>'
 +'<li><b>Windows mein OLLAMA_ORIGINS set karo:</b> pehle system tray (ghadi ke paas) Ollama icon par right-click → <b>Quit Ollama</b>. Phir Command Prompt (cmd) kholo aur chalao: <code>setx OLLAMA_ORIGINS "*"</code> — phir Ollama app dobara kholo (restart zaroori hai).</li>'
 +'<li><b>Chrome permission:</b> address bar ke left lock/site-settings icon → <b>Local network access / Devices on local network</b> ko <b>Allow</b> karo, phir page refresh karke dobara "Local models dhoondo" dabao. Chrome poochhe to <b>Allow</b> dabana.</li></ol>'
 +'<p>⚠️ <b>Sachai:</b> jab app tumhare laptop par local chale (<code>http://127.0.0.1:8765</code>) tab local model seedha mil jata hai — <b>yahi recommended hai</b>. '
 +'Hosted HTTPS website se Chrome security (Private Network Access) local laptop tak jaane se rok sakta hai; upar wale steps ke baad bhi na mile to local run karo ya cloud API key use karo.</p></div>';
async function _localFetch(url,ms){
 const ctl=new AbortController();const timer=setTimeout(()=>ctl.abort(),ms||2500);
 try{return await fetch(url,{signal:ctl.signal,mode:'cors',targetAddressSpace:'local'})}
 finally{clearTimeout(timer)}}
async function fetchLocalClient(ep){
 const hosts=ep.hosts||[ep.base_url];
 const paths=ep.paths||[ep.kind==='ollama'?'/api/tags':'/models'];
 let lastErr='';
 for(const host of hosts){for(const path of paths){
  try{const r=await _localFetch(host+path);
   if(!r.ok){lastErr='HTTP '+r.status;continue}
   const d=await r.json();
   const models=(d.models||[]).filter(m=>m.name).map(m=>({name:m.name,
     size_gb:m.size?Math.round(m.size/1e8)/10:null,
     family:(m.details||{}).family||'',params:(m.details||{}).parameter_size||''}))
    .concat((d.data||[]).filter(m=>m.id).map(m=>({name:m.id,size_gb:null,family:'',params:''})));
   if(models.length||path===paths[paths.length-1])
     return {...ep,base_url:host,found:true,models,via:'browser'};
  }catch(e){lastErr=e.name==='AbortError'?'timeout':'blocked/offline (CORS ya Private Network Access)'}
 }}
 return {...ep,found:false,models:[],error:lastErr}}
function isLocalApp(){return ['127.0.0.1','localhost'].includes(location.hostname)||window._desktop}
async function detectLocal(){
 // Desktop/local app par model dhoondhna bhi server se hoga — browser
 // se Ollama ko chhoone par CORS/Private-Network error aata hai, jabki
 // desktop server seedha 127.0.0.1:11434 se baat kar sakta hai.
 if(isLocalApp()){localmodels.innerHTML='Dhoondh raha hoon… (desktop server se seedha tumhare laptop par)';
  let server=[];try{const d=await api('/api/setup/detect');server=d.local||[]}catch(e){}
  return renderLocalModels(server)}
 localmodels.innerHTML='Dhoondh raha hoon… (browser se tumhare laptop par: 127.0.0.1 + localhost, /api/tags + /v1/models)';
 const client=await Promise.all(LOCAL_ENDPOINTS.map(fetchLocalClient));
 let server=[];
 try{const d=await api('/api/setup/detect');server=d.local||[]}catch(e){}
 const byProv={};
 [...server,...client].forEach(r=>{if(r.found&&r.models.length)byProv[r.provider]=r});
 return renderLocalModels(Object.values(byProv))}
function renderLocalModels(found){
 const total=found.reduce((n,r)=>n+r.models.length,0);
 if(!total){localmodels.innerHTML=LOCAL_HELP
  +'<p>Ya neeche Step 2 mein API key se chalao.</p>';return}
 localmodels.innerHTML=found.map(r=>
  `<h4>${esc(r.name)} — ${r.models.length} model</h4>`+r.models.map(m=>
   `<div class="card localcard" style="margin:6px 0" data-provider="${esc(r.provider)}" data-model="${esc(m.name)}" data-base="${esc(r.base_url)}"><b>${esc(m.name)}</b> <small>${m.size_gb?m.size_gb+' GB':''} ${esc(m.family||'')} ${esc(m.params||'')}</small>
    <button type="button" class="picklocal">Ye wala use karo</button></div>`).join('')
 ).join('');
 document.querySelectorAll('.localcard').forEach(c=>c.addEventListener('click',()=>
  pickLocal(c.dataset.provider,c.dataset.model,c.dataset.base)));
 if(curSettings&&curSettings.is_local&&!selLocal)
  selLocal={provider:curSettings.provider,model:curSettings.model,base:curSettings.base_url};
 markSelectedLocal()}
async function testLocalClient(provider,model,base){
 const ctl=new AbortController();const timer=setTimeout(()=>ctl.abort(),30000);
 try{const isOllama=provider==='ollama';
  const r=await fetch(isOllama?base+'/api/chat':base+'/chat/completions',
   {method:'POST',headers:{'Content-Type':'application/json'},signal:ctl.signal,mode:'cors',targetAddressSpace:'local',
    body:JSON.stringify(isOllama?{model,stream:false,messages:[{role:'user',content:'Reply with only: OK'}]}
                                 :{model,messages:[{role:'user',content:'Reply with only: OK'}]})});
  if(!r.ok)return {ok:false,message:'HTTP '+r.status};
  await r.json().catch(()=>({}));return {ok:true}}
 catch(e){return {ok:false,message:e.name==='AbortError'?'timeout (model load slow hai)':'connect/CORS error'}}
 finally{clearTimeout(timer)}}
async function pickLocal(provider,model,base){if(localBusy)return;localBusy=true;
 selLocal={provider,model,base};markSelectedLocal();
 // Pehle SELECT + SAVE, phir test. Pehle test-gate tha: Ollama first-load slow/fail
 // hote hi save kabhi hota hi nahi tha — user ko lagta tha select nahi ho raha.
 localMsg('✅ Select ho gaya: '+model+' — save kar raha hoon…');
 try{const d=await api('/api/setup/save',{method:'POST',body:JSON.stringify({provider,model,base_url:base,api_key:''})});
  curSettings=d.settings;
  setupcurrent.textContent='Abhi chal raha hai: '+d.settings.provider_name+' · '+d.settings.model+' (local, free)';
  localMsg('✅ Save ho gaya: '+model+' (local) — ab test kar raha hoon, pehli baar model load mein time lag sakta hai…');
  // Desktop par test server se hoga (CORS ka sawaal hi nahi);
  // hosted website par hi browser test + OLLAMA_ORIGINS wali salah.
  if(isLocalApp()){
   try{const t=await api('/api/setup/test',{method:'POST',
     body:JSON.stringify({provider,model,base_url:base,api_key:''})});
    localMsg(t.ok?('✅ Save ho gaya: '+model+' (local) — test pass, ab IDE mein agent chalao!')
     :('✅ Save ho gaya: '+model+' (local), lekin test abhi fail hua: '+t.message+' Model selected/save hai; Ollama app chal raha hai ya nahi dekho, phir dobara select karke test karo.'))}
   catch(e){localMsg('✅ Save ho gaya: '+model+' (local), lekin test abhi fail hua: '+e.message)}
  }else{
   const t=await testLocalClient(provider,model,base);
   localMsg(t.ok?('✅ Save ho gaya: '+model+' (local) — test pass, ab IDE mein agent chalao!')
    :('✅ Save ho gaya: '+model+' (local), lekin browser test abhi fail hua: '+t.message+' Ollama chal raha hai to OLLAMA_ORIGINS=* set karke restart karo; model selected/save hai, dobara select karne ki zaroorat nahi.'))}}
 catch(e){localMsg('❌ Save nahi hua: '+e.message)}
 finally{localBusy=false;markSelectedLocal()}}
function provMatches(q){q=(q||'').trim().toLowerCase();
 return q?PROVS.filter(p=>p.name.toLowerCase().includes(q)||p.id.includes(q)):PROVS}
function renderProvDrop(items){provdrop.hidden=!items.length;
 provdrop.innerHTML=items.map((p,i)=>`<div class="langitem${i===provIdx?' sel':''}" data-id="${esc(p.id)}">${esc(p.name)}</div>`).join('');
 provdrop.querySelectorAll('.langitem').forEach(d=>{
  d.onmousedown=ev=>{ev.preventDefault();pickProv(d.dataset.id)};
  d.onclick=()=>pickProv(d.dataset.id)})}
async function filterProvs(){if(!PROVS.length){const d=await api('/api/providers');PROVS=d.cloud}
 provIdx=0;renderProvDrop(provMatches(provsearch.value))}
function provKey(ev){const items=provMatches(provsearch.value);
 if(ev.key==='ArrowDown'){ev.preventDefault();provIdx=Math.min(provIdx+1,items.length-1)}
 else if(ev.key==='ArrowUp'){ev.preventDefault();provIdx=Math.max(provIdx-1,0)}
 else if(ev.key==='Enter'){ev.preventDefault();if(items[provIdx])return pickProv(items[provIdx].id)}
 else if(ev.key==='Escape'){provdrop.hidden=true;return}
 else return;renderProvDrop(items)}
function pickProv(id){selProv=PROVS.find(p=>p.id===id);provsearch.value=selProv?selProv.name:'';
 provdrop.hidden=true;
 baseurlrow.hidden=!(selProv&&(selProv.id==='custom'||selProv.id==='azure'));
 baseurl.value=selProv?(selProv.base_url||''):'';
 modelList=selProv?selProv.models.slice():[];modelsearch.value='';modelsel.textContent='';
 setupmsg.textContent=selProv?(selProv.name+' select hua — API key daalo, phir "Model list lao" dabao') :''}
async function fetchCloudModels(){if(!selProv)return setupmsg.textContent='Pehle provider select karo';
 setupmsg.textContent='Model list la raha hoon…';
 try{const d=await api('/api/setup/models',{method:'POST',body:JSON.stringify(
   {provider:selProv.id,api_key:apikey.value,base_url:baseurl.value})});
  modelList=d.models;
  setupmsg.textContent=d.count+' model mile'+(d.note?' ('+d.note+' — ready list dikha raha hoon)':'')+' — neeche list se model par click karo';
  modelsearch.focus();filterModels()}
 catch(e){setupmsg.textContent='❌ '+e.message}}
function modelMatches(q){q=(q||'').trim().toLowerCase();
 return q?modelList.filter(m=>m.toLowerCase().includes(q)):modelList}
function selectModel(m){modelsearch.value=m;modeldrop.hidden=true;
 modelsel.textContent='✅ Model select ho gaya: '+m+' — ab "Save karo" dabao';
 setupmsg.textContent='✅ Model select ho gaya: '+m+' — ab "Save karo" dabao'}
function renderModelDrop(items){modeldrop.hidden=!items.length;
 modeldrop.innerHTML=items.slice(0,40).map((m,i)=>`<div class="langitem${i===modelIdx||m===modelsearch.value?' sel':''}" data-m="${esc(m)}">${esc(m)}</div>`).join('');
 modeldrop.querySelectorAll('.langitem').forEach(d=>{
  d.onmousedown=ev=>{ev.preventDefault();selectModel(d.dataset.m)};
  d.onclick=()=>selectModel(d.dataset.m)})}
function filterModels(){modelIdx=0;renderModelDrop(modelMatches(modelsearch.value))}
function modelKey(ev){const items=modelMatches(modelsearch.value);
 if(ev.key==='ArrowDown'){ev.preventDefault();modelIdx=Math.min(modelIdx+1,items.length-1)}
 else if(ev.key==='ArrowUp'){ev.preventDefault();modelIdx=Math.max(modelIdx-1,0)}
 else if(ev.key==='Enter'){ev.preventDefault();if(items[modelIdx])selectModel(items[modelIdx]);return}
 else if(ev.key==='Escape'){modeldrop.hidden=true;return}
 else return;renderModelDrop(items)}
function setupPayload(){return {provider:selProv?selProv.id:'',model:modelsearch.value.trim(),
 base_url:baseurl.value.trim(),api_key:apikey.value}}
function setupReady(){if(!selProv){setupmsg.textContent='Pehle provider select karo';provsearch.focus();return false}
 if(!modelsearch.value.trim()){setupmsg.textContent='Pehle model select karo — "Model list lao" dabakar list se click karo, ya naam khud likho';modelsearch.focus();filterModels();return false}
 return true}
async function testSetup(){if(!setupReady())return;
 setupmsg.textContent='Test kar raha hoon…';
 try{const t=await api('/api/setup/test',{method:'POST',body:JSON.stringify(setupPayload())});
  setupmsg.textContent=t.message}catch(e){setupmsg.textContent='❌ '+e.message}}
async function saveSetup(){if(!setupReady())return;
 setupmsg.textContent='Save kar raha hoon…';
 try{const d=await api('/api/setup/save',{method:'POST',body:JSON.stringify(setupPayload())});
  apikey.value='';curSettings=d.settings;selLocal=null;
  setupmsg.textContent='✅ Save ho gaya: '+d.settings.provider_name+' · '+d.settings.model+' — key sahi hai ya nahi, Test dabakar pakka karo, phir IDE mein agent chalao.';
  loadSetup()}
 catch(e){setupmsg.textContent='❌ '+e.message}}
async function clearSetup(){try{await api('/api/setup',{method:'DELETE'});
 setupmsg.textContent='Model hata diya — demo mode chalega.';loadSetup()}
 catch(e){setupmsg.textContent='❌ '+e.message}}
document.addEventListener('click',e=>{
 if(!e.target.closest('.langpick')){provdrop.hidden=true;modeldrop.hidden=true}});
// ---- Mood themes ----
let THEMES=[],themeIdx=0,curThemeId=localStorage.getItem('dc_theme')||'focus';
function themeMatches(q){q=(q||'').trim().toLowerCase();
 return q?THEMES.filter(t=>t.name.toLowerCase().includes(q)||t.id.includes(q)||t.mood.toLowerCase().includes(q)):THEMES}
async function loadThemes(){if(!THEMES.length){const d=await api('/api/themes');THEMES=d.themes;
  autosuggest.textContent='(abhi ke time ke liye sujhav: '+d.suggested+')'}
 renderThemeCards();applyTheme(curThemeId,false)}
function renderThemeCards(){themecards.innerHTML=THEMES.map(t=>{const v=t.vars;
 return `<div class="card themecard${t.id===curThemeId?' sel':''}" data-act="applyTheme" data-arg="${esc(t.id)}">
  <div class="themepreview" style="background:${esc(v.gradient||v.bg)}">
   <div class="tp-bar"><i style="background:#f87171"></i><i style="background:#fbbf24"></i><i style="background:#34d399"></i></div>
   <div class="tp-line" style="width:72%;background:${esc(v.accent)}"></div>
   <div class="tp-line" style="width:52%;background:${esc(v.accent2||v.accent)}"></div>
   <div class="tp-line" style="width:62%;background:${esc(v.muted)}"></div>
   <span class="tp-btn" style="background:linear-gradient(90deg,${esc(v.accent)},${esc(v.accent2||v.accent)});color:${esc(v.on_accent)}">▶ Agent chalao</span>
  </div>
  <h3>${esc(t.emoji)} ${esc(t.name)}${t.id===curThemeId?' ✅':''}</h3><p>${esc(t.mood)}</p>
  <div class="swatches"><span style="background:${esc(v.bg)}"></span>
  <span style="background:${esc(v.card)}"></span>
  <span style="background:${esc(v.accent)}"></span>
  <span style="background:${esc(v.accent2||v.accent)}"></span>
  <span style="background:${esc(v.text)}"></span></div></div>`}).join('')}
function renderThemeDrop(items){themedrop.hidden=!items.length;
 themedrop.innerHTML=items.map((t,i)=>`<div class="langitem${i===themeIdx?' sel':''}" data-id="${esc(t.id)}">${esc(t.emoji)} ${esc(t.name)} <small>${esc(t.mood)}</small></div>`).join('');
 themedrop.querySelectorAll('.langitem').forEach(d=>d.onmousedown=ev=>{ev.preventDefault();
  applyTheme(d.dataset.id,true);themedrop.hidden=true})}
async function filterThemes(){if(!THEMES.length)await loadThemes();
 themeIdx=0;renderThemeDrop(themeMatches(themesearch.value))}
function themeKey(ev){const items=themeMatches(themesearch.value);
 if(ev.key==='ArrowDown'){ev.preventDefault();themeIdx=Math.min(themeIdx+1,items.length-1)}
 else if(ev.key==='ArrowUp'){ev.preventDefault();themeIdx=Math.max(themeIdx-1,0)}
 else if(ev.key==='Enter'){ev.preventDefault();if(items[themeIdx]){applyTheme(items[themeIdx].id,true);themedrop.hidden=true}return}
 else if(ev.key==='Escape'){themedrop.hidden=true;return}
 else return;renderThemeDrop(items)}
function applyTheme(id,save){const t=THEMES.find(x=>x.id===id);if(!t)return;
 curThemeId=id;const r=document.documentElement.style;
 const map={bg:'--bg',surface:'--surface',card:'--card',text:'--text',muted:'--muted',
  accent:'--accent',accent2:'--accent2',glow:'--glow',on_accent:'--on-accent',border:'--border',input_bg:'--input-bg',pre_bg:'--pre-bg'};
 Object.entries(map).forEach(([k,v])=>r.setProperty(v,t.vars[k]));
 document.body.style.background=t.vars.gradient||'';
 document.body.classList.toggle('mono',!!t.vars.mono);
 const link=document.getElementById('editortheme');
 link.href='https://cdnjs.cloudflare.com/ajax/libs/codemirror/5.65.16/theme/'+t.editor_theme+'.min.css';
 if(editor)editor.setOption('theme',t.editor_theme);
 const ct=document.getElementById('curtheme');if(ct)ct.textContent=t.emoji+' '+t.name;
 localStorage.setItem('dc_theme',id);
 renderThemeCards();
 if(save&&token)api('/api/prefs',{method:'POST',body:JSON.stringify(
  {theme:id,auto_theme:document.getElementById('autotheme').checked})}).catch(()=>{})}
async function toggleAutoTheme(){const on=autotheme.checked;
 localStorage.setItem('dc_autotheme',on?'1':'0');
 if(on){const d=await api('/api/themes');THEMES=d.themes;applyTheme(d.suggested,true)}
 else if(token)api('/api/prefs',{method:'POST',body:JSON.stringify({theme:curThemeId,auto_theme:false})}).catch(()=>{})}
async function initTheme(){try{const d=await api('/api/themes');THEMES=d.themes;
 let id=localStorage.getItem('dc_theme')||'focus';
 if(localStorage.getItem('dc_autotheme')==='1')id=d.suggested;
 if(token){const p=await api('/api/prefs');
  if(p.theme&&localStorage.getItem('dc_autotheme')!=='1')id=p.theme;
  const at=document.getElementById('autotheme');if(at)at.checked=p.auto_theme}
 applyTheme(id,false)}catch(e){}}
initTheme();
document.addEventListener('click',e=>{
 if(!e.target.closest('.langpick')){const td=document.getElementById('themedrop');if(td)td.hidden=true}});
// ---- Stage 2: Templates gallery / Viva quiz / Error-fix ----
// Har server/user text esc() ya textContent se lagta hai — XSS nahi.
// Free/Pro seema server par hai; yahan lock sirf dikhawa hai, asal
// mana server karta hai (403 + upgrade message).
async function loadTemplates(){
 const box=document.getElementById('templategallery');
 box.innerHTML='<p>Templates la raha hoon…</p>';
 try{const d=await api('/api/templates');
  document.getElementById('tplnote').textContent=
   'Free mein '+d.free_count+' templates khule hain, poori gallery ('+
   (d.free_count+d.pro_count)+') Pro mein hai. Tumhara plan: '+d.plan+'.';
  box.innerHTML=d.templates.map(t=>
   `<div class="card tplcard${t.locked?' locked':''}">
    <div class="tplemoji">${esc(t.emoji)}</div>
    <h3>${esc(t.name)} <span class="planbadge ${t.plan==='pro'?'pro':'free'}">${t.locked?'🔒 Pro':t.plan==='pro'?'⭐ Pro':'Free'}</span></h3>
    <p>${esc(t.desc)}</p>
    <p class="tpllearn"><b>Kya seekhoge:</b> ${t.learn.map(esc).join(' · ')}</p>
    ${t.files&&t.files.length>1?'<p class="tpllearn">📁 '+t.files.map(esc).join(' + ')+'</p>':''}
    <button data-tpl="${esc(t.id)}">${t.locked?'🔒 Pro mein khulega':'▶ Ek click mein banao'}</button>
   </div>`).join('');
  box.querySelectorAll('[data-tpl]').forEach(b=>
   b.onclick=()=>applyTemplate(b.dataset.tpl))}
 catch(e){box.innerHTML='';document.getElementById('tplmsg').textContent='❌ '+e.message}}
async function applyTemplate(id){
 const msg=document.getElementById('tplmsg');msg.textContent='Project bana raha hoon…';
 try{const d=await api('/api/templates/'+encodeURIComponent(id)+'/apply',
   {method:'POST',body:'{}'});
  show('ide');await loadFiles();await openFile(d.main_path,{force:true});
  ideTab('agent');
  steps.innerHTML=`<div class="card explain"><b>📖 ${esc(d.name)} — Code samjho</b>${mdLite(d.explanation)}</div>`;
  agentmsg.textContent='✅ '+d.name+' ban gaya: '+d.main_path+
   (d.files&&d.files.length>1?' ('+d.files.length+' files)':'')+
   (d.preview?' — preview khul gaya hai, khelo/dekho! 🌐 Live karo se live link banao.':' — ▶ Run dabakar chalao (local) ya code padho.');
  if(d.preview)togglePreview(true)}
 catch(e){msg.textContent='';
  const up=await confirmDlg(e.message+'\n\nPricing dekhein?',
   {title:'🔒 Pro template',okText:'Pricing dekho',cancelText:'Baad mein'});
  if(up)show('pricing')}}
// ---- Viva quiz: ek sawal ek samay, jawab par teacher samjhais + score ----
let quizState=null;
async function startQuiz(){
 if(busy)return;
 const okq=await confirmDlg('Quiz model se bane to Free plan par roz wale 5 free quota mein se 1 katega, paid plan par 0.25 credit katega. Apni API key ya local model lagaya hai to quota/credit nahi katega. Quiz shuru karein?',
  {title:'🎓 Viva Quiz',okText:'Haan, quiz shuru karo',cancelText:'Nahi'});
 if(!okq)return;
 const box=document.getElementById('quizbox');box.hidden=false;ideTab('agent');
 box.innerHTML='<p>🎓 '+esc(cur)+' par viva sawal bana raha hoon…</p>';
 try{if(isDirty())await saveFile();
  const d=await api('/api/quiz/start',{method:'POST',
   body:JSON.stringify({path:cur})});
  if(d.credits)renderCredits(d.credits);
  quizState={id:d.quiz_id,questions:d.questions,index:0,score:0,
   answered:0,total:d.total,note:[d.quota_note,d.upgrade_note].filter(Boolean).join(' ')};
  renderQuizQuestion()}
 catch(e){box.innerHTML='<p>❌ '+esc(e.message)+'</p>'}}
function renderQuizQuestion(){
 const box=document.getElementById('quizbox'),st=quizState;
 if(!st)return;
 if(st.index>=st.total){
  box.innerHTML='<h4>🎓 Viva khatm!</h4><p class="quizscore">Score: '+
   st.score+' / '+st.total+'</p><p>'+
   (st.score===st.total?'🏆 Perfect! Viva mein aise hi jawab dena.':
    st.score>=st.total/2?'👏 Bahut badhiya — galat wale sawal ki samjhais dobara padh lo.':
    '💪 Koi baat nahi — samjhais padhkar dobara try karo, yahi seekhna hai.')+
   '</p>'+(st.note?'<p class="muted">'+esc(st.note)+'</p>':'')+
   '<button data-act="startQuiz">↻ Dobara quiz</button>';
  return}
 const q=st.questions[st.index];
 box.innerHTML='<h4>🎓 Viva Quiz — sawal '+(st.index+1)+' / '+st.total+
  ' <small>Score: '+st.score+'</small></h4>'+
  '<p class="quizq"></p><div class="quizopts"></div><div class="quizfb"></div>';
 box.querySelector('.quizq').textContent=q.question;
 const opts=box.querySelector('.quizopts');
 if(q.type==='short'){
  const inp=document.createElement('input');
  inp.placeholder='Apna jawab likho…';inp.className='quizinput';
  const btn=document.createElement('button');btn.textContent='Jawab check karo';
  btn.onclick=()=>answerQuiz({answer_text:inp.value});
  inp.addEventListener('keydown',e=>{if(e.key==='Enter')btn.click()});
  opts.append(inp,btn);inp.focus()}
 else q.options.forEach((opt,i)=>{
  const b=document.createElement('button');b.className='quizopt';
  b.textContent=opt;b.onclick=()=>answerQuiz({choice:i});opts.appendChild(b)})}
async function answerQuiz(payload){
 const st=quizState,box=document.getElementById('quizbox');
 box.querySelectorAll('.quizopts button,.quizopts input')
  .forEach(el=>el.disabled=true);
 try{const d=await api('/api/quiz/'+st.id+'/answer',{method:'POST',
   body:JSON.stringify({index:st.index,...payload})});
  st.score=d.score;st.answered=d.answered;
  const fb=box.querySelector('.quizfb');
  fb.innerHTML='<div class="quizresult '+(d.correct?'sahi':'galat')+'">'+
   (d.correct?'✅ Sahi jawab!':'❌ Galat — sahi jawab: <b>'+esc(d.correct_answer)+'</b>')+
   '</div>'+mdLite(d.explanation)+
   '<p class="quizscore">Score: '+d.score+' / '+d.total+'</p>'+
   '<button id="quiznext">'+(d.finished?'Result dekho':'Agla sawal →')+'</button>';
  fb.querySelector('#quiznext').onclick=()=>{st.index++;renderQuizQuestion()}}
 catch(e){box.querySelector('.quizfb').innerHTML='<p>❌ '+esc(e.message)+'</p>'}}
// ---- Error-fix: wajah + fix steps + teacher samjhais, patch approve par ----
function toggleErrorFix(){
 const box=document.getElementById('errbox');box.hidden=!box.hidden;
 if(!box.hidden){ideTab('agent');document.getElementById('errtext').focus()}}
async function runErrorFix(){
 const err=document.getElementById('errtext').value.trim();
 const code=document.getElementById('errcode').value;
 const out=document.getElementById('errresult');
 if(!err){out.innerHTML='<p>❌ Pehle error message chipkao</p>';return}
 const btn=document.getElementById('errfixbtn');btn.disabled=true;
 out.innerHTML='<p>🐞 Error ki jaanch kar raha hoon…</p>';
 try{const d=await api('/api/error-fix',{method:'POST',
   body:JSON.stringify({error:err,code:code.trim()?code:null,path:cur})});
  let html='<h4>🐞 '+esc(d.error_type)+(d.line?' — line '+d.line:'')+'</h4>'+
   '<p><b>Wajah:</b> '+esc(d.cause)+'</p><p><b>Fix:</b></p><ul class="explist">'+
   d.fix_steps.map(s=>'<li>'+esc(s)+'</li>').join('')+'</ul>';
  if(d.suggested_line)html+='<p><b>Sudhaari line:</b></p><pre>'+esc(d.suggested_line)+'</pre>';
  html+='<div class="teacherbox"><b>📖 Teacher samjhais</b><p>'+esc(d.teacher)+'</p></div>';
  if(d.patch)html+='<p>✅ Fix ka patch taiyaar hai — neeche <b>Patch Diff</b> '+
   'dekhkar Approve dabao, tabhi file mein lagega.</p>';
  html+='<p class="muted">Aaj ke error-fix: '+d.used_today+' / '+d.limit+
   ' (baaki '+d.remaining_today+')</p>';
  out.innerHTML=html;
  if(d.credits)renderCredits(d.credits);
  if(d.patch){patchId=d.patch.id;patchPath=d.patch.path;
   renderDiff(d.patch.diff);approve.disabled=reject.disabled=false;
   agentmsg.textContent='🐞 Error-fix patch taiyaar hai '+patchPath+
    ' ke liye — diff dekhkar approve karo'}}
 catch(e){out.innerHTML='<p>❌ '+esc(e.message)+'</p>'}
 finally{btn.disabled=false}}
// ---- Stage 3: Share link (Free) / Zip + Report PDF (Pro) ----
// Har server/user text esc() ya textContent se lagta hai — XSS nahi.
// Pro seema server par hai; Free par 403 + upgrade message aayega.
function toggleShare(){const box=document.getElementById('sharebox');
 box.hidden=!box.hidden;if(!box.hidden){ideTab('agent');loadShares()}}
function toggleReport(){const box=document.getElementById('reportbox');
 box.hidden=!box.hidden;if(!box.hidden)ideTab('agent')}
async function createShare(kind){
 const out=document.getElementById('shareresult');
 out.innerHTML='<p>🔗 Link bana raha hoon…</p>';
 try{if(isDirty())await saveFile();
  const d=await api('/api/share',{method:'POST',
   body:JSON.stringify({path:kind==='file'?cur:''})});
  const full=location.origin+d.url;
  out.innerHTML='<p>✅ <b>'+esc(d.title)+'</b> ka link taiyaar hai ('+
   d.files.length+' file). Ye link abhi copy kar lo — suraksha ke liye '+
   'server par sirf iska hash rehta hai, link dobara nahi dikhega.</p>'+
   '<div class="sharelinkrow"><input id="sharelink" readonly></div>'+
   '<button id="sharecopy">📋 Link copy karo</button> '+
   '<a id="shareopen" target="_blank" rel="noopener">👁️ Khud kholkar dekho</a>';
  const inp=document.getElementById('sharelink');inp.value=full;
  const open=document.getElementById('shareopen');open.href=full;
  document.getElementById('sharecopy').onclick=async()=>{
   inp.select();
   try{await navigator.clipboard.writeText(full);
    agentmsg.textContent='📋 Share link copy ho gaya — jise bhejna hai bhej do'}
   catch(e){document.execCommand('copy');
    agentmsg.textContent='📋 Link select ho gaya — Ctrl+C dabao'}};
  loadShares()}
 catch(e){out.innerHTML='<p>❌ '+esc(e.message)+'</p>'}}
async function loadShares(){
 const box=document.getElementById('sharelist');
 try{const d=await api('/api/shares');
  if(!d.shares.length){box.innerHTML=
   '<p class="muted">Abhi koi share link nahi hai.</p>';return}
  box.innerHTML=d.shares.map(s=>
   '<div class="sharerow"><span><b>'+esc(s.title)+'</b> <small>'+
   esc(s.main_path)+' · '+s.views+' baar khula'+
   (s.revoked?' · ⛔ band hai':' · ✅ chalu hai')+'</small></span>'+
   (s.revoked?'':'<button data-revoke="'+s.id+'">⛔ Band karo</button>')+
   '</div>').join('');
  box.querySelectorAll('[data-revoke]').forEach(b=>
   b.onclick=()=>revokeShare(b.dataset.revoke))}
 catch(e){box.innerHTML='<p>❌ '+esc(e.message)+'</p>'}}
async function revokeShare(id){
 const ok=await confirmDlg('Ye share link band ho jayega — jiske paas '+
  'link hai use kuch nahi dikhega. Pakka band karein?',
  {title:'⛔ Share band karo',okText:'Haan, band karo',danger:true});
 if(!ok)return;
 try{await api('/api/share/'+encodeURIComponent(id),{method:'DELETE'});
  agentmsg.textContent='⛔ Share link band ho gaya';loadShares()}
 catch(e){alertDlg('❌ '+e.message,'Share band fail')}}
async function downloadFile(path,payload,fallbackName){
 const r=await fetch(path,{method:'POST',
  credentials:'same-origin',
  headers:{'Content-Type':'application/json',...authHeaders()},
  body:JSON.stringify(payload)});
 if(!r.ok){const d=await r.json().catch(()=>({}));
  const err=new Error(d.error||('Download fail: '+r.status));
  err.upgrade=!!d.upgrade;throw err}
 const blob=await r.blob();
 const m=(r.headers.get('Content-Disposition')||'')
  .match(/filename="([^"]+)"/);
 const a=document.createElement('a');
 a.href=URL.createObjectURL(blob);
 a.download=m?m[1]:fallbackName;
 document.body.appendChild(a);a.click();a.remove();
 setTimeout(()=>URL.revokeObjectURL(a.href),4000)}
async function proGate(e,title){
 if(e.upgrade){const up=await confirmDlg(e.message+'\n\nPricing dekhein?',
   {title,okText:'Pricing dekho',cancelText:'Baad mein'});
  if(up)show('pricing')}
 else alertDlg('❌ '+e.message,title)}
async function downloadZip(){
 const btn=document.getElementById('zipbtn');btn.disabled=true;
 try{if(isDirty())await saveFile();
  await downloadFile('/api/download/zip',{path:''},'druscodar-project.zip');
  agentmsg.textContent='⬇️ Project zip download ho gayi'}
 catch(e){proGate(e,'🔒 Zip download — Pro feature')}
 finally{btn.disabled=false}}
async function downloadReport(){
 const btn=document.getElementById('reportdlbtn');
 const msg=document.getElementById('reportmsg');
 btn.disabled=true;msg.textContent='📄 Report PDF bana raha hoon…';
 try{if(isDirty())await saveFile();
  await downloadFile('/api/download/report',{
   path:cur,
   title:document.getElementById('reporttitle').value,
   student:document.getElementById('reportstudent').value,
   college:document.getElementById('reportcollege').value,
   subject:document.getElementById('reportsubject').value},
   'assignment-report.pdf');
  msg.textContent='✅ Report PDF download ho gayi — print karke file mein lagao'}
 catch(e){msg.textContent='';proGate(e,'🔒 Report PDF — Pro feature')}
 finally{btn.disabled=false}}

// ---- Stage 4: ek-click Live link (share preview hi live website) ----
// Har server/user text esc() ya value/textContent se — XSS nahi.
// Link saaf bataya jata hai: live preview link hai, band ho sakta hai.
async function createLive(){
 const box=document.getElementById('livebox');box.hidden=false;ideTab('agent');
 const out=document.getElementById('liveresult');
 const btn=document.getElementById('livebtn');btn.disabled=true;
 out.innerHTML='<p>🌐 Live link bana raha hoon…</p>';
 try{if(isDirty())await saveFile();
  const d=await api('/api/live',{method:'POST',body:JSON.stringify({path:cur})});
  const live=location.origin+d.live_url, code=location.origin+d.url;
  const waText='Meri website live hai! 🌐\n'+live+'\nDruscodar AI se banayi hai — kholkar dekho!';
  out.innerHTML='<p>✅ <b>'+esc(d.title)+'</b> live ho gayi ('+d.files.length+
   ' file: '+d.files.map(esc).join(', ')+').</p>'+
   '<p class="muted">'+esc(d.note)+'</p>'+
   '<label>🌐 Live link (poori website khulegi)</label>'+
   '<div class="sharelinkrow"><input id="livelink" readonly></div>'+
   '<button id="livecopy">📋 Link copy karo</button> '+
   '<a id="livewa" class="wabtn" target="_blank" rel="noopener">💬 WhatsApp par bhejo</a> '+
   '<a id="liveopen" target="_blank" rel="noopener">👁️ Khud kholkar dekho</a>'+
   '<p class="muted" style="margin-top:10px">Code + samjhais wala link alag hai:</p>'+
   '<div class="sharelinkrow"><input id="livecodelink" readonly></div>'+
   '<button id="livecodecopy">📋 Code link copy karo</button> '+
   '<button id="liverevoke">⛔ Live link band karo</button>';
  const inp=document.getElementById('livelink');inp.value=live;
  document.getElementById('livecodelink').value=code;
  document.getElementById('liveopen').href=live;
  document.getElementById('livewa').href=
   'https://wa.me/?text='+encodeURIComponent(waText);
  const copy=async(text,el)=>{el.select();
   try{await navigator.clipboard.writeText(text);
    agentmsg.textContent='📋 Link copy ho gaya — jise bhejna hai bhej do'}
   catch(e){document.execCommand('copy');
    agentmsg.textContent='📋 Link select ho gaya — Ctrl+C dabao'}};
  document.getElementById('livecopy').onclick=()=>copy(live,inp);
  document.getElementById('livecodecopy').onclick=()=>
   copy(code,document.getElementById('livecodelink'));
  document.getElementById('liverevoke').onclick=async()=>{
   const ok=await confirmDlg('Live link band ho jayega — jiske paas link hai use website nahi dikhegi. Pakka band karein?',
    {title:'⛔ Live link band karo',okText:'Haan, band karo',danger:true});
   if(!ok)return;
   try{await api('/api/share/'+encodeURIComponent(d.id),{method:'DELETE'});
    out.innerHTML='<p>⛔ Live link band ho gaya. Naya chahiye to 🌐 Live karo dobara dabao.</p>';
    agentmsg.textContent='⛔ Live link band ho gaya'}
   catch(e){alertDlg('❌ '+e.message,'Band karna fail')}};
  agentmsg.textContent='🌐 Website live hai — link copy karke ya WhatsApp par bhej do!'}
 catch(e){out.innerHTML='<p>❌ '+esc(e.message)+'</p>'}
 finally{btn.disabled=false}}

// ---- Founder fixes: forgot/reset/verify, account, admin madad, track ----
function trackView(id){try{fetch('/api/track',{method:'POST',keepalive:true,
 credentials:'same-origin',headers:{'Content-Type':'application/json',...authHeaders()},
 body:JSON.stringify({event:'pageview',path:'/'+id})}).catch(()=>{})}catch(e){}}
async function forgotPassword(){
 const em=document.getElementById('email').value.trim();
 if(!em){authmsg.textContent='⚠️ Pehle upar apna email likho, fir ye dabao';return}
 try{const d=await api('/api/auth/forgot',{method:'POST',body:JSON.stringify({email:em})});
  authmsg.textContent='📧 '+d.note}catch(e){authmsg.textContent='❌ '+e.message}}
async function handleAuthLink(){
 const q=new URLSearchParams(location.search);
 const reset=q.get('reset'),verify=q.get('verify');
 if(verify){try{const d=await api('/api/auth/verify',{method:'POST',body:JSON.stringify({token:verify})});
   authmsg.textContent=d.note}catch(e){authmsg.textContent='❌ '+e.message}
  history.replaceState(null,'','/');return}
 if(reset){history.replaceState(null,'','/');
  const pw=await showDialog({title:'🔐 Naya password banao',
   message:'Naya password likho (kam se kam 10 character, akshar + number). Purane saare login band ho jayenge.',
   input:{placeholder:'naya password',type:'password'},okText:'Password badlo'});
  if(!pw)return;
  try{const d=await api('/api/auth/reset',{method:'POST',body:JSON.stringify({token:reset,password:pw})});
   authmsg.textContent=d.note;show('landing')}
  catch(e){authmsg.textContent='❌ '+e.message;show('landing')}}}
async function downloadBlob(path,filename){
 const r=await fetch(path,{credentials:'same-origin',headers:authHeaders()});
 if(!r.ok){const d=await r.json().catch(()=>({}));throw new Error(d.error||'Download nahi hua')}
 const blob=await r.blob();const a=document.createElement('a');
 a.href=URL.createObjectURL(blob);a.download=filename;a.click();
 setTimeout(()=>URL.revokeObjectURL(a.href),4000)}
function downloadInvoice(id){downloadBlob('/api/billing/invoice/'+id,'druscodar-bill.pdf')
 .catch(e=>alertDlg('❌ '+e.message,'Bill'))}
function downloadBackup(){downloadBlob('/api/admin/backup','druscodar-backup.json')
 .catch(e=>alertDlg('❌ '+e.message,'Backup'))}
function exportData(){downloadBlob('/api/account/export','druscodar-my-data.json')
 .then(()=>{document.getElementById('datamsg').textContent='✅ Data download ho gaya'})
 .catch(e=>{document.getElementById('datamsg').textContent='❌ '+e.message})}
async function loadAccount(){
 if(!token){show('landing');return}
 try{const u=await api('/api/me');setUser(u);
  const verified=u.email_verified;
  document.getElementById('accountinfo').innerHTML=
   '<h3>'+esc(u.email)+'</h3><p>Plan: <b>'+esc(u.plan)+'</b>'
   +(u.plan_expires_at?' · khatm: '+new Date(u.plan_expires_at*1000).toLocaleDateString('en-IN'):'')
   +'</p><p>Email: '+(verified?'✅ verify hai':'⏳ verify nahi hai'
     +(u.mail_configured?' — verification link email mein hai':' (email setup baki hai, tab tak poora use chalega)'))
   +(verified?'':' <button data-act="resendVerify">Naya verification link bhejo</button>')+'</p>'
   +(u.credits?'<p>🪙 Credits: '+u.credits.credits_remaining+' / '+u.credits.credits_total+'</p>':'');
  const inv=await api('/api/billing/invoices');
  document.getElementById('myinvoices').innerHTML=inv.invoices.length
   ?inv.invoices.map(x=>'<p>'+esc(x.invoice_no)+' · '+esc(x.plan)+' · ₹'+x.amount_inr
     +' · '+esc(x.status)+' <button data-act="downloadInvoice" data-num="'+x.id+'">PDF</button></p>').join('')
   :'<p class="muted">Abhi koi bill nahi — paid plan lene par yahan bill milega.</p>';
  const sub=await api('/api/billing/subscription');
  document.getElementById('substatus').textContent=sub.note;
  document.getElementById('subcancelbtn').hidden=!(sub.subscription&&sub.subscription.status==='active'&&!sub.subscription.cancel_at_end);
 }catch(e){document.getElementById('accountinfo').textContent='❌ '+e.message}}
async function resendVerify(){try{const d=await api('/api/auth/resend-verify',{method:'POST',body:'{}'});
 await alertDlg(d.note,'Email verify')}catch(e){alertDlg('❌ '+e.message,'Email verify')}}
async function cancelSubscription(){
 if(!await confirmDlg('Auto-renew band kar dein? Plan is mahine ke ant tak chalega, fir paisa nahi katega.',{title:'Auto-renew',okText:'Haan, band karo'}))return;
 try{const d=await api('/api/billing/subscription/cancel',{method:'POST',body:'{}'});
  await alertDlg(d.note,'Auto-renew');loadAccount()}catch(e){alertDlg('❌ '+e.message,'Auto-renew')}}
async function changePassword(){
 const msg=document.getElementById('pwmsg');
 try{const d=await api('/api/account/change-password',{method:'POST',body:JSON.stringify({
   old_password:document.getElementById('oldpw').value,
   new_password:document.getElementById('newpw').value})});
  msg.textContent=d.note;token='';setUser(null);show('landing')}
 catch(e){msg.textContent='❌ '+e.message}}
async function logoutAll(){try{await api('/api/account/logout-all',{method:'POST',body:'{}'})}catch(e){}
 token='';setUser(null);show('landing');
 authmsg.textContent='Saare device se logout ho gaya — dobara login karo'}
async function deleteAccount(){
 const pw=await showDialog({title:'🗑️ Account mita do',
  message:'Ye wapas nahi aayega — files, plan, credits sab mit jayega. Pakka karne ke liye apna password likho.',
  input:{placeholder:'password',type:'password'},okText:'Aage badho',danger:true});
 if(!pw)return;
 const conf=await showDialog({title:'Aakhri pakka?',
  message:'Mitane ke liye DELETE likho.',input:{placeholder:'DELETE'},okText:'Account mita do',danger:true});
 if(!conf)return;
 try{const d=await api('/api/account/delete',{method:'POST',body:JSON.stringify({password:pw,confirm:conf})});
  token='';setUser(null);show('landing');
  authmsg.textContent=d.note}
 catch(e){document.getElementById('datamsg').textContent='❌ '+e.message}}
async function adminRefund(id){
 if(!await confirmDlg('Is payment ka poora refund kar dein? Paisa customer ko wapas jayega aur plan band ho jayega.',{title:'Refund',okText:'Haan, refund karo',danger:true}))return;
 try{const d=await api('/api/admin/payments/'+id+'/refund',{method:'POST',body:'{}'});
  await alertDlg(d.note,'Refund');loadAdmin()}catch(e){alertDlg('❌ '+e.message,'Refund')}}
async function adminResetLink(uid){
 try{const d=await api('/api/admin/users/'+uid+'/reset-link',{method:'POST',body:'{}'});
  await showDialog({title:'🔐 Reset link',message:d.note,code:d.reset_link,okText:'Theek hai',hideCancel:true})}
 catch(e){alertDlg('❌ '+e.message,'Admin')}}
async function adminVerify(uid){
 try{await api('/api/admin/users/'+uid+'/verify',{method:'POST',body:'{}'});loadAdmin()}
 catch(e){alertDlg('❌ '+e.message,'Admin')}}
async function ticketStatus(id,status){
 try{await api('/api/admin/tickets/'+id+'/status',{method:'POST',body:JSON.stringify({status})});loadAdmin()}
 catch(e){alertDlg('❌ '+e.message,'Admin')}}
handleAuthLink();trackView('landing');
