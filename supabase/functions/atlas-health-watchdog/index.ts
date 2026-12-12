// Private opt-in Web Push. No anonymous dispatch, no arbitrary URLs or order execution.
import webpush from "npm:web-push@3.6.7";
const BASE=Deno.env.get("SUPABASE_URL")!,KEY=Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const FEED="https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-market-feed/latest.json";
const origins=new Set(["https://farham2021.github.io","https://alijafarital-atlas-terminal.static.hf.space"]);
const te=new TextEncoder();
const hash=async(s:string)=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",te.encode(s))),x=>x.toString(16).padStart(2,"0")).join("");
function fail(code:number,msg:string):never{throw Object.assign(new Error(msg),{code})}
async function db(path:string,method="GET",body?:unknown,prefer="return=representation"){
 const r=await fetch(BASE+"/rest/v1/"+path,{method,headers:{apikey:KEY,Authorization:"Bearer "+KEY,"Content-Type":"application/json",Prefer:prefer},body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(10000)});
 if(!r.ok)fail(503,"registry HTTP "+r.status);
 const t=await r.text();return t?JSON.parse(t):[];
}
async function config(){
 let c=(await db("atlas_push_config?id=eq.1&select=*"))[0];
 if(!c)fail(503,"registry not initialized");
 if(!c.vapid_public||!c.vapid_private){
  const k=webpush.generateVAPIDKeys();
  await db("atlas_push_config?id=eq.1&vapid_public=is.null","PATCH",{vapid_public:k.publicKey,vapid_private:k.privateKey});
  c=(await db("atlas_push_config?id=eq.1&select=*"))[0];
 }
 if(!c?.vapid_public||!c?.vapid_private)fail(503,"VAPID unavailable");
 return c;
}
function subscription(s:any){
 if(!s||typeof s.endpoint!=="string"||s.endpoint.length>2000)fail(400,"invalid endpoint");
 let u:URL;try{u=new URL(s.endpoint)}catch{fail(400,"invalid endpoint")}
 const host=u!.hostname;
 if(u!.protocol!=="https:"||u!.username||u!.password||u!.port||u!.hash||!["fcm.googleapis.com","updates.push.services.mozilla.com","web.push.apple.com"].some(x=>host===x||(x==="web.push.apple.com"&&host.endsWith("."+x))))fail(400,"unsupported push provider");
 if(!/^[A-Za-z0-9_-]{87}$/.test(s.keys?.p256dh||"")||! /^[A-Za-z0-9_-]{22}$/.test(s.keys?.auth||""))fail(400,"invalid subscription keys");
 return {endpoint:u!.href,keys:{p256dh:s.keys.p256dh,auth:s.keys.auth}};
}
async function send(c:any,s:any,message:any){
 const sub=subscription(s);
 const d=webpush.generateRequestDetails(sub,JSON.stringify(message),{TTL:900,urgency:"high",vapidDetails:{subject:"https://farham2021.github.io/atlas-terminal/desk/",publicKey:c.vapid_public,privateKey:c.vapid_private}});
 const r=await fetch(d.endpoint,{method:"POST",headers:d.headers,body:d.body as any,redirect:"error",signal:AbortSignal.timeout(10000)});
 return r.status;
}

const urls={
 raw:"https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-jev-feed/atlas_state.jev.json",
 mirror:"https://huggingface.co/spaces/Alijafarital/atlas-terminal/resolve/atlas-data/atlas_state.jev.json",
 pages:"https://farham2021.github.io/atlas-terminal/atlas_state.jev.json",
 hf:"https://alijafarital-atlas-terminal.static.hf.space/atlas_state.jev.json",
 lab:"https://raw.githubusercontent.com/farham2021/ATLAS-Trading-Lab/main/data/"
};
async function read(url:string,limit=2000000){
 const r=await fetch(url+"?health="+Math.floor(Date.now()/60000),{cache:"no-store",signal:AbortSignal.timeout(10000)});
 if(!r.ok)throw Error("HTTP "+r.status);
 const raw=await r.text();if(raw.length>limit)throw Error("size");return raw;
}
async function checkFeed(name:string,url:string){
 try{
  const e=JSON.parse(await read(url));if(e.schema!=="ATLAS_JEV_V3"||typeof e.payload!=="string"||await hash(e.payload)!==e.sha256)throw Error("integrity");
  const p=JSON.parse(e.payload),age=(Date.now()-Date.parse(p.ts_utc))/1000;
  if(p.schema!=="ATLAS_JEV_V3"||p.tokens_used!==0||p.supabase_reads!==0||!Array.isArray(p.assets)||!Number.isFinite(age)||age < -300)throw Error("contract");
  const now=Date.now(),hour=3600000,four=4*hour;
  // A 10-minute observation grace after a bar boundary; never changes the trading freshness gate.
  const expected=(step:number)=>Math.floor((now-600000)/step)*step;
  const core=["BTC","ETH","SOL"].every(symbol=>{
    const rows=p.assets.filter((a:any)=>a.symbol===symbol);if(rows.length!==1)return false;
    const a=rows[0],h=a.timeframes?.["1h"],f=a.timeframes?.["4h"];
    const match=(value:string,step:number)=>{const n=Date.parse(value);return Number.isFinite(n)&&n>=expected(step)&&n<=Math.floor(now/step)*step&&n%step===0};
    return h?.status==="OK"&&f?.status==="OK"&&h.source===a.source&&f.source===a.source&&typeof h.price==="number"&&Number.isFinite(h.price)&&h.price>0&&match(h.closed_at,hour)&&match(f.closed_at,four)&&a.candle_closed_at===f.closed_at;
  });
  return {name,valid:true,age:Math.round(age),ts:p.ts_utc,sha:e.sha256,assets:p.assets.length,core};
 }catch(e){return {name,valid:false,reason:String((e as Error).message).slice(0,80)}}
}
async function checkLab(){
 try{
  const [raw,j]=await Promise.all([read(urls.lab+"state.json"),read(urls.lab+"journal.jsonl",4000000)]);
  const t=raw.trim(),s=JSON.parse(t),matches=[...t.matchAll(/"sha256":"([a-f0-9]{64})"/g)];
  if(matches.length!==1||matches[0][1]!==s.sha256)throw Error("state integrity");
  const token=matches[0][0],i=matches[0].index!;
  const unsigned=t[i+token.length]===","?t.slice(0,i)+t.slice(i+token.length+1):t[i-1]===","?t.slice(0,i-1)+t.slice(i+token.length):"";
  if(!unsigned||await hash(unsigned)!==s.sha256||await hash(j)!==s.journal_sha256)throw Error("ledger integrity");
  const rows=j.split("\n").filter(Boolean).map(x=>JSON.parse(x));
  if(rows.length!==s.journal_count||rows.some((r,i)=>r.id!==i+1)||s.mode!=="PAPER"||s.limits?.hours!==336||s.limits?.capital!==4000||s.limits?.trade!==.015||s.limits?.book!==.045||s.limits?.drawdown!==.1)throw Error("lab contract");
  if(!["ACTIVE","HALTED","COMPLETED","READY"].includes(s.status))throw Error("lab status");
  const age=Math.round(Date.now()/1000-Math.min(s.observed||0,s.cursor||0));
  if(!Number.isFinite(age)||age< -300)throw Error("lab time");
  return {valid:true,status:s.status,age,observed:s.observed,cursor:s.cursor,end:s.end,journal_count:s.journal_count};
 }catch(e){return {valid:false,reason:String((e as Error).message).slice(0,80)}}
}
function severity(age:number){return age>=4500?"CRITICAL":age>=3600?"WARNING":"HEALTHY"}
function recoveryGate(old:any, observed:string, nowMs:number) {
  if (!old || old.severity === "HEALTHY" || observed !== "HEALTHY") return {level:observed, count:0, first:null, last:null};
  const p=old.evidence?.recovery;
  const prior=Number(p?.count)||0, last=Date.parse(p?.last||""), first=Date.parse(p?.first||"");
  if(prior>0 && prior<3 && Number.isFinite(last) && Number.isFinite(first) && nowMs>=last && nowMs-last<480000)
    return {level:old.severity,count:prior,first:p.first,last:p.last};
  const consecutive=prior>0&&prior<3&&Number.isFinite(last)&&Number.isFinite(first)&&nowMs-last>=480000&&nowMs-last<=1200000;
  const count=consecutive?prior+1:1, stamp=new Date(nowMs).toISOString();
  return {level:count>=3?"HEALTHY":old.severity,count,first:consecutive?p.first:stamp,last:stamp};
}
async function transition(target:string,level:string,evidence:any,body:string,c:any,subs:any[]){
 const old=(await db("atlas_health_state?target=eq."+target+"&select=*"))[0];
 // JEV only: immediate fault detection; recovery requires three spaced successful checks.
 // Store the actual observed level separately; never change candle/trading validation.
 if(target==="JEV"){
  const observed=level;
  const recovery=recoveryGate(old,observed,Date.now());
  level=recovery.level;
  evidence={...evidence,observed_level:observed,recovery};
  if(observed==="HEALTHY"&&level==="HEALTHY"&&old&&old.severity!=="HEALTHY")body+=" | بازیابی پایدار: سه پایش متوالی معتبر";
 }
 const wasDown=!!old&&old.severity!=="HEALTHY",down=level!=="HEALTHY";
 const changed=wasDown!==down;
 const incident=old&&!changed?old.incident_id:await hash(target+"|"+(old?.incident_id||"initial")+"|"+(down?"OUTAGE":"RECOVERED"));
 const now=new Date().toISOString();
 // Compare-and-swap prevents overlapping cron invocations claiming separate incidents.
 const next={target,severity:level,incident_id:incident,checked_at:now,evidence};
 const won=old?await db("atlas_health_state?target=eq."+target+"&checked_at=eq."+encodeURIComponent(old.checked_at)+"&incident_id=eq."+old.incident_id,"PATCH",next):await db("atlas_health_state?on_conflict=target","POST",next,"resolution=ignore-duplicates,return=representation");
 if(!won.length)return {target,level,accepted:0,status:"CONCURRENT_CHECK"};
 if(!changed)return {target,level,accepted:0,status:"UNCHANGED_INCIDENT"};
 let accepted=0,unconfirmed=0;
 for(const s of subs){
  const id=await hash("health|"+incident);
  const claim=await db("atlas_push_claims?on_conflict=subscription_id,event_id","POST",{subscription_id:s.id,event_id:id},"resolution=ignore-duplicates,return=representation");
  if(!claim.length)continue;
  let code=0;try{code=await send(c,s.subscription,{title:down?"ATLAS · اختلال فنی "+target:"ATLAS · بازیابی سرویس "+target,body:body+" | فنی؛ نه سیگنال معاملاتی",tag:"health-"+target,url:"alerts",category:"TECHNICAL_HEALTH"})}catch{}
  const status=code>=200&&code<300?"ACCEPTED":"UNCONFIRMED";
  await db("atlas_push_claims?subscription_id=eq."+s.id+"&event_id=eq."+id,"PATCH",{status});
  if(status==="ACCEPTED")accepted++;else unconfirmed++;
 }
 return {target,level,accepted,unconfirmed,status:down?"OUTAGE":"RECOVERY"};
}
Deno.serve(async req=>{
 const reply=(d:unknown,status=200)=>new Response(JSON.stringify(d),{status,headers:{"Content-Type":"application/json","Cache-Control":"no-store"}});
 if(req.method!=="POST")return reply({error:"method"},405);
 try{
  const key=req.headers.get("x-atlas-health-key")||"";
  if(!/^[a-f0-9]{64}$/.test(key))return reply({error:"denied"},403);
  const auth=(await db("atlas_health_config?id=eq.1&select=cron_hash"))[0];
  if(!auth||await hash(key)!==auth.cron_hash)return reply({error:"denied"},403);
  const [raw,mirror,pages,hf,lab]=await Promise.all([checkFeed("raw",urls.raw),checkFeed("mirror",urls.mirror),checkFeed("pages",urls.pages),checkFeed("hf",urls.hf),checkLab()]);
  const sources=[raw,mirror,pages,hf],verified=sources.filter(x=>x.valid&&Number.isFinite(x.age)&&x.assets!>0).sort((a,b)=>a.age!-b.age!);
  const conflict=verified.some(x=>verified[0]&&x.ts===verified[0].ts&&x.sha!==verified[0].sha);
  const age=raw.valid?raw.age??Infinity:Infinity;
  const level=conflict||!raw.valid?"CRITICAL":!raw.core?"CRITICAL":severity(age);
  const labLevel=!lab.valid?"CRITICAL":lab.status!=="ACTIVE"?"HEALTHY":lab.age!>=7200?"CRITICAL":lab.age!>=1800?"WARNING":"HEALTHY";
  const c=await config(),subs=await db("atlas_push_subscriptions?select=id,subscription&limit=10");
  const result=await Promise.all([
   transition("JEV",level,{sources,conflict,authoritative_age_sec:Number.isFinite(age)?age:null,core_current:raw.core??false},conflict?"تعارض هش فیدهای JEV؛ داده معتبر بررسی شود.":Number.isFinite(age)?"تازگی JEV: "+Math.round(age/60)+" دقیقه؛ وضعیت "+level+"؛ کندل‌های اصلی "+(raw.core?"معتبر":"نامعتبر یا قدیمی")+". این پیام سیگنال معاملاتی نیست.":"هیچ فید JEV قابل اعتبارسنجی نیست.",c,subs),
   transition("LAB",labLevel,{...lab},lab.valid?"آزمایشگاه ۳۳۶ ساعته: "+lab.status+"؛ تأخیر "+Math.round(lab.age!/60)+" دقیقه. قوانین آزمایش تغییر نکرده‌اند.":"دفتر آزمایشگاه در دسترس یا قابل اعتبارسنجی نیست.",c,subs)
  ]);
  return reply({status:"HEALTH_CHECKED",targets:result,sources,lab});
 }catch(e){return reply({error:"health check failed"},500)}
});
