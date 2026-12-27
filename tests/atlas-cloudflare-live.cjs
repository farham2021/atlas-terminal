const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const crypto=require('node:crypto');
const base='https://atlas-quant-terminal.pages.dev';
const sha=s=>crypto.createHash('sha256').update(s).digest('hex');
const expected=process.env.EXPECTED_COMMIT;
async function get(url,opts={}){return fetch(url,{cache:'no-store',signal:AbortSignal.timeout(15000),...opts})}
async function main(){
 // Bounded deployment gate: never silently test an older deployment.
 // Verify both static assets as seen by the page. release.txt can advance first.
 const assets=['atlas-v61.js','atlas-professional.js'];
 const local=await Promise.all(assets.map(async filename=>sha(await fs.readFile('docs/'+filename))));
 let deployed=false;
 for(let i=0;i<60;i++){
  try{
   const marker=await get(base+'/release.txt?check='+Date.now());
   if(marker.ok&&(await marker.text()).trim()===expected){
    const page=await get(base+'/desk/'),html=await page.text();
    if(page.ok&&html.includes(expected)){
     const scripts=Array.from(html.matchAll(/<script\b[^>]*\bsrc="([^"]+)"/g),m=>new URL(m[1],base+'/desk/'));
     const verified=await Promise.all(assets.map(async(filename,index)=>{
      const urls=scripts.filter(u=>u.origin===base&&u.pathname==='/desk/'+filename);
      if(urls.length!==1)return false;
      const file=await get(urls[0],{redirect:'error'});
      return file.ok&&sha(Buffer.from(await file.arrayBuffer()))===local[index];
     }));
     if(verified.every(Boolean)){deployed=true;break}
    }
   }
  }catch{}
  await new Promise(r=>setTimeout(r,5000));
 }
 assert(deployed,'Expected release and both dashboard assets not yet consistent');
 console.log('LIVE_RELEASE_ASSETS_VERIFIED',expected,local.join(' '));
 const root=await get(base+'/',{redirect:'manual'});assert([301,302,307,308].includes(root.status),'root redirect');assert(new URL(root.headers.get('location'),base).pathname==='/desk/');
 const secured=await get(base+'/desk/');assert(secured.ok);assert.match(secured.headers.get('strict-transport-security')||'',/max-age=31536000/);assert.match(secured.headers.get('content-security-policy')||'',/object-src 'none'/);assert.match(secured.headers.get('content-security-policy')||'',/frame-ancestors 'self'/);assert.match(secured.headers.get('permissions-policy')||'',/camera=\(\)/);assert.equal(secured.headers.get('x-content-type-options'),'nosniff');console.log('LIVE_SECURITY_HEADERS_PASS');
 const manifest=await get(base+'/desk/manifest.webmanifest');assert(manifest.ok);assert.equal((await manifest.json()).scope,'./');
 const missing=await get(base+'/atlas_state.jev.json');assert.equal(missing.status,404,'static host must not serve fake API or market data');
 const feedUrls=['https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-jev-feed/atlas_state.jev.json','https://huggingface.co/spaces/Alijafarital/atlas-terminal/resolve/atlas-data/atlas_state.jev.json'];
 const checks=await Promise.allSettled(feedUrls.map(async url=>{const r=await get(url);assert(r.ok);const env=await r.json();assert.equal(env.schema,'ATLAS_JEV_V3');assert.equal(sha(env.payload),env.sha256);const p=JSON.parse(env.payload);assert.equal(p.schema,'ATLAS_JEV_V3');return {hash:env.sha256,time:p.ts_utc,age:Date.now()-Date.parse(p.ts_utc),assets:p.assets.length,status:p.status}}));
 const valid=checks.filter(x=>x.status==='fulfilled').map(x=>x.value).filter(x=>x.age>=-300000&&x.age<=18000000);
 assert(valid.length>0,'No fresh valid JEV feed');if(valid.length===2&&valid[0].time===valid[1].time)assert.equal(valid[0].hash,valid[1].hash);
 console.log('LIVE_FEED_VERIFIED',JSON.stringify(valid));
 const push=await get('https://onnyytvtfcvlzkagijzz.supabase.co/functions/v1/atlas-web-push',{method:'OPTIONS',headers:{Origin:base,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type'}});assert.equal(push.status,204);assert.equal(push.headers.get('access-control-allow-origin'),base);
 const config=await get('https://onnyytvtfcvlzkagijzz.supabase.co/functions/v1/atlas-web-push',{headers:{Origin:base}});assert(config.ok);assert.equal(config.headers.get('access-control-allow-origin'),base);assert.equal((await config.json()).status,'READY');console.log('LIVE_PUSH_CORS_READY (no notification sent)');
 const browser=await chromium.launch({headless:true});
 try{
  for(const viewport of [{width:1440,height:900},{width:390,height:844}]){
   const context=await browser.newContext({viewport});
   const page=await context.newPage();
   // Avoid opening third-party chart/news widgets during acceptance; leave actual JEV, lab and push endpoints enabled.
   await page.route('**/*',route=>{const host=new URL(route.request().url()).hostname;return /tradingview|telegram\.org|unpkg|jsdelivr/.test(host)?route.abort():route.continue()});
   const begun=Date.now();await page.goto(base+'/',{waitUntil:'domcontentloaded',timeout:45000});
   await page.waitForFunction(()=>document.querySelector('#atlas-professional-status [data-key="integrity"][data-level="ok"]'),null,{timeout:30000});
   console.log('LIVE_VERIFIED_FEED_LOAD_MS',viewport.width,Date.now()-begun);
   await page.waitForFunction(()=>document.querySelector('#jev-mtf-matrix tbody tr[data-symbol="BTC"] td:nth-child(2)')?.textContent.trim()&&document.querySelector('#opsService')?.textContent.includes('JEV snapshot'),null,{timeout:30000});
   const price=await page.evaluate(async()=>{const s=await window.atlasJevState(),a=s.assets.find(x=>x.symbol==="BTC"),cell=document.querySelector('#jev-mtf-matrix tbody tr[data-symbol="BTC"] td:nth-child(2)');return {rendered:cell.textContent.trim(),expected:window.num?window.num(a.price):a.price,source:a.source,price:a.price}});
   assert(Number.isFinite(price.price)&&price.price>0&&price.rendered!=="—");
   console.log('LIVE_SERVICE_AND_BTC_RENDER_MS',viewport.width,Date.now()-begun,JSON.stringify(price));
   const timing=await page.evaluate(()=>({navigation:performance.getEntriesByType('navigation').map(n=>({responseStart:n.responseStart,domContentLoaded:n.domContentLoadedEventEnd})),paint:performance.getEntriesByType('paint').map(p=>({name:p.name,startTime:p.startTime})),resources:performance.getEntriesByType('resource').length}));
   console.log('LIVE_RENDER_BASELINE',viewport.width,JSON.stringify(timing));
   assert.equal(await page.locator('#atlas-professional-status .pro-stat').count(),8);
   await page.waitForFunction(()=>document.querySelector("#atlas-session-tracker")?.dataset.ready==="true");assert.equal(await page.locator(".session-clock").count(),6);assert.equal(await page.locator(".session-card").count(),8);console.log("LIVE_SESSION_TRACKER_PASS",viewport.width);
   const stamps=await page.evaluate(()=>({fa:document.getElementById('atlas-feed-fa').dateTime,en:document.getElementById('atlas-feed-en').dateTime,snapshot:window.atlasJevTransport.ts_utc}));assert.equal(Date.parse(stamps.fa),Date.parse(stamps.snapshot));assert.equal(stamps.fa,stamps.en);console.log('LIVE_DUAL_CALENDAR_TIMESTAMP_PASS',viewport.width);
   assert.equal(await page.locator('#atlas-primary-nav button').count(),4);
   const s=await page.evaluate(()=>window.atlasJevState());assert(valid.some(x=>x.time===s.ts_utc)||Date.now()-Date.parse(s.ts_utc)<=18000000);
   await page.locator('#atlas-professional-nav button[data-pro-tab="home"]').click();assert(await page.locator('#home').isVisible());
   await page.locator('#pro-theme-toggle').click();assert.equal(await page.locator('html').getAttribute('data-pro-theme'),'light');
   await page.locator('#pro-theme-toggle').click();assert.equal(await page.locator('html').getAttribute('data-pro-theme'),'dark');
   await page.locator('#atlas-professional-nav button[data-pro-tab="auto-lab"]').click();await page.locator('#auto-lab-body').getByText(/SHA-256 verified/).waitFor({timeout:35000});
   assert.match(await page.locator('#auto-lab-body').innerText(),/4,000/);
   await page.locator('#atlas-professional-nav button[data-pro-tab="futures"]').click();assert(await page.locator('#paper-calculator').isVisible());
   // Disposable context: exercise the real import UI, idempotency and conflict rejection.
   await page.locator('#atlas-professional-nav button[data-pro-tab="portfolio"]').click();
   const oldPage=await page.context().newPage();
   await oldPage.goto('https://farham2021.github.io/atlas-terminal/desk/',{waitUntil:'domcontentloaded',timeout:45000});
   await oldPage.waitForFunction(()=>window.AtlasJournal&&document.querySelector('#journalExport'));
   // Synthetic data only, in a fresh CI browser origin; never use the user's real journal.
   const seed={schema:"ATLAS_LOCAL_JOURNAL_V1",exported_at:new Date().toISOString(),records:[{id:"atlas-live-import-fixture",ts:"2026-01-01T00:00:00.000Z",type:"note",note:"ATLAS acceptance fixture only"}]};
   await oldPage.evaluate(data=>window.AtlasJournal.importJSON(JSON.stringify(data)),seed);
   await oldPage.locator('#atlas-primary-nav button[data-group="home"]').click();
   await oldPage.locator('#nav button[data-tab="portfolio"]').click();
   const downloadPromise=oldPage.waitForEvent('download');
   await oldPage.locator('#journalExport').click();
   const download=await downloadPromise;
   const backup=JSON.parse(await fs.readFile(await download.path(),'utf8'));
   assert.deepEqual(backup.records,seed.records);
   assert.equal(await oldPage.evaluate(()=>window.AtlasJournal.load().length),1);
   await oldPage.close();
   assert.equal(await page.evaluate(()=>window.AtlasJournal.load().length),0,'origins must stay isolated');
   console.log('LIVE_OLD_ORIGIN_EXPORT_PASS',viewport.width);
   const upload=async data=>page.locator('#journalImport').setInputFiles({name:'acceptance.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(data))});
   await upload(backup);
   await page.waitForFunction(()=>window.AtlasJournal.load().some(x=>x.id==="atlas-live-import-fixture"));
   await upload(backup);
   await page.waitForFunction(()=>document.getElementById("journalImport").value==="");
   assert.equal(await page.evaluate(()=>window.AtlasJournal.load().filter(x=>x.id==="atlas-live-import-fixture").length),1);
   await upload({...backup,records:[{...backup.records[0],note:"CONFLICT"}]});
   await page.waitForFunction(()=>document.getElementById("journalImport").value==="");
   assert.equal(await page.evaluate(()=>window.AtlasJournal.load().find(x=>x.id==="atlas-live-import-fixture").note),"ATLAS acceptance fixture only");
   await page.reload({waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>window.AtlasJournal?.load().some(x=>x.id==="atlas-live-import-fixture"));
   console.log("LIVE_JOURNAL_IMPORT_DEDUP_CONFLICT_PERSISTENCE_PASS",viewport.width);
   // Same-origin assistant must read the pre-existing journal without writing it.
   const prior=await page.evaluate(()=>JSON.stringify(window.AtlasJournal.load()));
   await page.locator("#atlas-copilot-toggle").click();
   await page.locator("#atlas-copilot-question").fill("ریسک معاملات باز من");
   await page.locator("#atlas-copilot-send").click();
   await page.locator('#atlas-copilot-log [data-status="LOCAL_ONLY"]').waitFor();
   assert.equal(await page.evaluate(()=>JSON.stringify(window.AtlasJournal.load())),prior);
   await page.locator("#atlas-copilot-close").click();
   await page.goto(base+"/desk/?utm_source=test.example",{waitUntil:"domcontentloaded"});
   assert.equal(page.url(),base+"/desk/");
   await page.waitForFunction(()=>window.AtlasJournal?.load().some(x=>x.id==="atlas-live-import-fixture"));
   console.log("LIVE_COPILOT_STABLE_ORIGIN_JOURNAL_PASS",viewport.width);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'horizontal overflow');
   assert(await page.evaluate(()=>Promise.race([navigator.serviceWorker.ready.then(r=>Boolean(r.active)),new Promise((_,rej)=>setTimeout(()=>rej(Error('PWA registration timeout')),20000))])),'PWA active');
   await page.screenshot({path:'atlas-cloudflare-'+viewport.width+'.png',fullPage:false});
   console.log('LIVE_BROWSER_PASS',viewport.width);
   await context.close();
  }
 }finally{await browser.close()}
 console.log('CLOUDFLARE_LIVE_ACCEPTANCE_PASS',expected);
}
main().catch(e=>{console.error(e);process.exit(1)});
