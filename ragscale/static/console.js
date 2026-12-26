"use strict";
const $ = id => document.getElementById(id);
const set = (id, text) => { $(id).textContent = String(text ?? "—"); };
const node = (tag, txt, cls) => { const e = document.createElement(tag); e.textContent = txt ?? ""; if(cls)e.className=cls; return e; };
const usageLabels = {requests:"Requests",answered:"Answered",l1_hits:"L1 exact hits",l2_hits:"L2 semantic hits",embedding_hits:"Embedding cache hits",shard_searches:"Search requests",llm_calls:"LLM requests",llm_failures:"LLM failures"};
let profile="unknown", connected=false, answer="", epoch=0, active=false;
function headers(){return {"Content-Type":"application/json","Authorization":"Bearer "+$("token").value.trim()};}
async function request(path,options={}){
  const r=await fetch(path,{cache:"no-store",...options});
  if(!r.ok){let detail="Request failed ("+r.status+")";try{const body=await r.json();if(typeof body.detail==="string")detail=body.detail;}catch{} throw new Error(detail);}
  return r.json();
}
function setTag(id,text,state=""){set(id,text);$(id).className="tag"+(state?" "+state:"");}
function setHealth(text,kind){set("health-text",text);$("health-dot").className="status-dot "+kind;$("side-dot").className="status-dot "+kind;set("environment-note",text);}
function reset(){
  answer="";$("copy").disabled=true;set("answer","Run a question to view the answer and its supporting evidence.");$("answer").className="answer muted";
  for(const id of ["citations","hits","pipeline"])$(id).replaceChildren();
  for(const id of ["latency","cache","source-count","llm-calls","candidate-count"])set(id,"—");
  setTag("status","Awaiting query");setTag("trace-route","No trace");set("trace","No query trace yet.");set("timings","Timing breakdown is available after a production request.");set("empty","Candidate results appear after retrieval.");set("request-id","No request submitted");set("error","");$("counters").replaceChildren(node("p","Connect to view usage.","muted"));
}
function disconnect(clear=true){
  epoch++;connected=false;active=false;reset();if(clear)$("token").value="";
  set("identity","Not connected");set("identity-sub","Use a workspace token");set("auth-message","");$("disconnect").hidden=true;$("connect").disabled=false;$("run").disabled=false;
}
async function health(){
  try{const h=await request("/health");profile=h.profile||"local-lab";
    const lab=profile==="local-lab";set("environment",lab?"Local evaluation lab":"Production services");set("profile-label",lab?"LOCAL EVALUATION • NO GPU":"PRODUCTION KNOWLEDGE OPERATIONS");set("foot-profile",lab?"Local hash-vector simulation, not a distributed deployment.":"Production API profile; verify dependency readiness.");
    $("mode-box").hidden=!lab;set("token-help",lab?"Local demo credentials available":"Bearer credential");
    try{await request("/ready");setHealth(lab?"Local lab ready":"Dependencies ready","good");}catch{setHealth("Dependencies not ready","bad");}
    if(lab&&!$("token").value&&!connected)$("token").value="acme-demo-token";
  }catch{setHealth("API unreachable","bad");}
}
async function connect(){
  if(!$("token").value.trim()){set("auth-message","Enter a workspace token first.");return false;}
  const current=epoch; $("connect").disabled=true;
  try{const s=await request("/session",{headers:headers()});if(current!==epoch)return false;connected=true;set("identity",s.tenant);set("identity-sub",s.subject+(s.groups?.length?" · "+s.groups.join(", "):""));set("auth-message","Authenticated");$("disconnect").hidden=false;refreshMetrics(current).catch(()=>{});return true;}
  catch(e){if(current===epoch){set("auth-message",e.message);connected=false;}return false;}
  finally{if(current===epoch)$("connect").disabled=false;}
}
function addRow(parent,key,val){const row=node("div","","trace-line");row.append(node("span",key),node("b",String(val??"—")));parent.append(row);}
function render(r){
  const t=r.trace||{};answer=r.answer||"";set("answer",answer||"No response.");$("answer").className="answer";
  setTag("status",r.status,r.status==="answered"?"good":r.status==="partial"?"warn":"bad");
  set("latency",Number.isFinite(r.latency_ms)?r.latency_ms.toFixed(2)+" ms":"—");
  set("cache",t.cache==="miss"?"MISS":t.cache||"—");set("source-count",r.citations?.length||0);set("llm-calls",t.llm_calls??0);
  set("request-id",r.request_id?"Request "+r.request_id.slice(0,12):"Local evaluation request");$("copy").disabled=!answer;
  $("citations").replaceChildren();
  for(const [i,c] of (r.citations||[]).entries()){const e=node("div","","cite");e.append(node("small","["+String(i+1)+"] "+c.source+" · version "+c.version),node("div",c.quote));$("citations").append(e);}
  setTag("trace-route",r.route||"—","good");
  $("pipeline").replaceChildren();
  for(const [label,val,on] of [["Query plan",(t.plan||[]).length+" task(s)",true],["Cache",t.cache||"—",true],["Vector search",String(t.shard_searches??0)+" request(s)",(t.shard_searches??0)>0],["Rerank",t.reranked===undefined?"Local scoring":String(t.reranked)+" candidates",(t.reranked??0)>0],["Verify",r.status,true]]){const e=node("div","","step"+(on?"":" off"));e.append(node("span",label,"step-name"),node("span",val,"step-value"));$("pipeline").append(e);}
  $("trace").replaceChildren();
  for(const [key,val] of [["Route",r.route],["Plan",(t.plan||[]).join(" / ")],["Embedding cache hits",t.embedding_hits],["Generation failures",t.llm_failures],["Index",r.generation||t.generation||"Local index"],["Prompt tokens",t.usage?.prompt_tokens??"Not reported"],["Completion tokens",t.usage?.completion_tokens??"Not reported"]])addRow($("trace"),key,val);
  $("timings").replaceChildren();
  const stages=Object.entries(t.stage_ms||{}).filter(([,v])=>Number.isFinite(v)&&v>=0);
  if(!stages.length)$("timings").append(node("p","Stage breakdown unavailable in this profile; query latency is measured.","muted"));
  else{const total=Math.max(...stages.map(([,v])=>v),1);for(const [k,v] of stages){const row=node("div","","timing-row");const track=node("progress","","timing-bar");track.max=total;track.value=v;track.setAttribute("aria-label",k+" latency");row.append(node("span",k.replaceAll("_"," ")),track,node("span",v.toFixed(2)+" ms","timing-value"));$("timings").append(row);}}
  $("hits").replaceChildren();for(const c of (t.retrieved||[])){const tr=node("tr");for(const val of [c.source,c.version,Number.isFinite(c.score)?c.score.toFixed(4):"—",c.chunk_id])tr.append(node("td",String(val)));$("hits").append(tr);}
  set("candidate-count",(t.retrieved||[]).length+" candidates");
  set("empty",(t.retrieved||[]).length?"":t.cache==="L1"||t.cache==="L2"?"Cached verified response: no new retrieval.":"No candidates returned.");
}
async function refreshMetrics(current=epoch){
  if(!connected)return;
  const data=await request("/metrics",{headers:headers()});if(current!==epoch)return;
  const selected=profile==="local-lab"?$("mode").value:"optimized";const metrics=data[selected]||{};
  $("counters").replaceChildren();for(const [key,label] of Object.entries(usageLabels)){const e=node("div","","usage-item");e.append(node("small",label),node("strong",String(metrics[key]??0)));$("counters").append(e);}
}
async function run(){
  if(active)return;
  if(!$("query").value.trim()){set("error","Enter a question.");return;}
  if(!connected&&!await connect())return;
  const current=epoch;active=true;$("run").disabled=true;set("error","");setTag("status","Retrieving…","warn");$("copy").disabled=true;
  try{const r=await request("/query",{method:"POST",headers:headers(),body:JSON.stringify({query:$("query").value,mode:profile==="local-lab"?$("mode").value:"optimized",k:Number($("k").value),use_cache:!$("bypass").checked})});if(current!==epoch)return;render(r);refreshMetrics(current).catch(()=>{});}
  catch(e){if(current===epoch){setTag("status","Request failed","bad");set("error",e.message);set("answer","No response for this request.");$("citations").replaceChildren();$("hits").replaceChildren();$("pipeline").replaceChildren();set("trace","No trace for failed request.");set("timings","No timing breakdown for failed request.");set("empty","No candidates returned.");set("request-id","Request failed");for(const id of ["latency","cache","source-count","llm-calls","candidate-count"])set(id,"—");answer="";}}
  finally{if(current===epoch){active=false;$("run").disabled=false;}}
}
function count(){set("charcount",$("query").value.length+" / 1500");}
$("run").onclick=run;$("connect").onclick=connect;$("disconnect").onclick=()=>disconnect();$("refresh").onclick=health;$("refresh-metrics").onclick=()=>refreshMetrics().catch(e=>set("auth-message",e.message));
$("mode").onchange=()=>{setTag("route-profile",$("mode").value);refreshMetrics().catch(()=>{});};
$("token").oninput=()=>disconnect(false);
$("query").oninput=count;$("query").onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){e.preventDefault();run();}};
$("copy").onclick=async()=>{try{await navigator.clipboard.writeText(answer);$("copy").textContent="Copied";setTimeout(()=>$("copy").textContent="Copy response",1200);}catch{set("error","Clipboard unavailable; select the answer to copy.");}};
document.querySelectorAll("[data-q]").forEach(b=>b.onclick=()=>{$("query").value=b.dataset.q;count();$("query").focus();});
document.querySelectorAll(".nav-item[href^='#']").forEach(a=>a.onclick=()=>{document.querySelectorAll(".nav-item").forEach(x=>x.classList.remove("active"));a.classList.add("active");});
count();health();
