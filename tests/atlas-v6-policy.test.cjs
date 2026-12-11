const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const source=fs.readFileSync("assets/atlas-ui.js","utf8");
const start=source.indexOf("function v6Policy(data){");
const end=source.indexOf("async function state(){",start);
assert(start>=0&&end>start);
const context={currentClosed4h:t=>t==="current"};
vm.createContext(context);
vm.runInContext(source.slice(start,end),context);
const row=(symbol,bars,side="LONG",candle_closed_at="current")=>({symbol,side,candle_closed_at,timeframes:{"1d":{bars,status:"OK"}},entry:10,sl:9,tp1:12,tp2:13,rr:3});
const input={assets:[row("BTC",220),row("GRAM",177),row("ETH",300,"WAIT"),row("SOL",300,"LONG","old")],observations:{candidates:[{symbol:"BTC"},{symbol:"GRAM"}]}};
const out=context.v6Policy(input);
assert.equal(out.assets[0].side,"LONG");
for(const a of out.assets.slice(1)){assert.equal(a.side,"WAIT");assert.equal(a.entry,null)}
assert.equal(out.observations.candidates.length,1);
assert.equal(input.assets[1].side,"LONG");
assert(source.includes("return v6Policy(good.data);"));
console.log("V6_POLICY_HOOK_PASS");
