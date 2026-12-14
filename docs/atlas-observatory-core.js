/* Independent read-only decision policy. No orders, storage, or legacy globals. */
(function(root){
'use strict';
const FEEDS={
 market:{schema:'ATLAS_JEV_V3',branch:'atlas-jev-feed',file:'atlas_state.jev.json',ttl:75*60000,label:'موتور و بازارها'},
 radar:{schema:'ATLAS_FAST_RADAR_V1',branch:'atlas-market-radar',file:'latest.json',ttl:20*60000,label:'رادار سریع'},
 broad:{schema:'ATLAS_SHADOW_V2',branch:'atlas-market-shadow',file:'latest.json',ttl:120*60000,label:'پایش گسترده'},
 news:{schema:'ATLAS_NEWS_INTELLIGENCE_V1',branch:'atlas-news-feed',file:'latest.json',ttl:120*60000,label:'اخبار و اجماع'}
};
const finite=x=>typeof x==='number'&&Number.isFinite(x),positive=x=>finite(x)&&x>0;
const fresh=(t,now,max)=>Number.isFinite(Date.parse(t))&&now-Date.parse(t)>=0&&now-Date.parse(t)<=max;
const stamp=p=>p?.ts_utc||p?.generated_at;
const safeUrl=v=>{try{const u=new URL(v);return u.protocol==='https:'&&!u.username&&!u.password&&(!u.port||u.port==='443')}catch{return false}};
async function verify(envelope,key,cryptoApi=root.crypto){
 const spec=FEEDS[key];
 if(!spec||envelope?.schema!==spec.schema||typeof envelope.payload!=='string'||envelope.payload.length>4000000||!/^[a-f0-9]{64}$/.test(envelope.sha256||''))throw Error('INVALID_ENVELOPE');
 const digest=Array.from(new Uint8Array(await cryptoApi.subtle.digest('SHA-256',new TextEncoder().encode(envelope.payload))),b=>b.toString(16).padStart(2,'0')).join('');
 if(digest!==envelope.sha256)throw Error('HASH_MISMATCH');
 const p=JSON.parse(envelope.payload);
 if(p.schema!==spec.schema||!Number.isFinite(Date.parse(stamp(p))))throw Error('INVALID_SCHEMA');
 const objects=a=>Array.isArray(a)&&a.every(x=>x&&typeof x==='object'&&!Array.isArray(x));
 if(key==='market'&&(!objects(p.assets)||p.assets.length>500||p.tokens_used!==0||p.supabase_reads!==0))throw Error('INVALID_MARKET');
 if(['radar','broad'].includes(key)&&(p.mode!=='SHADOW'||!objects(p.rows)||p.rows.length>200))throw Error('INVALID_RADAR');
 if(key==='news'&&(p.mode!=='RESEARCH_ONLY'||p.execution_authorized!==false||!objects(p.events)||!objects(p.warnings)||p.events.length>400||p.warnings.length>100||!p.health||typeof p.health!=='object'))throw Error('INVALID_NEWS');
 return p;
}
function health(key,p,now=Date.now(),error=null){
 if(error||!p)return {state:'UNAVAILABLE',age:null,reason:error||'NO_DATA'};
 const delta=now-Date.parse(stamp(p)),age=finite(delta)?Math.floor(delta/60000):null;
 if(!finite(delta)||delta<0)return {state:'INVALID',age,reason:'INVALID_CLOCK'};
 if(delta>FEEDS[key].ttl)return {state:'STALE',age,reason:'EXPIRED'};
 if(!['OK','PARTIAL'].includes(p.status))return {state:'UNAVAILABLE',age,reason:p.status||'INVALID_STATUS'};
 if(key==='market'&&!p.assets.length||['radar','broad'].includes(key)&&!p.rows.some(r=>r.status==='OBSERVED'||r.spot_status==='OBSERVED'))return {state:'UNAVAILABLE',age,reason:'EMPTY_COVERAGE'};
 if(key==='news'&&!Object.values(p.health||{}).some(h=>h.status==='NEWS_OK'&&h.fresh_items>0&&fresh(h.last_success,now,FEEDS.news.ttl)))return {state:'UNAVAILABLE',age,reason:'NO_VERIFIED_NEWS'};
 return {state:p.status==='PARTIAL'?'PARTIAL':'OK',age,reason:null};
}
const usable=h=>['OK','PARTIAL'].includes(h?.state);
function scenario(a,p,now=Date.now(),costBps=15){
 const reasons=[];const long=a?.side==='LONG';
 if(!a||!['LONG','SHORT'].includes(a.side))return null;
 if(!usable(health('market',p,now)))reasons.push('فید بازار تازه و قابل استفاده نیست');
 const venue=a.source,allowed=['OKX_SWAP','BYBIT_LINEAR','GATE_USDT','BINANCE_FAPI'];
 if(!allowed.includes(venue)||a.paper_only!==true||a.research_mode!=='RESEARCH_ONLY'||a.mtf_aligned!==true)reasons.push('هویت منبع یا هم‌سویی پژوهشی تأیید نشده');
 const tf=a.timeframes||{},d=tf['1d'],h=tf['1h'],four=tf['4h'];
 if(d?.status!=='OK'||d.bars<220||d.ema_period!==200||d.source!==venue||!fresh(d.closed_at,now,86400000))reasons.push('تاریخچه روزانه کافی و هم‌منبع نیست');
 if(h?.status!=='OK'||h.source!==venue||!fresh(h.closed_at,now,75*60000)||Date.parse(h.closed_at)!==Math.floor(now/3600000)*3600000)reasons.push('آخرین کندل بسته یک‌ساعته در دسترس نیست');
 if(four?.status!=='OK'||four.source!==venue||Date.parse(four.closed_at)!==Math.floor(now/14400000)*14400000||Date.parse(a.candle_closed_at)!==Date.parse(four.closed_at))reasons.push('کندل چهار‌ساعته معتبر نیست');
 const levels=[a.entry,a.sl,a.tp1,a.tp2];let netRR=null;
 if(!levels.every(positive)||!(long?a.sl<a.entry&&a.entry<a.tp1&&a.tp1<a.tp2:a.tp2<a.tp1&&a.tp1<a.entry&&a.entry<a.sl))reasons.push('ترتیب یا مقدار سطوح معتبر نیست');
 else {
  const fee=costBps/10000,loss=Math.abs(a.entry-a.sl)+(a.entry+a.sl)*fee/2,reward=Math.abs(a.tp2-a.entry)-(a.entry+a.tp2)*fee/2;netRR=reward/loss;
  if(!finite(costBps)||costBps<0||costBps>200||netRR<2)reasons.push('نسبت هدف دوم پس از هزینه فرضی کمتر از ۲ است');
 }
 if(!positive(h?.price)||!positive(a.entry)||Math.abs(h.price/a.entry-1)>.0025)reasons.push('قیمت مرجع از ورود فاصله گرفته است');
 const expires=Math.min(Date.parse(stamp(p))+FEEDS.market.ttl,(Math.floor(now/3600000)+1)*3600000,(Math.floor(now/14400000)+1)*14400000);
 return {id:a.signal_id||`${a.symbol}:${venue}:${a.candle_closed_at}`,symbol:String(a.symbol||'?'),side:a.side,venue,at:a.candle_closed_at,expires_at:new Date(expires).toISOString(),state:reasons.length?'BLOCKED':'RESEARCH_SCENARIO',reasons,netRR,levels:reasons.length?null:{entry:a.entry,sl:a.sl,tp1:a.tp1,tp2:a.tp2},costBps,
  evidence:[`روند روزانه: ${a.d1_trend||'نامشخص'}`,`روند چهار‌ساعته: ${a.h4_trend||'نامشخص'}`],
  counter:[`روند یک‌ساعته: ${a.h1_trend||'نامشخص'}`,'قیمت مرجع کندل بسته است؛ عمق قابل اجرا، لغزش واقعی و نتیجه OOS در این کارت تأیید نشده‌اند'],
  condition:'تأیید مجدد قیمت و نقدشوندگی در همان صرافی پیش از هر تصمیم؛ این کارت مجوز ورود نیست',
  invalidation:long?'عبور قیمت از حد ضرر، تغییر شرایط یا انقضای داده':'عبور قیمت از حد ضرر، تغییر شرایط یا انقضای داده'};
}
function newsWarnings(p,now){
 if(!usable(health('news',p,now)))return [];
 return p.warnings.filter(w=>w.execution_authorized===false&&['WATCH','RESEARCH_WARNING'].includes(w.status)&&['BULLISH','BEARISH'].includes(w.direction)&&fresh(w.observed_at,now,FEEDS.news.ttl)&&Array.isArray(w.sources)&&w.sources.length&&w.sources.every(safeUrl)&& (w.status!=='RESEARCH_WARNING'||Math.max(w.independent_bullish||0,w.independent_bearish||0)>=2)).map(w=>({...w,kind:'NEWS',expires_at:new Date(Date.parse(w.observed_at)+FEEDS.news.ttl).toISOString()}));
}
function model(feeds,errors={},now=Date.now(),costBps=15){
 const statuses=Object.fromEntries(Object.keys(FEEDS).map(k=>[k,health(k,feeds[k],now,errors[k])]));
 const p=feeds.market,scenarios=Array.isArray(p?.assets)?p.assets.map(a=>scenario(a,p,now,costBps)).filter(Boolean):[];
 if(errors.market)for(const s of scenarios){s.state='BLOCKED';s.levels=null;s.reasons.push('دریافت جدید فید ناموفق بود')}
 const warnings=errors.news?[]:newsWarnings(feeds.news,now),radar=[];
 if(usable(statuses.radar))for(const r of feeds.radar.rows){if(r.status==='OBSERVED'&&r.candidate?.status==='SHADOW_FAST_CANDIDATE'&&['LONG','SHORT'].includes(r.candidate.direction)&&r.microstructure?.book?.status==='OK'&&r.microstructure?.trade_flow?.status==='OK'&&fresh(r.technical?.closed_at,now,20*60000))radar.push(r)}
 const ready=scenarios.filter(s=>s.state==='RESEARCH_SCENARIO');
 const degraded=Object.values(statuses).some(h=>!usable(h));
 const state=degraded?'DATA_ISSUE':ready.length?'RESEARCH_AVAILABLE':warnings.length||radar.length?'WATCH':'NO_QUALIFIED_OPPORTUNITY';
 return {state,statuses,scenarios,warnings,radar,ready,checked_at:new Date(now).toISOString(),partial:Object.values(statuses).some(h=>h.state==='PARTIAL')};
}
function rewardCost(levels,costBps){if(!levels||![levels.entry,levels.tp1,levels.tp2].every(positive)||!finite(costBps)||costBps<=0)return null;const costPct=costBps/100;return {costPct,tp1NetCost:(100*Math.abs(levels.tp1-levels.entry)/levels.entry-costPct)/costPct,tp2NetCost:(100*Math.abs(levels.tp2-levels.entry)/levels.entry-costPct)/costPct};}
const api={rewardCost,FEEDS,fresh,stamp,safeUrl,verify,health,usable,scenario,newsWarnings,model};
if(typeof module==='object'&&module.exports)module.exports=api;else root.AtlasObservatoryPolicy=api;
})(typeof window==='object'?window:globalThis);
