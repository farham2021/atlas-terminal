/* Presentation only. Never generate prices, orders or synthetic account values. */
(()=>{"use strict";
function ageOk(at,now,ttl){
 const age=now-Date.parse(at);
 return typeof at==='string'&&Number.isFinite(age)&&age>=0&&age<=ttl;
}
function derivativesHealth(d,now){
 if(d?.status!=='OK')return d?.status||'UNAVAILABLE';
 const all=Object.values(d.symbols||{});
 if(!all.length||!['BTC','ETH','SOL'].every(k=>d.symbols[k]?.status==='OK'))return 'INCOMPLETE';
 return all.every(r=>r?.status==='OK'&&Number.isFinite(r.funding_rate_pct)&&Number.isFinite(r.open_interest_usd)&&r.open_interest_usd>0&&
   ageOk(r.funding_observed_at,now,900000)&&ageOk(r.oi_at,now,900000))?'OK':'DELAYED_OR_INVALID';
}
function globalCoverage(u,now){
 const rows=u?.global_top50;
 if(!Array.isArray(rows)||!rows.length||rows.length>50||
   rows.some(r=>!Number.isInteger(r?.global_rank)||r.global_rank<1||r.global_rank>50||typeof r.id!=='string'||!r.id.trim())||
   new Set(rows.map(r=>r.global_rank)).size!==rows.length||new Set(rows.map(r=>r.id)).size!==rows.length)return null;
 return {members:rows.length,fresh:rows.filter(r=>r.price_status==='OBSERVED'&&Number.isFinite(r.price_usd)&&r.price_usd>0&&ageOk(r.price_at,now,3600000)).length};
}
function analyticalCoverage(p,effective,now=Date.now()){
 const fail={state:'PARTIAL',limited:[],reasons:[]};if(!p)return {...fail,state:'UNAVAILABLE'};
 const age=now-Date.parse(p.ts_utc);const required=['USD_IRR','EUR_IRR','AED_IRR','TRY_IRR','USDT_IRR','GOLD18','COIN_EMAMI','COIN_AZADI','COIN_HALF','COIN_QUARTER'];
 const validRows=new Set((effective?.rows||[]).filter(r=>['OBSERVED','COMPUTED'].includes(r.data_class)&&Number.isFinite(r.price_toman)&&r.price_toman>0&&now-Date.parse(r.captured_at)>=0&&now-Date.parse(r.captured_at)<=7200000&&(r.inputs_at||[]).every(t=>/^\d{4}-\d{2}-\d{2}$/.test(t)?now-Date.parse(t)>=0&&now-Date.parse(t)<=5*86400000:now-Date.parse(t)>=0&&now-Date.parse(t)<=7200000)).map(r=>r.covers));
 const fxOK=effective?.effective===10&&required.every(k=>validRows.has(k));
 const reasons=[],limited=[];for(const k of Object.keys(p.errors||{})){
  if(k==='iran_fx'&&fxOK)continue;
  const m=k.match(/^mtf:([A-Z0-9]+):1d$/),row=m&&(p.assets||[]).find(a=>a.symbol===m[1])?.timeframes?.['1d'];
  if(m&&row?.status==='SHORT_HISTORY'&&Number.isInteger(row.bars)&&row.bars>=0&&row.bars<220)limited.push(m[1]);else reasons.push(k);
 }
 if(!Number.isFinite(age)||age<0||age>4500000)reasons.push('STALE_ENGINE');
 if(p.top50?.items?.length!==50)reasons.push('TOP50_INCOMPLETE');
 if(derivativesHealth(p.derivatives,now)!=='OK')reasons.push('DERIVATIVES_UNAVAILABLE');
 for(const symbol of ['BTC','ETH','SOL']){
  const rows=Array.isArray(p.assets)?p.assets.filter(a=>a?.symbol===symbol):[];
  if(rows.length!==1||!rows[0].source||!['1h','4h','1d'].every((tf,i)=>{
    const r=rows[0].timeframes?.[tf],step=[3600000,14400000,86400000][i];
    return r?.status==='OK'&&r.source===rows[0].source&&Date.parse(r.closed_at)===Math.floor(now/step)*step&&
      Date.parse(r.closed_at)<=Date.parse(p.ts_utc)&&(tf!=='1d'||Number.isInteger(r.bars)&&r.bars>=220);
  }))reasons.push('CANDLE_UNVERIFIED_'+symbol);
 }
 if(!fxOK)reasons.push('EFFECTIVE_FX_UNVERIFIED');
 if(!Array.isArray(p.assets)||!p.assets.length)reasons.push('NO_ANALYTICAL_ASSETS');
 if(!['OK','PARTIAL'].includes(p.status)||p.status==='PARTIAL'&&!Object.keys(p.errors||{}).length)reasons.push('UNEXPLAINED_ENGINE_STATUS');
 return {state:reasons.length?'PARTIAL':limited.length?'SYMBOL_LIMITED':'AVAILABLE',limited:[...new Set(limited)],reasons:[...new Set(reasons)]};
}
if(typeof module==='object'&&module.exports){module.exports={analyticalCoverage,derivativesHealth,globalCoverage};return}
const $=id=>document.getElementById(id),root=$("atlas-professional-status"),nav=$("atlas-professional-nav");
if(!root||!nav)return;
const en=()=>document.documentElement.lang==="en",t=(fa,enText)=>en()?enText:fa;
const make=(tag,text,cls)=>{const x=document.createElement(tag);if(text)x.textContent=text;if(cls)x.className=cls;return x};
const links=[["home","home","نمای کلی","Overview"],["markets","crypto","رمزارز","Crypto"],["markets","iran","ایران","Iran"],["home","futures","فیوچرز","Futures"],["ai","market-shadow","رادار","Radar"],["home","auto-lab","آزمایشگاه","Lab"],["ai","operations","سلامت","Health"],["home","portfolio","دفتر محلی","Journal"]];
let expanded=false,observation=null,lastDate=null,lastError="",busy=false;
function open(group,id){const g=document.querySelector('#atlas-primary-nav button[data-group="'+group+'"]');if(!g)return;g.click();const b=document.querySelector('#nav button[data-tab="'+id+'"]');if(b)b.click()}
function theme(){return document.documentElement.dataset.proTheme==="light"?"light":"dark"}
function renderNav(){
 nav.replaceChildren();
 for(const [group,id,fa,eng] of links){const b=make("button",t(fa,eng));b.type="button";b.dataset.proTab=id;b.onclick=()=>open(group,id);nav.append(b)}
 const b=make("button",theme()==="light"?t("تاریک","Dark"):t("روشن","Light"),"pro-theme");b.type="button";b.id="pro-theme-toggle";b.onclick=()=>{document.documentElement.dataset.proTheme=theme()==="light"?"dark":"light";try{localStorage.setItem("atlas-pro-theme",theme())}catch{}renderNav()};nav.append(b);
 if(["atlas-quant-terminal.pages.dev","atlas-terminal-2m7.pages.dev"].includes(location.hostname)){const p=make("div",t("دفتر محلی و اشتراک اعلان وابسته به دامنه هستند. انتقال خودکار داده شخصی انجام نمی‌شود؛ از نسخه قبلی خروجی بگیرید. ","Local journal and push subscriptions are origin-specific; export from the old site before importing. "),"pro-transfer");const a=make("a",t("نسخه قبلی","Previous site"));a.href="https://farham2021.github.io/atlas-terminal/desk/";p.append(a);const transfer=make("button",t("وارد کردن فایل پشتیبان","Import backup"));transfer.type="button";transfer.id="pro-journal-transfer";transfer.onclick=()=>{open("home","portfolio");$("journalImport")?.click()};p.append(document.createTextNode(" · "),transfer);nav.append(p)}
}
const fmtDate=(ms,calendar,withTime)=>new Intl.DateTimeFormat(calendar==="persian"?"fa-IR-u-ca-persian-nu-latn":"en-GB-u-ca-gregory-nu-latn",{timeZone:"Asia/Tehran",year:"numeric",month:"2-digit",day:"2-digit",...(withTime?{hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"}:{})}).format(new Date(ms));
function renderDates(valid){
 const now=Date.now(),today=new Date(now);
 for(const [id,cal] of [["atlas-today-fa","persian"],["atlas-today-en","gregory"]]){const x=$(id);if(x){x.textContent=fmtDate(now,cal,true);x.dateTime=today.toISOString()}}
 $("atlas-today-label").textContent=t("تاریخ و ساعت امروز · تهران","Current date and time · Tehran");
 $("atlas-feed-date-label").textContent=t("زمان تولید آخرین فید تأییدشده · تهران","Last verified snapshot generated · Tehran");
 const ts=lastDate?Date.parse(lastDate):NaN;
 for(const [id,cal] of [["atlas-feed-fa","persian"],["atlas-feed-en","gregory"]]){const x=$(id);if(!x)continue;x.textContent=Number.isFinite(ts)?fmtDate(ts,cal,true):"—";if(Number.isFinite(ts))x.dateTime=new Date(ts).toISOString();else x.removeAttribute("datetime")}
 const status=$("atlas-feed-date-state");status.dataset.level=valid?"ok":"warning";
 status.textContent=valid?t("زمان تولید فید؛ زمان هر قیمت ممکن است متفاوت باشد","Snapshot time; individual quote times may differ"):lastDate?t("آخرین زمان ثبت‌شده؛ داده فعلی تأیید نشده","Last recorded time; current data not verified"):t("در انتظار فید معتبر","Awaiting verified snapshot");
}
function renderJournalCount(){
 const x=$("atlas-journal-count"),button=$("atlas-my-paper");if(!x||!button)return;
 button.textContent=t("مشاهده معاملات من","My saved trades");
 try{const rows=window.AtlasJournal.load().filter(r=>r.type==="paper"),n=rows.filter(r=>r.status==="OPEN").length;
 x.textContent=t("معاملات ذخیره‌شده در همین مرورگر: ","Saved trades in this browser: ")+rows.length+" · "+t("باز: ","Open: ")+n+" · "+t("بسته: ","Closed: ")+(rows.length-n);x.dataset.count=String(rows.length);x.dataset.level=rows.length?"ok":"warning";
 if(!rows.length)x.textContent+=t(" · اگر قبلاً ثبت کرده‌اید، همان اپ/مرورگر یا فایل پشتیبان را بررسی کنید."," · If previously saved, check the original app/browser or backup.");
 }catch{x.textContent=t("ژورنال قابل خواندن نیست؛ از پاک‌سازی حافظه خودداری کنید.","Journal unreadable; do not clear storage.");delete x.dataset.count;x.dataset.level="warning";}
}
$("atlas-my-paper").onclick=()=>{open("home","futures");if(typeof window.renderLocalJournal==="function")window.renderLocalJournal();const h=$("atlas-my-paper-heading");h?.focus({preventScroll:true});h?.scrollIntoView({block:"start",behavior:"auto"})};
window.addEventListener("atlas-journal-rendered",renderJournalCount);
window.addEventListener("storage",renderJournalCount);
window.addEventListener("pageshow",renderJournalCount);
document.addEventListener("visibilitychange",()=>{if(!document.hidden){renderJournalCount();refresh()}});
function stat(key,label,value,level,detail,codes){const el=make("div","","pro-stat");el.dataset.key=key;el.dataset.level=level||"";const v=make("strong",value);if(/^[0-9]/.test(value))v.dir="ltr";el.append(make("small",label),v);if(detail)el.append(make("small",detail,"pro-stat-detail"));if(codes?.length){
  const more=make('details','','pro-stat-detail');
  more.open=expanded;
  more.addEventListener('toggle',()=>{if(more.isConnected)expanded=more.open});
  const text=make('small',codes.join(' · '));text.dir='ltr';
  more.append(make('summary',t('کدهای بررسی','Diagnostic codes')),text);el.append(more);
 }root.append(el)}
function render(){
 root.replaceChildren();const ms=observation?Date.now()-Date.parse(observation.ts_utc):NaN;
 const valid=navigator.onLine!==false&&Number.isFinite(ms)&&ms>=-300000&&ms<=18000000;
 renderDates(valid);renderJournalCount();
 const p=valid?observation:null;
 const age=valid?Math.max(0,Math.floor(ms/60000)):null;
 stat("integrity",t("اعتبار فید موتور","Engine integrity"),valid?t("معتبر","Verified"):t("داده ناموجود","Unavailable"),valid?"ok":"bad",valid?(ms<0||ms>4500000?t("هش معتبر · زمان تحلیل نامعتبر","Hash verified · analysis time invalid"):t("کنترل هش و زمان","Hash and time verified")):"");
 const overlay=window.AtlasV61Public?.snapshot?.(),effective=overlay?.fx,coverage=analyticalCoverage(p,effective);
 const coverageLabel=coverage.state==='AVAILABLE'?t('کانال‌ها معتبر','Channels verified'):coverage.state==='SYMBOL_LIMITED'?t('معتبر · '+coverage.limited.length+' نماد محدود','Verified · '+coverage.limited.length+' limited symbol(s)'):coverage.state==='UNAVAILABLE'?'—':t('نیازمند بررسی','Needs review');
 const reasonLabels={STALE_ENGINE:t('زمان فید تأیید نشد','Check feed time'),DERIVATIVES_UNAVAILABLE:t('مشتقات به‌روز نیست','Check derivatives'),EFFECTIVE_FX_UNVERIFIED:t('نرخ‌های معتبر کافی نیست','Check FX'),TOP50_INCOMPLETE:t('فهرست موتور ناقص است','JEV list incomplete'),'metal:COPPER':t('داده مس تأیید نشد','Copper unavailable')};
 const describe=k=>k.startsWith('CANDLE_UNVERIFIED_')?t('کندل‌های مرجع تأیید نشد','Check reference candles'):k==='top50'?reasonLabels.TOP50_INCOMPLETE:reasonLabels[k]||k;
 const coverageDetail=coverage.state==='SYMBOL_LIMITED'?coverage.limited.join(', ')+' · WAIT · '+t('کمبود سابقه فقط برای همین نماد؛ کامل بودن تحلیل همه ۵۰ دارایی ادعا نمی‌شود.','History restriction applies to these symbols only; not full analytical coverage of all 50 assets.'):[...new Set(coverage.reasons.map(describe))].join(' · ');
 stat('coverage',t('وضعیت کانال‌های تحلیل','Analysis channel status'),coverageLabel,['AVAILABLE','SYMBOL_LIMITED'].includes(coverage.state)?'ok':p?'warning':'',coverageDetail,coverage.reasons);
 const count=p?.top50?.items?.length;
 const missing=p?.top50?.missing_ranks||[];
 const global=globalCoverage(overlay?.universe,Date.now());
 const missingDetail=missing.length?t("رتبه‌های غایب در JEV ","Missing JEV ranks ")+missing.join(", "):"";
 if(global)stat("top50",t("رتبه‌های جهانی","Global Top 50"),global.members+"/50",
   global.fresh===50&&count===50&&!missing.length?"ok":"warning",
   [t("قیمت تازه ","Fresh prices ")+global.fresh+"/50","JEV "+(Number.isInteger(count)?count+"/50":"—"),missingDetail].filter(Boolean).join(" · "));
 else stat("top50","JEV Top 50",Number.isInteger(count)?count+"/50":"—",count===50&&!missing.length?"ok":p?"warning":"",missingDetail);
 const required=["USD_IRR","EUR_IRR","AED_IRR","TRY_IRR","USDT_IRR","GOLD18","COIN_EMAMI","COIN_AZADI","COIN_HALF","COIN_QUARTER"];
 const observed=new Set((p?.iran?.fx||[]).filter(x=>x.derived===false&&ageOk(x.captured_at,Date.now(),7200000)&&Number.isFinite(x.price_toman)&&x.price_toman>0).map(x=>x.symbol));
 const fxCount=p?required.filter(x=>observed.has(x)).length:null;
 const absent=required.filter(x=>!observed.has(x));
 stat("iranfx",effective?t("پوشش مؤثر نرخ‌های ایران","Effective Iran rate coverage"):t("نرخ مستقیم ایران","Direct Iran quotes"),effective?effective.effective+"/10":fxCount!==null?fxCount+"/10":"—",effective?.effective===10?"ok":p?"warning":"",effective?t("مستقیم: ","Direct: ")+effective.direct+"/10 · "+t("محاسباتی معتبر: ","Valid derived: ")+effective.computed+" · V6.1":p&&absent.length?t("فاقد نرخ مستقیم: ","Missing direct quotes: ")+absent.join(", "):"");
 const deriv=p?derivativesHealth(p.derivatives,Date.now()):null;
 stat("derivatives",t("مشتقات","Derivatives"),deriv||"—",deriv==="OK"?"ok":p?"warning":"",deriv==="DELAYED_OR_INVALID"?t("زمان یا مقدار Funding و OI تأیید نشد","Check funding and OI data or age"):"");
 const gram=p?.assets?.find(a=>a.symbol==="GRAM")?.timeframes?.["1d"];
 stat("gram",t("GRAM · تاریخچه روزانه","GRAM · daily history"),gram?.status==="OK"?"OK":gram?.status==="SHORT_HISTORY"?String(gram.bars)+" / 220":gram?.status||"—",gram?.status==="OK"?"ok":p?"warning":"",gram?.status==="SHORT_HISTORY"?t("داده هم‌منبع موجود: "+gram.bars+" روز؛ "+Math.max(0,220-gram.bars)+" کندل معتبر دیگر لازم است؛ معیار EMA200 ثابت","OKX contract since 17 June 2026; "+Math.max(0,220-gram.bars)+" more valid bars needed; EMA200 gate unchanged"):"");
 stat("age",t("سن داده","Snapshot age"),age!==null?age+" min":"—",valid?(ms<0||ms>4500000?"warning":"ok"):"bad",valid?(observation.source||"JEV"):"");
 const left=14400000-Date.now()%14400000;stat("clock",t("تا بسته‌شدن 4H","Next 4H close"),Math.floor(left/3600000)+"h "+String(Math.floor(left/60000)%60).padStart(2,"0")+"m","");
 if(lastError)root.title=lastError;else root.removeAttribute("title");
}
async function refresh(){if(busy)return;busy=true;try{if(typeof window.atlasJevState!=="function")throw Error("JEV transport unavailable");const s=await window.atlasJevState();if(window.atlasJevTransport?.status!=="VERIFIED")throw Error("Transport not verified");lastDate=s.ts_utc;observation={ts_utc:s.ts_utc,status:s.status,source:window.atlasJevTransport?.source,errors:s.errors,top50:s.top50,iran:s.iran,derivatives:s.derivatives,assets:s.assets};lastError=""}catch(e){observation=null;lastError=String(e.message||e)}finally{busy=false;render()}}
try{document.documentElement.dataset.proTheme=localStorage.getItem("atlas-pro-theme")==="light"?"light":"dark"}catch{}
renderNav();render();refresh();
new MutationObserver(()=>{renderNav();render()}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
document.addEventListener("atlas-v61-update",render);
window.addEventListener("offline",()=>{observation=null;render()});window.addEventListener("online",refresh);
setInterval(()=>{if(!document.hidden)refresh()},60000);setInterval(render,15000);
})();
