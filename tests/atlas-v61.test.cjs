const test=require('node:test'),assert=require('node:assert/strict'),crypto=require('node:crypto'),P=require('../docs/atlas-v61.js');
const now=Date.parse('2026-12-14T16:00:00Z');
test('small observed prices retain nonzero magnitude and sign',()=>{for(const v of [0.0000007,0.00000491,1e-14,-0.0000007,Number.MIN_VALUE]){const rendered=P.formatNumber(v);assert.notEqual(Number(rendered),0);assert.equal(Math.sign(Number(rendered)),Math.sign(v));assert(Math.abs(Number(rendered)/v-1)<1e-6)}});
test('missing and nonfinite numbers are never rendered as an observed zero',()=>{for(const v of [null,undefined,NaN,Infinity,'0.0000007'])assert.equal(P.formatNumber(v),'ناموجود');assert.equal(P.formatNumber(0),'0')});
test('ordinary price formatting remains readable',()=>{assert.equal(P.formatNumber(45713.25),'45,713.25');assert.equal(P.formatNumber(12.3456789),'12.34568')});
const p=()=>({schema:'ATLAS_V61_V1',generated_at:new Date(now).toISOString(),mode:'RESEARCH_AND_FORWARD_PAPER_ONLY',execution_authorized:false,policy:{daily_min_bars:220,rr_min:2,production_parameter_changes:false},diagnostics:[],mtf:[],forward:{kind:'FORWARD_PAPER',records:[]},learning:{production_parameters_changed:false}});
function wrap(x){const payload=JSON.stringify(x);return {schema:x.schema,payload,sha256:crypto.createHash('sha256').update(payload).digest('hex')}}
test('valid public research envelope and policy',async()=>{const r=await P.validate(wrap(p()),now,crypto.webcrypto);assert.equal(r.execution_authorized,false)});
test('changed hash, weakened 220 gate and auto parameter mutation fail closed',async()=>{let e=wrap(p());e.payload+=' ';await assert.rejects(P.validate(e,now,crypto.webcrypto));for(const field of ['bars','parameters']){const x=p();if(field==='bars')x.policy.daily_min_bars=219;else x.learning.production_parameters_changed=true;await assert.rejects(P.validate(wrap(x),now,crypto.webcrypto));}});
test('stale cache is allowed only as history; rollback and equal-time conflict are rejected',async()=>{const x=p();x.generated_at=new Date(now-3600000).toISOString();await assert.rejects(P.validate(wrap(x),now,crypto.webcrypto));const r=await P.validate(wrap(x),now,crypto.webcrypto,null,{allowStale:true});assert.equal(P.fresh(r,now),false);const latest=await P.validate(wrap(p()),now,crypto.webcrypto);await assert.rejects(P.validate(wrap(x),now,crypto.webcrypto,latest,{allowStale:true}));const changed=p();changed.diagnostics=[{symbol:'BTC'}];await assert.rejects(P.validate(wrap(changed),now,crypto.webcrypto,latest));});
test('calendar months, weeks and individual TF clocks remain independent of snapshot age',()=>{assert.equal(P.boundary(now,'1M'),Date.UTC(2026,11,1));assert.equal(P.boundary(now,'1W'),Date.UTC(2026,11,14));assert(P.usableTf({status:'OK',timeframe:'1H',closed_at:new Date(now).toISOString()},now));assert(!P.usableTf({status:'OK',timeframe:'1H',closed_at:new Date(now-3600000).toISOString()},now));});
test('source selector uses official HTTPS destinations and unresolved names have no guessed URL',()=>{assert.equal(Object.keys(P.SOURCE_LINKS).length,11);assert.equal(P.SOURCE_LINKS.TradingSignals,'https://tradingsignals.app/');assert.equal(P.SOURCE_LINKS.FreeCryptoSignals,'https://cryptet.com/en/');assert(Object.values(P.SOURCE_LINKS).filter(Boolean).every(x=>new URL(x).protocol==='https:'));});

test('numeric audit mismatch blocks a timeframe even if status claims OK',()=>{const t={status:'OK',timeframe:'1H',closed_at:new Date(now).toISOString(),indicator_audit:{status:'MISMATCH'}};assert.equal(P.usableTf(t,now),false);t.indicator_audit.status='PASS';assert.equal(P.usableTf(t,now),true)});
test('audit detail preserves numerical checks without dumping frozen raw candles',()=>{const x={indicator_audit:{status:'PASS',checks:{rsi14:{reported:50,reference:50}},frozen_input_available:true,frozen_evidence:{input:{rows:[[1,2,3]]}}}};const s=P.indicatorAuditSummary(x);assert.equal(s.status,'PASS');assert.equal(s.checks.rsi14.reference,50);assert.equal(s.frozen_input_available,true);assert.equal(s.frozen_evidence,undefined);assert.equal(P.indicatorAuditSummary({}).status,'NOT_CHECKED');assert(x.indicator_audit.frozen_evidence)});

const ago=seconds=>new Date(now-seconds*1000).toISOString();
const response=e=>({ok:true,text:async()=>JSON.stringify(e)});
test('public replay cannot bypass watermark with a different UTC offset',async()=>{
 const prior=await P.validate(wrap(p()),now,crypto.webcrypto);
 await assert.rejects(P.validate(wrap({...p(),generated_at:'2026-12-14T17:00:00+01:00'}),now,crypto.webcrypto,prior),/CONFLICT/);
});
test('weaker or missing RR policy fails closed even on saved history',async()=>{
 for(const value of [null,undefined,'2',1.999]){let r=p();r.policy.rr_min=value;
  await assert.rejects(P.validate(wrap(r),now,crypto.webcrypto,null,{allowStale:true}),/POLICY/)}
});
test('tampered primary falls back only to an independently verified public copy',async()=>{
 const seen=[];const fetch=async(url,opt)=>{seen.push(url);assert.equal(opt.credentials,'omit');assert.equal(opt.redirect,'error');
  return response(seen.length===1?{...wrap(p()),sha256:'0'.repeat(64)}:wrap(p()))};
 const value=await P.readVerified(fetch,crypto.webcrypto,null,()=>now);
 assert.equal(value.provider,'jsDelivr');assert.equal(value.failures[0],'GitHub HASH');assert.equal(seen.length,2);
 assert.equal(new URL(seen[1]).hostname,'cdn.jsdelivr.net');assert.equal(value.payload.generated_at,p().generated_at);
});
test('primary success makes only one request',async()=>{
 let n=0;const x=await P.readVerified(async()=>{n++;return response(wrap(p()))},crypto.webcrypto,null,()=>now);
 assert.equal(n,1);assert.equal(x.provider,'GitHub');
});
test('both transports reject rollback, stale and invalid data without leaking errors',async()=>{
 const prior=await P.validate(wrap(p()),now,crypto.webcrypto);
 for(const dt of [1,2000,-1]){
  let n=0;await assert.rejects(P.readVerified(async()=>{if(++n===1)throw Error('private URL');return response(wrap({...p(),generated_at:ago(dt)}))},crypto.webcrypto,prior,()=>now),
  e=>!e.message.includes('private')&&/ROLLBACK|STALE/.test(e.message));assert.equal(n,2)
 }
});
function display(){
 const market={status:'VERIFIED',at:ago(0)};
 const quote={id:'test',global_rank:1,symbol:'TEST',price_at:ago(3599),price_status:'OBSERVED',price_usd:80};
 const row={covers:'USD_IRR',price_toman:123,captured_at:ago(7199),data_class:'OBSERVED'};
 const review={state:'REVIEW',source_at:ago(0),reference_at:ago(0),reference_rr_net:2,rr_net_scenario:2.1,execution_authorized:false,symbol:'TEST',reasons:[],
   remaining:[],reference_price:100,entry_distance_pct:0,rr_gross:2.4,reference_rr_gross:2.3,
   checks:{daily_220:true,current_4h:true,current_1h:true,rr_after_cost:true,rr_gross:true,snapshot_fresh:true,canonical_research:true,side:true,entry_distance:true,alignment:true,geometry:true,reference_rr:true,reference_clock:true,unique_asset:true}};
 return {...p(),health:{market,radar:{...market}},fx:{effective:10,rows:[row,{...row,covers:'EUR_IRR',data_class:'COMPUTED',inputs_at:[ago(1),'2026-12-10']}]},
  universe:{global_top50:[quote],opportunity_top50:[quote]},news:[{news_freshness:'FRESH',published_at:ago(7199)}],
  diagnostics:[review],opportunity_ranking:[review],fast_radar:{mode:'SHADOW_OBSERVATION_ONLY',status:'CURRENT',execution_authorized:false,generated_at:ago(0),
   checked_at:ago(0),expected_close:ago(0),targeted:1,observed:1,rows:[{symbol:'TEST',venue:'CI_ONLY',contract:'TEST-USDT',closed_at:ago(0),close:80}]}};
}
test('duplicate identities or ranks cannot inflate either global coverage count',()=>{
 for(const change of [{id:'test'},{global_rank:1},{id:' '},{global_rank:true},{global_rank:51}]){
  const x=display(),rows=x.universe.global_top50;
  rows.push({...rows[0],id:'other',global_rank:2,...change});
  const u=P.currentView(x,now).universe;
  assert.equal(u.global_member_count,null);
  assert.equal(u.fresh_global_prices,null);
 }
});
test('timestamps after publication cannot mature into valid prices or effective rates',()=>{
 const x=display();
 x.universe.global_top50[0].price_at=ago(-1);
 x.fx.rows[0].captured_at=ago(-1);
 x.fx.rows[1].inputs_at=[ago(-1)];
 const view=P.currentView(x,now+1000);
 assert.equal(view.universe.fresh_global_prices,0);
 assert.equal(view.fx.effective,0);
});
test('row prices, FX and news expire independently, global ranks retained and hash input unchanged',()=>{
 const x=display(),before=JSON.stringify(x);
 const good=P.currentView(x,now);assert.equal(good.universe.fresh_global_prices,1);
 assert.equal(good.fx.direct,1);assert.equal(good.fx.effective,2);assert.equal(good.news[0].news_freshness,'FRESH');
 const expired=P.currentView(x,now+1001);
 assert.equal(expired.universe.global_top50.length,1);assert.equal(expired.universe.global_top50[0].price_usd,null);
 assert.equal(expired.universe.opportunity_top50.length,0);assert.equal(expired.fx.effective,0);
 assert.equal(expired.news[0].news_freshness,'STALE_OR_UNKNOWN');assert.equal(P.nextUpdate(x,now),now+1001);
 assert.equal(JSON.stringify(x),before);
});
test('invalid, missing and five-day FX bases are excluded without extending the calendar TTL',()=>{
 for(const t of ['2026-12-09','2026-12-15','2026-11-31','bad',null,ago(-1)]){const x=display();x.fx.rows[1].inputs_at=[t];assert.equal(P.currentView(x,now).fx.effective,1)}
});
test('numeric gross and net evidence cannot be replaced by flags for reviews or distance-only rows',()=>{
 for(const k of ['rr_gross','reference_rr_gross','rr_net_scenario','reference_rr_net']){
  for(const bad of [undefined,null,'3',1.999,NaN,Infinity,true]){
   const x=display(),d=x.diagnostics[0];d[k]=bad;
   const v=P.currentView(x,now);
   assert.equal(v.diagnostics[0].state,'WAIT');assert.equal(v.universe.opportunity_top50.length,0);
   assert.equal(v.opportunity_ranking[0].state,'WAIT');
   Object.assign(d,{state:'WAIT',entry_distance_pct:.4,reasons:['entry_distance'],remaining:['entry_distance']});
   d.checks.entry_distance=false;assert.equal(P.currentView(x,now).near_entry.length,0);
  }
 }
 for(const patch of [{entry_distance_pct:.251},{entry_distance_pct:null},{reference_price:0},{rr_net_scenario:3},{remaining:['side']}]){
  const x=display();Object.assign(x.diagnostics[0],patch);assert.equal(P.currentView(x,now).diagnostics[0].state,'WAIT');
 }
 const x=display();x.diagnostics.push({...x.diagnostics[0]});assert.ok(P.currentView(x,now).diagnostics.every(r=>r.state==='WAIT'));
});
test('current files do not keep analytical clocks current after a boundary or an identity conflict',()=>{
 const x=display(),row=x.diagnostics[0];
 x.diagnostics=['BTC','ETH','SOL'].map(symbol=>({...row,symbol,state:'WAIT',checks:{...row.checks}}));
 assert.deepEqual(P.currentView(x,now).analytical_clocks,{market:true,radar:true});
 assert.deepEqual(P.currentView(x,now,true).analytical_clocks,{market:false,radar:false});
 const later=P.currentView(x,now+900000);
 assert.deepEqual(later.analytical_clocks,{market:true,radar:false});
 assert.equal(later.fast_radar.status,'CURRENT_CLOSED_BAR_MISSING');
 assert.equal(x.fast_radar.status,'CURRENT');
 x.diagnostics[0].checks.current_4h=false;x.fast_radar.rows.push(x.fast_radar.rows[0]);
 x.fast_radar.targeted=x.fast_radar.observed=2;
 assert.deepEqual(P.currentView(x,now).analytical_clocks,{market:false,radar:false});
 x.fast_radar.rows.pop();x.fast_radar.observed=1;x.fast_radar.status='PARTIAL';
 assert.equal(P.currentView(x,now).analytical_clocks.radar,true);
 x.health.radar.status='UNAVAILABLE';assert.equal(P.currentView(x,now).fast_radar.rows.length,0);
});
test('saved history cannot present current quotes, radar observations, reviews or fresh news',()=>{
 const x=P.currentView(display(),now,true);
 assert.equal(x.fx.effective,0);assert.equal(x.universe.fresh_global_prices,0);
 assert.equal(x.diagnostics[0].state,'WAIT');assert.equal(x.opportunity_ranking[0].state,'WAIT');
 assert.equal(x.fast_radar.rows.length,0);assert.equal(x.news[0].news_freshness,'STALE_OR_UNKNOWN');
});
test('15m close expires before the parent file; observations never replace the gate',()=>{
 const x=display();assert.equal(P.currentView(x,now).fast_radar.rows.length,1);
 assert.equal(P.currentView(x,now+900000).fast_radar.rows.length,0);
 x.fast_radar.execution_authorized=true;assert.equal(P.currentView(x,now).fast_radar.rows.length,0);
});
test('new hour or insufficient observed RR immediately withdraws REVIEW',()=>{
 const x=display();assert.equal(P.currentView(x,now).diagnostics[0].state,'REVIEW');
 x.diagnostics[0].reference_rr_net=1.99;assert.equal(P.currentView(x,now).diagnostics[0].state,'WAIT');
 x.diagnostics[0].reference_rr_net=2;x.generated_at=ago(-3500);
 assert.equal(P.currentView(x,now+3600000).diagnostics[0].state,'WAIT');
});

function sampleMarket(){
 const x=p();
 x.mtf=[{symbol:'BTC',market:'PERPETUAL',derivatives:{source:'OKX_SWAP',instrument:'BTC-USDT-SWAP',
  funding_rate_pct:0,funding_observed_at:ago(899),funding_status:'FRESH',oi_at:ago(130),open_interest_usd:71,open_interest_status:'FRESH'}}];
 return x;
}
test('funding expires independently even at a recent snapshot and a zero funding rate is valid',()=>{
 const x=sampleMarket();
 assert.equal(P.nextUpdate(x,now),now+1001);
 const at=P.currentView(x,now+1000).mtf[0].derivatives,after=P.currentView(x,now+1001).mtf[0].derivatives;
 assert.equal(at.funding_rate_pct,0);assert.equal(after.funding_rate_pct,null);
 assert.equal(after.open_interest_usd,71);assert.equal(after.status,'PARTIAL');
 assert.equal(x.mtf[0].derivatives.funding_rate_pct,0);
});
test('cached, future, unidentified and legacy derivative quotes never count as fresh',()=>{
 const x=sampleMarket();
 assert.equal(P.currentView(x,now,true).mtf[0].derivatives.status,'UNAVAILABLE');
 for(const change of [{source:''},{oi_at:ago(-1)},{open_interest_usd:-2},{open_interest_status:undefined},{oi_at:null}]){
  const y=sampleMarket();Object.assign(y.mtf[0].derivatives,change);
  assert.equal(P.currentView(y,now+8000).mtf[0].derivatives.open_interest_usd,null);
 }
});
test('spot does not display perpetual observations',()=>{
 const y=sampleMarket();y.mtf[0].market='SPOT';
 assert.deepEqual(P.currentView(y,now).mtf[0].derivatives,{status:'NOT_APPLICABLE_TO_SPOT'});
});
test('near entries require distance as the only blocker and expire with the original reference',()=>{
 const x=display(),d=x.diagnostics[0];
 Object.assign(d,{state:'WAIT',entry_distance_pct:.4,reference_price:100,remaining:['entry_distance'],reasons:['entry_distance']});
 d.checks.entry_distance=false;
 x.near_entry=[{symbol:'OLD'}];
 x.diagnostics.push({...d,symbol:'SECOND',entry_distance_pct:.27},{...d,symbol:'EMPTY',entry_distance_pct:null});
 const original=JSON.stringify(x);
 assert.deepEqual(P.currentView(x,now).near_entry.map(r=>r.symbol),['SECOND','TEST']);
 assert.equal(JSON.stringify(x),original);
 assert.deepEqual(P.currentView(x,now,true).near_entry,[]);
 assert.deepEqual(P.currentView(x,now+1800001).near_entry,[]);
 x.diagnostics=[d];
 for(const patch of [{entry_distance_pct:.25},{entry_distance_pct:NaN},{remaining:[]},{rr_net_scenario:1.99},
   {reference_at:ago(3600)},{checks:{...d.checks,daily_220:false}},{checks:{...d.checks,jev_numeric_agreement:false}}]){
  assert.deepEqual(P.currentView({...x,diagnostics:[{...d,...patch}]},now).near_entry,[]);
 }
 assert.deepEqual(P.currentView({...x,diagnostics:[d,d]},now).near_entry,[]);
});
test('fully closed net and partial exits reconcile before displaying a breakdown',()=>{
 const f={kind:'FORWARD_PAPER',metrics:{reconciliation:'PASS',closed:1,open:1,realized_pnl:6},
  records:[{id:'closed',kind:'FORWARD_PAPER',status:'CLOSED',realized_pnl:-4},{id:'open',kind:'FORWARD_PAPER',status:'OPEN',realized_pnl:10}]};
 assert.deepEqual(P.realizedBreakdown(f),{closed:-4,partial:10});
 for(const patch of [{id:'open'},{kind:'DEMO'},{realized_pnl:0},{realized_pnl:null},{status:'UNKNOWN'}])
  assert.equal(P.realizedBreakdown({...f,records:[{...f.records[0],...patch},f.records[1]]}),null);
 assert.equal(P.realizedBreakdown({...f,metrics:{...f.metrics,reconciliation:'FAIL'}}),null);
});
