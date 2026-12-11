/* Presentation only. Never generate prices, orders or synthetic account values. */
(()=>{"use strict";
const $=id=>document.getElementById(id),root=$("atlas-professional-status"),nav=$("atlas-professional-nav");
if(!root||!nav)return;
const en=()=>document.documentElement.lang==="en",t=(fa,enText)=>en()?enText:fa;
const make=(tag,text,cls)=>{const x=document.createElement(tag);if(text)x.textContent=text;if(cls)x.className=cls;return x};
const links=[["home","home","نمای کلی","Overview"],["markets","crypto","رمزارز","Crypto"],["markets","iran","ایران","Iran"],["home","futures","فیوچرز","Futures"],["ai","market-shadow","رادار","Radar"],["home","auto-lab","آزمایشگاه","Lab"],["ai","operations","سلامت","Health"]];
let observation=null,lastError="",busy=false;
function open(group,id){const g=document.querySelector('#atlas-primary-nav button[data-group="'+group+'"]');if(!g)return;g.click();const b=document.querySelector('#nav button[data-tab="'+id+'"]');if(b)b.click()}
function theme(){return document.documentElement.dataset.proTheme==="light"?"light":"dark"}
function renderNav(){
 nav.replaceChildren();
 for(const [group,id,fa,eng] of links){const b=make("button",t(fa,eng));b.type="button";b.dataset.proTab=id;b.onclick=()=>open(group,id);nav.append(b)}
 const b=make("button",theme()==="light"?t("تاریک","Dark"):t("روشن","Light"),"pro-theme");b.type="button";b.id="pro-theme-toggle";b.onclick=()=>{document.documentElement.dataset.proTheme=theme()==="light"?"dark":"light";try{localStorage.setItem("atlas-pro-theme",theme())}catch{}renderNav()};nav.append(b);
 if(["atlas-quant-terminal.pages.dev","atlas-terminal-2m7.pages.dev"].includes(location.hostname)){const p=make("div",t("دفتر محلی و اشتراک اعلان وابسته به دامنه هستند. انتقال خودکار داده شخصی انجام نمی‌شود؛ از نسخه قبلی خروجی بگیرید. ","Local journal and push subscriptions are origin-specific; export from the old site before importing. "),"pro-transfer");const a=make("a",t("نسخه قبلی","Previous site"));a.href="https://farham2021.github.io/atlas-terminal/desk/";p.append(a);nav.append(p)}
}
function stat(label,value,level){const el=make("div","","pro-stat");el.dataset.level=level||"";el.append(make("small",label),make("strong",value));root.append(el)}
function render(){
 root.replaceChildren();const ms=observation?Date.now()-Date.parse(observation.ts_utc):NaN;
 const valid=navigator.onLine!==false&&Number.isFinite(ms)&&ms>=-300000&&ms<=18000000;
 const state=valid?(observation.status==="PARTIAL"?t("معتبر؛ پوشش ناقص","Verified · partial coverage"):t("فید معتبر","Verified feed")):t("داده ناموجود","Unavailable");
 stat(t("وضعیت موتور","Data engine"),state,valid?(ms>7200000||observation.status!=="OK"?"warning":"ok"):"bad");
 stat(t("سن داده","Snapshot age"),valid?Math.max(0,Math.floor(ms/60000))+" min":"—",valid&&ms>7200000?"warning":"");
 stat(t("منبع داده","Data source"),valid?(observation.source||"JEV"):"—","");
 const left=14400000-Date.now()%14400000;stat(t("تا بسته‌شدن 4H","Next 4H close"),Math.floor(left/3600000)+"h "+String(Math.floor(left/60000)%60).padStart(2,"0")+"m","");
 if(lastError)root.title=lastError;else root.removeAttribute("title");
}
async function refresh(){if(busy)return;busy=true;try{if(typeof window.atlasJevState!=="function")throw Error("JEV transport unavailable");const s=await window.atlasJevState();observation={ts_utc:s.ts_utc,status:s.status,source:window.atlasJevTransport?.source};lastError=""}catch(e){observation=null;lastError=String(e.message||e)}finally{busy=false;render()}}
try{document.documentElement.dataset.proTheme=localStorage.getItem("atlas-pro-theme")==="light"?"light":"dark"}catch{}
renderNav();render();refresh();
new MutationObserver(()=>{renderNav();render()}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
window.addEventListener("offline",()=>{observation=null;render()});window.addEventListener("online",refresh);
setInterval(()=>{if(!document.hidden)refresh()},60000);setInterval(render,15000);
})();
