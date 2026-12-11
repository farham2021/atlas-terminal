"use strict";
// Descriptive, fixed 30-day sample; no thresholds fitted, no signal or trading output.
const fs=require("node:fs"),{createHash}=require("node:crypto"),{label}=require("../docs/atlas-market-sessions.js");
const STEP=3600000,END=Date.parse("2026-12-11T00:00:00Z"),START=END-30*86400000;
const avg=a=>a.length?a.reduce((s,x)=>s+x,0)/a.length:null;
function study(raw,start=START,end=END){
 const bars=raw.map(x=>({t:Number(x.t)*1000,o:Number(x.o),h:Number(x.h),l:Number(x.l),c:Number(x.c),v:Number(x.sum)})).sort((a,b)=>a.t-b.t).filter(x=>x.t>=start&&x.t<end);
 if(bars.length!==(end-start)/STEP||bars.some((x,i)=>x.t!==start+i*STEP||![x.o,x.h,x.l,x.c,x.v].every(Number.isFinite)||x.o<=0||x.c<=0||x.l<=0||x.v<0||x.h<Math.max(x.o,x.c)||x.l>Math.min(x.o,x.c)))throw Error("Missing, duplicate or invalid closed hourly candles");
 const buckets={};for(let i=20;i<bars.length;i++){
  const b=bars[i],prev=bars.slice(i-20,i),hi=Math.max(...prev.map(x=>x.h)),lo=Math.min(...prev.map(x=>x.l)),key=label(b.t);
  const g=buckets[key]??={vol:[],abs:[],range:[],breakout:0};
  g.vol.push(b.v);g.abs.push(Math.abs(Math.log(b.c/b.o))*100);g.range.push((b.h-b.l)/b.o*100);g.breakout+=Number(b.c>hi||b.c<lo);
 }
 return Object.entries(buckets).sort().map(([session,g])=>({session,n:g.vol.length,mean_quote_turnover_usdt:avg(g.vol),mean_abs_log_return_pct:avg(g.abs),mean_intrabar_range_pct:avg(g.range),close_outside_prior_20h_count:g.breakout,empirical_breakout_pct:100*g.breakout/g.vol.length}));
}
async function main(){
 const report={schema:"ATLAS_SESSION_RESEARCH_V1",from:new Date(START).toISOString(),until_exclusive:new Date(END).toISOString(),venue:"GATE_USDT",method:"Fixed 30-day 1h closed candles; group by FX session at bar open; prior 20 bars only; quote turnover is a liquidity proxy, not spread/depth; descriptive frequencies, no causal or predictive inference.",assets:[],errors:[]};
 for(const contract of ["BTC_USDT","ETH_USDT"]){
  try{
   const url=new URL("https://api.gateio.ws/api/v4/futures/usdt/candlesticks");url.search=new URLSearchParams({contract,interval:"1h",from:String(START/1000),to:String(END/1000-1)});
   const res=await fetch(url,{signal:AbortSignal.timeout(20000),redirect:"error"});if(!res.ok)throw Error("HTTP "+res.status);
   const text=await res.text();if(text.length>2000000)throw Error("response limit");const rows=study(JSON.parse(text));report.assets.push({contract,raw_sha256:createHash("sha256").update(text).digest("hex"),rows});
  }catch(e){report.errors.push({contract,error:String(e.message).slice(0,150)})}
 }
 report.status=report.assets.length===2?"OK":report.assets.length?"PARTIAL":"UNAVAILABLE";
 fs.writeFileSync("session-study.json",JSON.stringify(report,null,2));console.log("SESSION_STUDY_RESULT "+JSON.stringify(report));if(report.status!=="OK")process.exitCode=1;
}
module.exports={study};if(require.main===module)main().catch(e=>{console.error(e);process.exitCode=1});
