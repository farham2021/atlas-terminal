/* Separate, read-only X intelligence display. No X credential or direct X API call. */
(function(root){
"use strict";
const SCHEMA="ATLAS_X_INTELLIGENCE_V1",URL="https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-x-intelligence/latest.json";
const events=new Set(["listing","delisting","exploit","bankruptcy","rally","selloff","macro"]);
const modes=new Set(["SOCIAL_QUANT_ALIGNED_SHADOW","SOCIAL_WATCH_UNCONFIRMED"]);
const directions=new Set(["UPSIDE","DOWNSIDE","MIXED"]);
async function validate(e,now=Date.now(),cryptoApi=root.crypto){
 if(e?.schema!==SCHEMA||typeof e.payload!=="string"||e.payload.length>500000||!/^[a-f0-9]{64}$/.test(e.sha256||""))throw Error("INVALID_ENVELOPE");
 const digest=Array.from(new Uint8Array(await cryptoApi.subtle.digest("SHA-256",new TextEncoder().encode(e.payload))),x=>x.toString(16).padStart(2,"0")).join("");
 if(digest!==e.sha256)throw Error("HASH_MISMATCH");
 const p=JSON.parse(e.payload),age=now-Date.parse(p.generated_at);
 if(p.schema!==SCHEMA||p.mode!=="SHADOW_ONLY"||p.trade_authorized!==false||!Number.isFinite(age)||age<0||age>3600000||!Array.isArray(p.items)||p.items.length>100)throw Error("STALE_OR_INVALID");
 if(!["OK","PARTIAL","BLOCKED","UNAVAILABLE"].includes(p.status))throw Error("INVALID_STATUS");
 if(!["OK","PARTIAL"].includes(p.status)&&p.items.length)throw Error("BLOCKED_WITH_ITEMS");
 for(const x of p.items){
  if(!/^[A-Z0-9]{2,15}$/.test(x.asset||"")||!events.has(x.event)||!directions.has(x.direction)||!modes.has(x.status)||x.trade_authorized!==false||x.action!=="REVIEW_ONLY"||!Number.isInteger(x.authors)||x.authors<2||!Array.isArray(x.posts)||x.posts.length!==x.authors||x.posts.length>100)throw Error("INVALID_OBSERVATION");
  if(x.status==="SOCIAL_QUANT_ALIGNED_SHADOW"&&(!Number.isFinite(Date.parse(x.market_generated_at))||now-Date.parse(x.market_generated_at)<0||now-Date.parse(x.market_generated_at)>3600000))throw Error("STALE_QUANT_EVIDENCE");
  const ids=new Set();
  for(const post of x.posts){const a=now-Date.parse(post.created_at);if(!/^[0-9]{1,25}$/.test(post.post_id||"")||ids.has(post.post_id)||!Number.isFinite(a)||a<0||a>7200000)throw Error("INVALID_POST");ids.add(post.post_id)}
 }
 return p;
}
if(typeof module==="object"&&module.exports){module.exports={validate};return}
const doc=root.document,$=id=>doc.getElementById(id);
if(!$("atlas-x-intelligence"))return;
const t=(fa,en)=>doc.documentElement.lang==="en"?en:fa;
let latest=null,busy=false;
function el(tag,text){const x=doc.createElement(tag);x.textContent=text;return x}
async function refresh(){
 if(busy)return;busy=true;$("atlas-x-refresh").disabled=true;$("atlas-x-rows").replaceChildren();
 try{
  const r=await fetch(URL,{cache:"no-store",credentials:"omit",redirect:"error",signal:AbortSignal.timeout(12000)});
  if(!r.ok)throw Error("HTTP_"+r.status);
  const raw=await r.text();if(raw.length>600000)throw Error("OVERSIZED");
  const p=await validate(JSON.parse(raw));
  if(latest&&Date.parse(p.generated_at)<Date.parse(latest))throw Error("ROLLBACK");
  latest=p.generated_at;
  if(!["OK","PARTIAL"].includes(p.status)){ $("atlas-x-status").textContent=t("منبع X فعال یا مجاز نیست؛ هیچ هشدار جدیدی تولید نشده.","X source unavailable or not authorized; no new warning.");return}
  $("atlas-x-status").textContent=p.status+" · "+t("تاریخ تولید: ","Generated: ")+p.generated_at+" · "+t("پوشش رتبه‌ها: ","Rank coverage: ")+String(Number.isInteger(p.top100_ranked)?p.top100_ranked:"—")+"/100";
  for(const x of p.items){const card=el("div","");card.className="card";card.append(el("strong",x.asset+" · "+x.direction+" · "+x.event),el("p",x.status+" · "+t("تعداد نویسندگان متمایز (نه لزوماً مستقل): ","Distinct authors (not necessarily independent): ")+x.authors),el("small",t("فقط پژوهشی، بدون مجوز معامله","Research only; no trade authorization")));
   for(const post of x.posts){const a=el("a","X · "+post.created_at);a.href="https://x.com/i/web/status/"+post.post_id;a.target="_blank";a.rel="noopener noreferrer";card.append(el("p",""));card.lastChild.append(a)}
   $("atlas-x-rows").append(card);
  }
  if(!p.items.length)$("atlas-x-rows").append(el("p",t("در نمونه دریافت‌شده مشاهده واجد شرایط وجود ندارد؛ به معنی نبود ریسک نیست.","No qualifying observation in the fetched sample; not proof of no risk.")));
 }catch{$("atlas-x-status").textContent=t("فید مستقل X در دسترس یا معتبر نیست؛ هیچ سیگنال ساختگی نمایش داده نمی‌شود.","Independent X feed unavailable or invalid; no synthetic signal shown.")}
 finally{busy=false;$("atlas-x-refresh").disabled=false}
}
$("atlas-x-refresh").onclick=refresh;
})(typeof window==="object"?window:globalThis);
