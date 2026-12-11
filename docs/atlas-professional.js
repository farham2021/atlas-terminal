/* Presentation only. Never generate prices, orders or synthetic account values. */
(()=>{"use strict";
const $=id=>document.getElementById(id),root=$("atlas-professional-status"),nav=$("atlas-professional-nav");
if(!root||!nav)return;
const en=()=>document.documentElement.lang==="en",t=(fa,enText)=>en()?enText:fa;
const make=(tag,text,cls)=>{const x=document.createElement(tag);if(text)x.textContent=text;if(cls)x.className=cls;return x};
const links=[["home","home","نمای کلی","Overview"],["markets","crypto","رمزارز","Crypto"],["markets","iran","ایران","Iran"],["home","futures","فیوچرز","Futures"],["ai","market-shadow","رادار","Radar"],["home","auto-lab","آزمایشگاه","Lab"],["ai","operations","سلامت","Health"],["home","portfolio","دفتر محلی","Journal"]];
let observation=null,lastError="",busy=false;
function open(group,id){const g=document.querySelector('#atlas-primary-nav button[data-group="'+group+'"]');if(!g)return;g.click();const b=document.querySelector('#nav button[data-tab="'+id+'"]');if(b)b.click()}
function theme(){return document.documentElement.dataset.proTheme==="light"?"light":"dark"}
function renderNav(){
 nav.replaceChildren();
 for(const [group,id,fa,eng] of links){const b=make("button",t(fa,eng));b.type="button";b.dataset.proTab=id;b.onclick=()=>open(group,id);nav.append(b)}
 const b=make("button",theme()==="light"?t("تاریک","Dark"):t("روشن","Light"),"pro-theme");b.type="button";b.id="pro-theme-toggle";b.onclick=()=>{document.documentElement.dataset.proTheme=theme()==="light"?"dark":"light";try{localStorage.setItem("atlas-pro-theme",theme())}catch{}renderNav()};nav.append(b);
 if(["atlas-quant-terminal.pages.dev","atlas-terminal-2m7.pages.dev"].includes(location.hostname)){const p=make("div",t("دفتر محلی و اشتراک اعلان وابسته به دامنه هستند. انتقال خودکار داده شخصی انجام نمی‌شود؛ از نسخه قبلی خروجی بگیرید. ","Local journal and push subscriptions are origin-specific; export from the old site before importing. "),"pro-transfer");const a=make("a",t("نسخه قبلی","Previous site"));a.href="https://farham2021.github.io/atlas-terminal/desk/";p.append(a);const transfer=make("button",t("وارد کردن فایل پشتیبان","Import backup"));transfer.type="button";transfer.id="pro-journal-transfer";transfer.onclick=()=>{open("home","portfolio");$("journalImport")?.click()};p.append(document.createTextNode(" · "),transfer);nav.append(p)}
}
function stat(key,label,value,level,detail){const el=make("div","","pro-stat");el.dataset.key=key;el.dataset.level=level||"";el.append(make("small",label),make("strong",value));if(detail)el.append(make("small",detail,"pro-stat-detail"));root.append(el)}
function render(){
 root.replaceChildren();const ms=observation?Date.now()-Date.parse(observation.ts_utc):NaN;
 const valid=navigator.onLine!==false&&Number.isFinite(ms)&&ms>=-300000&&ms<=18000000;
 const p=valid?observation:null;
 const age=valid?Math.max(0,Math.floor(ms/60000)):null;
 stat("integrity",t("اعتبار فید موتور","Engine integrity"),valid?t("معتبر","Verified"):t("داده ناموجود","Unavailable"),valid?"ok":"bad",valid?t("کنترل هش و زمان","Hash and time verified"):"");
 stat("coverage",t("پوشش کلی","Overall coverage"),p?(p.status==="OK"?t("کامل","Complete"):p.status==="PARTIAL"?t("ناقص","Partial"):t("نامشخص","Unknown")):"—",p?.status==="OK"?"ok":p?"warning":"",p?String(Object.keys(p.errors||{}).length)+" "+t("محدودیت ثبت‌شده","reported limitations"):"");
 const count=p?.top50?.items?.length;
 const missing=p?.top50?.missing_ranks||[];
 stat("top50","Crypto Top50",Number.isInteger(count)?count+"/50":"—",count===50?"ok":p?"warning":"",missing.length?t("رتبه‌های غایب: ","Missing ranks: ")+missing.join(", "):"");
 const required=["USD_IRR","EUR_IRR","AED_IRR","TRY_IRR","USDT_IRR","GOLD18","COIN_EMAMI","COIN_AZADI","COIN_HALF","COIN_QUARTER"];
 const missingFx=p?.iran?.fx_missing_market_quotes;
 const fxCount=Array.isArray(missingFx)?required.filter(x=>!missingFx.includes(x)).length:null;
 stat("iranfx",t("نرخ مشاهده‌شده ایران","Iran market quotes"),fxCount!==null?fxCount+"/10":"—",p?.iran?.fx_status==="OK"?"ok":p?"warning":"",p&&p.iran?.fx_status!=="OK"?t("نرخ‌های مرجع و ذاتی، قیمت بازار نیستند","Reference/fair values are not market quotes"):"");
 const deriv=p?.derivatives?.status;
 stat("derivatives",t("مشتقات","Derivatives"),deriv||"—",deriv==="OK"?"ok":p?"warning":"");
 const gram=p?.assets?.find(a=>a.symbol==="GRAM")?.timeframes?.["1d"];
 stat("gram","GRAM · 1D",gram?.status==="OK"?"OK":gram?.status==="SHORT_HISTORY"?String(gram.bars)+" / 220":gram?.status||"—",gram?.status==="OK"?"ok":p?"warning":"",gram?.status==="SHORT_HISTORY"?t("تاریخچه ناکافی برای معیار EMA200؛ بدون تأیید روند","Insufficient EMA200 warm-up; no trend confirmation"):"");
 stat("age",t("سن داده","Snapshot age"),age!==null?age+" min":"—",valid?(ms>7200000?"warning":"ok"):"bad",valid?(observation.source||"JEV"):"");
 const left=14400000-Date.now()%14400000;stat("clock",t("تا بسته‌شدن 4H","Next 4H close"),Math.floor(left/3600000)+"h "+String(Math.floor(left/60000)%60).padStart(2,"0")+"m","");
 if(lastError)root.title=lastError;else root.removeAttribute("title");
}
async function refresh(){if(busy)return;busy=true;try{if(typeof window.atlasJevState!=="function")throw Error("JEV transport unavailable");const s=await window.atlasJevState();observation={ts_utc:s.ts_utc,status:s.status,source:window.atlasJevTransport?.source,errors:s.errors,top50:s.top50,iran:s.iran,derivatives:s.derivatives,assets:s.assets};lastError=""}catch(e){observation=null;lastError=String(e.message||e)}finally{busy=false;render()}}
try{document.documentElement.dataset.proTheme=localStorage.getItem("atlas-pro-theme")==="light"?"light":"dark"}catch{}
renderNav();render();refresh();
new MutationObserver(()=>{renderNav();render()}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
window.addEventListener("offline",()=>{observation=null;render()});window.addEventListener("online",refresh);
setInterval(()=>{if(!document.hidden)refresh()},60000);setInterval(render,15000);
})();
