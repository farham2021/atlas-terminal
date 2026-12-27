const test=require('node:test'),assert=require('node:assert/strict'),{analyticalCoverage:C}=require('../docs/atlas-professional.js');
const now=Date.parse('2026-12-15T00:00:00Z'),at=new Date(now).toISOString();
function fixtures(){const keys=['USD_IRR','EUR_IRR','AED_IRR','TRY_IRR','USDT_IRR','GOLD18','COIN_EMAMI','COIN_AZADI','COIN_HALF','COIN_QUARTER'];const assets=['BTC','ETH','SOL'].map(symbol=>({symbol,source:'OKX_SWAP',timeframes:Object.fromEntries(['1h','4h','1d'].map(tf=>[tf,{status:'OK',source:'OKX_SWAP',closed_at:at,bars:220}]))}));const symbols=Object.fromEntries(assets.map(a=>[a.symbol,{status:'OK',funding_rate_pct:0,funding_observed_at:at,oi_at:at,open_interest_usd:1}]));return [{ts_utc:at,status:'PARTIAL',errors:{iran_fx:'PARTIAL','mtf:GRAM:1d':'SHORT_HISTORY'},top50:{items:Array(50).fill({})},derivatives:{status:'OK',symbols},assets:[{symbol:'GRAM',timeframes:{'1d':{status:'SHORT_HISTORY',bars:180}}},...assets]},{effective:10,rows:keys.map((covers,i)=>({covers,data_class:i<3?'COMPUTED':'OBSERVED',price_toman:10,captured_at:at}))}];}
test('effective FX resolves aggregate dependency; short history remains symbol-only',()=>{const [p,f]=fixtures(),r=C(p,f,now);assert.equal(r.state,'SYMBOL_LIMITED');assert.deepEqual(r.limited,['GRAM']);assert.equal(p.assets[0].timeframes['1d'].bars,180)});
test('no optimistic override when V6.1 absent or stale FX rows',()=>{let [p,f]=fixtures();assert.equal(C(p,null,now).state,'PARTIAL');f.rows[0].captured_at=new Date(now-7200001).toISOString();assert.equal(C(p,f,now).state,'PARTIAL')});
test('unknown error is preserved despite full effective rates',()=>{const [p,f]=fixtures();p.errors['perp:BTC']='UNAVAILABLE';assert(C(p,f,now).reasons.includes('perp:BTC'))});
test('short history exception cannot cover mismatched actual failure',()=>{const [p,f]=fixtures();p.assets[0].timeframes['1d'].status='UNAVAILABLE';assert.equal(C(p,f,now).state,'PARTIAL')});
test('stale snapshot, missing derivatives and top50 remain partial',()=>{for(const kind of ['age','derivatives','top50']){const [p,f]=fixtures();if(kind==='age')p.ts_utc=new Date(now-4500001).toISOString();if(kind==='derivatives')p.derivatives.status='PARTIAL';if(kind==='top50')p.top50.items.pop();assert.equal(C(p,f,now).state,'PARTIAL')}});
test('unexplained partial is not relabeled healthy',()=>{const [p,f]=fixtures();p.errors={};assert.equal(C(p,f,now).state,'PARTIAL')});

const {globalCoverage:G,derivativesHealth:D}=require('../docs/atlas-professional.js');
test('membership is independent of quote freshness and rejects rank and ID conflicts',()=>{
 const rows=Array.from({length:50},(_,i)=>({global_rank:i+1,id:'a'+i,price_usd:1,price_at:at,price_status:'OBSERVED'}));
 const u={global_top50:rows}; rows[7].price_at=new Date(now-3600001).toISOString();
 assert.deepEqual(G(u,now),{members:50,fresh:49});
 rows[7].global_rank=1;assert.equal(G(u,now),null);rows[7].global_rank=8;rows[7].id='a1';assert.equal(G(u,now),null);
});
test('derivative receipt does not refresh delayed funding or missing open interest',()=>{
 const [p,f]=fixtures(),d=p.derivatives;assert.equal(D(d,now+900000),'OK');
 d.symbols.BTC.funding_observed_at=new Date(now-900001).toISOString();assert.equal(D(d,now),'DELAYED_OR_INVALID');
 assert.equal(C(p,f,now).state,'PARTIAL');delete d.symbols.ETH;assert.equal(D(d,now),'INCOMPLETE');
});
test('engine clock alone cannot authorize an old 1h or mismatched daily observation',()=>{
 for(const kind of ['close','source','history','duplicate']){
  const [p,f]=fixtures(),a=p.assets[1],r=a.timeframes;
  if(kind==='close')r['1h'].closed_at=new Date(now-3600000).toISOString();
  if(kind==='source')r['4h'].source='OTHER';
  if(kind==='history')r['1d'].bars=219;
  if(kind==='duplicate')p.assets.push(a);
  assert(C(p,f,now).reasons.includes('CANDLE_UNVERIFIED_BTC'));
 }
});
