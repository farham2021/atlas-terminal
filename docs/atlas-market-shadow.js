/* Read-only phase-2 research, loaded only when selected. */
(()=>{
"use strict";
const $=id=>document.getElementById(id);
const panel=$("market-shadow");if(!panel)return;
const URL="https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-market-shadow/latest.json";
const status=$("shadowStatus"),summary=$("shadowSummary"),rows=$("shadowRows"),filter=$("shadowFilter"),refresh=$("shadowRefresh");
let data=null,busy=false;
const en=()=>document.documentElement.lang==="en",t=(a,b)=>en()?b:a;
function n(tag,text){const e=document.createElement(tag);e.textContent=text;return e}
function fmt(v){return typeof v==="number"&&Number.isFinite(v)?v.toLocaleString("en-US",{maximumFractionDigits:4}):"—"}
async function verify(p){
 if(p.schema!=="ATLAS_SHADOW_V2"||typeof p.payload!=="string"||p.payload.length>4000000)throw Error("schema");
 const sha=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(p.payload))),x=>x.toString(16).padStart(2,"0")).join("");
 if(sha!==p.sha256)throw Error("checksum");
 const x=JSON.parse(p.payload),age=Date.now()-Date.parse(x.generated_at);
 if(x.schema!==p.schema||x.mode!=="SHADOW"||!["OK","PARTIAL"].includes(x.status)||!Array.isArray(x.rows)||x.rows.length>150||!Number.isFinite(age)||age< -300000||age>7200000)throw Error("stale or unavailable research");
 if(!x.coverage||!x.regime)throw Error("missing coverage");
 return x;
}
function render(){
 rows.replaceChildren();summary.replaceChildren();
 if(!data)return;
 const x=data,c=x.coverage;
 status.textContent="SHADOW · "+x.status+" | "+x.generated_at+" | "+(x.venue||"—");
 const grid=n("div","");grid.className="grid";
 for(const [label,v] of [[t("پوشش رتبه‌بندی","Ranking coverage"),fmt(c.top100_ranked)+"/100"],[t("کندل معتبر","Observed contracts"),fmt(c.top100_observed)+"/100"],[t("تحلیل عمیق کامل","Complete deep coverage"),fmt(c.deep_complete)+"/"+fmt(c.deep_selected)],[t("رژیم بازار","Market regime"),x.regime.label],[t("هشدار پژوهشی","Shadow warnings"),fmt(c.shadow_warnings)]]){
 const card=n("article","");card.className="card";card.append(n("small",label),n("h3",v));grid.append(card)
 }
 summary.append(grid,n("p",t("فقط پژوهش؛ امتیاز، احتمال موفقیت نیست. حجم و مشتقات وابسته به صرافی‌اند. پوشش ناقص و داده ناموجود به معنی صفر نیست.","Research only; scores are not probabilities. Volume and derivatives are venue-specific. Missing data is not zero.")));
 const table=n("table",""),head=n("tr","");table.style.cssText="width:100%;white-space:nowrap";
 for(const h of ["Rank","Symbol","Venue","Status","1H %","RSI","MACD hist","RVOL","OI Δ %","Funding %","Taker buy %","CVD proxy","Event","V4 direction","V4 score","V4 status"])head.append(n("th",h));table.append(head);
 for(const r of x.rows){
 if(filter.value==="observed"&&r.status!=="OBSERVED"||filter.value==="deep"&&!r.deep||filter.value==="warning"&&r.quant_v2?.status!=="SHADOW_EARLY_WARNING")continue;
 const m=r.technical||{},q=r.quant_v2||{},d=r.deep?.find(y=>y.timeframe==="1h"),e=d?.details||{},tr=n("tr","");
 const pct=v=>typeof v==="number"?fmt(v*100):"—";
 for(const v of [r.rank??"—",r.symbol,r.venue||"—",r.status,fmt(m.change_pct),fmt(m.rsi14),fmt(m.macd_hist),fmt(m.rvol_quote),pct(e.oi_change),pct(e.funding?.rate),pct(e.taker_buy_fraction),fmt(d?.cvd_proxy_24bar_base),e.event||"—",q.direction||"—",fmt(q.score),q.status||"—"])tr.append(n("td",String(v)));
 table.append(tr)
 }
 rows.append(table);
}
async function load(){
 if(busy)return;busy=true;refresh.disabled=true;status.textContent=t("در حال دریافت داده پژوهشی…","Loading research…");
 try{
 const native=window.Capacitor?.isNativePlatform?.()&&window.Capacitor.Plugins?.CapacitorHttp;
 const url=URL+"?v="+Math.floor(Date.now()/30000);
 let p;
 if(native){const r=await native.get({url,headers:{"Cache-Control":"no-cache"},connectTimeout:10000,readTimeout:10000});if(r.status!==200)throw Error("HTTP "+r.status);p=typeof r.data==="string"?JSON.parse(r.data):r.data}
 else{const r=await fetch(url,{cache:"no-store",credentials:"omit",signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error("HTTP "+r.status);p=await r.json()}
 data=await verify(p);render();
 }catch(e){data=null;summary.replaceChildren();rows.replaceChildren();status.textContent="SHADOW UNAVAILABLE — "+String(e.message||e)}
 finally{busy=false;refresh.disabled=false}
}
refresh.onclick=load;filter.onchange=render;
new MutationObserver(()=>{if(!panel.hidden)load()}).observe(panel,{attributes:true,attributeFilter:["hidden"]});
new MutationObserver(()=>{if(!panel.hidden&&data)render()}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
setInterval(()=>{if(!document.hidden&&!panel.hidden)load()},60000);
if(!panel.hidden)load();
})();
