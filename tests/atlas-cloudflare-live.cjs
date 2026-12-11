const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const crypto=require('node:crypto');
const production='https://atlas-quant-terminal.pages.dev';
const base=process.env.ATLAS_ACCEPTANCE_ORIGIN||production;
assert([production,'https://upgrade-v6-production-base.atlas-quant-terminal.pages.dev'].includes(base),'Unexpected acceptance origin');
const sha=s=>crypto.createHash('sha256').update(s).digest('hex');
const expected=process.env.EXPECTED_COMMIT;
async function get(url,opts={}){return fetch(url,{cache:'no-store',signal:AbortSignal.timeout(15000),...opts})}
async function main(){
 // Bounded deployment gate: never silently test an older deployment.
 let deployed=false;
 for(let i=0;i<60;i++){try{const r=await get(base+'/release.txt?check='+Date.now());if(r.ok&&(await r.text()).trim()===expected){deployed=true;break}}catch{}await new Promise(r=>setTimeout(r,5000))}
 assert(deployed,'Expected Cloudflare release not visible');
 const root=await get(base+'/',{redirect:'manual'});assert([301,302,307,308].includes(root.status),'root redirect');assert(new URL(root.headers.get('location'),base).pathname==='/desk/');
 const manifest=await get(base+'/desk/manifest.webmanifest');assert(manifest.ok);assert.equal((await manifest.json()).scope,'./');
 const missing=await get(base+'/atlas_state.jev.json');assert.equal(missing.status,404,'static host must not serve fake API or market data');
 const feedUrls=['https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-jev-feed/atlas_state.jev.json','https://huggingface.co/spaces/Alijafarital/atlas-terminal/resolve/atlas-data/atlas_state.jev.json'];
 const checks=await Promise.allSettled(feedUrls.map(async url=>{const r=await get(url);assert(r.ok);const env=await r.json();assert.equal(env.schema,'ATLAS_JEV_V3');assert.equal(sha(env.payload),env.sha256);const p=JSON.parse(env.payload);assert.equal(p.schema,'ATLAS_JEV_V3');return {hash:env.sha256,time:p.ts_utc,age:Date.now()-Date.parse(p.ts_utc),assets:p.assets.length,status:p.status}}));
 const valid=checks.filter(x=>x.status==='fulfilled').map(x=>x.value).filter(x=>x.age>=-300000&&x.age<=18000000);
 assert(valid.length>0,'No fresh valid JEV feed');if(valid.length===2&&valid[0].time===valid[1].time)assert.equal(valid[0].hash,valid[1].hash);
 console.log('LIVE_FEED_VERIFIED',JSON.stringify(valid));
 const push=await get('https://onnyytvtfcvlzkagijzz.supabase.co/functions/v1/atlas-web-push',{method:'OPTIONS',headers:{Origin:production,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type'}});assert.equal(push.status,204);assert.equal(push.headers.get('access-control-allow-origin'),production);
 const config=await get('https://onnyytvtfcvlzkagijzz.supabase.co/functions/v1/atlas-web-push',{headers:{Origin:production}});assert(config.ok);assert.equal(config.headers.get('access-control-allow-origin'),production);assert.equal((await config.json()).status,'READY');console.log('PRODUCTION_PUSH_CORS_READY (no notification sent)');
 if(base!==production){const pr=await get('https://onnyytvtfcvlzkagijzz.supabase.co/functions/v1/atlas-web-push',{method:'OPTIONS',headers:{Origin:base,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type'}});const allowed=pr.headers.get('access-control-allow-origin');assert(allowed===null||allowed===base||allowed===production,'Unexpected preview CORS policy');console.log('PREVIEW_PUSH_ORIGIN',allowed===base?'ALLOWED':'NOT_ENABLED (no subscription attempted)');}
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
   const keys=await page.locator('#atlas-professional-status .pro-stat').evaluateAll(nodes=>nodes.map(n=>n.dataset.key));assert.deepEqual(keys.sort(),['integrity','coverage','top50','iranfx','derivatives','gram','age','clock','sources','blocked','warnings','budget'].sort());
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
   await page.locator('#journalCommitImport').click();
   await page.waitForFunction(()=>window.AtlasJournal.load().some(x=>x.id==="atlas-live-import-fixture"));
   await upload(backup);
   await page.locator('#journalCommitImport').click();
   await page.waitForFunction(()=>document.getElementById("journalImport").value==="");
   assert.equal(await page.evaluate(()=>window.AtlasJournal.load().filter(x=>x.id==="atlas-live-import-fixture").length),1);
   await upload({...backup,records:[{...backup.records[0],note:"CONFLICT"}]});
   await page.locator("#journalKeepExisting").click();
   await page.locator("#journalCommitImport").click();
   await page.waitForFunction(()=>document.getElementById("journalImport").value==="");
   assert.equal(await page.evaluate(()=>window.AtlasJournal.load().find(x=>x.id==="atlas-live-import-fixture").note),"ATLAS acceptance fixture only");
   await page.reload({waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>window.AtlasJournal?.load().some(x=>x.id==="atlas-live-import-fixture"));
   console.log("LIVE_JOURNAL_IMPORT_DEDUP_CONFLICT_PERSISTENCE_PASS",viewport.width);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'horizontal overflow');
   assert(await page.evaluate(()=>Promise.race([navigator.serviceWorker.ready.then(r=>Boolean(r.active)),new Promise((_,rej)=>setTimeout(()=>rej(Error('PWA registration timeout')),20000))])),'PWA active');
   await page.screenshot({path:'atlas-cloudflare-'+viewport.width+'.png',fullPage:false});
   console.log('LIVE_BROWSER_PASS',viewport.width);
   await context.close();
  }
 }finally{await browser.close()}
 console.log('CLOUDFLARE_LIVE_ACCEPTANCE_PASS',base,expected);
}
main().catch(e=>{console.error(e);process.exit(1)});
