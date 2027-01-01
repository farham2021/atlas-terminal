/* CI-only deterministic E2E; fixtures are never published as market/performance data. */
const {chromium}=require('playwright'),assert=require('node:assert/strict'),http=require('node:http'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
async function main(){
 const now=new Date().toISOString(),state={schema:'ATLAS_V61_V1',generated_at:now,mode:'RESEARCH_AND_FORWARD_PAPER_ONLY',execution_authorized:false,policy:{daily_min_bars:220,rr_min:2,production_parameter_changes:false},universe:{global_top50:[{global_rank:8,symbol:'FIGR_HELOC',name:'Fixture',price_usd:null,price_status:'STALE',price_at:now}],fresh_global_prices:0,missing_global_ranks:[],ranking_source:'Fixture'},fx:{direct:7,effective:10,rows:[]},diagnostics:[{symbol:'BTC',source:'fixture',state:'WAIT',readiness_score:50,entry_distance_pct:null,rr_net_scenario:null,reasons:['daily_220']}],mtf:[],forward:{kind:'FORWARD_PAPER',started_at:now,initial_capital_usd:1000,records:[],metrics:{open:0,closed:0,realized_pnl:0,unrealized_pnl:0,equity_curve:[],groups:{}},parameter_versions:[],attribution:{},portfolio_risk:{}},learning:{production_parameters_changed:false},regime:{label:'FIXTURE_ONLY'},correlation:{rows:[]},opportunity_ranking:[],iran_scores:[],news:[{title_fa:'اطلاعیه آزمایشی',title_original:'CI-only publication fixture',source:'fed',url:'https://www.federalreserve.gov/',published_at:now,verification_status:'CONFIRMED',news_freshness:'FRESH',credibility:'PRIMARY_PUBLISHER_METADATA',translation_status:'FIXTURE_ONLY',impact_direction:'NEUTRAL',urgency:'WATCH'}],health:{market:{status:"VERIFIED",at:new Date(Date.now()-120000).toISOString(),sla_seconds:60,last_success_at:now,success_rate:.5,recovery_seconds:30,source:"FIXTURE_TRANSPORT"}},news_source_health:{},economic_calendar:{events:[]},meme_alt_radar:{assets:[],dex_pools:[]},delivery:{},evidence_planes:{},competition_lab:{},wait_root_causes:{}};
 state.service_observations={status:'RECORDING',started_at:now,last_observed_at:now,summary:{retained_cycles:2,retained_days_with_samples:1,gap_events:1,max_gap_seconds:3600,channels:{market:{FRESH:1,STALE:1,UNAVAILABLE:0,TIME_UNVERIFIED:0,fresh_sample_fraction:.5}}}};
 const close15=new Date(Math.floor(Date.parse(now)/900000)*900000).toISOString();
 state.health={...state.health,radar:{status:'VERIFIED',at:now,sla_seconds:1200}};
 state.fast_radar={status:'CURRENT',mode:'SHADOW_OBSERVATION_ONLY',execution_authorized:false,generated_at:now,targeted:1,rows:[{symbol:'TEST',contract:'TEST-USDT',venue:'CI_ONLY',closed_at:close15,close:123.45,rvol:1.2}]};
 Object.assign(state.fast_radar,{observed:1,expected_close:close15,checked_at:now});
 state.universe.global_top50[0].id='fixture-8';
 state.universe.global_top50.push({id:'fixture-9',symbol:'OLDTEST',global_rank:9,price_usd:111.259,price_at:new Date(Date.now()-3700000).toISOString(),price_status:'OBSERVED'});
 state.universe.global_top50.push({id:'fixture-10',symbol:'FRESH',global_rank:10,price_usd:12,price_at:now,price_status:'OBSERVED'});
 state.mtf=[{symbol:'BTC',market:'PERPETUAL',timeframes:{'1H':{status:'OK',timeframe:'1H',source:'CI_ONLY',closed_at:new Date(Date.parse(now)-7200000).toISOString(),rsi14:88.164}},derivatives:{instrument:'BTC-USDT-SWAP',source:'OKX_SWAP',status:'AVAILABLE',
  funding_observed_at:new Date(Date.parse(now)-901000).toISOString(),funding_rate_pct:1.2345,funding_status:'FRESH',
  oi_at:now,open_interest_usd:7141,open_interest_status:'FRESH'}}];
 const payload=JSON.stringify(state),wrapped={schema:state.schema,payload,sha256:crypto.createHash('sha256').update(payload).digest('hex')};
 const server=http.createServer((req,res)=>{const u=new URL(req.url,'http://127.0.0.1'),file=path.join(process.cwd(),'_professional',u.pathname.endsWith('/')?u.pathname+'index.html':u.pathname);if(!file.startsWith(path.join(process.cwd(),'_professional'))){res.writeHead(403).end();return}try{const ext=path.extname(file);res.setHeader('content-type',ext==='.html'?'text/html':ext==='.css'?'text/css':'application/javascript');res.end(fs.readFileSync(file))}catch{res.writeHead(404).end()}});await new Promise(r=>server.listen(0,'127.0.0.1',r));const base='http://127.0.0.1:'+server.address().port;
 const browser=await chromium.launch({headless:true});try{for(const width of [1440,390]){const context=await browser.newContext({viewport:{width,height:900}}),page=await context.newPage();
 await page.clock.setFixedTime(new Date(now));
 const failures=[];page.on('pageerror',error=>{if(/atlas-v61\.js/.test(error.stack||''))failures.push(error.message)});
 await page.route('**/*',route=>{const url=route.request().url();if(url.includes('/atlas-v61-feed/latest.json')&&width===390)return route.abort();
 if(url.includes('/atlas-v61-feed/latest.json')||url.includes('@atlas-v61-feed/latest.json'))return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(wrapped),headers:{'Access-Control-Allow-Origin':'*'}});if(!url.startsWith(base))return route.abort();return route.continue()});await page.goto(base+'/desk/');await page.locator('#v61-header-status').click();await page.locator('#v61-status').filter({hasText:'SHA-256'}).waitFor();assert.match(await page.locator('#atlas-v7-release').innerText(),/ATLAS PRO V7/);
 assert.match(await page.locator('#v61-status').innerText(),width===390?/jsDelivr/:/GitHub/);
 assert.match(await page.locator('#v61-header-status').innerText(),/قیمت تازه 1\/50 · رتبه 3\/50 · ایران مؤثر 0\/10/);
 assert.match(await page.locator('#v61-status').innerText(),/SOL تأیید نشد.*رادار ۱۵ دقیقه 1 از 1 ردیف به‌روز/);
 await page.locator('#v61-nav [data-pane="mtf"]').click();
 const derivatives=page.locator('#v7-observed-derivatives');
 await derivatives.waitFor({state:'visible'});
 assert.match(await derivatives.innerText(),/منقضی/);
 assert.match(await derivatives.innerText(),/7,141/);
 assert.doesNotMatch(await derivatives.textContent(),/1\.2345/);
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));
 const here=page.url(),pages=context.pages().length;
 assert.doesNotMatch(await page.locator('#v61-mtf-table').innerText(),/88\.164/);
 await page.selectOption('#v61-market','SPOT');
 await page.selectOption('#v61-source','DexScreener');
 assert.equal(await page.locator('#v61-mtf-table tr').count(),0);
 assert.equal(await page.locator('#v7-observed-derivatives').count(),0);
 assert.match(await page.locator('#v61-inline-source h3').innerText(),/DexScreener.*BTC.*SPOT/);
 await page.locator('#v61-nav [data-pane="gates"]').click();
 await page.locator('#v61-nav [data-pane="mtf"]').click();
 assert.match(await page.locator('#v61-inline-source h3').innerText(),/DexScreener.*BTC.*SPOT/);
 await page.selectOption('#v61-market','PERPETUAL');
 await derivatives.waitFor({state:'visible'});
 assert.match(await page.locator('#v61-inline-source h3').innerText(),/DexScreener.*BTC.*PERPETUAL/);
 assert.equal(page.url(),here);assert.equal(context.pages().length,pages);
 await page.locator('#v61-nav [data-pane="meme"]').click();
 assert.match(await page.locator('#v7-fast-radar').innerText(),/TEST-USDT/);
 assert.match(await page.locator('#v7-fast-radar').innerText(),/123.45/);
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));
 assert.match(await page.locator('#atlas-v7-release').innerText(),/تأیید نهایی کل مأموریت هنوز صادر نشده/);await page.getByRole('button',{name:'چهار فهرست بازار',exact:true}).click();assert.match(await page.locator('#v61-universe-table').innerText(),/FIGR_HELOC/);
 const staleRow=await page.locator('#v61-universe-table tr').filter({hasText:'OLDTEST'}).innerText();
 assert.match(staleRow,/STALE/);assert.doesNotMatch(staleRow,/111.259/);
 await page.getByRole('button',{name:'گیت و نزدیک ورود',exact:true}).click();assert.match(await page.locator('#v61-gate-table').innerText(),/۲۲۰/);assert.equal(await page.locator('#v61-distance-only tbody tr').count(),0);
 assert.match(await page.locator('#v61-distance-only').innerText(),/WAIT/);
 assert.equal(await page.locator('#v61-gate-table tbody tr').count(),1);
 await page.getByRole('button',{name:'عملکرد و معاملات',exact:true}).click();assert(await page.evaluate(()=>!!(document.getElementById('v61-performance-metrics').compareDocumentPosition(document.getElementById('atlas-v7-research'))&Node.DOCUMENT_POSITION_FOLLOWING)));assert.match(await page.locator('#atlas-v7-research').innerText(),/53,214/);assert.match(await page.locator('#atlas-v7-research').innerText(),/9,867/);assert.equal(await page.locator('#atlas-v7-research').getAttribute('data-evidence-plane'),'BACKTEST_DECISIONS_ONLY');assert.equal(await page.locator('#atlas-v7-outcomes').getAttribute('data-evidence-plane'),'BACKTEST_SCENARIO');await page.locator('#atlas-v7-outcomes summary').click();assert.match(await page.locator('#atlas-v7-outcomes').innerText(),/620/);assert.match(await page.locator('#atlas-v7-outcomes').innerText(),/Funding نامعلوم/);assert.match(await page.locator('#v61-performance-metrics').innerText(),/0 \/ 0/);await page.getByRole('button',{name:'اخبار فارسی',exact:true}).click();assert.match(await page.locator('#v61-news-list').innerText(),/تأیید انتشار اطلاعیه رسمی.*CI-only publication fixture/s);await page.getByRole('button',{name:'منابع و ممیزی',exact:true}).click();assert.match(await page.locator('#v61-source-health').innerText(),/STALE.*داده قدیمی/s);assert.match(await page.locator('#v61-source-health').innerText(),/50.0.*30.*FIXTURE_TRANSPORT/s);await page.locator('#v7-service-observations summary').click();assert.match(await page.locator('#v7-service-observations').innerText(),/50.*تازگی نمونه/s);assert.match(await page.locator('#v7-service-observations').innerText(),/اختلال اثبات‌شده نیست/);assert(await page.locator('#atlas-session-tracker').count());assert(await page.locator('#journalImport').count());assert(await page.locator('#atlas-copilot-toggle').count());assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2));assert.deepEqual(failures,[]);console.log('V61_E2E_PASS',width);await context.close()}}finally{await browser.close();server.close()}
}
main().catch(e=>{console.error(e);process.exit(1)});
