/* Market calendar context only. No orders, no signal generation, no network. */
(function(root){
"use strict";
const DAY=86400000,MIN=60000,NY="America/New_York",CT="America/Chicago",TEH="Asia/Tehran";
const zones=[["Tehran","تهران",TEH],["UTC","UTC","UTC"],["Sydney","سیدنی","Australia/Sydney"],["Tokyo","توکیو","Asia/Tokyo"],["London","لندن","Europe/London"],["New York","نیویورک",NY]];
const defs=[
{id:"sydney",en:"Sydney",fa:"سیدنی",zone:"Australia/Sydney",start:420,end:960,kind:"fx"},
{id:"tokyo",en:"Tokyo",fa:"توکیو",zone:"Asia/Tokyo",start:540,end:1080,kind:"fx"},
{id:"london",en:"London",fa:"لندن",zone:"Europe/London",start:480,end:960,kind:"fx"},
{id:"newyork",en:"New York",fa:"نیویورک",zone:NY,start:480,end:1020,kind:"fx"},
{id:"nyse",en:"NYSE core",fa:"بورس آمریکا · NYSE",zone:NY,start:570,end:960,kind:"nyse"},
{id:"tse",en:"Tehran equities",fa:"بورس تهران",zone:TEH,start:540,end:750,kind:"tse"},
{id:"comex",en:"COMEX GC / SI / HG",fa:"فلزات COMEX · GC/SI/HG",zone:CT,start:1020,end:960,kind:"comex"},
{id:"crypto",en:"Crypto spot/perpetuals",fa:"رمزارز · اسپات/پرپچوال",zone:"UTC",kind:"crypto"}];
const set=s=>new Set(s.split(" "));
const nyseH=set("2026-01-01 2026-01-19 2026-02-16 2026-04-03 2026-05-25 2026-06-19 2026-07-03 2026-09-07 2026-11-26 2026-12-25 2027-01-01 2027-01-18 2027-02-15 2027-03-26 2027-05-31 2027-06-18 2027-07-05 2027-09-06 2027-11-25 2027-12-24 2028-01-17 2028-02-21 2028-04-14 2028-05-29 2028-06-19 2028-07-04 2028-09-04 2028-11-23 2028-12-25");
const nyseEarly=set("2026-11-27 2026-12-24 2027-11-26 2028-07-03 2028-11-24");
const iranH=set("2026-03-21 2026-03-22 2026-03-23 2026-03-24 2026-04-01 2026-04-02 2026-04-14 2026-05-27 2026-06-04 2026-06-05 2026-06-24 2026-06-25 2026-08-04 2026-08-12 2026-08-13 2026-08-21 2026-08-30 2026-11-13 2026-12-23 2027-01-06 2027-01-24 2027-02-11 2027-02-28 2027-03-10 2027-03-11 2027-03-20");
const cmeClosed=set("2026-12-25 2027-01-01");
const cmeEarly=set("2026-12-24");
// Other holiday windows require product-specific exchange confirmation. No assumed hours.
const cmeUnknown=set("2026-01-01 2026-01-02 2026-01-19 2026-02-16 2026-04-02 2026-04-03 2026-05-25 2026-06-18 2026-06-19 2026-07-03 2026-09-07 2026-11-26 2026-11-27 2027-01-18 2027-02-15 2027-03-26 2027-05-31 2027-06-17 2027-06-18 2027-07-05 2027-09-06 2027-11-25 2027-11-26 2027-12-24 2027-12-31");
const fxHoliday=set("01-01 12-25"); // global OTC no universal holiday timetable; mark uncertain, not closed
const cache=new Map();
function parts(ms,zone){
 let f=cache.get(zone);if(!f){f=new Intl.DateTimeFormat("en-CA",{timeZone:zone,calendar:"gregory",numberingSystem:"latn",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});cache.set(zone,f)}
 const p=Object.fromEntries(f.formatToParts(new Date(ms)).filter(x=>x.type!=="literal").map(x=>[x.type,Number(x.value)]));
 return {y:p.year,m:p.month,d:p.day,h:p.hour,min:p.minute,s:p.second};
}
const dayUTC=p=>Date.UTC(p.y,p.m-1,p.d);
const dateStr=d=>new Date(d).toISOString().slice(0,10);
const wd=d=>new Date(d).getUTCDay();
function wall(day,minute,zone){
 const target=day+minute*MIN;let guess=target;
 for(let i=0;i<4;i++){const p=parts(guess,zone);const represented=dayUTC(p)+p.h*3600000+p.min*MIN+p.s*1000;const delta=target-represented;if(!delta)return guess;guess+=delta}
 throw Error("Unresolved local time");
}
function fxWeekWindows(ms){
 const d=dayUTC(parts(ms,NY)),out=[];
 for(let i=-8;i<=10;i++){const x=d+i*DAY;if(wd(x)===0)out.push([wall(x,1020,NY),wall(x+5*DAY,1020,NY)])}
 return out;
}
function calendar(def,d){
 const date=dateStr(d),w=wd(d);
 if(def.kind==="fx"){if(w===0||w===6)return {closed:true};return fxHoliday.has(date.slice(5))?{unknown:true}:{}}
 if(def.kind==="nyse"){if(w===0||w===6)return {closed:true};if(date<"2026-01-01"||date>"2028-12-31")return {unknown:true};return nyseH.has(date)?{closed:true,holiday:true}:nyseEarly.has(date)?{end:780,early:true}:{}}
 if(def.kind==="tse"){if(w===4||w===5)return {closed:true};if(date<"2026-03-21"||date>"2027-03-20")return {unknown:true};return iranH.has(date)?{closed:true,holiday:true}:{}}
 if(def.kind==="comex"){if(w===0||w===6)return {closed:true};if(date<"2026-01-01"||date>"2027-12-31"||cmeUnknown.has(date))return {unknown:true};return cmeClosed.has(date)?{closed:true,holiday:true}:cmeEarly.has(date)?{end:765,early:true}:{}}
 return {};
}
let planKey=null,plan=null;
function windows(ms){
 const key=Math.floor(ms/DAY);if(key===planKey)return plan;
 const weekly=fxWeekWindows(ms),rows={};
 for(const def of defs.filter(x=>x.kind!=="crypto")){
  const d=dayUTC(parts(ms,def.zone)),intervals=[],unknown=[],holidays=[];
  for(let i=-2;i<=10;i++){
   const day=d+i*DAY,cal=calendar(def,day),a=wall(def.kind==="comex"?day-DAY:day,def.start,def.zone),b=wall(day,cal.end??def.end,def.zone);
   if(cal.unknown){unknown.push([a,b]);continue}
   if(cal.closed){if(cal.holiday)holidays.push([wall(day,0,def.zone),wall(day+DAY,0,def.zone)]);continue}
   if(def.kind==="fx"){for(const [x,y] of weekly){const start=Math.max(x,a),end=Math.min(y,b);if(end>start)intervals.push({start,end,early:false})}}
   else intervals.push({start:a,end:b,early:!!cal.early});
  }
  rows[def.id]={intervals,unknown,holidays};
 }
 planKey=key;plan={rows,weekly};return plan;
}
function state(ms=Date.now()){
 if(!Number.isFinite(ms))throw Error("Invalid time");
 const {rows,weekly}=windows(ms),sessions=defs.map(d=>{
  if(d.kind==="crypto")return {...d,status:"OPEN",next:null,reason:"CONTINUOUS_NOMINAL"};
  const {intervals,unknown,holidays}=rows[d.id];
  const active=intervals.find(x=>x.start<=ms&&ms<x.end),unconfirmed=unknown.some(([a,b])=>a<=ms&&ms<b),holiday=holidays.some(([a,b])=>a<=ms&&ms<b);
  if(unconfirmed)return {...d,status:"UNKNOWN",next:null,reason:"HOLIDAY_HOURS_UNVERIFIED"};
  if(active)return {...d,status:"OPEN",next:active.end,reason:active.early?"EARLY_CLOSE":"SCHEDULE"};
  const next=intervals.find(x=>x.start>ms),earlierUnknown=unknown.some(([a])=>a>ms&&(!next||a<next.start));
  return {...d,status:"CLOSED",next:earlierUnknown?null:next?.start??null,reason:holiday?"HOLIDAY":earlierUnknown?"NEXT_UNVERIFIED":"SCHEDULE"};
 });
 const active=sessions.filter(x=>x.kind==="fx"&&x.status==="OPEN").map(x=>x.id);
 return {asOf:new Date(ms).toISOString(),sessions,fxOpen:weekly.some(([a,b])=>a<=ms&&ms<b),active,overlap:active.length>=2,mode:"CONTEXT_ONLY"};
}
function label(ms){const s=state(ms);return s.active.length?s.active.join("+"):"outside_named_fx_windows"}
function countdown(ms){const sec=Math.max(0,Math.ceil(ms/1000));return String(Math.floor(sec/86400))+"d "+[Math.floor(sec/3600)%24,Math.floor(sec/60)%60,sec%60].map(x=>String(x).padStart(2,"0")).join(":")}
const api={state,parts,wall,label,defs,zones,countdown};
if(typeof module==="object"&&module.exports){module.exports=api;return}
root.AtlasMarketSessions=Object.freeze(api);
const doc=root.document,host=doc?.getElementById("atlas-session-tracker");if(!host)return;
const el=(tag,txt,cls)=>{const e=doc.createElement(tag);if(txt)e.textContent=txt;if(cls)e.className=cls;return e};
const title=el("summary"),clocks=el("div","","session-clocks"),bar=el("p","","session-overlap"),grid=el("div","","session-grid"),foot=el("p","","session-foot");
host.append(title,clocks,bar,grid,foot);let currentLang="",clockEls=[],cardEls=[];
function setup(lang){
 const fa=lang!=="en";title.textContent=fa?"سشن زنده بازار و ساعت جهانی":"Live Market Session Tracker";
 clocks.replaceChildren();grid.replaceChildren();
 clockEls=zones.map(([en,f,zone])=>{const x=el("div","", "session-clock"),v=el("time");v.dir="ltr";x.append(el("small",fa?f:en),v);clocks.append(x);return {zone,v}});
 cardEls=defs.map(d=>{const x=el("div","","session-card"),name=el("strong",fa?d.fa:d.en),status=el("small"),timer=el("span");timer.dir="ltr";x.append(name,status,timer);grid.append(x);return {x,status,timer}});
 foot.textContent=fa?"ساعات برنامه‌ریزی‌شده، نه وضعیت لحظه‌ای صرافی. فارکس: پنجره‌های متعارف OTC؛ تعطیلی کارگزار متفاوت است. NYSE: معاملات عادی؛ ایران: تقویم ۱۴۰۵ (منبع ثانویه)، تعطیلی اضطراری تأیید نمی‌شود. فلزات: قراردادهای اصلی GC/SI/HG، نه محصولات ۲۴/۷. ساعت گوشی مبناست؛ بدون سیگنال صرفاً زمانی.":"Scheduled hours, not live exchange status. FX: indicative OTC windows; broker holidays vary. NYSE core; Iran 1405 public calendar (secondary source), emergency closures unverified. Metals: standard GC/SI/HG, not 24/7 contracts. Device clock; no time-only signals.";
 for(const [name,url] of [["FX","https://www.forex.com/en/trading-guides/forex-market-hours/"],["NYSE","https://www.nyse.com/trade/hours-calendars"],["CME","https://www.cmegroup.com/trading-hours"],["Iran","https://iranmehr.com/fa/persian-calendar/1405/"]]){const a=el("a",name);a.href=url;a.target="_blank";a.rel="noopener noreferrer";foot.append(doc.createTextNode(" · "),a)}
 currentLang=lang;
}
function tick(){
 try{const lang=doc.documentElement.lang,fa=lang!=="en";if(lang!==currentLang)setup(lang);const now=Date.now(),s=state(now);
 for(const {zone,v} of clockEls){const p=parts(now,zone);v.textContent=[p.h,p.min,p.s].map(x=>String(x).padStart(2,"0")).join(":");v.dateTime=new Date(now).toISOString()}
 bar.dataset.overlap=String(s.overlap);bar.textContent=(s.overlap?(fa?"هم‌پوشانی: ":"Overlap: "):s.active.length?(fa?"سشن فعال: ":"Active: "):(fa?"بدون پنجره فعال: ":"No named window: "))+s.active.map(id=>{const d=defs.find(x=>x.id===id);return fa?d.fa:d.en}).join(" + ")+(s.fxOpen?(fa?" · هفته فارکس باز":" · FX week open"):(fa?" · هفته فارکس بسته":" · FX week closed"));
 s.sessions.forEach((a,i)=>{const {x,status,timer}=cardEls[i];x.dataset.status=a.status;status.textContent=a.status==="OPEN"?(fa?"باز طبق برنامه":"Scheduled open"):a.status==="UNKNOWN"?(fa?"تعطیلی/ساعت نامشخص":"Unverified holiday hours"):(a.reason==="HOLIDAY"?(fa?"تعطیل رسمی":"Holiday"):(fa?"بسته":"Closed"));if(a.reason==="EARLY_CLOSE")status.textContent+=fa?" · پایان زودهنگام":" · Early close";timer.textContent=a.next!==null?countdown(a.next-now):a.kind==="crypto"?"24/7":"—";timer.title=a.next!==null?new Date(a.next).toISOString():"";});
 host.dataset.ready="true";
 }catch{host.dataset.ready="false";bar.textContent="Session calendar unavailable / تقویم سشن ناموجود"}
}
tick();root.setInterval(()=>{if(!doc.hidden)tick()},1000);doc.addEventListener("visibilitychange",tick);root.addEventListener("pageshow",tick);
})(typeof window==="object"?window:globalThis);
