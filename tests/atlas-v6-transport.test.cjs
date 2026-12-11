const {test}=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const {webcrypto,createHash}=require("node:crypto");
const src=fs.readFileSync("assets/atlas-ui.js","utf8");
const end=src.indexOf("// Explicit same-origin public-data adapter");
test("dual-source recovery, circuit break, rollback and stale view never become live",async()=>{
 let now=Date.parse("2026-12-11T12:30:00Z"),mode="valid",calls=0;
 const host="https://upgrade-v6-production-base.atlas-quant-terminal.pages.dev";
 const loc=new URL(host+"/desk/");
 class Clock extends Date{static now(){return now}}
 const row={symbol:"BTC",side:"LONG",candle_closed_at:"2026-12-11T12:00:00Z",price:10,paper_only:true,timeframes:{"1d":{bars:220,status:"OK",closed_at:"2026-12-11T00:00:00Z"}},entry:10,sl:9,tp1:12,tp2:13,rr:3};
 const ctx={URL,Date:Clock,TextEncoder,crypto:webcrypto,AbortSignal,navigator:{onLine:true},location:loc,document:{currentScript:{src:host+"/assets/atlas-ui.js"}},window:{},setTimeout:fn=>{fn()},fetch:async url=>{
   calls++; assert.match(url,/^(https:\/\/raw\.githubusercontent\.com\/|https:\/\/huggingface\.co\/)/);
   if(mode==="both-fail"||mode==="github-fail"&&url.includes("githubusercontent"))return {ok:false,status:503};
   const payload=JSON.stringify({schema:"ATLAS_JEV_V3",tokens_used:0,supabase_reads:0,status:"OK",ts_utc:new Date(now-(mode==="rollback"?600000:0)).toISOString(),assets:[row]});
   return {ok:true,json:async()=>({schema:"ATLAS_JEV_V3",payload,sha256:createHash("sha256").update(payload).digest("hex")})};
 }};
 vm.createContext(ctx);
 vm.runInContext(src.slice(0,end)+"})();",ctx);
 const w=ctx.window;
 assert.equal((await w.atlasJevState()).assets[0].side,"LONG");
 mode="github-fail";now+=61000;w.atlasResetJev();
 assert.equal((await w.atlasJevState()).assets[0].side,"LONG");
 assert.match(w.atlasJevTransport.source,/huggingface/);
 mode="both-fail";now+=61000;w.atlasResetJev();
 await assert.rejects(w.atlasJevState());
 const last=w.atlasJevLastVerified();
 assert.equal(last.status,"STALE");assert.equal(last.assets[0].side,"WAIT");
 assert.equal(last.assets[0].entry,null);assert.equal(w.atlasJevTransport.status,"STALE");
 // A failed transport must not return stale data from its live accessor.
 mode="both-fail";w.atlasResetJev();await assert.rejects(w.atlasJevState());
 assert.ok(w.atlasJevTransport.circuits.some(x=>x.state==="OPEN"));
 now+=121000;mode="rollback";w.atlasResetJev();await assert.rejects(w.atlasJevState(),/rollback/);
 now+=61000;mode="valid";w.atlasResetJev();
 assert.equal((await w.atlasJevState()).assets[0].side,"LONG");
 assert.equal(w.atlasJevTransport.status,"VERIFIED");assert.ok(calls>=6);
});
