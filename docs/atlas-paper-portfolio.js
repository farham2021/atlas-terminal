/* Local paper portfolio: no order endpoints, no user-data transmission, no legacy record migration. */
(function(root){
"use strict";
const VENUES=new Set(["OKX_SWAP","BYBIT_LINEAR","GATE_USDT","BINANCE_FAPI"]);
const AUTO="AUTO_PAPER:",MAX_AGE=75*60000,ONE=3600000,FOUR=4*ONE;
const finite=x=>typeof x==="number"&&Number.isFinite(x),pos=x=>finite(x)&&x>0,age=(v,now)=>now-Date.parse(v);
const fresh=(v,now,max)=>finite(age(v,now))&&age(v,now)>=0&&age(v,now)<=max;
function venue(r){if(VENUES.has(r.source))return r.source;if(typeof r.source==="string"&&r.source.startsWith(AUTO)){const v=r.source.split(":")[1];return VENUES.has(v)?v:null}
 const m=String(r.note||"").match(/^RESEARCH_ONLY\s*·\s*(OKX_SWAP|BYBIT_LINEAR|GATE_USDT|BINANCE_FAPI)\s*·/);return m?m[1]:null}
function verified(s,transport,now){return s?.schema==="ATLAS_JEV_V3"&&["OK","PARTIAL"].includes(s.status)&&fresh(s.ts_utc,now,MAX_AGE)&&transport?.status==="VERIFIED"&&/^[a-f0-9]{64}$/.test(transport.sha256||"")&&Date.parse(transport.ts_utc)===Date.parse(s.ts_utc)&&Array.isArray(s.assets)}
function mark(s,symbol,v,now){
 if(!v||!Array.isArray(s?.assets))return null;
 const rows=s.assets.filter(a=>a.symbol===symbol&&a.source===v);if(rows.length!==1)return null;
 const x=rows[0].timeframes?.["1h"];
 if(!x||x.status!=="OK"||x.source!==v||!pos(x.price)||!fresh(x.closed_at,now,MAX_AGE)||Date.parse(x.closed_at)!==Math.floor(now/ONE)*ONE)return null;
 return {price:x.price,at:x.closed_at,venue:v};
}
function metrics(r,q){
 const direction=r.side==="LONG"?1:-1;
 if(r.status==="CLOSED"){
  const gross=direction*(r.exit-r.entry)*r.qty,net=gross-r.cost;
  return {gross,net,cost:r.cost,r:net/r.planned_risk,returnPct:100*net/(r.entry*r.qty),outcome:net>0?"WIN":net<0?"LOSS":"BREAKEVEN"};
 }
 if(!q||!pos(q.price)||Date.parse(q.at)<Date.parse(r.ts))return null;
 const gross=direction*(q.price-r.entry)*r.qty,cost=r.qty*(q.price+r.entry)*r.fee_pct/100,net=gross-cost;
 return {gross,net,cost,r:net/r.planned_risk,returnPct:100*net/(r.entry*r.qty),quote:q};
}
function exitPlan(rows,s,now){
 const exits=[];
 for(const r of rows){
  if(r.type!=="paper"||r.status!=="OPEN"||!String(r.source).startsWith(AUTO))continue;
  const q=mark(s,r.symbol,venue(r),now);
  if(!q||Date.parse(q.at)<=Date.parse(r.ts))continue;
  const long=r.side==="LONG",target=r.tp2??r.tp1,stop=long?q.price<=r.sl:q.price>=r.sl,profit=long?q.price>=target:q.price<=target;
  if(!stop&&!profit)continue;
  const cost=r.qty*(r.entry+q.price)*r.fee_pct/100;
  if(!finite(cost)||cost<0)continue;
  exits.push({id:r.id,price:q.price,cost,paper_close:{method:"OBSERVED_1H_CLOSE",reason:stop?"SL_REFERENCE":r.tp2!==null?"TP2_REFERENCE":"TP1_REFERENCE",observed_at:q.at,venue:q.venue}});
 }
 return exits;
}
function portfolio(rows,s,now){
 let realized=0,openNet=0,cost=0,wins=0,losses=0,flat=0,closed=0,open=0,priced=0;
 for(const r of rows.filter(x=>x.type==="paper")){
  if(r.status==="CLOSED"){const m=metrics(r);realized+=m.net;cost+=m.cost;closed++;if(m.net>0)wins++;else if(m.net<0)losses++;else flat++}
  else {open++;const m=metrics(r,mark(s,r.symbol,venue(r),now));if(m){openNet+=m.net;priced++}}
 }
 return {realized,unrealized:priced===open?openNet:null,pricedSubtotal:openNet,total:priced===open?realized+openNet:null,cost,wins,losses,flat,closed,open,priced,winRate:closed?100*wins/closed:null};
}
function candidate(a,s,now,equity,risk,feePct,mmr){
 if(!a||!VENUES.has(a.source)||!a.paper_only||a.research_mode!=="RESEARCH_ONLY"||a.mtf_aligned!==true||!["LONG","SHORT"].includes(a.side)||!/^[A-Z0-9]{2,20}$/.test(a.symbol||"")||!/^[a-f0-9]{32}$/.test(a.signal_id||""))return null;
 const d=a.timeframes?.["1d"],h4=a.timeframes?.["4h"];
 if(d?.status!=="OK"||d.bars<220||d.ema_period!==200||d.source!==a.source||!fresh(d.closed_at,now,86400000)||h4?.status!=="OK"||h4.source!==a.source||Date.parse(a.candle_closed_at)!==Math.floor(now/FOUR)*FOUR||Date.parse(h4.closed_at)!==Date.parse(a.candle_closed_at))return null;
 const q=mark(s,a.symbol,a.source,now);
 if(!q||![a.entry,a.sl,a.tp1,a.tp2].every(pos)||Math.abs(q.price/a.entry-1)>.0025)return null;
 const entry=q.price,sl=a.sl,tp1=a.tp1,tp2=a.tp2,long=a.side==="LONG";
 if(!(long?sl<entry&&entry<tp1&&tp1<tp2:tp2<tp1&&tp1<entry&&entry<sl))return null;
 const dist=Math.abs(entry-sl),rr=Math.abs(tp2-entry)/dist;if(rr<2)return null;
 const stopRisk=equity*risk/100,qty=stopRisk/dist,fees=qty*(entry+sl)*feePct/100,notional=qty*entry;
 if(![stopRisk,qty,fees,notional].every(finite)||stopRisk+fees>equity*.015+1e-8)return null;
 const k=(mmr+feePct)/100;
 let leverage=0;for(const l of [1,2,3]){const liq=entry*(long?1-1/l:1+1/l)/(long?1-k:1+k);if((long?sl-liq:liq-sl)>=entry*.005&&notional/l+notional*feePct/100<=equity){leverage=l;break}}
 if(!leverage)return null;
 const source=AUTO+a.source+":"+a.signal_id;
 return {rr,at:q.at,record:{type:"paper",symbol:a.symbol,side:a.side,entry,sl,tp1,tp2,equity_usdt:equity,risk_pct:risk,leverage,qty,planned_risk:stopRisk,mmr_pct:mmr,fee_pct:feePct,status:"OPEN",source,note:"AUTO RESEARCH ONLY · "+a.source+" · 1H closed reference "+q.at+" · signal "+a.signal_id+" · simulated fill; not executable live"}};
}
function plan(rows,s,now,{equity=1000,risk=1,feePct=.05,mmr=.5}={}){
 if(!pos(equity)||!finite(risk)||risk<.1||risk>1.5||!finite(feePct)||feePct<0||feePct>1||!finite(mmr)||mmr<0||mmr>10)return {records:[],reason:"INVALID_SETTINGS"};
 const paper=rows.filter(x=>x.type==="paper"),open=paper.filter(x=>x.status==="OPEN"),all=new Set(paper.map(x=>x.source)),symbols=new Set(open.map(x=>x.symbol));
 if(open.some(x=>x.equity_usdt!==equity))return {records:[],reason:"EXISTING_EQUITY_MISMATCH"};
 const capital=equity+paper.filter(x=>x.status==="CLOSED").reduce((z,x)=>z+x.pnl,0);
 if(capital<=equity*.9)return {records:[],reason:"REALIZED_DRAWDOWN_STOP"};
 let used=open.reduce((z,x)=>z+x.planned_risk+x.qty*(x.entry+x.sl)*x.fee_pct/100,0),margin=open.reduce((z,x)=>z+x.qty*x.entry*(1/x.leverage+x.fee_pct/100),0);
 const candidates=s.assets.map(a=>candidate(a,s,now,equity,risk,feePct,mmr)).filter(Boolean).sort((a,b)=>b.rr-a.rr||a.record.symbol.localeCompare(b.record.symbol)),records=[];
 for(const c of candidates){const x=c.record;if(all.has(x.source)||symbols.has(x.symbol))continue;
  const loss=x.planned_risk+x.qty*(x.entry+x.sl)*x.fee_pct/100,need=x.qty*x.entry*(1/x.leverage+x.fee_pct/100);
  if(open.length+records.length>=3||used+loss>Math.min(equity,capital)*.045||loss>Math.min(equity,capital)*.015||margin+need>Math.min(equity,capital))continue;
  used+=loss;margin+=need;symbols.add(x.symbol);all.add(x.source);records.push(x);
 }
 return {records,eligible:candidates.length,reason:records.length?"READY":"WAIT_OR_RISK_LIMIT"};
}
const api={venue,verified,mark,metrics,portfolio,candidate,plan,exitPlan};
if(typeof module==="object"&&module.exports){module.exports=api;return}
const doc=root.document,$=id=>doc.getElementById(id),host=$("atlas-paper-portfolio");if(!host)return;
const fa=()=>doc.documentElement.lang!=="en",t=(a,b)=>fa()?a:b,el=(tag,v,cls)=>{const e=doc.createElement(tag);if(v!==undefined)e.textContent=String(v);if(cls)e.className=cls;return e};
const money=v=>finite(v)?(v>0?"+":"")+v.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2})+" USDT":"—",dec=v=>finite(v)?v.toLocaleString("en-US",{maximumFractionDigits:8}):"—",pct=v=>finite(v)?(v>0?"+":"")+v.toFixed(2)+"%":"—";
const KEY="atlas_paper_scan_enabled_v1";let snap=null,auto=false,busy=false;
try{auto=root.localStorage.getItem(KEY)==="yes"}catch{}
function controls(){const b=$("atlas-paper-auto");b.setAttribute("aria-pressed",String(auto));b.textContent=auto?t("توقف ثبت خودکار","Stop auto paper entry"):t("فعال‌سازی ثبت خودکار آزمایشی","Enable auto paper entry");$("atlas-paper-refresh").textContent=t("به‌روزرسانی PNL","Refresh PNL");$("atlas-paper-scan").textContent=t("اسکن و ثبت فرصت واجد شرایط","Scan & save eligible paper setups");$("atlas-paper-policy").textContent=t("صرفاً محلی، هنگام باز و فعال بودن صفحه؛ همه نمادهای JEV بررسی می‌شوند. حداکثر ۳ معامله باز، سقف ریسک سبد ۴.۵٪ و هر معامله با هزینه تخمینی ۱.۵٪. قیمت مرجع کندل بسته 1H؛ ثبت فرضی، نه اجرای واقعی. خروج خودکار فقط برای معاملات ایجادشده توسط موتور، بر اساس عبور قیمت مرجع کندل بسته‌شده پس از ورود از SL یا هدف نهایی؛ نه اجرای لحظه‌ای. معاملات دستی قبلی محفوظ‌اند. تنظیمات سرمایه و ریسک از ماشین‌حساب خوانده می‌شوند.","Local only while page is active; all JEV symbols scanned. Max 3 open, portfolio risk 4.5%, each including estimated fees ≤1.5%. Closed 1H reference, simulated fill, not execution. Auto exits only for engine-created positions at observed post-entry closed reference beyond SL or final target; not intrabar execution. Legacy manual positions unchanged. Calculator equity/risk settings apply.")}
function render(){
 controls();const now=Date.now(),s=snap&&verified(snap.data,snap.transport,now)?snap.data:null;
 let rows;try{rows=root.AtlasJournal.load()}catch{$("atlas-paper-summary").textContent=t("ژورنال قابل خواندن نیست","Journal unreadable");return}
 const m=portfolio(rows,s,now),summary=$("atlas-paper-summary");summary.replaceChildren();summary.dataset.realized=String(m.realized);summary.dataset.open=String(m.open);summary.dataset.closed=String(m.closed);summary.dataset.priced=String(m.priced);summary.dataset.total=m.total===null?"unknown":String(m.total);
 const items=[[t("PNL تحقق‌یافته خالص","Net realized PNL"),money(m.realized),m.realized],[t("PNL باز تخمینی","Estimated open PNL"),money(m.unrealized),m.unrealized],[t("PNL کل تخمینی","Estimated total PNL"),money(m.total),m.total],[t("هزینه ثبت‌شده معاملات بسته","Recorded closed costs"),money(m.cost),null],[t("باز / بسته","Open / closed"),m.open+" / "+m.closed,null],[t("برد / باخت / سر‌به‌سر","Win / loss / flat"),m.wins+" / "+m.losses+" / "+m.flat,null],[t("نرخ برد","Win rate"),m.winRate===null?"—":m.winRate.toFixed(1)+"%",null]];
 for(const [label,value,n] of items){const d=el("div",undefined,"paper-metric"),v=el("strong",value);v.dir="ltr";if(finite(n))v.dataset.sign=n>0?"positive":n<0?"negative":"flat";d.append(el("small",label),v);summary.append(d)}
 $("atlas-paper-prices").textContent=t("پوشش قیمت باز: ","Open mark coverage: ")+m.priced+"/"+m.open+(m.priced<m.open?t("؛ مجموع کامل نامشخص است. PNL باز بر اساس قیمت مرجع و هزینه فرضی، بدون Funding/لغزش.","; full total unknown. Open PNL uses reference and estimated fees, excludes funding/slippage."):t("؛ قیمت مرجع بسته‌شده 1H، نه قیمت لحظه‌ای. هزینه باز تخمینی است.","; closed 1H reference, not live mark. Open costs estimated."));
 const by=new Map(rows.map(x=>[x.id,x]));
 for(const box of doc.querySelectorAll("[data-paper-detail]")){const r=by.get(box.dataset.paperDetail);if(!r)continue;const q=mark(s,r.symbol,venue(r),now),v=metrics(r,q);box.replaceChildren();
  box.append(el("small",t("حجم: ","Quantity: ")+dec(r.qty)+" · "+t("ریسک ناخالص: ","Gross risk: ")+dec(r.planned_risk)+" USDT"));
  if(!v){box.append(el("p",t("PNL باز نامشخص — قیمت تازه هم‌منبع در دسترس نیست.","Open PNL unknown — no fresh same-venue reference."),"paper-pnl-unknown"));continue}
  const line=el("strong",(r.status==="CLOSED"?t("سود/ضرر خالص ثبت‌شده: ","Recorded net PNL: "):t("PNL باز تخمینی: ","Estimated open PNL: "))+money(v.net)+" · "+pct(v.returnPct));line.dataset.sign=v.net>0?"positive":v.net<0?"negative":"flat";box.append(line);
  box.append(el("small",t("ناخالص: ","Gross: ")+money(v.gross)+" | "+t("هزینه: ","Costs: ")+dec(v.cost)+" USDT | "+v.r.toFixed(2)+" R"));
  if(r.status==="CLOSED")box.append(el("small",t("خروج: ","Exit: ")+dec(r.exit)+" | "+new Date(r.closed_at).toLocaleString(fa()?"fa-IR":"en-GB",{timeZone:"Asia/Tehran"})+" · "+v.outcome));
  if(r.status==="CLOSED"&&r.paper_close)box.append(el("small",t("خروج فرضی؛ هزینه تخمینی بدون فاندینگ/لغزش: ","Simulated exit; estimated fee, no funding/slippage: ")+r.paper_close.reason+" · "+r.paper_close.observed_at));
  if(r.status==="OPEN")box.append(el("small",t("قیمت مرجع: ","Reference: ")+dec(q.price)+" · "+q.venue+" · "+new Date(q.at).toLocaleString(fa()?"fa-IR":"en-GB",{timeZone:"Asia/Tehran"})));
 }
}
function settings(){return {equity:Number($("fEquity").value),risk:Number($("fRisk").value),feePct:Number($("fFee").value),mmr:Number($("fMmr").value)}}
async function refresh(scan=false){
 if(busy)return;busy=true;const out=$("atlas-paper-scan-status");$("atlas-paper-refresh").disabled=$("atlas-paper-scan").disabled=true;
 try{const s=await root.atlasJevState(),transport={...root.atlasJevTransport},now=Date.now();if(!verified(s,transport,now))throw Error("STALE_OR_UNVERIFIED");snap={data:s,transport};
  if(scan){if(!root.navigator.locks)throw Error("LOCAL_LOCK_UNAVAILABLE");
   await root.navigator.locks.request("atlas-paper-auto-v1",{ifAvailable:true},lock=>{
    if(!lock||doc.hidden)throw Error("SCAN_LOCK_OR_PAGE_INACTIVE");
    if(!verified(s,transport,Date.now()))throw Error("STALE_OR_UNVERIFIED");
    const closed=[];if(auto){for(const x of exitPlan(root.AtlasJournal.load(),s,Date.now())){root.AtlasJournal.close(x.id,x.price,x.cost,x.paper_close);closed.push(x.id)}}
    const p=plan(root.AtlasJournal.load(),s,Date.now(),settings());let saved=[];
    for(const x of p.records){root.AtlasJournal.add(x);saved.push(x.symbol)}
    if((saved.length||closed.length)&&typeof root.renderLocalJournal==="function")root.renderLocalJournal();
    out.textContent=t("بررسی نمادها: ","Symbols scanned: ")+s.assets.length+" · "+t("ثبت جدید: ","New paper records: ")+(saved.join(", ")||"0")+" · "+t("خروج خودکار: ","Auto exits: ")+closed.length+" · "+p.reason;
   });
  }else out.textContent=t("قیمت مرجع تازه تأیید شد","Fresh reference validated");
 }catch(e){snap=null;out.textContent=t("عملیات متوقف شد: ","Paused: ")+String(e.message||e)}
 finally{busy=false;$("atlas-paper-refresh").disabled=$("atlas-paper-scan").disabled=false;render()}
}
$("atlas-paper-refresh").onclick=()=>refresh(false);$("atlas-paper-scan").onclick=()=>refresh(true);
$("atlas-paper-auto").onclick=()=>{try{const next=!auto;root.localStorage.setItem(KEY,next?"yes":"no");auto=next;controls();if(auto)refresh(true)}catch{$("atlas-paper-scan-status").textContent="Local storage unavailable"}};
let scheduled=false;function scheduleRender(){if(scheduled)return;scheduled=true;queueMicrotask(()=>{scheduled=false;render()})}
root.addEventListener("atlas-journal-rendered",scheduleRender);new MutationObserver(scheduleRender).observe($("paperOrders"),{childList:true});root.addEventListener("storage",e=>{if(e.key===KEY){auto=e.newValue==="yes";controls()}render()});new MutationObserver(render).observe(doc.documentElement,{attributes:true,attributeFilter:["lang"]});
const visible=()=>!doc.hidden&&!host.closest("section").hidden;
new MutationObserver(()=>{if(visible())refresh(auto)}).observe(host.closest("section"),{attributes:true,attributeFilter:["hidden"]});
doc.addEventListener("visibilitychange",()=>{if(visible())refresh(auto)});
root.setInterval(()=>{if(visible())refresh(auto);else render()},60000);render();host.dataset.ready="true";if(visible())refresh(auto);
})(typeof window==="object"?window:globalThis);
