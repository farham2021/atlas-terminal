const {chromium}=require("playwright"),assert=require("node:assert/strict"),{validate}=require("../docs/atlas-news-intelligence.js"),crypto=require("node:crypto");
const BASE=process.env.NEWS_TEST_BASE||"http://127.0.0.1:8765",FEED_URL="https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-news-feed/latest.json",EXPECTED=process.env.EXPECTED_COMMIT;
(async()=>{
 if(EXPECTED){let ok=false;for(let i=0;i<40;i++){try{const r=await fetch(BASE+"/release.txt?check="+Date.now());if(r.ok&&(await r.text()).trim()===EXPECTED){ok=true;break}}catch{}await new Promise(r=>setTimeout(r,5000))}assert(ok,"exact deployment absent")}
 const r=await fetch(FEED_URL,{signal:AbortSignal.timeout(15000)});assert(r.ok);const p=await validate(await r.json(),Date.now(),crypto.webcrypto);assert(p.counts.NEWS_OK>0);
 const browser=await chromium.launch({headless:true});try{for(const width of [1440,390]){
 const ctx=await browser.newContext({viewport:{width,height:900}}),page=await ctx.newPage();
 await page.route("**/*",route=>{const u=new URL(route.request().url());return u.origin===new URL(BASE).origin||u.origin==="https://raw.githubusercontent.com"||u.origin==="https://huggingface.co"?route.continue():route.abort()});
 await page.goto(BASE+"/desk/",{waitUntil:"domcontentloaded",timeout:45000});
 await page.waitForFunction(()=>window.AtlasJournal&&document.querySelector("#atlas-news-intelligence-refresh"));
 await page.evaluate(()=>window.AtlasJournal.add({type:"note",note:"NEWS_REGRESSION_FIXTURE"}));const before=await page.evaluate(()=>JSON.stringify(window.AtlasJournal.load()));
 await page.locator('#atlas-primary-nav button[data-group="macro"]').click();
 await page.locator('#nav button[data-tab="news"]').click();
 await page.locator("#atlas-news-intelligence[data-status=PARTIAL]").waitFor({timeout:30000});
 assert.equal(await page.locator("#atlas-news-intelligence-health [data-source]").count(),25);
 assert(await page.locator("#atlas-news-intelligence-events a").count()>0);
 assert.equal(await page.evaluate(()=>JSON.stringify(window.AtlasJournal.load())),before);
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),"mobile overflow");
 await page.locator("#language").selectOption("en");await page.waitForFunction(()=>document.querySelector("#atlas-news-intelligence-status").textContent.includes("validated news"));
 console.log("NEWS_LIVE_BROWSER_PASS",width,"real sources",p.counts.NEWS_OK,"events",p.events.length);
 await ctx.close();
 }}finally{await browser.close()}
 console.log("NEWS_REAL_FEED_ACCEPTANCE_PASS",p.generated_at,p.counts.NEWS_OK)
})().catch(e=>{console.error(e);process.exit(1)});
