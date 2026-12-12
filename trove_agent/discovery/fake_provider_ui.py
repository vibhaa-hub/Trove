"""The browser page of the fake provider (served at /ui). Development only."""

UI_PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Asha Rao - mail, SMS and drive (fictional)</title>
<style>
:root{--bg:#f4f6f9;--card:#fff;--ink:#1d2330;--muted:#646d7c;--line:#e3e6eb;--accent:#2f5bd3;--sel:#e8eefc;--added:#e9f6ee}
*{box-sizing:border-box}html,body{height:100%}
body{margin:0;font:14px/1.45 system-ui,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink);display:flex;flex-direction:column}
header{display:flex;align-items:center;gap:14px;padding:10px 18px;background:var(--card);border-bottom:1px solid var(--line)}
.avatar{width:34px;height:34px;border-radius:50%;background:#7b4fd6;color:#fff;display:grid;place-items:center;font-weight:700}
header .who b{display:block}header .who span{color:var(--muted);font-size:12px}
.banner{margin-left:auto;font-size:12px;color:#8a5a00;background:#fff4dc;border:1px solid #f3dfae;border-radius:6px;padding:4px 10px}
.app{flex:1;display:grid;grid-template-columns:190px minmax(300px,420px) 1fr;min-height:0}
nav{padding:12px 8px;border-right:1px solid var(--line);background:var(--card)}
nav button{display:flex;justify-content:space-between;width:100%;border:0;background:none;padding:9px 12px;border-radius:18px;font:inherit;cursor:pointer;color:var(--ink)}
nav button.on{background:var(--sel);font-weight:600}nav .n{color:var(--muted);font-size:12px}
nav .new{background:var(--accent);color:#fff;justify-content:center;margin-bottom:12px;font-weight:600}
nav .reset{margin-top:18px;color:var(--muted);font-size:12px}
.list{overflow:auto;border-right:1px solid var(--line);background:var(--card)}
.row{padding:10px 14px;border-bottom:1px solid var(--line);cursor:pointer;display:grid;gap:2px}
.row:hover{background:#f7f9fc}.row.on{background:var(--sel)}.row.added{box-shadow:inset 3px 0 0 #2e9d58}
.row .top{display:flex;gap:8px;justify-content:space-between}.row .from{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.row .when{color:var(--muted);font-size:12px;white-space:nowrap}.row .subj{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.row .snip{color:var(--muted);font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.clip{font-size:11px;color:var(--muted);border:1px solid var(--line);border-radius:10px;padding:0 6px;margin-right:4px}
.folder{padding:8px 14px;font-size:12px;color:var(--muted);background:#f7f8fa;border-bottom:1px solid var(--line);font-weight:600}
.icon{width:30px;height:36px;border-radius:4px;display:grid;place-items:center;font-size:10px;font-weight:700;color:#fff;flex:none}
.pdf{background:#d93025}.img{background:#1e8e3e}.txt{background:#5f6368}
.filerow{display:flex;gap:10px;align-items:center}
.reader{overflow:auto;padding:18px 24px}
.reader h2{margin:0 0 6px;font-size:20px;font-weight:600}.meta{color:var(--muted);font-size:13px;margin-bottom:14px}
.mailframe{width:100%;height:520px;border:1px solid var(--line);border-radius:8px;background:#fff}
pre.plain{white-space:pre-wrap;font:inherit;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px}
.atts{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}
.att{display:flex;gap:10px;align-items:center;border:1px solid var(--line);background:var(--card);border-radius:8px;padding:8px 12px;cursor:pointer}
.att:hover{border-color:var(--accent)}.att small{color:var(--muted);display:block}
.preview{width:100%;height:640px;border:1px solid var(--line);border-radius:8px;background:#fff}
.preview-img{max-width:100%;border-radius:8px;border:1px solid var(--line)}
.bubble{max-width:520px;background:var(--card);border:1px solid var(--line);border-radius:4px 16px 16px 16px;padding:12px 14px;margin:8px 0}
.empty{color:var(--muted);padding:30px}
form{display:grid;gap:10px;max-width:640px}label{display:grid;gap:4px;font-size:12px;color:var(--muted)}
input,textarea{font:inherit;padding:8px 10px;border:1px solid var(--line);border-radius:6px;color:var(--ink);background:#fff}textarea{min-height:140px}
.btn{border:0;background:var(--accent);color:#fff;padding:8px 16px;border-radius:6px;cursor:pointer;font:inherit;font-weight:600}
.btn.danger{background:#b42318}.btn.ghost{background:none;color:var(--accent);border:1px solid var(--accent)}
.err{color:#b42318}.ok{color:#1e7a3c}.tag{font-size:11px;background:#2e9d58;color:#fff;border-radius:4px;padding:1px 6px;margin-left:6px;vertical-align:middle}
@media(max-width:900px){.app{grid-template-columns:1fr}nav{display:flex;gap:4px;overflow:auto}nav button{width:auto}.list{max-height:40vh}}
</style></head><body>
<header><div class="avatar">AR</div><div class="who"><b>Asha Rao</b><span>asha.rao@mail.example &middot; +91 98000 00001</span></div>
<div class="banner">Fictional test data for Trove &middot; nothing here is real</div></header>
<div class="app">
<nav>
 <button class="new" id="newBtn">+ New</button>
 <button data-tab="mail" class="on">Inbox <span class="n" id="n-mail"></span></button>
 <button data-tab="sms">Messages <span class="n" id="n-sms"></span></button>
 <button data-tab="files">Drive <span class="n" id="n-files"></span></button>
 <button class="reset" id="reset">Remove items I added</button>
</nav>
<section class="list" id="list"></section>
<section class="reader" id="reader"><p class="empty">Pick an item to read it.</p></section>
</div>
<script>
const TOKEN=__TOKEN__,MAILBOX="asha.rao@mail.example",PHONE="+919800000001";
const BASE={mail:`/v1/mail/${MAILBOX}/messages`,sms:`/v1/sms/${encodeURIComponent(PHONE)}/messages`,files:`/v1/cloud/${MAILBOX}/files`};
let tab="mail",cache={},urls=[];
const $=id=>document.getElementById(id);
function el(tag,attrs={},...kids){const e=document.createElement(tag);for(const[k,v]of Object.entries(attrs)){if(k==="class")e.className=v;else if(k.startsWith("on"))e[k]=v;else e.setAttribute(k,v)}for(const c of kids)if(c!=null)e.append(c);return e}
async function api(path,opt={}){const r=await fetch(path,{...opt,headers:{Authorization:"Bearer "+TOKEN,"Content-Type":"application/json"}});
 if(!r.ok){let m=r.status;try{m=(await r.json()).error}catch{}throw new Error(m)}return r}
const json=async(p,o)=>(await api(p,o)).json();
const TZ="Asia/Kolkata";
function when(iso){const d=new Date(iso);if(isNaN(d))return iso;
 const sameYear=d.getFullYear()===new Date().getFullYear();
 return d.toLocaleDateString("en-IN",{day:"numeric",month:"short",timeZone:TZ,...(sameYear?{}:{year:"numeric"})})}
function full(iso){const d=new Date(iso);return isNaN(d)?iso:d.toLocaleString("en-IN",{dateStyle:"medium",timeStyle:"short",timeZone:TZ})}
function kb(n){return n>1048576?(n/1048576).toFixed(1)+" MB":Math.max(1,Math.round(n/1024))+" KB"}
function kindOf(mime){return mime==="application/pdf"?["pdf","PDF"]:mime.startsWith("image/")?["img","IMG"]:["txt","TXT"]}
function freeUrls(){urls.forEach(URL.revokeObjectURL);urls=[]}
function b64blob(b64,mime){const bin=atob(b64),a=new Uint8Array(bin.length);for(let i=0;i<bin.length;i++)a[i]=bin.charCodeAt(i);return new Blob([a],{type:mime})}
function showBlob(blob,mime,name,into){const u=URL.createObjectURL(blob);urls.push(u);into.replaceChildren(el("p",{class:"meta"},name));
 if(mime==="application/pdf")into.append(el("iframe",{class:"preview",src:u,title:name}));
 else if(mime.startsWith("image/"))into.append(el("img",{class:"preview-img",src:u,alt:name}));
 else blob.text().then(t=>into.append(el("pre",{class:"plain"},t)))}
async function loadAll(kind){const key=kind==="files"?"files":"messages",all=[];let off=0;
 while(off!==null){const p=await json(`${BASE[kind]}?offset=${off}&limit=100`);all.push(...p[key]);off=p.next_offset}
 cache[kind]=all;$("n-"+kind).textContent=all.length;return all}
function select(row){document.querySelectorAll(".row.on").forEach(r=>r.classList.remove("on"));row.classList.add("on")}
async function render(){const items=await loadAll(tab),list=$("list");list.replaceChildren();
 if(tab==="files"){const groups={};for(const f of items)(groups[f.folder]??=[]).push(f);
  for(const folder of Object.keys(groups).sort()){list.append(el("div",{class:"folder"},"\u{1F4C1} "+folder));
   for(const f of groups[folder]){const[c,l]=kindOf(f.mime);const row=el("div",{class:"row"+(f.id.startsWith("u")?" added":"")},
     el("div",{class:"filerow"},el("div",{class:"icon "+c},l),el("div",{},el("div",{class:"subj"},f.name,f.id.startsWith("u")?el("span",{class:"tag"},"added"):null),el("div",{class:"snip"},`${when(f.modified)} · ${kb(f.size)}`))));
    row.onclick=()=>{select(row);openFile(f)};list.append(row)}}return}
 for(const m of items){const added=m.id.startsWith("u");let row;
  if(tab==="mail")row=el("div",{class:"row"+(added?" added":"")},
   el("div",{class:"top"},el("span",{class:"from"},m.from.replace(/\s*<.*>/,"")),el("span",{class:"when"},when(m.date))),
   el("div",{class:"subj"},m.subject,added?el("span",{class:"tag"},"added"):null),
   el("div",{class:"snip"},...m.attachments.map(a=>el("span",{class:"clip"},"\u{1F4CE} "+a)),m.attachments.length?null:m.snippet));
  else row=el("div",{class:"row"+(added?" added":"")},el("div",{class:"top"},el("span",{class:"from"},m.sender),el("span",{class:"when"},when(m.date))),el("div",{class:"snip"},m.body));
  row.onclick=()=>{select(row);tab==="mail"?openMail(m.id):openSms(m)};list.append(row)}}
function delButton(kind,id){return id.startsWith("u")?el("p",{},el("button",{class:"btn danger",onclick:async()=>{await api(`${BASE[kind]}/${encodeURIComponent(id)}`,{method:"DELETE"});$("reader").replaceChildren(el("p",{class:"empty"},"Deleted."));render()}},"Delete this item")):null}
async function openMail(id){freeUrls();const m=await json(`${BASE.mail}/${encodeURIComponent(id)}`),r=$("reader"),prev=el("div");
 r.replaceChildren(el("h2",{},m.subject),el("div",{class:"meta"},`From ${m.from}`,el("br"),`To ${m.to} · ${full(m.date)}`));
 if(m.html)r.append(el("iframe",{class:"mailframe",sandbox:"",srcdoc:m.html,title:"Email body"}));else r.append(el("pre",{class:"plain"},m.body));
 if(m.attachments.length){const box=el("div",{class:"atts"});for(const a of m.attachments){const[c,l]=kindOf(a.mime);
  box.append(el("div",{class:"att",onclick:async()=>{const x=await json(`${BASE.mail}/${encodeURIComponent(id)}/attachments/${a.id}`);showBlob(b64blob(x.data_base64,x.mime),x.mime,x.filename,prev);prev.scrollIntoView({behavior:"smooth"})}},
   el("div",{class:"icon "+c},l),el("div",{},a.filename,el("small",{},kb(a.size)))))}r.append(box)}
 r.append(prev,delButton("mail",id))}
function openSms(m){freeUrls();$("reader").replaceChildren(el("h2",{},m.sender),el("div",{class:"meta"},full(m.date)),el("div",{class:"bubble"},m.body),delButton("sms",m.id))}
async function openFile(f){freeUrls();const r=$("reader"),prev=el("div");r.replaceChildren(el("h2",{},f.name),el("div",{class:"meta"},`${f.folder} · modified ${when(f.modified)} · ${kb(f.size)}`),prev,delButton("files",f.id));
 const blob=await (await api(`${BASE.files}/${encodeURIComponent(f.id)}/content`)).blob();showBlob(blob,f.mime,"Preview",prev)}
function readB64(file){return new Promise((ok,no)=>{const fr=new FileReader();fr.onload=()=>ok(String(fr.result).split(",")[1]);fr.onerror=no;fr.readAsDataURL(file)})}
function newForm(){freeUrls();const r=$("reader"),msg=el("span");const f=el("form");
 const field=(name,label,ph,big)=>el("label",{},label,el(big?"textarea":"input",{name,placeholder:ph}));
 if(tab==="mail"){r.replaceChildren(el("h2",{},"New email in Asha's inbox"));
  f.append(field("from","From","SBI <alerts@sbi.example>"),field("subject","Subject","Your SBI fixed deposit receipt"),field("date","Date (optional)","2026-12-12"),field("body","Body","Dear Asha Rao, ...",1),
   el("label",{},"Attachments (optional: PDF, TXT, PNG, JPG; up to 5, 3 MB each)",el("input",{type:"file",name:"files",multiple:"",accept:".pdf,.txt,.png,.jpg,.jpeg"})))}
 else if(tab==="sms"){r.replaceChildren(el("h2",{},"New SMS on Asha's phone"));
  f.append(field("sender","Sender","AX-SBIINB"),field("date","Date (optional)","2026-12-12"),field("body","Message","Your SBI A/c XX1234 is credited with Rs 5,000...",1))}
 else{r.replaceChildren(el("h2",{},"New file in Asha's drive"));
  f.append(field("folder","Folder","Finance/Bank"),el("label",{},"File (PDF, TXT, PNG, JPG; up to 3 MB)",el("input",{type:"file",name:"file",accept:".pdf,.txt,.png,.jpg,.jpeg"})),
   el("p",{class:"meta"},"Or type a text note instead of a file:"),field("name","Name for a text note","Locker_details.txt"),field("content","Text","HDFC Bank locker no. 214, Koramangala...",1))}
 f.append(el("p",{},el("button",{class:"btn",type:"submit"},"Add"),"  ",msg));
 f.onsubmit=async e=>{e.preventDefault();msg.className="";msg.textContent="Adding…";const fd=new FormData(f),body={};
  try{for(const k of["from","subject","date","body","sender","folder","name","content"]){const v=fd.get(k);if(v&&String(v).trim())body[k]=String(v)}
   if(tab==="mail"){body.attachments=[];for(const file of fd.getAll("files"))if(file.size)body.attachments.push({filename:file.name,data_base64:await readB64(file)})}
   if(tab==="files"){const file=fd.get("file");if(file&&file.size){body.name=file.name;body.data_base64=await readB64(file);delete body.content}}
   const res=await json(BASE[tab],{method:"POST",body:JSON.stringify(body)});msg.className="ok";msg.textContent="Added. Scan again in Trove to see if it is kept.";f.reset();await render();
   const row=[...document.querySelectorAll(".row.added")].pop();if(row)select(row);
  }catch(err){msg.className="err";msg.textContent=err.message}};
 r.append(f)}
document.querySelectorAll("nav button[data-tab]").forEach(b=>b.onclick=()=>{tab=b.dataset.tab;document.querySelectorAll("nav button[data-tab]").forEach(n=>n.classList.toggle("on",n===b));
 freeUrls();$("reader").replaceChildren(el("p",{class:"empty"},"Pick an item to read it."));render()});
$("newBtn").onclick=newForm;
$("reset").onclick=async()=>{if(confirm("Remove every item you added? The built-in items stay.")){await api("/v1/reset",{method:"POST"});$("reader").replaceChildren();render()}};
Promise.all(["sms","files"].map(loadAll)).catch(()=>{});
render().catch(e=>$("list").replaceChildren(el("p",{class:"empty err"},e.message)));
</script></body></html>"""
