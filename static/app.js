let token=localStorage.getItem('dc_token')||'',cur='main.py',patchId=null,lastCheckpoint=null,editor=null,busy=false;
function authUI(){const on=!!token;['logoutbtn','mfabtn'].forEach(id=>{const b=document.getElementById(id);if(b)b.style.display=on?'':'none'})}
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path,opts={}){opts.headers={'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})};
 const r=await fetch(path,opts);const d=await r.json().catch(()=>({}));
 if(!r.ok){if(r.status===401&&!path.startsWith('/api/auth/')){token='';localStorage.removeItem('dc_token');who.textContent='';authUI();
   show('landing');authmsg.textContent='⚠️ Session khatm ho gaya — dobara login karo';const e=document.getElementById('email');if(e)e.focus()}
  throw new Error(d.error||r.status)}return d}
function show(id){['landing','ide','pricing','admin','setup','themes'].forEach(x=>document.getElementById(x).hidden=x!==id);
 if(id==='ide'){if(!token){show('landing');authmsg.textContent='⚠️ IDE ke liye pehle login/register karo';document.getElementById('email').focus();return}
  if(!editor)editor=CodeMirror.fromTextArea(document.getElementById('editor'),{mode:'python',theme:'dracula',lineNumbers:true});loadLangs();loadFiles();openFile(cur)}
 if(id==='pricing')loadPlans();if(id==='themes')loadThemes();if(id==='setup'){if(!token){show('landing');authmsg.textContent='⚠️ Model Setup ke liye pehle login/register karo';document.getElementById('email').focus();return}loadSetup()}}
async function auth(kind){if(busy)return;busy=true;try{
 if(!email.value.trim()||password.value.length<8)throw new Error('Email aur 8+ character password chahiye');
 const d=await api('/api/auth/'+kind,{method:'POST',body:JSON.stringify({email:email.value,password:password.value,totp:totp.value})});
 if(!d.token)throw new Error('Server ne token nahi diya');
 token=d.token;localStorage.setItem('dc_token',token);
 const me=await api('/api/me');who.textContent=me.email+' ('+me.plan+')';authUI();
 authmsg.textContent='✅ Login ho gaya';show('ide');checkSetup()}
 catch(e){authmsg.textContent='❌ '+e.message}finally{busy=false}}
async function logout(){try{await api('/api/auth/logout',{method:'POST',body:'{}'})}catch(e){}
 token='';localStorage.removeItem('dc_token');who.textContent='';authUI();show('landing');authmsg.textContent='Logout ho gaya'}
async function enableMfa(){if(!token)return alert('Pehle login karo');
 try{const d=await api('/api/auth/mfa/enable',{method:'POST',body:'{}'});
  const code=prompt('Authenticator app mein ye secret add karo:\n'+d.secret+'\n\nPhir app ka 6-digit code yahan likho:');
  if(!code)return alert('MFA on nahi hua — code confirm nahi kiya');
  await api('/api/auth/mfa/confirm',{method:'POST',body:JSON.stringify({totp:code})});alert('✅ MFA on ho gaya')}
 catch(e){alert('❌ '+e.message)}}
async function loadFiles(){try{const d=await api('/api/files');
 files.innerHTML=d.files.map(f=>`<li data-p="${esc(f.path)}" data-dir="${f.dir}">${f.dir?'📁':'📄'} ${esc(f.name)}</li>`).join('');
 files.querySelectorAll('li').forEach(li=>li.onclick=()=>li.dataset.dir==='true'?alert('Folder hai — andar ki files abhi list nahi hoti'):openFile(li.dataset.p))}
 catch(e){files.textContent=e.message}}
async function openFile(p){try{const d=await api('/api/file?path='+encodeURIComponent(p));cur=p;curfile.textContent=p;editor.setValue(d.content);detectLang(p)}
 catch(e){agentmsg.textContent='❌ '+e.message}}
async function saveFile(){try{await api('/api/file',{method:'PUT',body:JSON.stringify({path:cur,content:editor.getValue()})});agentmsg.textContent='✅ Saved '+cur}
 catch(e){agentmsg.textContent='❌ '+e.message}}
async function newFile(){const p=prompt('File name, jaise notes.txt');if(!p)return;
 try{await api('/api/file',{method:'PUT',body:JSON.stringify({path:p,content:''})});loadFiles();openFile(p)}
 catch(e){alert('❌ '+e.message)}}
async function deleteFile(){if(!confirm(cur+' delete karein? Wapas nahi aayegi.'))return;
 try{await api('/api/file?path='+encodeURIComponent(cur),{method:'DELETE'});agentmsg.textContent='🗑️ Deleted '+cur;loadFiles();openFile('main.py')}
 catch(e){alert('❌ '+e.message)}}
async function runCmd(){if(!cmd.value.trim())return termout.textContent='Command likho pehle';
 try{const d=await api('/api/terminal',{method:'POST',body:JSON.stringify({command:cmd.value})});
  termout.textContent=d.status+': '+d.output;
  if(d.status==='pending_approval'&&confirm('Command approve karein? '+cmd.value)){
   const a=await api('/api/terminal/'+d.id+'/approve',{method:'POST',body:'{}'});termout.textContent=a.status+': '+a.output}}
 catch(e){termout.textContent='❌ '+e.message}}
async function runAgent(){if(busy)return;const tp=document.getElementById('taskprompt');if(!tp.value.trim())return agentmsg.textContent='❌ Task likho pehle';
 busy=true;const btn=document.getElementById('runagentbtn');btn.disabled=true;const t0=Date.now();
 const tick=()=>{const sec=Math.round((Date.now()-t0)/1000);btn.textContent='⏳ Agents chal rahe hain… '+sec+'s';steps.textContent='Pipeline chal raha hai… '+sec+'s (model slow ho to 35s tak lag sakta hai)'};
 tick();const timer=setInterval(tick,1000);
 try{const d=await api('/api/agent/run',{method:'POST',body:JSON.stringify({prompt:tp.value,path:cur,language:curLang?curLang.id:null})});
  steps.innerHTML=d.steps.map(s=>`<div class="card"><b>${esc(s.agent)}</b> <small>${esc(s.provider)}</small><p>${esc(s.output)}</p></div>`).join('');
  patchId=d.patch.id;diff.textContent=d.patch.diff||'(koi diff nahi)';approve.disabled=reject.disabled=false;agentmsg.textContent='✅ Patch taiyaar hai ('+Math.round((Date.now()-t0)/1000)+'s) — diff dekhkar approve/reject karo'}
 catch(e){steps.textContent='';agentmsg.textContent='❌ Agent run fail: '+e.message+' — dobara try karo ya Model Setup check karo'}
 finally{clearInterval(timer);busy=false;btn.disabled=false;btn.textContent='▶ 6-Agent Pipeline Chalao'}}
async function patchAction(a){try{const d=await api(`/api/patches/${patchId}/${a}`,{method:'POST',body:'{}'});
 lastCheckpoint=d.checkpoint||lastCheckpoint;agentmsg.textContent=a==='approve'?'✅ Patch apply ho gaya, checkpoint ban gaya':'❌ Patch reject ho gaya';
 approve.disabled=reject.disabled=true;openFile(cur)}catch(e){agentmsg.textContent='❌ '+e.message}}
async function checkpoint(){try{const d=await api('/api/checkpoint',{method:'POST',body:'{}'});
 lastCheckpoint=d.checkpoint;agentmsg.textContent='✅ Checkpoint '+d.checkpoint.slice(0,8)}catch(e){agentmsg.textContent='❌ '+e.message}}
async function rollback(){if(!lastCheckpoint)return alert('Pehle checkpoint banao ya patch approve karo');
 if(!confirm('Rollback se baad ke changes hat jayenge. Pakka?'))return;
 try{const d=await api('/api/rollback',{method:'POST',body:JSON.stringify({checkpoint:lastCheckpoint})});
 agentmsg.textContent='↩️ Rollback '+d.head.slice(0,8);openFile(cur)}catch(e){agentmsg.textContent='❌ '+e.message}}
async function loadPlans(){try{const d=await api('/api/plans');
 plans.innerHTML=Object.entries(d.plans).map(([k,p])=>`<div class="card"><h3>${esc(p.name)}</h3><h2>₹${p.price_inr}/mo</h2><ul>${p.features.map(f=>'<li>'+esc(f)+'</li>').join('')}</ul><button onclick="buy('${k}')">Choose ${esc(p.name)}</button></div>`).join('')}
 catch(e){plans.textContent=e.message}}
async function buy(plan){if(busy)return;busy=true;
 try{const d=await api('/api/billing/checkout',{method:'POST',body:JSON.stringify({plan})});alert(d.note);
  const u=await api('/api/me');who.textContent=u.email+' ('+u.plan+')'}
 catch(e){alert(token?'❌ '+e.message:'Pehle login karo')}finally{busy=false}}
async function loadAdmin(){try{metrics.textContent=JSON.stringify(await api('/api/admin/metrics'),null,2)}catch(e){metrics.textContent='❌ '+e.message}}
authUI();if(token)api('/api/me').then(u=>who.textContent=u.email+' ('+u.plan+')').catch(()=>{token='';localStorage.removeItem('dc_token');authUI()});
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
 applyLang(lang);
 agentmsg.textContent='🌐 Language: '+lang.name+' ('+lang.extensions.join(' ')+')'
  +(lang.runnable?' — ▶ Run chalega':' — run command nahi, sirf highlighting')}
async function detectLang(path){await loadLangs();
 try{const d=await api('/api/languages/detect?path='+encodeURIComponent(path));
  applyLang(d.language)}catch(e){}}
async function runFile(){try{await saveFile();
 const d=await api('/api/run-file',{method:'POST',body:JSON.stringify({path:cur,language:curLang?curLang.id:null})});
 termout.textContent=d.status+': '+d.output;
 if(d.status==='pending_approval'&&confirm(d.output+'\n\nRun approve karein?')){
  const a=await api('/api/run-file/'+d.id+'/approve',{method:'POST',body:'{}'});
  termout.textContent=a.status+': '+a.output}}
 catch(e){termout.textContent='❌ '+e.message}}
// ---- New file dialog with language search+dropdown ----
async function showNewFile(){await loadLangs();nfLang=curLang||LANGS.find(l=>l.id==='python');
 nflangsearch.value=nfLang?nfLang.name:'';nfname.value='';nfPreview();
 newfiledlg.hidden=false;nfname.focus()}
function hideNewFile(){newfiledlg.hidden=true}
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
 if(!p)return alert('File name likho');
 try{await api('/api/file',{method:'PUT',body:JSON.stringify({path:p,
   content:nftemplate.checked&&nfLang?nfLang.template:''})});
  hideNewFile();loadFiles();openFile(p)}
 catch(e){alert('❌ '+e.message)}}
document.addEventListener('click',e=>{
 if(!e.target.closest('.langpick')){langdrop.hidden=true;nflangdrop.hidden=true}});
// ---- Setup wizard: local detect + cloud provider/model ----
let PROVS=[],selProv=null,modelList=[],provIdx=0,modelIdx=0,selLocal=null,curSettings=null,localBusy=false;
async function checkSetup(){try{const d=await api('/api/setup/current');
 if(!d.settings){show('setup');setupmsg.textContent='👋 Pehle model setup kar lo — local model hai to ek click, nahi to API key.'}}
 catch(e){}}
async function loadSetup(){try{
 const d=await api('/api/providers');PROVS=d.cloud;
 const cur=await api('/api/setup/current');curSettings=cur.settings;
 setupcurrent.textContent=cur.settings
  ?('Abhi chal raha hai: '+cur.settings.provider_name+' · '+cur.settings.model
    +(cur.settings.is_local?' (local, free)':' (key: '+cur.settings.api_key_masked+')'))
  :'Abhi koi model set nahi hai — demo mode chal raha hai.';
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
const LOCAL_HELP='<div class="card" style="margin:8px 0"><b>Ollama chal raha hai phir bhi model nahi dikha? Step-by-step ye karo:</b>'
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
async function detectLocal(){localmodels.innerHTML='Dhoondh raha hoon… (browser se tumhare laptop par: 127.0.0.1 + localhost, /api/tags + /v1/models)';
 const client=await Promise.all(LOCAL_ENDPOINTS.map(fetchLocalClient));
 let server=[];
 try{const d=await api('/api/setup/detect');server=d.local||[]}catch(e){}
 const byProv={};
 [...server,...client].forEach(r=>{if(r.found&&r.models.length)byProv[r.provider]=r});
 const found=Object.values(byProv);
 const total=found.reduce((n,r)=>n+r.models.length,0);
 if(!total){localmodels.innerHTML='<p>😕 Koi local model nahi mila.</p>'+LOCAL_HELP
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
  const t=await testLocalClient(provider,model,base);
   localMsg(t.ok?('✅ Save ho gaya: '+model+' (local) — test pass, ab IDE mein agent chalao!')
    :('✅ Save ho gaya: '+model+' (local), lekin browser test abhi fail hua: '+t.message+' Ollama chal raha hai to OLLAMA_ORIGINS=* set karke restart karo; model selected/save hai, dobara select karne ki zaroorat nahi.'))}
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
  setupmsg.textContent='✅ Save ho gaya: '+d.settings.provider_name+' · '+d.settings.model+' — ab IDE mein agent chalao!';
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
 return `<div class="card themecard${t.id===curThemeId?' sel':''}" onclick="applyTheme('${esc(t.id)}',true)">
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
