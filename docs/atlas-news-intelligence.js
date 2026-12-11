/* Independent read-only research panel; public metadata only. */
(function(root){
"use strict";
const SCHEMA="ATLAS_NEWS_INTELLIGENCE_V1",BASE="https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-news-feed/";
const NAMES=["coindesk","cointelegraph","fed","bls","ecb","bea","sec","cryptopanic","newsapi","gdelt","fred","nasdaq","whale_alert","dexscreener","geckoterminal","world_gold_council","cme","usgs","binance","okx","coinbase","codal","tsetmc","cbi","sena"];
const STATES=["NEWS_OK","DATA_ONLY","INDEX_ONLY","STALE","BLOCKED","UNAVAILABLE"];
const EVENTS=["MONETARY_POLICY","ECONOMIC_RELEASE","REGULATORY_NOTICE","EXCHANGE_INCIDENT","MINERALS_UPDATE","IRAN_CENTRAL_BANK_RELEASE","EXCHANGE_NOTICE","LISTING","DELISTING","TRADING_SUSPENSION"];
const age=(t,now)=>now-Date.parse(t);
const validTime=(t,now,max)=>Number.isFinite(age(t,now))&&age(t,now)>=-120000&&age(t,now)<=max;
function safeUrl(v){try{const u=new URL(v);return u.protocol==="https:"&&!u.username&&!u.password&&(!u.port||u.port==="443")&&v.length<=1500}catch{return false}}
async function validate(e,now=Date.now(),c=root.crypto){
 if(e?.schema!==SCHEMA||typeof e.payload!=="string"||e.payload.length>1800000||!/^[a-f0-9]{64}$/.test(e.sha256||""))throw Error("ENVELOPE");
 const digest=Array.from(new Uint8Array(await c.subtle.digest("SHA-256",new TextEncoder().encode(e.payload))),v=>v.toString(16).padStart(2,"0")).join("");
 if(digest!==e.sha256)throw Error("HASH");
 const p=JSON.parse(e.payload);
 if(p.schema!==SCHEMA||p.x!=="DEFERRED"||p.mode!=="RESEARCH_ONLY"||p.execution_authorized!==false||p.source_count!==25||!validTime(p.generated_at,now,7200000)||!["PARTIAL","UNAVAILABLE"].includes(p.status))throw Error("STALE_OR_SCHEMA");
 if(!p.health||Object.keys(p.health).length!==25||!NAMES.every(n=>STATES.includes(p.health[n]?.status)))throw Error("INVENTORY");
 const counts=Object.fromEntries(STATES.map(s=>[s,NAMES.filter(n=>p.health[n].status===s).length]));
 if(STATES.some(s=>counts[s]!==p.counts?.[s]))throw Error("COUNTS");
 for(const n of NAMES){const h=p.health[n];if(!Number.isSafeInteger(h.items)||h.items<0||!Number.isSafeInteger(h.fresh_items)||h.fresh_items<0||h.fresh_items>h.items)throw Error("SOURCE_COUNTS");if(h.status==="NEWS_OK"&&(!h.fresh_items||!validTime(h.last_success,now,7200000)))throw Error("SOURCE_RECEIPT");if(h.status==="DATA_ONLY"&&(!h.items||!validTime(h.last_success,now,7200000)))throw Error("DATA_RECEIPT")}
 if(!Array.isArray(p.events)||p.events.length>400||!Array.isArray(p.warnings)||p.warnings.length>100||p.learning?.weights_changed!==false)throw Error("PAYLOAD");
 for(const e of p.events){if(!NAMES.includes(e.source)||!["NEWS_OK","INDEX_ONLY"].includes(p.health[e.source].status)||!safeUrl(e.url)||!validTime(e.published_at,now,100*86400000)||!["PUBLISHED","INCIDENT_CREATED","INDEXED_NOT_PUBLISHED"].includes(e.clock)||!["NEUTRAL","BULLISH","BEARISH"].includes(e.direction)||e.event&&!EVENTS.includes(e.event))throw Error("EVENT")}
 for(const w of p.warnings){if(w.execution_authorized!==false||!["WATCH","RESEARCH_WARNING"].includes(w.status)||!["NEUTRAL","BULLISH","BEARISH"].includes(w.direction)||!Number.isFinite(w.impact_score)||w.impact_score<0||w.impact_score>100||!validTime(w.observed_at,now,7200000)||!Array.isArray(w.sources)||!w.sources.length||w.sources.some(u=>!safeUrl(u)))throw Error("WARNING");if(w.status==="RESEARCH_WARNING"&&(w.direction==="NEUTRAL"||Math.max(w.independent_bullish,w.independent_bearish)<2))throw Error("CONSENSUS")}
 return p;
}
if(typeof module==="object"&&module.exports){module.exports={validate,NAMES,STATES};return}
const doc=root.document,$=id=>doc.getElementById(id),host=$("atlas-news-intelligence");if(!host)return;
const fa=()=>doc.documentElement.lang!=="en",t=(a,b)=>fa()?a:b,el=(tag,text,cls)=>{const x=doc.createElement(tag);if(text!==undefined)x.textContent=String(text);if(cls)x.className=cls;return x};
const label={NEWS_OK:["خبر معتبر","News validated"],DATA_ONLY:["داده بازار؛ نه خبر","Data only"],INDEX_ONLY:["فهرست خبر؛ زمان انتشار تأیید نشده","Indexed only"],STALE:["قدیمی","Stale"],BLOCKED:["مسدود","Blocked"],UNAVAILABLE:["ناموجود","Unavailable"]};
const events={MONETARY_POLICY:["سیاست پولی","Monetary policy"],ECONOMIC_RELEASE:["انتشار داده اقتصادی","Economic release"],REGULATORY_NOTICE:["اطلاعیه مقرراتی","Regulatory notice"],EXCHANGE_INCIDENT:["رخداد عملیاتی صرافی","Exchange incident"],MINERALS_UPDATE:["اطلاعیه مواد معدنی","Minerals update"],IRAN_CENTRAL_BANK_RELEASE:["اطلاعیه بانک مرکزی","Iran central bank release"],EXCHANGE_NOTICE:["اطلاعیه بازار","Exchange notice"],LISTING:["اعلان لیست‌شدن","Listing announcement"],DELISTING:["اعلان حذف نماد","Delisting announcement"],TRADING_SUSPENSION:["تعلیق معاملات","Trading suspension"]};
const time=v=>new Intl.DateTimeFormat(fa()?"fa-IR-u-ca-persian-nu-latn":"en-GB",{timeZone:"Asia/Tehran",dateStyle:"medium",timeStyle:"short"}).format(new Date(v));
let last=null,delivery=null,busy=false;
function link(url,txt){const a=el("a",txt);a.href=url;a.target="_blank";a.rel="noopener noreferrer";return a}
function clear(){for(const k of ["agents","warnings","learning","delivery","health","events"])$("atlas-news-intelligence-"+k).replaceChildren()}
function render(){
 clear();const s=$("atlas-news-intelligence-status");host.dataset.status="UNAVAILABLE";
 $("atlas-news-intelligence-health-label").textContent=t("سلامت ۲۵ منبع","25 source health");
 $("atlas-news-intelligence-events-label").textContent=t("خبرهای دارای لینک منبع","Source-linked news");
 $("atlas-news-intelligence-refresh").textContent=t("بروزرسانی منابع","Refresh sources");
 if(!last||!validTime(last.generated_at,Date.now(),7200000)){s.textContent=t("فید تازه و معتبر در دسترس نیست؛ هیچ هشدار ساختگی نمایش داده نمی‌شود.","Fresh verified feed unavailable; no synthetic warning.");return}
 const p=last;host.dataset.status=p.status;host.dataset.generatedAt=p.generated_at;
 s.textContent=t("فید پژوهشی · پوشش ناقص · خبر معتبر: ","Research feed · partial coverage · validated news: ")+p.counts.NEWS_OK+"/25 · "+t("داده بازار: ","Data only: ")+p.counts.DATA_ONLY+" · "+time(p.generated_at)+" · X DEFERRED";
 const agents=$("atlas-news-intelligence-agents");if(p.universe)agents.append(el("span",t("دامنه بازار: ","Market universe: ")+JSON.stringify(p.universe),"news-chip"));for(const [name,a] of Object.entries(p.agents||{})){agents.append(el("span",name+" · "+a.verified_news+"/"+a.sources+" news","news-chip"))}
 const wbox=$("atlas-news-intelligence-warnings");wbox.append(el("h3",t("هشدار و اجماع خبری","News consensus and warnings")));
 if(!p.warnings.length)wbox.append(el("p",t("هیچ هشدار دارای اجماع خبری کافی ثبت نشده است. این به معنی نبود ریسک نیست.","No warning with sufficient independent news consensus. This does not imply absence of risk.")));
 for(const w of p.warnings){const d=el("div","","news-row");d.append(el("strong",w.symbol+" · "+w.status+" · "+w.direction),el("small",w.trigger+" · "+t("امتیاز شواهد، نه احتمال: ","Evidence score, not probability: ")+w.impact_score+" · "+time(w.observed_at)));for(const url of w.sources)d.append(link(url,t("منبع","Source")));wbox.append(d)}
 const l=p.learning;$("atlas-news-intelligence-learning").append(el("p",t("Self-Learning پژوهشی · نمونه ارزیابی‌شده: ","Observation-only learning · evaluated: ")+l.evaluated+" · "+t("در انتظار: ","Pending: ")+l.pending+" · "+t("وزن‌ها قفل؛ OOS تأیید نشده","Weights locked; OOS unapproved")));
 const d=$("atlas-news-intelligence-delivery");d.append(el("p",t("تحویل اعلان خبری: ","News delivery: ")+(["telegram","ntfy"].map(k=>k+" "+(delivery?.channels?.[k]?.status||"UNVERIFIED")+(delivery?.channels?.[k]?.last_receipt?" · API receipt":"")).join(" · "))));
 const health=$("atlas-news-intelligence-health");for(const name of NAMES){const h=p.health[name],row=el("div","","news-row");row.dataset.source=name;row.dataset.status=h.status;row.append(el("strong",name+" · "+label[h.status][fa()?0:1]),el("small",h.items+" "+t("رکورد","records")+" · "+h.fresh_items+" "+t("تازه","fresh")+" · "+(h.latest?time(h.latest):h.reason||"—")));health.append(row)}
 const list=$("atlas-news-intelligence-events");for(const e of p.events.slice().sort((a,b)=>Date.parse(b.published_at)-Date.parse(a.published_at))){const row=el("div","","news-row");row.append(el("strong",e.source+" · "+(events[e.event]?.[fa()?0:1]||e.category)),el("small",time(e.published_at)+" · "+e.clock+" · "+e.direction+(Number.isFinite(e.impact_score)?" · "+t("اولویت: ","Priority: ")+e.impact_score:"")),link(e.url,t("مشاهده منبع","Open original source")));list.append(row)}
 }
async function refresh(){
 if(busy)return;busy=true;$("atlas-news-intelligence-refresh").disabled=true;
 try{const r=await fetch(BASE+"latest.json",{cache:"no-store",credentials:"omit",redirect:"error",signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error("HTTP");const raw=await r.text();if(raw.length>2000000)throw Error("SIZE");const p=await validate(JSON.parse(raw));if(last&&Date.parse(p.generated_at)<Date.parse(last.generated_at))throw Error("ROLLBACK");last=p;
 try{const a=await fetch(BASE+"delivery.json",{cache:"no-store",credentials:"omit",redirect:"error",signal:AbortSignal.timeout(5000)});const z=await a.json();const allowed=["API_ACKNOWLEDGED","NOT_CONFIGURED","NO_NEW_WARNINGS","REJECTED","UNCONFIRMED"];if(a.ok&&z.schema==="ATLAS_NEWS_DELIVERY_V1"&&validTime(z.generated_at,Date.now(),7200000)&&["telegram","ntfy"].every(k=>allowed.includes(z.channels?.[k]?.status)))delivery=z;else delivery=null}catch{delivery=null}
 }catch{last=null;delivery=null}
 finally{busy=false;$("atlas-news-intelligence-refresh").disabled=false;render()}
}
$("atlas-news-intelligence-refresh").onclick=refresh;
const observer=new MutationObserver(()=>{if(!host.closest("section").hidden)refresh()});observer.observe(host.closest("section"),{attributes:true,attributeFilter:["hidden"]});
new MutationObserver(render).observe(doc.documentElement,{attributes:true,attributeFilter:["lang"]});
root.setInterval(()=>{if(!host.closest("section").hidden&&!doc.hidden)refresh()},60000);
render();if(!host.closest("section").hidden)refresh();
})(typeof window==="object"?window:globalThis);
