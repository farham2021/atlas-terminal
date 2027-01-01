/* Additive public research UI; no account, journal migration, order, or production parameter write. */
(function(root){'use strict';
const SCHEMA='ATLAS_V61_V1',BASE='https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-v61-feed/latest.json';
const SOURCE_LINKS={TradingView:'https://www.tradingview.com/chart/',CoinMarketCap:'https://coinmarketcap.com/',CoinGecko:'https://www.coingecko.com/',CoinGlass:'https://www.coinglass.com/',TradingSignals:'https://tradingsignals.app/',FreeCryptoSignals:'https://cryptet.com/en/',TradingSignal:'https://tradingsignal.io/',OKX:'https://www.okx.com/markets/prices',Binance:'https://www.binance.com/en/markets/overview',DexScreener:'https://dexscreener.com/',GeckoTerminal:'https://www.geckoterminal.com/'};
const pos=v=>typeof v==='number'&&Number.isFinite(v)&&v>0;
function boundary(value,tf){const d=new Date(value);if(tf==='1M')return Date.UTC(d.getUTCFullYear(),d.getUTCMonth(),1);if(tf==='1W'){d.setUTCHours(0,0,0,0);d.setUTCDate(d.getUTCDate()-(d.getUTCDay()+6)%7);return +d}const step={'15M':900000,'1H':3600000,'4H':14400000,'1D':86400000}[tf];return Math.floor(+d/step)*step}
function fresh(p,now=Date.now()){const age=now-Date.parse(p?.generated_at);return Number.isFinite(age)&&age>=0&&age<=1800000}
function usableTf(t,now=Date.now()){return t?.status==='OK'&&(!t.indicator_audit||t.indicator_audit.status==='PASS')&&Date.parse(t.closed_at)===boundary(now,t.timeframe)}
async function validate(e,now=Date.now(),crypto=root.crypto,previous,{allowStale=false}={}){
 if(e?.schema!==SCHEMA||typeof e.payload!=='string'||e.payload.length>15000000||!/^[a-f0-9]{64}$/.test(e.sha256||''))throw Error('ENVELOPE');
 const h=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(e.payload))),x=>x.toString(16).padStart(2,'0')).join('');if(h!==e.sha256)throw Error('HASH');const p=JSON.parse(e.payload);
 if(p.schema!==SCHEMA||p.execution_authorized!==false||p.mode!=='RESEARCH_AND_FORWARD_PAPER_ONLY'||p.policy?.daily_min_bars!==220||!Number.isFinite(p.policy?.rr_min)||p.policy.rr_min<2||p.policy?.production_parameter_changes!==false||(!allowStale&&!fresh(p,now)||!Number.isFinite(Date.parse(p.generated_at))||Date.parse(p.generated_at)>now)||!Array.isArray(p.diagnostics)||!Array.isArray(p.mtf)||p.forward?.kind!=='FORWARD_PAPER'||!Array.isArray(p.forward.records)||p.learning?.production_parameters_changed!==false)throw Error('POLICY_OR_STALE');
 if(previous&&(Date.parse(p.generated_at)<Date.parse(previous.generated_at)||Date.parse(p.generated_at)===Date.parse(previous.generated_at)&&e.sha256!==previous._hash))throw Error('ROLLBACK_OR_CONFLICT');p._hash=e.sha256;return p;
}
function formatNumber(v){if(typeof v!=='number'||!Number.isFinite(v))return 'ناموجود';const a=Math.abs(v);if(a>0&&a<1e-12)return v.toExponential(6);return v.toLocaleString('en-US',a>0&&a<1e-5?{maximumSignificantDigits:8,useGrouping:false}:{maximumFractionDigits:5})}
function indicatorAuditSummary(t){const a=t?.indicator_audit;if(!a)return {status:'NOT_CHECKED'};const {frozen_evidence,...summary}=a;return summary}
const MIRROR='https://cdn.jsdelivr.net/gh/farham2021/atlas-terminal@atlas-v61-feed/latest.json';
const FX_KEYS=new Set(['USD_IRR','EUR_IRR','AED_IRR','TRY_IRR','USDT_IRR','GOLD18','COIN_EMAMI','COIN_AZADI','COIN_HALF','COIN_QUARTER']);
function within(at,now,seconds){
 const delta=now-Date.parse(at);
 return typeof at==='string'&&/(Z|[+-]\d\d:\d\d)$/.test(at)&&Number.isFinite(delta)&&delta>=0&&delta<=seconds*1000;
}
function fxInputOk(t,now){
 if(!/^\d{4}-\d{2}-\d{2}$/.test(t))return within(t,now,7200);
 const day=Date.parse(t);
 return Number.isFinite(day)&&new Date(day).toISOString().slice(0,10)===t&&day<=now&&boundary(now,'1D')-day<=4*86400000;
}
function derivativeView(row,now,live,published){
 if(row.market!=='PERPETUAL')return {status:'NOT_APPLICABLE_TO_SPOT'};
 const d={...row.derivatives};
 let count=0;
 for(const [key,field,at] of [['funding','funding_rate_pct','funding_observed_at'],['open_interest','open_interest_usd','oi_at']]){
  const status=key+'_status';
  const typed=Number.isFinite(d[field])&&(key==='funding'||d[field]>0);
  const identified=typeof d.source==='string'&&!!d.source&&typeof d.instrument==='string'&&!!d.instrument;
  if(live&&typed&&identified&&d[status]==='FRESH'&&within(d[at],now,900)&&Date.parse(d[at])<=Date.parse(published))count++;
  else {d[field]=null;d[status]=d[status]==='STALE'||d[status]==='FRESH'&&typed&&identified&&Date.parse(d[at])<=Date.parse(published)?'STALE':'INVALID'}
 }
 d.status=['UNAVAILABLE','PARTIAL','AVAILABLE'][count];
 return d;
}
// Compute an expiring display copy. Never mutate the verified envelope or its watermark.
const REQUIRED_CHECKS=['daily_220','current_4h','current_1h','rr_after_cost','rr_gross','snapshot_fresh','canonical_research','side','entry_distance','alignment','geometry','reference_rr','reference_clock','unique_asset'];
function rrEvidence(r,floor){
 return Number.isFinite(floor)&&floor>=2&&
  [[r.rr_gross,r.rr_net_scenario],[r.reference_rr_gross,r.reference_rr_net]]
   .every(([gross,net])=>pos(gross)&&pos(net)&&gross>=net&&net>=floor);
}
function distanceOnly(p,diagnostics,now,sourceCurrent){
 const floor=p.policy?.rr_min;
 if(!sourceCurrent||p.execution_authorized!==false||p.policy?.daily_min_bars!==220||
    p.policy?.production_parameter_changes!==false||!Number.isFinite(floor)||floor<2)return [];
 const counts=new Map();
 for(const r of diagnostics)counts.set(r.symbol,(counts.get(r.symbol)||0)+1);
 const single=a=>Array.isArray(a)&&a.length===1&&a[0]==='entry_distance';
 return diagnostics.filter(r=>{
  const checks=r.checks||{};
  return typeof r.symbol==='string'&&r.symbol.length>0&&counts.get(r.symbol)===1&&
   r.state==='WAIT'&&r.execution_authorized===false&&single(r.reasons)&&single(r.remaining)&&
   Number.isFinite(r.reference_price)&&r.reference_price>0&&Number.isFinite(r.entry_distance_pct)&&r.entry_distance_pct>.25&&
   Date.parse(r.source_at)===Date.parse(p.health.market.at)&&Date.parse(r.reference_at)===boundary(now,'1H')&&
   rrEvidence(r,floor)&&
   REQUIRED_CHECKS.every(k=>Object.hasOwn(checks,k))&&Object.entries(checks).every(([k,v])=>v===(k!=='entry_distance'));
 }).sort((a,b)=>a.entry_distance_pct-b.entry_distance_pct||(a.symbol<b.symbol?-1:1)).slice(0,20);
}
function realizedBreakdown(f){
 const m=f?.metrics,rows=f?.records;
 if(m?.reconciliation!=='PASS'||!Number.isFinite(m.realized_pnl)||!Array.isArray(rows)||f.kind!=='FORWARD_PAPER')return null;
 let closed=0,partial=0,nClosed=0,nOpen=0;
 const seen=new Set();
 for(const row of rows){
  if(row.kind!==f.kind||!row.id||seen.has(row.id)||!Number.isFinite(row.realized_pnl))return null;
  seen.add(row.id);
  if(row.status==='CLOSED'){nClosed++;closed+=row.realized_pnl}
  else if(row.status==='OPEN'){nOpen++;partial+=row.realized_pnl}
  else if(!['CANCELLED','EXPIRED'].includes(row.status)||row.realized_pnl!==0)return null;
 }
 if(nClosed!==m.closed||nOpen!==m.open||!Number.isFinite(closed+partial)||Math.abs(closed+partial-m.realized_pnl)>1e-7)return null;
 return {closed,partial};
}
function marketClocks(rows,at,now){
 const selected=rows.filter(r=>['BTC','ETH','SOL'].includes(r.symbol));
 return selected.length===3&&new Set(selected.map(r=>r.symbol)).size===3&&selected.every(r=>
  Date.parse(r.source_at)===Date.parse(at)&&Date.parse(r.reference_at)===boundary(now,'1H')&&
  pos(r.reference_price)&&['unique_asset','reference_clock','daily_220','current_1h','current_4h'].every(k=>r.checks?.[k]===true));
}
function observedRadar(p,now){
 const h=p.health?.radar,r=p.fast_radar,close=boundary(now,'15M');
 if(h?.status!=='VERIFIED'||!within(h.at,now,1200)||r?.execution_authorized!==false||
    r.mode!=='SHADOW_OBSERVATION_ONLY'||Date.parse(r.generated_at)!==Date.parse(h.at)||
    Date.parse(r.checked_at)!==Date.parse(p.generated_at)||Date.parse(h.at)>Date.parse(p.generated_at)||
    Date.parse(r.expected_close)!==close||Date.parse(h.at)<close||!Array.isArray(r.rows)||
    !Number.isInteger(r.observed)||!Number.isInteger(r.targeted)||!r.rows.length||
    r.rows.length>r.observed||r.observed>r.targeted||r.targeted>10||
    r.status!==(r.rows.length===r.targeted?'CURRENT':'PARTIAL'))return [];
 const ids=new Set();
 for(const row of r.rows){
  if(!pos(row?.close)||Date.parse(row.closed_at)!==close)return [];
  const key=[row.symbol,row.venue,row.contract],id=JSON.stringify(key);
  if(!key.every(v=>typeof v==='string'&&v.trim()&&v.trim().length<=60)||ids.has(id))return [];
  ids.add(id);
 }
 return r.rows;
}
function currentView(p,now=Date.now(),cached=false){
 const live=!cached&&fresh(p,now),published=Date.parse(p.generated_at),u={...p.universe},fx={...p.fx};
 const accepted=new Set(),direct=new Set();
 fx.rows=(fx.rows||[]).map(r=>{
  if(!['OBSERVED','COMPUTED'].includes(r.data_class))return r;
  if(!pos(r.price_toman))return {...r,data_class:'INVALID'};
  const inputs=r.inputs_at===undefined?[]:r.inputs_at;
  if(!live||!Array.isArray(inputs)||![published,now].every(at=>within(r.captured_at,at,7200)&&inputs.every(t=>fxInputOk(t,at))))
    return {...r,data_class:'STALE'};
  if(FX_KEYS.has(r.covers)){accepted.add(r.covers);if(r.data_class==='OBSERVED')direct.add(r.covers)}
  return r;
 });
 fx.effective=accepted.size;fx.direct=direct.size;fx.computed=accepted.size-direct.size;
 fx.missing=[...FX_KEYS].filter(k=>!accepted.has(k));
 const market=p.health?.market;
 const sourceCurrent=live&&market?.status==='VERIFIED'&&within(market.at,now,4500)&&Date.parse(market.at)>=boundary(now,'1H')&&Date.parse(market.at)<=Date.parse(p.generated_at);
 const rows=p.diagnostics||[],counts=new Map();
 for(const row of rows)counts.set(row.symbol,(counts.get(row.symbol)||0)+1);
 const diagnostics=rows.map(r=>{
  if(r.state!=='REVIEW')return r;
  const checks=r.checks||{};
  const valid=sourceCurrent&&within(r.source_at,now,4500)&&Date.parse(r.source_at)===Date.parse(market.at)&&
   Date.parse(r.reference_at)===boundary(now,'1H')&&r.execution_authorized===false&&
   p.execution_authorized===false&&p.policy?.daily_min_bars===220&&p.policy.production_parameter_changes===false&&
   typeof r.symbol==='string'&&r.symbol.trim()&&counts.get(r.symbol)===1&&pos(r.reference_price)&&
   Number.isFinite(r.entry_distance_pct)&&r.entry_distance_pct>=0&&r.entry_distance_pct<=.25&&
   REQUIRED_CHECKS.every(k=>checks[k]===true)&&Object.values(checks).every(x=>x===true)&&
   [r.reasons,r.remaining].every(a=>Array.isArray(a)&&!a.length)&&rrEvidence(r,p.policy.rr_min);
  return valid?r:{...r,state:'WAIT',reasons:[...(r.reasons||[]),'reference_expired']};
 });
 const reviews=new Set(diagnostics.filter(r=>r.state==='REVIEW').map(r=>r.symbol));
 for(const k of ['global_top50','tradable_top50','perpetual_top50','opportunity_top50']){
  u[k]=(u[k]||[]).map(r=>r.price_status==='OBSERVED'&&live&&pos(r.price_usd)&&within(r.price_at,published,3600)&&within(r.price_at,now,3600)?r:
    {...r,price_usd:null,price_status:r.price_status==='INVALID'?'INVALID':'STALE'});
 }
 const members=u.global_top50;
 const distinct=members.every(r=>Number.isInteger(r.global_rank)&&r.global_rank>=1&&r.global_rank<=50&&typeof r.id==='string'&&r.id.trim())&&
   new Set(members.map(r=>r.global_rank)).size===members.length&&new Set(members.map(r=>r.id.trim())).size===members.length;
 u.global_member_count=distinct?members.length:null;
 u.fresh_global_prices=distinct?members.filter(r=>r.price_status==='OBSERVED').length:null;
 u.opportunity_top50=u.opportunity_top50.filter(r=>r.price_status==='OBSERVED'&&reviews.has(r.symbol));
 const news=(p.news||[]).map(r=>live&&r.news_freshness==='FRESH'&&within(r.published_at,now,7200)?r:{...r,news_freshness:'STALE_OR_UNKNOWN'});
 const radar=p.fast_radar;
 const radarRows=live?observedRadar(p,now):[];
 const clocks={market:sourceCurrent&&marketClocks(rows,market.at,now),radar:radarRows.length>0};
 const status=clocks.radar?radar.status:['CURRENT','PARTIAL'].includes(radar?.status)?'CURRENT_CLOSED_BAR_MISSING':radar?.status;
 const ranking=(p.opportunity_ranking||[]).map(r=>r.state==='REVIEW'&&!reviews.has(r.symbol)?
  {...r,state:'WAIT',reasons:[...(r.reasons||[]),'reference_expired']}:r);
 const mtf=(p.mtf||[]).map(r=>({...r,derivatives:derivativeView(r,now,live,p.generated_at)}));
 return {...p,fx,universe:u,mtf,diagnostics,analytical_clocks:clocks,near_entry:distanceOnly(p,diagnostics,now,sourceCurrent),news,opportunity_ranking:ranking,fast_radar:{...radar,status,rows:radarRows}};
}
async function readVerified(fetcher,crypto,previous,clock=Date.now){
 const failures=[];
 for(const [provider,base] of [['GitHub',BASE],['jsDelivr',MIRROR]]){
  try{
   const url=base===BASE?base+'?v='+Math.floor(clock()/60000):base;
   const r=await fetcher(url,{cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(12000)});
   if(!r.ok)throw Error('HTTP_'+r.status);
   const raw=await r.text();if(raw.length>15000000)throw Error('SIZE');
   const payload=await validate(JSON.parse(raw),clock(),crypto,previous);
   if(!fresh(payload,clock()))throw Error('POLICY_OR_STALE');
   return {raw,payload,provider,failures};
  }catch(e){
   const code=/^(HASH|ENVELOPE|SIZE|ROLLBACK_OR_CONFLICT|POLICY_OR_STALE|HTTP_\d{3})$/.test(e.message)?e.message:'NETWORK_OR_FORMAT';
   failures.push(provider+' '+code);
  }
 }
 throw Error(failures.join(' · '));
}
function nextUpdate(p,now){
 let next=boundary(now,'15M')+900000;
 function due(at,seconds){const t=Date.parse(at)+seconds*1000+1;if(t>now)next=Math.min(next,t)}
 due(p.generated_at,1800);due(p.health?.market?.at,4500);due(p.fast_radar?.generated_at,1200);
 for(const row of p.fx?.rows||[]){due(row.captured_at,7200);if(Array.isArray(row.inputs_at))for(const at of row.inputs_at)due(at,7200)}
 for(const k of ['global_top50','tradable_top50','perpetual_top50','opportunity_top50'])for(const row of p.universe?.[k]||[])due(row.price_at,3600);
 for(const r of p.news||[])due(r.published_at,7200);
 for(const r of p.mtf||[]){due(r.derivatives?.funding_observed_at,900);due(r.derivatives?.oi_at,900)}
 return next;
}
const exported={realizedBreakdown,readVerified,currentView,nextUpdate,validate,fresh,usableTf,boundary,SOURCE_LINKS,formatNumber,indicatorAuditSummary};if(typeof module==='object'&&module.exports){module.exports=exported;return}
const doc=root.document,$=id=>doc.getElementById(id);if(!$('v61'))return;
const el=(tag,text,cls)=>{const e=doc.createElement(tag);if(text!==undefined)e.textContent=String(text);if(cls)e.className=cls;return e};
const n=formatNumber;const pct=v=>typeof v==='number'&&Number.isFinite(v)?n(v*100)+'٪':'نمونه ناکافی';
const time=v=>Number.isFinite(Date.parse(v))?new Intl.DateTimeFormat('fa-IR-u-ca-persian-nu-latn',{timeZone:'Asia/Tehran',dateStyle:'short',timeStyle:'short'}).format(new Date(v)):'نامشخص';
function link(url,label){try{const u=new URL(url);if(u.protocol!=='https:'||u.username||u.password||u.port&&u.port!=='443')throw Error('URL');const a=el('a',label);a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';return a}catch{return el('span','لینک تأیید نشده')}}
function table(host,headers,rows){host.replaceChildren();if(!rows.length){host.append(el('p','دادهٔ واجد شرایط ثبت نشده است؛ ردیف ساختگی اضافه نمی‌شود.','v61-note'));return}const scroll=el('div',undefined,'v61-scroll'),t=el('table'),head=el('thead'),tr=el('tr');headers.forEach(h=>tr.append(el('th',h)));head.append(tr);t.append(head);const body=el('tbody');for(const row of rows){const tr=el('tr');for(const v of row){const td=el('td');td.append(v instanceof Node?v:doc.createTextNode(String(v??'ناموجود')));tr.append(td)}body.append(tr)}t.append(body);scroll.append(t);host.append(scroll)}
function metrics(host,rows){host.replaceChildren();for(const [label,value]of rows){const d=el('div',undefined,'v61-metric');d.append(el('small',label),el('strong',value));host.append(d)}}
function details(label,value){const d=el('details');d.append(el('summary',label),el('pre',JSON.stringify(value,null,2)));return d}
const reasons={no_entry:'قیمت ورود یا قیمت مرجع در دسترس نیست',jev_numeric_agreement:'محاسبهٔ مستقل با مقدار موتور در همان قرارداد و زمان بسته‌شدن هم‌خوان نیست',reference_expired:'شواهد به‌روز قیمت و ریسک تأیید نشد',reference_clock:'زمان فید از کندل مرجع عقب است',reference_rr:'نسبت سود به ریسک قیمت مرجع پس از هزینه به ۲ نمی‌رسد یا معتبر نیست',unique_asset:'نماد تکراری یا نامشخص است',snapshot_fresh:'فید تازه نیست',canonical_research:'منبع فقط مشاهده‌ای است یا قرارداد پژوهشی معتبر نیست',side:'محرک معتبر LONG/SHORT وجود ندارد',daily_220:'۲۲۰ کندل روزانهٔ معتبر و هم‌منبع فراهم نیست',current_4h:'آخرین کندل بستهٔ ۴ساعته در دسترس نیست',current_1h:'آخرین کندل بستهٔ یک‌ساعته در دسترس نیست',alignment:'هم‌سویی تایم‌فریم‌ها تأیید نشده',geometry:'هندسهٔ ورود/حدضرر/اهداف معتبر نیست',rr_gross:'نسبت ناخالص سود به ریسک کمتر از ۲ است',rr_after_cost:'نسبت پس از هزینه کمتر از ۲ است',entry_distance:'قیمت از محدودهٔ ورود بیشتر از ۰٫۲۵٪ فاصله دارد'};
let data=null,busy=false,pane='overview',error='',cached=false,watermark=null,route='',updateAt=0;
const panes=[['overview','نمای هوشمند'],['universes','چهار فهرست بازار'],['gates','گیت و نزدیک ورود'],['mtf','تحلیل چندبازه‌ای'],['meme','رادار آلت و میم'],['iran','کوانت ایران'],['performance','عملکرد و معاملات'],['learning','یادگیری و راهبردها'],['news','اخبار فارسی'],['calendar','رویدادها'],['health','منابع و ممیزی']];
for(const [id,title]of panes){const b=el('button',title);b.type='button';b.dataset.pane=id;b.onclick=()=>{pane=id;render()};$('v61-nav').append(b)}
function renderUniverse(){const field=$('v61-universe-kind').value,u=data.universe||{};table($('v61-universe-table'),['رتبه جهانی','دارایی','نام','قیمت USD','زمان قیمت','اعتبار قیمت','بازار/منبع'],(u[field]||[]).map(r=>[r.global_rank,r.symbol,r.name,n(r.price_usd),time(r.price_at),r.price_status,r.venue||u.ranking_source]));$('v61-universe-note').textContent='عضویت جهانی: '+(u.global_top50||[]).length+'/50 · قیمت تازه: '+u.fresh_global_prices+'/50 · رتبه‌های غایب: '+(u.missing_global_ranks||[]).join(', ')+'؛ فیلتر استیبل/Wrapped: '+(u.category_filter_status==='VERIFIED'?'معتبر':'تأیید نشده')+'؛ تعداد Tradable: '+(u.tradable_top50||[]).length+'/50؛ فهرست فرصت‌ها حداکثر ۵۰ مورد دارد و با موارد ضعیف پر نمی‌شود.'}
function waitingReasons(r){
 const blocked=r.reasons||[];
 const absent=!Number.isFinite(r.entry_distance_pct);
 return blocked.map(k=>{
  if(k==='entry_distance'&&absent)return reasons.no_entry;
  if((k==='rr_gross'||k==='rr_after_cost')&&!Number.isFinite(k==='rr_gross'?r.rr_gross:r.rr_net_scenario))return 'نسبت سود به ریسک قابل محاسبه نیست';
  return reasons[k]||k;
 }).filter((v,i,a)=>a.indexOf(v)===i).join('، ');
}
function renderGates(){
 const q=$('v61-gate-search').value.trim().toUpperCase();
 let near=$('v61-distance-only');
 if(!near){near=el('div');near.id='v61-distance-only';$('v61-gate-table').before(near)}
 const active=fresh(data)&&!cached;
 const candidates=active?(data.near_entry||[]).filter(r=>r.symbol.includes(q)):[];
 near.replaceChildren(el('h4','نزدیک ورود · فقط مانع فاصله · WAIT'));
 if(candidates.length){
  near.append(el('p','فاصله با قیمت ورود بر اساس آخرین کندل بستهٔ یک‌ساعته سنجیده شده است. حد مجاز ۰٫۲۵٪ است. این موارد هنوز در انتظار بررسی‌اند.','v61-note'));
  const host=el('div');near.append(host);
  table(host,['نماد','فاصله از ورود','زمان مرجع تهران','وضعیت'],candidates.map(r=>[r.symbol,n(r.entry_distance_pct)+'٪',time(r.reference_at),'WAIT']));
 }else near.append(el('p',active?'در این انتخاب، نمادی با تنها مانع فاصله وجود ندارد.':'دادهٔ تازه برای بررسی فاصله در دسترس نیست.','v61-note'));
 near.append(el('h4','نتیجهٔ همهٔ بررسی‌ها'));
 table($('v61-gate-table'),['نماد','منبع','وضعیت پژوهشی','کیفیت داده','هم‌جهتی روند / پوشش','آمادگی شرایط','فاصله ورود','RR طرح پس از هزینه','RR مرجع پس از هزینه','علت انتظار / توضیح'],data.diagnostics.filter(r=>!q||r.symbol.includes(q)).map(r=>[r.symbol,r.source,fresh(data)&&!cached?r.state:'STALE · WAIT',n(r.data_quality_score),n(r.confluence_score)+' / '+(r.confluence_coverage||'ناموجود'),n(r.readiness_score)+'/100',r.entry_distance_pct===null?'مرجع ورود موجود نیست':n(r.entry_distance_pct)+'٪',n(r.rr_net_scenario),n(r.reference_rr_net),(!active?'این نمونه تاریخی است':waitingReasons(r)||(r.state==='REVIEW'?'فقط قابل بررسی پژوهشی':'شواهد کافی نیست'))]));$('v61-wait-root').replaceChildren(details('قراردادهای متفاوتِ WAIT و ریشه‌یابی مسیر',data.wait_root_causes))}
function renderDerivativeObservations(host,d){
 if(d.status==='NOT_APPLICABLE_TO_SPOT')return;
 const card=el('article',undefined,'v61-tile');card.id='v7-observed-derivatives';
 card.append(el('h3','مشتقات · '+(d.instrument||'قرارداد تأیید نشده')));
 const value=(k,v,unit)=>d[k]==='FRESH'?n(v)+' '+unit:d[k]==='STALE'?'منقضی':'تأیید نشده';
 const info=el('div',undefined,'grid');
 metrics(info,[['نرخ تأمین مالی',value('funding_status',d.funding_rate_pct,'%')],['زمان مشاهدهٔ نرخ',time(d.funding_observed_at)],
               ['ارزش قراردادهای باز',value('open_interest_status',d.open_interest_usd,'USD')],['زمان مشاهدهٔ OI',time(d.oi_at)]]);
 card.append(info,el('small',(d.source||'منبع نامشخص')+' · اعتبار هر مشاهده ۱۵ دقیقه است. مبلغ تسویه از این نرخ محاسبه نمی‌شود.','v61-note'),
             details('جزئیات منبع و کدهای اعتبار',d));
 host.prepend(card);
}
function renderMtf(){const symbol=$('v61-symbol').value,market=$('v61-market').value,r=data.mtf.find(x=>x.symbol===symbol&&x.market===market),host=$('v61-mtf-detail');
 const src=$('v61-source').value;
 $('v61-source-link').textContent='نمایش در همین صفحه · '+src;
 // Independent source charts can remain usable while an engine timeframe is missing.
 root.AtlasInlineSources?.show($('v61-inline-source'),src,symbol,$('v61-inline-tf')?.value||'1H',market);
 if(!r){$('v61-mtf-table').replaceChildren();host.textContent='این نماد هنوز در چرخهٔ جمع‌آوری چندبازه‌ای قرار نگرفته است.';return}
 table($('v61-mtf-table'),['بازه','زمان بسته‌شدن','منبع','روند / ساختار','BOS / CHoCH','حمایت / مقاومت','VWAP','RSI','MACD / Hist','ATR','حجم نسبی','وضعیت','تطبیق مستقل اعداد'],Object.entries(r.timeframes).map(([tf,x])=>{
   const verified=usableTf(x)&&fresh(data)&&!cached;
   const columns=verified?[x.trend+' / '+x.structure,[x.bos,x.choch].filter(Boolean).join(' / ')||'ناموجود',n(x.support)+' / '+n(x.resistance),
     n(x.vwap),n(x.rsi14),n(x.macd)+' / '+n(x.macd_histogram),n(x.atr14),n(x.relative_volume)]:Array(8).fill('نامعتبر');
   return [tf,time(x.closed_at),x.source||'ناموجود',...columns,verified?'داده مشاهده‌شده':'منقضی یا ناموجود',
     x.indicator_audit?.status==='PASS'?'مطابق مرجع عددی':x.indicator_audit?.status==='MISMATCH'?'اختلاف، تحلیل متوقف':'هنوز تطبیق نشده'];
 }));
 host.replaceChildren();for(const [tf,x]of Object.entries(r.timeframes)){if(!usableTf(x)||!fresh(data)||cached)continue;const d=el('div',undefined,'v61-tile');d.append(el('h3',tf+' · '+x.regime),details('نقدینگی، FVG و iFVG',{liquidity:x.liquidity,fvg:x.fvg,ifvg:x.ifvg}),details('سناریوهای شرطی و نقاط ابطال؛ بدون مجوز معامله',{bullish:x.bullish,bearish:x.bearish,daily_gate:x.daily_gate}),el('p',x.vwap_basis,'v61-note'),details('تطبیق مستقل اندیکاتورها؛ روش، خطا و تلورانس',indicatorAuditSummary(x)));host.append(d)}renderDerivativeObservations(host,r.derivatives);}
function drawdownCurve(){let host=$('v61-drawdown');if(!host){host=el('div');host.id='v61-drawdown';$('v61-equity-note').after(host)}host.replaceChildren();const rows=data.forward.metrics.drawdown_curve||[];host.append(el('h3','افت سرمایهٔ تحقق‌یافته / Realized Drawdown'));if(!rows.length){host.append(el('p','رویداد خروج ثبت نشده؛ منحنی ساختگی رسم نمی‌شود.'));return}const max=Math.max(...rows.map(r=>r.drawdown),.000001),svg=doc.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 900 220');svg.setAttribute('role','img');svg.setAttribute('aria-label','Realized scenario drawdown curve');const p=doc.createElementNS(svg.namespaceURI,'polyline');p.setAttribute('points',rows.map((r,i)=>(15+i/Math.max(1,rows.length-1)*870)+','+(20+r.drawdown/max*180)).join(' '));p.setAttribute('fill','none');p.setAttribute('stroke','#ff969d');p.setAttribute('stroke-width','3');svg.append(p);host.append(svg,el('small','بر مبنای خروج‌های ثبت‌شده، شامل TP1؛ افت لحظه‌ای بین نمونه‌ها نامعلوم است.'))}
function curve(){drawdownCurve();const svg=$('v61-equity');svg.replaceChildren();const rows=data.forward.metrics.equity_curve||[];if(!rows.length){$('v61-equity-note').textContent='سرمایهٔ آغازین مجازی: '+n(data.forward.initial_capital_usd)+' USD؛ هنوز معاملهٔ بسته‌ای برای رسم مسیر واقعی وجود ندارد.';return}const values=[data.forward.initial_capital_usd,...rows.map(r=>r.equity)],min=Math.min(...values),max=Math.max(...values),span=max-min||1,points=values.map((v,i)=>(15+i/(values.length-1)*870)+','+(200-(v-min)/span*180)).join(' '),p=doc.createElementNS('http://www.w3.org/2000/svg','polyline');p.setAttribute('points',points);p.setAttribute('fill','none');p.setAttribute('stroke','#8adbbb');p.setAttribute('stroke-width','3');svg.append(p);$('v61-equity-note').textContent='منحنی سرمایهٔ تحقق‌یافته از رویدادهای خروج کامل و جزئی؛ هزینه‌های سناریویی لحاظ شده‌اند، فاندینگ نامعلوم است.';}
function replayPanel(){const panel=el('details');panel.append(el('summary','بازپخش کندل‌های واقعی؛ لمس سطح، نه اثبات اجرا'));const a=data.replay_audit;if(!a){panel.append(el('p','دادهٔ ممیزی هنوز جمع‌آوری نشده است.','v61-note'));return panel}panel.append(el('p','حداکثر ۲۰ معامله از ژورنال چرخهٔ قبل؛ کندل‌های بستهٔ همان قرارداد. لمس سطح در بازهٔ یک کندل، ترتیب برخورد یا اجرای سفارش را اثبات نمی‌کند. زمان‌های جدول پایان کندل‌اند. PnL ژورنال تغییر نمی‌کند. دادهٔ خام با خروجی JSON دریافت می‌شود.','v61-note'),el('small','زمان ممیزی: '+time(a.generated_at)+' · پایان بازهٔ بررسی: '+time(a.as_of)+' · زمان ژورنال ورودی: '+time(a.journal_observed_at)));const host=el('div');host.id='v61-replay-audit-table';const labels={AUDITED_RANGE_ONLY:'بازه‌ها بررسی شدند',ENTRY_WINDOW_AMBIGUOUS:'ابهام کندل ورود',UNAVAILABLE:'داده یا هویت تأیید نشده',DEFERRED:'موکول به چرخه بعد',AWAITING_FIRST_CLOSE:'منتظر اولین کندل بسته'};table(host,['نماد / قرارداد','حالت ممیزی','اولین بازهٔ SL','اولین بازهٔ TP1 / TP2','فاصله خروج مرجع از بازه SL (دقیقه)','ابهام ترتیب'],Object.values(a.results||{}).map(r=>[r.symbol+' / '+(r.provenance?.instrument||'نامشخص'),(labels[r.status]||r.status)+(r.reason?' · '+r.reason:''),time(r.first_touches?.SL),time(r.first_touches?.TP1)+' / '+time(r.first_touches?.TP2),r.reference_exit_minus_first_stop_touch_seconds==null?'ناموجود':n(r.reference_exit_minus_first_stop_touch_seconds/60),(r.events||[]).filter(e=>e.status!=='RANGE_TOUCH_NOT_FILL').length]));const scenario=el('div');scenario.id='v61-execution-scenario-table';table(scenario,['نماد','مدل مستقل پژوهشی','پایان کندل خروج فرضی','PnL سناریویی بدون Funding','ابهام ترتیب'],Object.values(a.results||{}).map(r=>{const x=r.execution_scenario||{};return [r.symbol,({CLOSED_SCENARIO:'بسته؛ سناریوی محافظه‌کارانه',OPEN_SCENARIO:'باز؛ سناریوی محافظه‌کارانه',ENTRY_WINDOW_UNRESOLVED:'ورود قابل تعیین نیست',UNAVAILABLE:'داده ناکافی'})[x.status]||'هنوز محاسبه نشده',time(x.closed_bar_at),n(x.scenario_realized_pnl_excluding_funding),(x.ambiguities||[]).map(e=>e.code).join('؛ ')||'—']}));panel.append(host,el('h3','شبیه‌سازی SL/TP؛ جدا از ژورنال و عملکرد واقعی'),el('p','ورود ثبت‌شده فقط یک فرض پژوهشی است. گپ SL با قیمت بازشدن، TP با قیمت محدود، و ترتیب نامعلوم با فرض محافظه‌کارانه محاسبه می‌شود. سود یا زیان این جدول Funding را شامل نمی‌شود و به آمار عملکرد، یادگیری یا ژورنال اضافه نمی‌شود.','v61-note'),scenario,details('شواهد، قرارداد و محدودیت‌های بازپخش',{scope:a.scope,requests_used:a.requests_used,results:a.results,input_manifests:Object.fromEntries(Object.entries(a.inputs||{}).map(([k,v])=>[k,{venue:v.venue,instrument:v.instrument,received_at:v.received_at,bars:v.bars?.length,provider_url:v.provider_url}]))}));return panel}
function fundingPanel(){const panel=el('details');panel.append(el('summary','Funding مشاهده‌شده؛ نرخ تسویه، نه مبلغ هزینه'));const f=data.funding_history;if(!f){panel.append(el('p','تاریخچهٔ نرخ تسویه هنوز دریافت نشده است.','v61-note'));return panel}panel.append(el('small','زمان مبنای بررسی: '+time(f.as_of)+' · زمان دریافت و تکمیل: '+time(f.generated_at)),el('p','فقط realizedRate همان قرارداد در بازهٔ نگهداری مرجع؛ نرخ پیش‌بینی‌شده جایگزین نمی‌شود. قیمت Mark تسویه و ترتیب دقیق ارزیابی موجود نیست؛ مبلغ Funding نامعلوم است و به PnL یا یادگیری اضافه نمی‌شود. بازپخش SL/TP ممکن است خروج زودتری نشان دهد.','v61-note'));const host=el('div');host.id='v61-funding-history-table';table(host,['نماد / قرارداد','وضعیت نرخ واقعی','رویداد مشاهده‌شده / مرز نامعلوم','آخرین نرخ تسویه','داده تا','مبلغ Funding'],Object.values(f.results||{}).map(r=>{const e=(r.events||[]).at(-1);return [r.symbol+' / '+(r.provenance?.instrument||'نامشخص'),r.status==='OBSERVED_SETTLEMENT_RATES_ONLY'?'نرخ واقعی دریافت شد':r.status+(r.reason?' · '+r.reason:''),r.observed_events==null?'ناموجود':r.observed_events+' / '+r.boundary_unknown,e?n(e.realized_rate*100)+'٪ · '+time(e.at):'رویدادی گزارش نشده',time(r.observed_through),'نامعلوم؛ قیمت تسویه تأیید نشده']}));panel.append(host,details('شواهد نرخ تسویه و ابهام زمان نگهداری',f));return panel}
function renderPerformance(){const f=data.forward,m=f.metrics,cash=realizedBreakdown(f);metrics($('v61-performance-metrics'),[['آغاز ثبت واقعی',time(f.started_at)],['باز / بسته',m.open+' / '+m.closed],['جمع تحقق‌یافتهٔ آزمایشی',n(m.realized_pnl)+' USD'],...(cash?[['سهم معاملات کاملاً بسته',n(cash.closed)+' USD'],['سهم خروج جزئی معاملات باز',n(cash.partial)+' USD']]:[]),['PNL باز سناریویی',n(m.unrealized_pnl)+' USD'],['Win Rate · معاملات بسته',pct(m.win_rate)],['Profit Factor',n(m.profit_factor)],['Expectancy',n(m.expectancy)],['Average R',n(m.average_r)],['وضعیت نمونه',m.sample_status||'ثبت نشده'],['Sharpe',n(m.sharpe)],['Sortino',n(m.sortino)],['Maximum Drawdown',pct(m.max_drawdown)],['MFE میانگین',n(m.mfe_mean)+'٪'],['MAE میانگین',n(m.mae_mean)+'٪']]);const type=$('v61-record-status').value;table($('v61-forward-table'),['نماد','راهبرد / منبع','حالت','جهت','ورود / زمان','SL','TP1 / TP2','حجم / اهرم','خروج / زمان','PNL تحقق‌یافته','PNL باز','هزینه سناریویی','علت خروج'],f.records.filter(r=>type==='ALL'||r.status===type).map(r=>[r.symbol,r.strategy+' / '+r.venue,r.status,r.side,n(r.entry)+' · '+time(r.entered_at),n(r.sl),n(r.tp1)+' / '+n(r.tp2),n(r.qty)+' / '+r.leverage+'x',n(r.exit)+' · '+time(r.closed_at),n(r.realized_pnl),n(r.unrealized_pnl),n(r.costs),r.exit_reason||'باز']));curve();$('v61-performance-details').replaceChildren(details('تطبیق دفتر و منحنی سرمایه',{reconciliation:m.reconciliation,basis:m.curve_basis,average_r_coverage:m.average_r_coverage}),replayPanel(),fundingPanel(),details('Signal Replay؛ صرفاً رویدادهای ثبت‌شده',f.records.map(r=>({id:r.id,symbol:r.symbol,entered_at:r.entered_at,entry:r.entry,checks:r.entry_checks,fills:r.fills,last_mark_at:r.last_mark_at,last_mark_price:r.last_mark_price,status:r.status}))),details('عملکرد تفکیکی نماد / راهبرد / بازه / سشن',m.groups),details('ریسک سبد، تمرکز و آزمون تنش',f.portfolio_risk),details('Trade Attribution و فرصت‌های ازدست‌رفته',f.attribution),details('روش محاسبه و صفحه‌های مستقل شواهد',{ratio_basis:m.ratio_basis,evidence_planes:data.evidence_planes,cost_policy:'18 bp رفت‌وبرگشت، سناریویی؛ فاندینگ مشاهده‌نشده هزینهٔ صفر محسوب نمی‌شود. MFE/MAE بر مبنای نمونه‌های بسته‌شدهٔ ساعتی است.'}));}
function renderNews(){const host=$('v61-news-list');host.replaceChildren();for(const r of data.news||[]){const d=el('article',undefined,'v61-news');d.append(el('strong',({'CONFIRMED':'تأیید انتشار اطلاعیه رسمی','SPECULATIVE':'محتوای احتمالی؛ نه واقعیت قطعی','UNVERIFIED':'تأییدنشده'})[r.verification_status]||'وضعیت تأیید ثبت نشده'),el('small',r.news_freshness==='FRESH'?' · تازه':' · قدیمی یا زمان نامشخص'),el('h3',r.title_fa||'ترجمه هنوز آماده نیست'),el('p',r.summary_fa||'خلاصهٔ ترجمه‌شده در دسترس نیست؛ متن منبع را بررسی کنید.'));const original=el('p',r.title_original||'تیتر اصلی در فید قبلی ذخیره نشده است.');original.lang='en';d.append(original);if(r.summary_original){const p=el('p',r.summary_original);p.lang='en';d.append(p)}d.append(el('small',r.source+' · '+time(r.published_at)+' · '+r.impact_direction+' · '+r.credibility+' · '+r.urgency+' · '+r.translation_status),el('br'),link(r.url,'مشاهدهٔ منبع اصلی'));host.append(d)}host.append(details('دامنه تأیید خبر؛ تأیید انتشار با صحت ادعا یا پیش‌بینی قیمت متفاوت است',{scope:'CONFIRMED فقط اطلاعیه ناشر رسمی با زمان انتشار معتبر؛ SPECULATIVE براساس واژه‌های صریح احتمال و شایعه؛ UNVERIFIED در سایر موارد. این طبقه‌بندی دستی تأیید نشده و سیگنال معامله نیست.'}));if(!(data.news||[]).length)host.append(el('p','خبر تازهٔ دارای متادیتای معتبر دریافت نشده است.'));}
function clockSampleText(service){
 const totals={samples:0,market:0,radar:0};
 for(const d of Array.isArray(service.days)?service.days:[]){
  const c=d?.analytical_clocks;
  if(c===undefined)continue;
  if(!Number.isInteger(c?.samples)||c.samples<=0||!Number.isInteger(d.cycles)||c.samples>d.cycles||
     !['market','radar'].every(k=>Number.isInteger(c[k])&&c[k]>=0&&c[k]<=c.samples&&c[k]<=d.channels?.[k]?.FRESH))
   return 'شمارش کندل‌های معتبر قابل تأیید نیست.';
  for(const k of Object.keys(totals))totals[k]+=c[k];
 }
 return totals.samples?'کندل به‌روز در '+n(totals.samples)+' نمونهٔ دارای بررسی زمانی · سه نماد BTC، ETH و SOL در ۱ و ۴ ساعت با سابقهٔ روزانهٔ کافی '+n(totals.market)+' بار · حداقل یک ردیف رادار ۱۵ دقیقه‌ای '+n(totals.radar)+' بار':'ثبت جداگانهٔ زمان کندل هنوز نمونه‌ای ندارد.';
}
function serviceObservationPanel(){const panel=el('details');panel.id='v7-service-observations';panel.append(el('summary','سابقه پایدار پایش سرویس · نمونه‌ها، نه تضمین آپ‌تایم'));const s=data.service_observations;if(s?.status!=='RECORDING'||!s.summary){panel.append(el('p',s?.status==='HISTORY_REJECTED'?'سابقه پایش قرنطینه شده است؛ شمارنده‌ها بازنشانی نشده‌اند. کد: '+s.reason:'ثبت پایدار این بخش هنوز دریافت نشده است.'));return panel}const m=s.summary;panel.append(el('p','آغاز ثبت: '+time(s.started_at)+' · آخرین مشاهده: '+time(s.last_observed_at)+' · چرخه ثبت‌شده: '+n(m.retained_cycles)+' · روز دارای نمونه: '+n(m.retained_days_with_samples)));const host=el('div');table(host,['کانال','فایل تازه / کل','نسبت تازگی نمونه‌ها','قدیمی','ناموجود','زمان نامعتبر'],Object.entries(m.channels||{}).map(([name,r])=>[name,n(r.FRESH)+' / '+n(m.retained_cycles),pct(r.fresh_sample_fraction),n(r.STALE),n(r.UNAVAILABLE),n(r.TIME_UNVERIFIED)]));panel.append(host,el('p',clockSampleText(s),'v61-note'),el('p','فاصله‌های بیش از ۳۰ دقیقه بدون مشاهده: '+n(m.gap_events)+' · بیشترین فاصله ثبت: '+n(m.max_gap_seconds)+' ثانیه'),el('p','تازگی فایل منبع سنجیده می‌شود؛ زمان هر قیمت و خبر جداگانه بررسی می‌شود. این درصد، تازگی نمونه‌های دریافت‌شده است؛ آپ‌تایم پیوسته یا وضعیت لحظه‌ای بازار را اثبات نمی‌کند. فاصله بدون مشاهده، اختلال اثبات‌شده نیست. نگهداری روزانه تا ۱۸۳ روز؛ تاریخچه گذشته ساخته نمی‌شود.','v61-note'));return panel}
function renderSourceHealth(){table($('v61-source-health'),['منبع','حالت اکنون / کد','زمان داده / سن','حد تازگی','آخرین دریافت موفق','موفقیت / بازیابی','مسیر دریافت'],Object.entries(data.health).map(([k,v])=>{const age=v.at?(Date.now()-Date.parse(v.at))/1000:null;const expired=v.sla_seconds!=null&&(!Number.isFinite(age)||age<0||age>v.sla_seconds);return[k,(expired?'STALE · داده قدیمی':v.status)+(v.reason?' · '+v.reason:''),v.at?time(v.at)+' · '+Math.max(0,Math.floor(age/60))+' دقیقه':'ناموجود',v.sla_seconds!=null?v.sla_seconds+' ثانیه':'ثبت نشده',time(v.last_success_at),v.success_rate!=null?(100*v.success_rate).toFixed(1)+'٪ / '+(v.recovery_seconds!=null?v.recovery_seconds+' ثانیه':'بدون بازیابی ثبت‌شده'):'ثبت نشده',v.source||'ثبت نشده']}));}
function renderFastRadar(){
 let panel=$('v7-fast-radar');
 if(!panel){panel=el('section');panel.id='v7-fast-radar';$('v61-meme-table').before(panel)}
 const radar=data.fast_radar,rows=radar.rows;
 panel.replaceChildren(el('h3','رادار سریع · کندل بسته ۱۵ دقیقه'));
 if(!rows.length){
  panel.append(el('p','برای این بازه کندل معتبر دریافت نشده است. آخرین فایل '+time(radar.generated_at)+' · '+(radar.status==='UNAVAILABLE'?'UNAVAILABLE':'WAIT'),'v61-note'));
  return;
 }
 const host=el('div');
 panel.append(el('p','نماد با کندل جاری '+rows.length+' از '+radar.targeted+' · زمان فایل '+time(radar.generated_at)+' · فقط مشاهده','v61-note'),host);
 table(host,['نماد','بازار','بسته‌شدن به وقت تهران','قیمت بسته','حجم نسبی'],rows.map(r=>[r.symbol,r.venue+' · '+r.contract,time(r.closed_at),n(r.close),n(r.rvol)]));
}
function render(){if(watermark){const now=Date.now();data=currentView(watermark,now,cached);updateAt=nextUpdate(watermark,now)}for(const b of $('v61-nav').children)b.setAttribute('aria-selected',String(b.dataset.pane===pane));for(const p of doc.querySelectorAll('#v61 [data-v61-pane]'))p.hidden=p.dataset.v61Pane!==pane;
 $('v61-status').textContent=data?(cached||!fresh(data)?'CACHED · STALE؛ صرفاً سابقه، ورود و تحلیل تازه تأیید نمی‌شود.':'دریافت و SHA-256 تأیید شد · '+route+' · '+time(data.generated_at))+(error?' · '+error:''):(error?'هر دو مسیر دریافت ناموفق بود. بررسی خودکار ادامه دارد. '+error:'در حال بررسی داده‌های بازار…');if(!data)return;
 const clocks=data.analytical_clocks;
 $('v61-status').textContent+=' · کندل ۱ و ۴ ساعتهٔ BTC، ETH و SOL '+(clocks.market?'به‌روز':'تأیید نشد')+
  ' · رادار ۱۵ دقیقه '+(clocks.radar?data.fast_radar.rows.length+' از '+data.fast_radar.targeted+' ردیف به‌روز':'تأیید نشد');
 const u=data.universe||{},live=!cached&&fresh(data);
 const coverage=count=>Number.isInteger(count)?count+'/50':'تأیید نشد';
 const prices=live?coverage(u.fresh_global_prices):'STALE',ranks=coverage(u.global_member_count);
 metrics($('v61-overview-metrics'),[['رژیم مشاهده‌شده',data.regime?.label||'ناموجود'],['رتبه‌های جهانی',ranks],['قیمت تازه جهانی',prices],['ایران: مستقیم / مؤثر',live?data.fx.direct+'/10 · '+data.fx.effective+'/10':'STALE'],['بررسی پژوهشی معتبر',live?data.diagnostics.filter(r=>r.state==='REVIEW').length:0],['ردیف Forward Paper',data.forward.records.length]]);
 $('v61-overview-note').textContent='فهرست‌های بازار، دادهٔ مشاهده‌شده و تصمیم پژوهشی مستقل‌اند. ثبت ژورنال از '+time(data.forward.started_at)+' آغاز شده؛ سابقهٔ شش‌ماههٔ قبلی ساخته نشده است.';
 renderUniverse();renderGates();renderMtf();renderPerformance();renderNews();
 renderFastRadar();
 table($('v61-meme-table'),['دارایی / منبع','حجم نسبی','قدرت نسبی BTC','نشانه‌های مشاهده‌شده','نهنگ / تمرکز مالکیت','ریسک / اقدام'],(data.meme_alt_radar?.assets||[]).map(r=>[r.symbol+' / '+r.venue,n(r.relative_volume),n(r.relative_strength_vs_btc_1h),r.signals.join(' · ')||'نشانه کافی نیست',r.whale_flow?'نمونه جریان؛ نه شناسایی نهنگ':'ناموجود / ناموجود',r.manipulation_risk+' / '+r.action]));
 $('v61-dex-details').replaceChildren(details('استخرهای DEX با شناسهٔ زنجیره و آدرس؛ بدون ادعای هویت از روی نماد',data.meme_alt_radar?.dex_pools));
 table($('v61-fx-table'),['نرخ','پوشش','تومان','نوع داده','زمان منبع','روش'],data.fx.rows.map(r=>[r.symbol,r.covers,n(r.price_toman),r.data_class,time(r.captured_at),r.method]));
 table($('v61-iran-table'),['نماد','وضعیت','امتیاز کامل شواهد','پوشش اجزا','زمان ثبت قیمت','زمان دریافت','اعتبار زمان قیمت','حباب NAV','زمان NAV','داده‌های مفقود'],data.iran_scores.map(r=>[r.symbol,r.state,n(r.score),pct(r.coverage),time(r.quote_at),time(r.retrieved_at),r.components?.quote_fresh===100?'تازه؛ زمان ثبت قیمت موجود':r.quote_timestamp_status==='VERIFIED_SOURCE_TIME'?'زمان ثبت موجود؛ تازگی تأیید نشده':'زمان قیمت تأیید نشده',n(r.nav_bubble_pct)+'٪',time(r.nav_at),r.missing.join(' · ')]));
 $('v61-learning-details').replaceChildren(details('Walk-forward، OOS و وزن‌های نامزد',data.learning),details('نسخه‌ها و Rollback پارامترها؛ Production قفل است',data.forward.parameter_versions),details('رقابت راهبردها؛ محیط پژوهشی ایزوله',data.competition_lab));
 table($('v61-ranking-table'),['بازار','نماد','وضعیت','امتیاز شواهد','علت'],data.opportunity_ranking.map(r=>[r.market,r.symbol,r.state,n(r.score),waitingReasons(r)]));
 table($('v61-correlation-table'),['دارایی ۱','دارایی ۲','همبستگی','نمونه هم‌زمان','وضعیت'],data.correlation.rows.map(r=>[r.a,r.b,n(r.correlation),r.samples,r.status]));
 table($('v61-events-table'),['رویداد','زمان تهران','شمارش معکوس','نوع','منبع'],data.economic_calendar.events.map(r=>[r.title,time(r.event_at),Math.max(0,Math.floor((Date.parse(r.event_at)-Date.now())/60000))+' دقیقه',r.kind,r.source]));
 renderSourceHealth();
 table($('v61-news-health'),['Agent خبری','حالت','رکورد / تازه','علت'],Object.entries(data.news_source_health).map(([k,v])=>[k,v.status,v.items+' / '+v.fresh_items,v.reason||'—']));
 $('v61-delivery').replaceChildren(serviceObservationPanel(),details('بازیابی رادار و زمان اصلی فایل',data.fast_radar?.transport||{status:'NO_RECHECK'}),details('بازبینی عددی موتور JEV در زمان ثبت با ۲۵۰ کندل هم‌منبع',data.jev_reconciliation||{status:'NOT_CHECKED'}),details('تطبیق مستقل اندیکاتورها و دامنهٔ بررسی',data.indicator_reconciliation||{status:'NOT_CHECKED'}),details('بازیابی مستقل نرخ‌های ایران؛ زمان اصلی داده محفوظ است',data.fx_recovery),details('طبقه‌بندی دارایی‌ها و علت حذف از Tradable',data.universe?.category_decisions||[]),details('پذیرش نهایی مأموریت و معیارهای باز',data.mission_acceptance||{status:'NOT_YET_ASSESSED'}),details('تازگی قیمت، مشتقات، نرخ ایران و NAV؛ مستقل از سن فایل',data.component_health||{status:'NOT_YET_COLLECTED'}),details('رسید کانال‌های Early Warning و تأیید API',data.delivery));
 for(const parent of ['paperChart','labChart']){const target=$('v61-'+parent+'-summary');if(!target)continue;const symbol=parent==='paperChart'?$('paperChartSymbol')?.value:$('labSymbol')?.value?.replace(/USDT$/,'');const r=data.mtf.find(x=>x.symbol===symbol&&x.market===(parent==='paperChart'?'PERPETUAL':'SPOT'));target.replaceChildren(el('strong','تحلیل حرفه‌ای V7 · '+(symbol||'انتخاب نماد')));if(r){for(const [tf,x]of Object.entries(r.timeframes))target.append(el('p',tf+' · '+(usableTf(x)&&fresh(data)&&!cached?x.trend+' · RSI '+n(x.rsi14)+' · ATR '+n(x.atr14):'دادهٔ تازه ناموجود'),'v61-note'))}else target.append(el('p','برای این نماد هنوز داده چندبازه‌ای جمع‌آوری نشده است.'));const b=el('button','باز کردن تحلیل کامل و منابع');b.onclick=()=>{root.switchTab?.('v61');pane='mtf';if(/^[A-Z0-9]{2,20}$/.test(symbol||'')){
 const select=$('v61-symbol');if(!Array.from(select.options).some(o=>o.value===symbol))select.append(el('option',symbol));
 select.value=symbol;$('v61-market').value=parent==='paperChart'?'PERPETUAL':'SPOT';
}render()};target.append(b)}
 $('v61-header-status').textContent=live?'V7 · قیمت تازه '+prices+' · رتبه '+ranks+' · ایران مؤثر '+data.fx.effective+'/10':'V7 · STALE · قیمت و نرخ جاری تأیید نشد';
}
root.AtlasV61Public={snapshot:()=>watermark&&!cached&&fresh(watermark)?currentView(watermark):null};
async function refresh(){if(busy)return;busy=true;$('v61-refresh').disabled=true;try{const {raw,payload:p,provider,failures}=await readVerified(root.fetch.bind(root),root.crypto,watermark);data=p;watermark=p;cached=false;route=provider;error=failures.length?'مسیر پشتیبان فعال شد · '+failures.join(' · '):'';try{localStorage.setItem('atlas_v61_public_cache',raw)}catch{}const selected=$('v61-symbol').value,choices=[...new Set(p.mtf.map(x=>x.symbol))];if(/^[A-Z0-9]{2,20}$/.test(selected)&&!choices.includes(selected))choices.push(selected);$('v61-symbol').replaceChildren(...choices.map(x=>{const o=el('option',x);o.value=x;return o}));if(choices.includes(selected))$('v61-symbol').value=selected;}catch(e){error=String(e.message);cached=!!data}finally{busy=false;$('v61-refresh').disabled=false;render();doc.dispatchEvent(new Event('atlas-v61-update'))}}
$('v61-refresh').onclick=refresh;for(const id of ['v61-universe-kind','v61-market','v61-symbol','v61-source','v61-record-status'])$(id).onchange=render;$('v61-gate-search').oninput=renderGates;
$('v61-export').onclick=()=>{if(!data)return;const b=new Blob([JSON.stringify({schema:'ATLAS_V61_FORWARD_EXPORT_V1',exported_at:new Date().toISOString(),forward:data.forward,replay_audit:data.replay_audit,funding_history:data.funding_history,indicator_audits:(data.mtf||[]).map(r=>({symbol:r.symbol,market:r.market,timeframes:Object.fromEntries(Object.entries(r.timeframes).map(([tf,x])=>[tf,x.indicator_audit||null]))})),evidence_planes:data.evidence_planes},null,2)],{type:'application/json'}),url=URL.createObjectURL(b),a=el('a');a.href=url;a.download='atlas-v61-forward-journal.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
for(const [name,url]of Object.entries(SOURCE_LINKS)){const o=el('option',name+(url?'':' · نشانی تأیید نشده'));o.value=name;$('v61-source').append(o)}
for(const [anchor,market]of [['paperChart','PERPETUAL'],['labChart','SPOT']]){const parent=$(anchor);if(parent){const d=el('article',undefined,'card');d.id='v61-'+anchor+'-summary';parent.after(d)}}
$('v61-header-status').onclick=()=>{root.switchTab?.('v61');refresh()};new MutationObserver(()=>{if(!$('v61').hidden)refresh()}).observe($('v61'),{attributes:true,attributeFilter:['hidden']});
for(const id of ['paperChartSymbol','labSymbol'])$(id)?.addEventListener('change',()=>{if(data)render()});
async function initialize(){try{const saved=localStorage.getItem('atlas_v61_public_cache');if(saved){const e=JSON.parse(saved),p=await validate(e,Date.now(),root.crypto,null,{allowStale:true});data=p;watermark=p;cached=true;render()}}catch{}await refresh()}
initialize();setInterval(()=>{if(!doc.hidden)refresh()},60000);setInterval(()=>{if(!doc.hidden&&data){if(Date.now()>=updateAt){render();doc.dispatchEvent(new Event('atlas-v61-update'))}else if(pane==='calendar')render();else if(pane==='health')renderSourceHealth()}},1000);doc.addEventListener('visibilitychange',()=>{if(!doc.hidden){if(data)render();refresh()}});
})(typeof window==='object'?window:globalThis);
