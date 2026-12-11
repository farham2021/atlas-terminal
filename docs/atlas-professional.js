/* Presentation only. Never generate prices, orders or synthetic account values. */
(()=>{"use strict";
const $=id=>document.getElementById(id),root=$("atlas-professional-status"),nav=$("atlas-professional-nav");
if(!root||!nav)return;
const en=()=>document.documentElement.lang==="en",t=(fa,enText)=>en()?enText:fa;
const make=(tag,text,cls)=>{const x=document.createElement(tag);if(text)x.textContent=text;if(cls)x.className=cls;return x};
const links=[["home","home","نمای کلی","Overview"],["markets","crypto","رمزارز","Crypto"],["markets","iran","ایران","Iran"],["home","futures","فیوچرز","Futures"],["ai","market-shadow","رادار","Radar"],["home","auto-lab","آزمایشگاه","Lab"],["ai","operations","سلامت","Health"],["home","portfolio","دفتر محلی","Journal"]];
let observation=null,lastError="",busy=false;
function remember(s){return s?{ts_utc:s.ts_utc,status:s.status,source:window.atlasJevTransport?.source,errors:s.errors,top50:s.top50,iran:s.iran,derivatives:s.derivatives,assets:s.assets,v6_governance:s.v6_governance,v6_early_warning:s.v6_early_warning,v6_budget:s.v6_budget}:null}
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
 const stale=!!observation&&(observation.status==="STALE"||navigator.onLine===false||ms>18000000);
 const valid=!stale&&navigator.onLine!==false&&Number.isFinite(ms)&&ms>=-300000&&ms<=18000000;
 const p=valid?observation:null;
 const age=(valid||stale)&&Number.isFinite(ms)?Math.max(0,Math.floor(ms/60000)):null;
 stat("integrity",t("اعتبار فید موتور","Engine integrity"),valid?t("معتبر","Verified"):stale?"STALE":t("داده ناموجود","Unavailable"),valid?"ok":"bad",valid?t("کنترل هش و زمان","Hash and time verified"):stale?t("آخرین داده معتبر؛ سیگنال‌ها قفل شده‌اند","Last verified snapshot; signals locked"):"");
 stat("coverage",t("پوشش کلی","Overall coverage"),p?(p.status==="OK"?t("کامل","Complete"):p.status==="PARTIAL"?t("ناقص","Partial"):t("نامشخص","Unknown")):"—",p?.status==="OK"?"ok":p?"warning":"",p?String(Object.keys(p.errors||{}).length)+" "+t("محدودیت ثبت‌شده","reported limitations"):"");
 const count=p?.top50?.items?.length;
 const missing=p?.top50?.missing_ranks||[];
 stat("top50","Crypto Top50",Number.isInteger(count)?count+"/50":"—",count===50?"ok":p?"warning":"",missing.length?t("رتبه‌های غایب: ","Missing ranks: ")+missing.join(", "):"");
 const required=["USD_IRR","EUR_IRR","AED_IRR","TRY_IRR","USDT_IRR","GOLD18","COIN_EMAMI","COIN_AZADI","COIN_HALF","COIN_QUARTER"];
 const quotes=p?.iran?.fx;
 const fxCount=Array.isArray(quotes)?new Set(quotes.filter(x=>required.includes(x.symbol)&&x.derived!==true&&typeof x.source==="string"&&x.source.trim()&&Number.isFinite(x.price_toman)&&x.price_toman>0&&Number.isFinite(Date.parse(x.captured_at))).map(x=>x.symbol)).size:null;
 stat("iranfx",t("نرخ مشاهده‌شده ایران","Iran market quotes"),fxCount!==null?fxCount+"/10":"—",fxCount===10?"ok":p?"warning":"",p&&fxCount!==10?t("نرخ‌های مرجع و ذاتی، قیمت بازار نیستند","Reference/fair values are not market quotes"):"");
 const deriv=p?.derivatives?.status;
 stat("derivatives",t("مشتقات","Derivatives"),deriv||"—",deriv==="OK"?"ok":p?"warning":"");
 const gram=p?.assets?.find(a=>a.symbol==="GRAM")?.timeframes?.["1d"];
 stat("gram","GRAM · 1D",gram?.status==="OK"?"OK":gram?.status==="SHORT_HISTORY"?String(gram.bars)+" / 220":gram?.status||"—",gram?.status==="OK"?"ok":p?"warning":"",gram?.status==="SHORT_HISTORY"?t("تاریخچه ناکافی برای معیار EMA200؛ بدون تأیید روند","Insufficient EMA200 warm-up; no trend confirmation"):"");
 stat("age",t("سن داده","Snapshot age"),age!==null?age+" min":"—",valid?(ms>7200000?"warning":"ok"):"bad",(valid||stale)?(observation.source||"JEV"):"");
 const left=14400000-Date.now()%14400000;stat("clock",t("تا بسته‌شدن 4H","Next 4H close"),Math.floor(left/3600000)+"h "+String(Math.floor(left/60000)%60).padStart(2,"0")+"m","");
 const circuits=window.atlasJevTransport?.circuits||[];
 stat("sources",t("وضعیت منابع","Source recovery"),circuits.length?circuits.map(x=>x.source+" "+x.state).join(" / "):"—",circuits.some(x=>x.state==="OPEN")?"warning":"");
 const blocked=observation?.v6_governance?.blocked_symbols;
 stat("blocked",t("نمادهای مسدود","Blocked symbols"),Array.isArray(blocked)?String(blocked.length):"—",blocked?.length?"warning":"",blocked?.join(", "));
 const warning=p?.v6_early_warning;
 stat("warnings",t("هشدار پژوهشی V6","V6 shadow warnings"),warning?.status==="SHADOW_ONLY"?String(warning.active?.length||0):"—",warning?"warning":"",t("فاقد تأیید OOS؛ بدون ارسال جدید","No OOS approval; no new delivery"));
 const budget=p?.v6_budget;
 stat("budget",t("سهمیه منابع","Resource budget"),budget?.state||"UNKNOWN",budget?.state==="NORMAL"?"ok":"warning",t("در نبود داده مصرف، عملیات اختیاری مسدود است","Optional actions blocked without verified usage"));
 if(lastError)root.title=lastError;else root.removeAttribute("title");
}
async function refresh(){if(busy)return;busy=true;try{if(typeof window.atlasJevState!=="function")throw Error("JEV transport unavailable");const s=await window.atlasJevState();observation=remember(s);lastError=""}catch(e){observation=remember(window.atlasJevLastVerified?.());lastError=String(e.message||e)}finally{busy=false;render()}}
try{document.documentElement.dataset.proTheme=localStorage.getItem("atlas-pro-theme")==="light"?"light":"dark"}catch{}
renderNav();render();refresh();
new MutationObserver(()=>{renderNav();render()}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
window.addEventListener("offline",()=>{observation=remember(window.atlasJevLastVerified?.());render()});window.addEventListener("online",refresh);
setInterval(()=>{if(!document.hidden)refresh()},60000);setInterval(render,15000);
})();
