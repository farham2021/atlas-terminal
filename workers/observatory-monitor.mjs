/* Isolated public-data observer. No strategy engine, orders, user data or GitHub writes. */
export const QUOTE_CRON='1-59/2 * * * *';
export const NEWS_CRON='3,18,33,48 * * * *';
export const SYMBOLS=['BTC','ETH','XRP','SOL','BNB','DOGE','ADA','TRX','LINK','XLM','SUI','AVAX','LTC','SHIB','HBAR','DOT','BCH','NEAR','PEPE','BONK','WIF','FLOKI','XAU','XAG'];
const METALS=new Set(['XAU','XAG']),QUOTE_TTL=120000,LOOP_TTL=6*60000,NEWS_TTL=35*60000;
const iso=t=>new Date(t).toISOString(),finite=x=>typeof x==='number'&&Number.isFinite(x),pos=x=>finite(x)&&x>0;
export function fresh(t,now,max){const a=now-Date.parse(t);return Number.isFinite(a)&&a>=0&&a<=max}
function price(v){if(typeof v!=='string'&&typeof v!=='number')return NaN;return Number(v)}
export function parseOKX(j,symbol,now){
 const instrument=METALS.has(symbol)?symbol+'-USDT-SWAP':symbol+'-USDT',r=j?.data?.[0];
 if(j?.code!=='0'||r?.instId!==instrument)throw Error('INSTRUMENT_MISMATCH');
 const p=price(r.last),bid=price(r.bidPx),ask=price(r.askPx),ts=Number(r.ts);
 if(!pos(p)||!pos(bid)||!pos(ask)||ask<bid||!Number.isFinite(ts)||ts>now||now-ts>QUOTE_TTL)throw Error('STALE_OR_INVALID_QUOTE');
 return {symbol,instrument,venue:'OKX',market:METALS.has(symbol)?'PERPETUAL_PROXY':'SPOT',quote:'USDT',price:p,bid,ask,spread_bps:(ask-bid)/((ask+bid)/2)*10000,source_at:iso(ts),status:'OK'};
}
export function parseBinance(j,symbol,now){
 if(METALS.has(symbol)||j?.symbol!==symbol+'USDT')throw Error('INSTRUMENT_MISMATCH');
 const p=price(j.lastPrice),bid=price(j.bidPrice),ask=price(j.askPrice),ts=Number(j.closeTime);
 if(!pos(p)||!pos(bid)||!pos(ask)||ask<bid||!Number.isFinite(ts)||ts>now||now-ts>QUOTE_TTL)throw Error('STALE_OR_INVALID_QUOTE');
 return {symbol,instrument:j.symbol,venue:'BINANCE_PUBLIC_DATA',market:'SPOT',quote:'USDT',price:p,bid,ask,spread_bps:(ask-bid)/((ask+bid)/2)*10000,source_at:iso(ts),status:'OK'};
}
async function read(url,kind='json',max=1000000,permit=()=>true){
 if(!permit())throw Error('REQUEST_BUDGET');
 const options=()=>({headers:{'Accept':kind==='json'?'application/json':'application/rss+xml, application/xml, text/xml','User-Agent':'ATLAS-public-observatory/1.0'},signal:AbortSignal.timeout(8000),redirect:'follow',cf:{cacheTtl:0}});
 let r=await fetch(url,options());
 // One bounded retry only; honor long Retry-After by leaving this cycle unavailable.
 if([429,503].includes(r.status)){
  const header=r.headers.get('retry-after'),seconds=header===null?1:Number(header),delay=Number.isFinite(seconds)?seconds*1000:Date.parse(header)-Date.now();
  if(delay>=0&&delay<=2000){await r.body?.cancel();await new Promise(resolve=>setTimeout(resolve,delay));if(!permit())throw Error('REQUEST_BUDGET');r=await fetch(url,options())}
 }
 if(!r.ok)throw Error('HTTP_'+r.status);if(Number(r.headers.get('content-length'))>max)throw Error('SIZE_LIMIT');
 const raw=await r.text();if(raw.length>max)throw Error('SIZE_LIMIT');return kind==='json'?JSON.parse(raw):raw;
}
export function parseCoinbase(j,symbol,now){
 if(METALS.has(symbol))throw Error('INSTRUMENT_MISMATCH');
 const p=price(j.price),bid=price(j.bid),ask=price(j.ask),ts=Date.parse(j.time);
 if(!pos(p)||!pos(bid)||!pos(ask)||ask<bid||!Number.isFinite(ts)||ts>now||now-ts>QUOTE_TTL)throw Error('STALE_OR_INVALID_QUOTE');
 return {symbol,instrument:symbol+'-USD',venue:'COINBASE_EXCHANGE',market:'SPOT',quote:'USD',price:p,bid,ask,spread_bps:(ask-bid)/((ask+bid)/2)*10000,source_at:iso(ts),status:'OK'};
}
// Gate REST order books have source clocks; midpoint is explicitly distinct from last trade.
export function parseGateBook(book,meta,symbol,now){
 const metal=METALS.has(symbol),instrument=symbol+'_USDT';
 if(metal?meta?.name!==instrument||meta.type!=='direct'||meta.in_delisting!==false||meta.status!=='trading'||meta.contract_type!=='metals':meta?.id!==instrument||meta.base!==symbol||meta.quote!=='USDT'||meta.trade_status!=='tradable')throw Error('INSTRUMENT_MISMATCH');
 const bid=price(metal?book?.bids?.[0]?.p:book?.bids?.[0]?.[0]),ask=price(metal?book?.asks?.[0]?.p:book?.asks?.[0]?.[0]);
 const ts=Number(book?.current)*(metal?1000:1),updated=Number(book?.update)*(metal?1000:1);
 if(!pos(bid)||!pos(ask)||ask<bid||![ts,updated].every(t=>Number.isFinite(t)&&t<=now&&now-t<=QUOTE_TTL)||updated>ts)throw Error('STALE_OR_INVALID_QUOTE');
 return {symbol,instrument,venue:'GATE_PUBLIC',market:metal?'PERPETUAL_PROXY':'SPOT',quote:'USDT',price:(bid+ask)/2,price_kind:'ORDER_BOOK_MIDPOINT',bid,ask,spread_bps:(ask-bid)/((ask+bid)/2)*10000,source_at:iso(ts),book_updated_at:iso(updated),status:'OK'};
}
export async function batchQuotes(){
 const batches={};let requests=0,catalogPromise;
 const quoteRead=(url,max=1000000)=>read(url,'json',max,()=>++requests<=48);
 const catalogs=()=>catalogPromise??=(async()=>{const result={};await Promise.all([['SPOT','spot/currency_pairs'],['SWAP','futures/usdt/contracts']].map(async([type,path])=>{try{const rows=await quoteRead('https://api.gateio.ws/api/v4/'+path,5000000);if(!Array.isArray(rows))throw Error('INVALID_CATALOG');result[type]=new Map(rows.map(r=>[r.id||r.name,r]))}catch(e){result[type]={error:e.message}}}));return result})();
 await Promise.all(['SPOT','SWAP'].map(async type=>{try{const j=await quoteRead('https://www.okx.com/api/v5/market/tickers?instType='+type);if(j.code!=='0'||!Array.isArray(j.data))throw Error('INVALID_BATCH');batches[type]={rows:new Map(j.data.map(r=>[r.instId,r]))}}catch(e){batches[type]={error:e.message}}}));
 return pooled(SYMBOLS,async symbol=>{const type=METALS.has(symbol)?'SWAP':'SPOT',id=symbol+(type==='SWAP'?'-USDT-SWAP':'-USDT'),b=batches[type],attempts={};
 try{return {...parseOKX({code:'0',data:[b.rows?.get(id)]},symbol,Date.now()),attempts}}catch(e){attempts.OKX=b.error||e.message}
 try{const c=(await catalogs())[type],meta=c instanceof Map?c.get(symbol+'_USDT'):null;if(!meta)throw Error(c?.error||'CATALOG_MISSING');const path=METALS.has(symbol)?'futures/usdt/order_book?contract=':'spot/order_book?currency_pair=';return {...parseGateBook(await quoteRead('https://api.gateio.ws/api/v4/'+path+symbol+'_USDT&limit=1'),meta,symbol,Date.now()),attempts}}catch(e){attempts.GATE_PUBLIC=e.message}
 if(!METALS.has(symbol)){
  try{return {...parseCoinbase(await quoteRead('https://api.exchange.coinbase.com/products/'+symbol+'-USD/ticker'),symbol,Date.now()),attempts}}catch(e){attempts.COINBASE_EXCHANGE=e.message}
  try{return {...parseBinance(await quoteRead('https://data-api.binance.vision/api/v3/ticker/24hr?symbol='+symbol+'USDT'),symbol,Date.now()),attempts}}catch(e){attempts.BINANCE_PUBLIC_DATA=e.message}
 }
 return {symbol,status:'UNAVAILABLE',attempts};
 },2);
}
async function pooled(values,fn,n=4){const out=new Array(values.length);let next=0;await Promise.all(Array.from({length:Math.min(n,values.length)},async()=>{while(next<values.length){const i=next++;out[i]=await fn(values[i])}}));return out}
export function movement(current,previous,now){
 if(current.status!=='OK'||previous?.status!=='OK'||current.venue!==previous.venue||current.instrument!==previous.instrument||current.market!==previous.market||current.quote!==previous.quote||(current.price_kind||'LAST_TRADE')!==(previous.price_kind||'LAST_TRADE')||!pos(previous.price))return null;
 const elapsed=Date.parse(current.source_at)-Date.parse(previous.source_at);
 if(elapsed<60000||elapsed>LOOP_TTL||!fresh(current.source_at,now,QUOTE_TTL))return null;
 const change=100*(current.price/previous.price-1),direction=change>=3?'UP':change<=-2?'DOWN':null;
 return direction?{symbol:current.symbol,direction,change_pct:change,interval_seconds:elapsed/1000,venue:current.venue,instrument:current.instrument,quote:current.quote,market:current.market,observed_at:current.source_at,previous_at:previous.source_at,previous_price:previous.price,price:current.price,kind:'OBSERVED_MOVEMENT_NOT_PREDICTION',execution_authorized:false}:null;
}
export function reduceQuotes(previous,rows,started,completed,trigger){
 const before=new Map((previous?.rows||[]).map(r=>[r.symbol,r])),events=[...(previous?.events||[])],active={};
 const add=e=>events.push({id:completed+':'+e.kind+':'+(e.symbol||''),at:iso(completed),...e});
 for(const r of rows){const old=before.get(r.symbol),outage='OUTAGE:'+r.symbol,move='MOVE:'+r.symbol;
  if(r.status!=='OK'){active[outage]=true;if(!previous?.active?.[outage])add({kind:'SOURCE_UNAVAILABLE',symbol:r.symbol});if(old?.status==='OK')r.last_valid={price:old.price,source_at:old.source_at,venue:old.venue,instrument:old.instrument,quote:old.quote,market:old.market,price_kind:old.price_kind};else if(old?.last_valid)r.last_valid=old.last_valid;continue}
  if(previous?.active?.[outage])add({kind:'SOURCE_RECOVERED',symbol:r.symbol});
  const m=movement(r,old,completed);if(m){active[move]=m.direction;if(previous?.active?.[move]!==m.direction)add(m)}
 }
 const valid=rows.filter(r=>r.status==='OK').length;
 return {schema:'ATLAS_CONTINUOUS_QUOTES_V1',mode:'OBSERVATION_ONLY',execution_authorized:false,generated_at:iso(started),completed_at:iso(completed),last_cron_at:trigger==='CRON'?iso(started):previous?.last_cron_at||null,last_trigger:trigger,runs:(previous?.runs||0)+1,cron_runs:(previous?.cron_runs||0)+(trigger==='CRON'?1:0),status:valid===rows.length?'OK':valid?'PARTIAL':'UNAVAILABLE',coverage:{requested:SYMBOLS.length,valid,missing:rows.filter(r=>r.status!=='OK').map(r=>r.symbol)},rows,active,events:events.slice(-150),next_due_at:iso(started+120000),max_cycle_age_ms:LOOP_TTL,quote_max_age_ms:QUOTE_TTL};
}
export const SOURCES=[
 {id:'fed',category:'macro',url:'https://www.federalreserve.gov/feeds/press_all.xml',hosts:['federalreserve.gov']},
 {id:'ecb',category:'macro',url:'https://www.ecb.europa.eu/rss/press.html',hosts:['ecb.europa.eu']},
 {id:'sec',category:'equity',url:'https://www.sec.gov/news/pressreleases.rss',hosts:['sec.gov']},
 {id:'cme',category:'metals',url:'https://investor.cmegroup.com/rss/news-releases.xml',hosts:['cmegroup.com']},
 {id:'cbi',category:'iran',url:'https://www.cbi.ir/NewsRss.aspx?ln=fa',hosts:['cbi.ir']},
 {id:'nasdaq',category:'equity',url:'https://nasdaqtrader.com/rss.aspx?categorylist=0&feed=currentheadlines',hosts:['nasdaqtrader.com']},
 {id:'coinbase_status',category:'exchange_health',url:'https://status.coinbase.com/api/v2/incidents.json',hosts:['status.coinbase.com'],json:true}
];
const clean=s=>String(s||'').replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g,'$1').replace(/<[^>]*>/g,' ').replace(/&amp;/g,'&').replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/\s+/g,' ').trim().slice(0,300);
function field(xml,name){return xml.match(new RegExp('<'+name+'(?:\\s[^>]*)?>([\\s\\S]*?)<\\/'+name+'>','i'))?.[1]||''}
function allowedUrl(value,hosts){try{const u=new URL(value);return u.protocol==='https:'&&!u.username&&!u.password&&(!u.port||u.port==='443')&&hosts.some(h=>u.hostname===h||u.hostname.endsWith('.'+h))}catch{return false}}
export function parseRSS(raw,source,now){
 if(!/<(?:rss|feed|rdf:RDF)\b/i.test(raw))throw Error('INVALID_RSS');
 const items=raw.match(/<item\b[^>]*>[\s\S]*?<\/item>/gi)||raw.match(/<entry\b[^>]*>[\s\S]*?<\/entry>/gi)||[];const out=[];
 for(const item of items.slice(0,50)){const title=clean(field(item,'title')),url=clean(field(item,'link'))||item.match(/<link[^>]*href=["']([^"']+)["']/i)?.[1],date=clean(field(item,'pubDate')||field(item,'published')||field(item,'updated')||field(item,'dc:date')),ts=Date.parse(date);
  if(!title||!allowedUrl(url,source.hosts)||!Number.isFinite(ts)||ts>now||now-ts>7*86400000)continue;
  out.push({title,url,source:source.id,category:source.category,published_at:iso(ts),direction:'UNASSESSED',kind:'SOURCE_NEWS_NOT_TRADE_SIGNAL'});
 }return out.slice(0,12);
}
async function newsSource(source){try{const raw=await read(source.url,source.json?'json':'text',750000),now=Date.now();let items;
 if(source.json){if(!Array.isArray(raw.incidents))throw Error('INVALID_INCIDENTS');items=raw.incidents.slice(0,20).filter(x=>allowedUrl(x.shortlink,source.hosts)&&fresh(x.created_at,now,7*86400000)).map(x=>({source:source.id,category:source.category,title:clean(x.name),url:x.shortlink,published_at:iso(Date.parse(x.created_at)),incident_status:clean(x.status),direction:'UNASSESSED',kind:'EXCHANGE_STATUS_NOT_TRADE_SIGNAL'}))}else items=parseRSS(raw,source,now);
 return {source:source.id,status:'OK',fetched_at:iso(now),items,recent_items:items.filter(e=>fresh(e.published_at,now,72*3600000)).length};
 }catch(e){return {source:source.id,status:'UNAVAILABLE',reason:e.message,items:[]}}}
export async function collectQuotes(env,trigger){const started=Date.now(),previous=await env.OBSERVATORY.get('quotes','json'),rows=await batchQuotes(),data=reduceQuotes(previous,rows,started,Date.now(),trigger);await env.OBSERVATORY.put('quotes',JSON.stringify(data));return {status:data.status,coverage:data.coverage,runs:data.runs}}
export async function collectNews(env,trigger){const started=Date.now(),previous=await env.OBSERVATORY.get('news','json'),results=await pooled(SOURCES,newsSource,3),items=results.flatMap(r=>r.items).sort((a,b)=>Date.parse(b.published_at)-Date.parse(a.published_at)),known=new Set(previous?.seen||[]),seen=items.map(x=>x.url+'|'+x.published_at),events=[...(previous?.events||[])];
 for(const item of items)if(!known.has(item.url+'|'+item.published_at))events.push({...item,first_observed_at:iso(started)});
 const valid=results.filter(r=>r.status==='OK').length,data={schema:'ATLAS_CONTINUOUS_NEWS_V1',mode:'OBSERVATION_ONLY',execution_authorized:false,generated_at:iso(started),completed_at:iso(Date.now()),last_cron_at:trigger==='CRON'?iso(started):previous?.last_cron_at||null,last_trigger:trigger,runs:(previous?.runs||0)+1,cron_runs:(previous?.cron_runs||0)+(trigger==='CRON'?1:0),status:valid===SOURCES.length?'OK':valid?'PARTIAL':'UNAVAILABLE',coverage:{requested:SOURCES.length,valid},sources:results.map(({items,...r})=>r),items:items.slice(0,45),events:events.slice(-80),seen:[...new Set([...seen,...(previous?.seen||[])])].slice(0,400),max_cycle_age_ms:NEWS_TTL};
 await env.OBSERVATORY.put('news',JSON.stringify(data));return {status:data.status,coverage:data.coverage,runs:data.runs};
}
function headers(){return {'Content-Type':'application/json; charset=utf-8','Access-Control-Allow-Origin':'*','Access-Control-Allow-Methods':'GET, OPTIONS','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'}}
const response=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:headers()});
function publicData(data,now,kind){if(!data)return {schema:'ATLAS_MONITOR_PENDING_V1',status:'PENDING',served_at:iso(now)};const p={...data,served_at:iso(now),cycle_fresh:fresh(data.generated_at,now,kind==='quotes'?LOOP_TTL:NEWS_TTL)};delete p.seen;delete p.active;if(kind==='quotes')p.rows=p.rows.map(r=>({...r,status:r.status==='OK'&&!fresh(r.source_at,now,QUOTE_TTL)?'STALE':r.status}));return p}
export default {
 async scheduled(event,env,ctx){ctx.waitUntil((event.cron===NEWS_CRON?collectNews(env,'CRON'):collectQuotes(env,'CRON')).then(r=>console.log(JSON.stringify({event:'ATLAS_CRON_COMPLETED',cron:event.cron,...r}))));},
 async fetch(request,env){const u=new URL(request.url);
  if(request.method==='OPTIONS')return new Response(null,{headers:headers()});
  if(request.method==='POST'&&u.pathname==='/internal/run'){if(!env.BOOTSTRAP_TOKEN||request.headers.get('Authorization')!=='Bearer '+env.BOOTSTRAP_TOKEN)return response({error:'UNAUTHORIZED'},401);const kind=u.searchParams.get('kind');if(!['quotes','news'].includes(kind))return response({error:'INVALID_KIND'},400);try{return response(await(kind==='quotes'?collectQuotes(env,'MANUAL_TEST'):collectNews(env,'MANUAL_TEST')))}catch(e){return response({error:'COLLECTION_FAILED',reason:e.message},503)}}
  if(request.method!=='GET')return response({error:'METHOD_NOT_ALLOWED'},405);
  if(['/api/quotes','/api/news'].includes(u.pathname)){const kind=u.pathname.endsWith('quotes')?'quotes':'news';let data=await env.OBSERVATORY.get(kind,'json');if(!data){await(kind==='quotes'?collectQuotes(env,'INITIALIZE'):collectNews(env,'INITIALIZE'));data=await env.OBSERVATORY.get(kind,'json')}return response(publicData(data,Date.now(),kind))}
  if(u.pathname==='/health'||u.pathname==='/'){const [quotes,news]=await Promise.all(['quotes','news'].map(k=>env.OBSERVATORY.get(k,'json'))),now=Date.now();return response({schema:'ATLAS_CONTINUOUS_HEALTH_V1',served_at:iso(now),schedule:{quotes:QUOTE_CRON,news:NEWS_CRON},mode:'OBSERVATION_ONLY',execution_authorized:false,quotes:quotes?{generated_at:quotes.generated_at,last_cron_at:quotes.last_cron_at,cron_runs:quotes.cron_runs,runs:quotes.runs,status:quotes.status,coverage:quotes.coverage,cycle_fresh:fresh(quotes.generated_at,now,LOOP_TTL)}:{status:'PENDING'},news:news?{generated_at:news.generated_at,last_cron_at:news.last_cron_at,cron_runs:news.cron_runs,runs:news.runs,status:news.status,coverage:news.coverage,cycle_fresh:fresh(news.generated_at,now,NEWS_TTL)}:{status:'PENDING'}})}
  return response({error:'NOT_FOUND'},404);
 }
};
