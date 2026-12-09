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
 for(const [label,v] of [[t("پوشش رتبه‌بندی","Ranking coverage"),fmt(c.top100_ranked)+"/100"],[t("کندل معتبر","Observed contracts"),fmt(c.top100_observed)+"/100"],[t("تحلیل عمیق کامل","Complete deep coverage"),fmt(c.deep_complete)+"/"+fmt(c.deep_selected)],[t("رژیم بازار","Market regime"),x.regime.label],[t("هشدار پژوهشی","Shadow warnings"),fmt(c.shadow_warnings)],[t("نمونه معاملات واقعی","Actual trade samples"),fmt(c.trade_samples)],[t("عمق دفتر سفارش","Depth snapshots"),fmt(c.book_snapshots)],[t("CVD کندل‌های بسته","Closed-window CVD"),fmt(c.cvd_intervals)],[t("پوشش تکمیلی اسپات","Additional spot coverage"),fmt(c.top100_spot_only_observed)]]){
 const card=n("article","");card.className="card";card.append(n("small",label),n("h3",v));grid.append(card)
 }
 summary.append(grid,n("p",t("فقط پژوهش؛ امتیاز، احتمال موفقیت نیست. حجم و مشتقات وابسته به صرافی‌اند. پوشش ناقص و داده ناموجود به معنی صفر نیست.","Research only; scores are not probabilities. Volume and derivatives are venue-specific. Missing data is not zero.")));
 if(x.evaluation){const e=x.evaluation;summary.append(n("p",t("هشدارهای ثبت‌شده برای ارزیابی آینده‌نگر: ","Prospective warnings recorded: ")+fmt(e.events)));for(const [h,m] of Object.entries(e.horizons_hours||{}))summary.append(n("small",h+"H | observed "+fmt(m.observed)+" · pending "+fmt(m.pending)+" · direction hit "+(m.directional_hit_rate==null?"—":fmt(m.directional_hit_rate*100)+"%")+" · cost scenario "+fmt(m.mean_net_cost_scenario_pct)+"%"));}
 const table=n("table",""),head=n("tr","");table.style.cssText="width:100%;white-space:nowrap";
 for(const h of ["Rank","Symbol","Venue","Status","1H %","RSI","MACD hist","RVOL","OI Δ %","Funding %","Taker buy %","CVD proxy","Trade Δ (base)","Depth imbalance","Event","V4 direction","V4 score","V4 status"])head.append(n("th",h));table.append(head);
 for(const r of x.rows){
 if(filter.value==="observed"&&r.status!=="OBSERVED"&&r.spot_status!=="OBSERVED"||filter.value==="deep"&&!r.deep||filter.value==="warning"&&r.quant_v2?.status!=="SHADOW_EARLY_WARNING")continue;
 const m=r.technical||r.spot_technical||{},q=r.quant_v2||{},d=r.deep?.find(y=>y.timeframe==="1h"),e=d?.details||{},tr=n("tr","");
 const pct=v=>typeof v==="number"?fmt(v*100):"—";
 for(const v of [r.rank??"—",r.symbol,r.venue||r.spot_venue||"—",r.spot_status==="OBSERVED"?"SPOT_ONLY":r.status,fmt(m.change_pct),fmt(m.rsi14),fmt(m.macd_hist),fmt(m.rvol_quote),pct(e.oi_change),pct(e.funding?.rate),pct(e.taker_buy_fraction),fmt(d?.cvd_proxy_24bar_base),fmt(r.microstructure?.trade_flow?.signed_volume_base),fmt(r.microstructure?.book?.imbalance),e.event||"—",q.direction||"—",fmt(q.score),q.status||"—"])tr.append(n("td",String(v)));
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
const fastStatus=$("shadowFastStatus"),fastRows=$("shadowFastRows");
let fastBusy=false;
async function loadFast(){
 if(!fastStatus||!fastRows||fastBusy)return;
 fastBusy=true;
 try{
  const url="https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-market-radar/latest.json?v="+Math.floor(Date.now()/30000);
  const native=window.Capacitor?.isNativePlatform?.()&&window.Capacitor.Plugins?.CapacitorHttp;
  let p;if(native){const r=await native.get({url,connectTimeout:10000,readTimeout:10000});if(r.status!==200)throw Error("HTTP "+r.status);p=typeof r.data==="string"?JSON.parse(r.data):r.data}
  else{const r=await fetch(url,{cache:"no-store",credentials:"omit",signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error("HTTP "+r.status);p=await r.json()}
  if(p.schema!=="ATLAS_FAST_RADAR_V1"||typeof p.payload!=="string"||p.payload.length>400000)throw Error("schema");
  const sha=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(p.payload))),x=>x.toString(16).padStart(2,"0")).join("");
  if(sha!==p.sha256)throw Error("checksum");
  const x=JSON.parse(p.payload),age=Date.now()-Date.parse(x.generated_at);
  if(x.schema!==p.schema||x.mode!=="SHADOW"||x.status!=="PARTIAL"||!Array.isArray(x.rows)||x.rows.length>10||!Number.isFinite(age)||age< -300000||age>1200000)throw Error("stale or unavailable");
  fastStatus.textContent="SHADOW · "+x.generated_at+" | "+x.coverage.observed+"/"+x.coverage.targeted+" · "+x.coverage.candidates+" candidates";
  const table=n("table",""),head=n("tr","");table.style.cssText="width:100%;white-space:nowrap";
  for(const h of ["Symbol","Venue","15m %","RSI","RVOL","Trade Δ (base)","Depth imbalance","Status","Direction"])head.append(n("th",h));table.append(head);
  for(const r of x.rows){const m=r.technical||{},tr=n("tr","");for(const v of [r.symbol,r.venue,fmt(m.change_pct),fmt(m.rsi14),fmt(m.rvol_quote),fmt(r.microstructure?.trade_flow?.signed_volume_base),fmt(r.microstructure?.book?.imbalance),r.candidate?.status||r.status,r.candidate?.direction||"—"])tr.append(n("td",String(v)));table.append(tr)}
  fastRows.replaceChildren(table);
 }catch(e){fastRows.replaceChildren();fastStatus.textContent="FAST SHADOW UNAVAILABLE — "+String(e.message||e)}
 finally{fastBusy=false}
}
function refreshAll(){load();loadFast()}
refresh.onclick=refreshAll;filter.onchange=render;
new MutationObserver(()=>{if(!panel.hidden)refreshAll()}).observe(panel,{attributes:true,attributeFilter:["hidden"]});
new MutationObserver(()=>{if(!panel.hidden&&data)render()}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
setInterval(()=>{if(!document.hidden&&!panel.hidden)refreshAll()},60000);
if(!panel.hidden)refreshAll();
})();
