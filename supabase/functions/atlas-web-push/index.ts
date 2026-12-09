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
Deno.serve(async(req)=>{
 const origin=req.headers.get("origin")||"";
 const headers:Record<string,string>={"Content-Type":"application/json","Cache-Control":"no-store","Vary":"Origin"};
 if(origins.has(origin)){headers["Access-Control-Allow-Origin"]=origin;headers["Access-Control-Allow-Methods"]="GET, POST, OPTIONS";headers["Access-Control-Allow-Headers"]="content-type"}
 const reply=(data:unknown,status=200)=>new Response(JSON.stringify(data),{status,headers});
 if(req.method==="OPTIONS")return origins.has(origin)?new Response(null,{status:204,headers}):reply({error:"origin denied"},403);
 try{
  if(req.method==="GET"){const c=await config();return reply({status:"READY",publicKey:c.vapid_public})}
  if(req.method!=="POST")fail(405,"method");
  const raw=await req.text();if(raw.length>10000)fail(413,"request too large");
  const b=JSON.parse(raw),c=await config(),op=b.action;
  if(op==="dispatch"){
   // A valid caller must possess the privileged key for this project.
   // Legacy service-role and rotated secret keys need not match runtime env bytes.
   const supplied=req.headers.get("x-atlas-dispatch-key")||"";
   if(!supplied||supplied.length>2048)fail(403,"dispatcher denied");
   if(supplied!==KEY){
    const proof=await fetch(BASE+"/rest/v1/atlas_push_config?id=eq.1&select=id",{headers:{apikey:supplied,Authorization:"Bearer "+supplied},signal:AbortSignal.timeout(10000)});
    if(!proof.ok)fail(403,"dispatcher permission denied");
    const rows=await proof.json();if(!Array.isArray(rows)||rows.length!==1||rows[0].id!==1)fail(403,"dispatcher permission denied");
   }
   const r=await fetch(FEED+"?v="+Date.now(),{cache:"no-store",signal:AbortSignal.timeout(10000),redirect:"error"});
   if(!r.ok)fail(503,"feed unavailable");const rows=await r.json();if(!Array.isArray(rows)||rows.length>200)fail(503,"feed invalid");
   const now=Date.now(),fresh=rows.filter((x:any)=>x.alert===true&&["LONG","SHORT"].includes(x.direction)&&["1h","4h"].includes(x.timeframe)&&/^[A-Z0-9]{2,24}$/.test(x.symbol)&&/^[A-Z0-9_]{2,24}$/.test(x.venue)&&Number.isFinite(x.quant_score)&&now-Date.parse(x.candle_close)>=0&&now-Date.parse(x.candle_close)<3300000);
   const subs=await db("atlas_push_subscriptions?select=id,subscription&limit=10");
   const stats={devices:subs.length,fresh:fresh.length,accepted:0,unconfirmed:0,removed:0,duplicate:0};
   for(const s of subs)for(const x of fresh.slice(0,12)){
    const id=await hash([x.venue,x.symbol,x.timeframe,x.candle_close,x.direction].join("|"));
    const claim=await db("atlas_push_claims?on_conflict=subscription_id,event_id","POST",{subscription_id:s.id,event_id:id},"resolution=ignore-duplicates,return=representation");
    if(!claim.length){stats.duplicate++;continue}
    let code=0;try{code=await send(c,s.subscription,{title:"ATLAS "+(x.direction==="LONG"?"🟢 هشدار رشد ":"🔴 هشدار ریزش ")+x.symbol,body:x.timeframe+" · "+x.venue+" · "+String(x.details?.event||"research observation").slice(0,80)+" | پژوهشی؛ نه دستور معامله",tag:id,url:"alerts",at:x.candle_close})}catch{}
    if(code===404||code===410){await db("atlas_push_subscriptions?id=eq."+s.id,"DELETE");stats.removed++;break}
    const status=code>=200&&code<300?"ACCEPTED":"UNCONFIRMED";
    await db("atlas_push_claims?subscription_id=eq."+s.id+"&event_id=eq."+id,"PATCH",{status});
    if(status==="ACCEPTED")stats.accepted++;else stats.unconfirmed++;
   }
   await db("atlas_push_claims?created_at=lt."+encodeURIComponent(new Date(now-7*86400000).toISOString()),"DELETE");
   return reply({status:stats.unconfirmed?"PARTIAL":"DISPATCH_CHECKED",...stats});
  }
  if(!origins.has(origin))fail(403,"origin denied");
  if(typeof b.code!=="string"||!/^[a-f0-9]{32}$/.test(b.code)||await hash(b.code)!==c.enrollment_hash)fail(403,"invalid enrollment code");
  const sub=subscription(b.subscription),id=await hash(sub.endpoint);
  if(op==="subscribe"){
   const existing=await db("atlas_push_subscriptions?id=eq."+id+"&select=id");
   const subs=await db("atlas_push_subscriptions?select=id&limit=10");
   if(!existing.length&&subs.length>=10)fail(409,"device limit");
   await db("atlas_push_subscriptions?on_conflict=id","POST",{id,subscription:sub},"resolution=merge-duplicates,return=representation");
   return reply({status:"SUBSCRIBED"});
  }
  if(op==="unsubscribe"){await db("atlas_push_subscriptions?id=eq."+id,"DELETE");return reply({status:"UNSUBSCRIBED"})}
  if(op==="test"){
   const t=new Date().toISOString();
   const claim=await db("atlas_push_subscriptions?id=eq."+id+"&or=(test_at.is.null,test_at.lt."+encodeURIComponent(new Date(Date.now()-600000).toISOString())+")","PATCH",{test_at:t});
   if(!claim.length)fail(429,"device unregistered or test cooldown 10 minutes");
   let code=0;try{code=await send(c,claim[0].subscription,{title:"ATLAS AI · تست اعلان",body:"اعلان آزمایشی Web Push؛ سیگنال معاملاتی نیست.",tag:"atlas-push-test",url:"alerts"})}catch{}
   if(code===404||code===410)await db("atlas_push_subscriptions?id=eq."+id,"DELETE");
   return reply({status:code>=200&&code<300?"API_ACCEPTED":"UNCONFIRMED",provider_status:code},code>=200&&code<300?200:502);
  }
  fail(400,"unknown action");
 }catch(e){const code=Number((e as any).code)||500;return reply({error:code===500?"push service unavailable":String((e as Error).message)},code)}
});
