const {chromium}=require("playwright"),assert=require("node:assert/strict");
(async()=>{const b=await chromium.launch({headless:true});try{
 for(const viewport of [{width:1440,height:900},{width:390,height:844}]){
  const c=await b.newContext({viewport,serviceWorkers:"block"}),p=await c.newPage();
  await p.route("**/*",r=>new URL(r.request().url()).origin==="http://localhost:8765"?r.continue():r.abort());
  await p.goto("http://localhost:8765/desk/?utm_source=chatgpt.com",{waitUntil:"domcontentloaded"});assert.equal(p.url(),"http://localhost:8765/desk/");
  await p.waitForFunction(()=>window.AtlasCopilot&&window.AtlasJournal);
  await p.evaluate(()=>{window.AtlasJournal.add({type:"note",note:"PRIVATE_FIXTURE_NEVER_SEND"})});
  await p.reload({waitUntil:"domcontentloaded"});await p.waitForFunction(()=>window.AtlasJournal?.load().some(x=>x.note==="PRIVATE_FIXTURE_NEVER_SEND"));
  await p.evaluate(()=>{window.atlasJevState=async()=>{throw Error("offline fixture")}});
  const before=await p.evaluate(()=>window.AtlasJournal.exportJSON());let requests=[];
  p.on("request",r=>requests.push({url:r.url(),body:r.postData()}));
  await p.locator("#atlas-copilot-toggle").click();
  await p.locator("#atlas-copilot-question").fill("ریسک معاملات باز من");
  await p.locator("#atlas-copilot-send").click();
  await p.locator('#atlas-copilot-log [data-status="LOCAL_ONLY"]').waitFor();
  assert.equal(JSON.stringify(JSON.parse(await p.evaluate(()=>window.AtlasJournal.exportJSON())).records),JSON.stringify(JSON.parse(before).records));
  await p.locator("#atlas-copilot-question").fill("BTC");
  await p.locator("#atlas-copilot-send").click();
  await p.locator('#atlas-copilot-log [data-status="NO_FRESH_DATA"]').waitFor();
  await p.evaluate(()=>{const now=Date.now(),ts=new Date(now).toISOString();window.atlasJevTransport={status:"VERIFIED",sha256:"a".repeat(64),ts_utc:ts,source:"synthetic fixture"};window.atlasJevState=async()=>({schema:"ATLAS_JEV_V3",ts_utc:ts,status:"OK",assets:[{symbol:"BTC",price:100,source:"fixture",candle_closed_at:new Date(Math.floor(now/14400000)*14400000).toISOString(),side:"WAIT",paper_only:true,timeframes:{"1d":{bars:220,status:"OK",closed_at:new Date(Math.floor(now/86400000)*86400000).toISOString()}}}]})});
  await p.locator("#atlas-copilot-question").fill("BTC");
  await p.locator("#atlas-copilot-send").click();
  await p.locator('#atlas-copilot-log [data-status="RESEARCH_ONLY"]').waitFor();
  assert.match(await p.locator('#atlas-copilot-log [data-status="RESEARCH_ONLY"]').innerText(),/WAIT/);
  await p.locator("#atlas-copilot-question").fill("delete my journal");
  await p.locator("#atlas-copilot-send").click();
  await p.locator('#atlas-copilot-log [data-status="READ_ONLY"]').waitFor();
  assert(!requests.some(x=>JSON.stringify(x).includes("PRIVATE_FIXTURE_NEVER_SEND")||JSON.stringify(x).includes("delete my journal")||JSON.stringify(x).includes(encodeURIComponent("ریسک معاملات باز من"))));
  const bounds=await p.locator("#atlas-copilot-panel").boundingBox();assert(bounds.x>=0&&bounds.x+bounds.width<=viewport.width+1);
  await p.screenshot({path:"atlas-v7-"+viewport.width+".png"});
  await p.locator("#atlas-copilot-clear").click();assert.equal(await p.locator("#atlas-copilot-log article").count(),0);
  await p.locator("#atlas-copilot-close").click();assert(!(await p.locator("#atlas-copilot-panel").isVisible()));
  console.log("V7_BROWSER_PRIVACY_PASS",viewport.width);
  await c.close();
 }
}finally{await b.close()}})().catch(e=>{console.error(e);process.exit(1)});
