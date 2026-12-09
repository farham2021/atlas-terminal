/* Web Push: user gesture, private enrollment code, no secret persisted. */
(()=>{
"use strict";
const $=id=>document.getElementById(id),api="https://onnyytvtfcvlzkagijzz.supabase.co/functions/v1/atlas-web-push";
const status=$("pushStatus"),prepare=$("pushPrepare"),subscribe=$("pushSubscribe"),test=$("pushTest"),remove=$("pushUnsubscribe"),code=$("pushEnrollCode");
if(!status||!subscribe)return;
let reg,key,sub,busy=false;
const note=x=>status.textContent=x;
const toggle=()=>{prepare.disabled=busy;subscribe.disabled=busy||!reg||!key;test.disabled=busy||!sub;remove.disabled=busy||!sub};
function bytes(s){return Uint8Array.from(atob(s.replace(/-/g,"+").replace(/_/g,"/").padEnd(Math.ceil(s.length/4)*4,"=")),c=>c.charCodeAt(0))}
async function request(action,subscription){
 const token=code.value.trim();if(!/^[a-f0-9]{32}$/.test(token))throw Error("کد خصوصی ثبت دستگاه را وارد کنید");
 const r=await fetch(api,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action,code:token,subscription:subscription.toJSON()}),cache:"no-store",signal:AbortSignal.timeout(15000)});
 const p=await r.json();if(!r.ok)throw Error(p.error||p.status||"HTTP "+r.status);return p;
}
async function act(f){if(busy)return;busy=true;toggle();try{await f()}catch(e){note("Web Push: "+String(e.message||e))}finally{busy=false;toggle()}}
subscribe.onclick=()=>act(async()=>{
 if(!/^[a-f0-9]{32}$/.test(code.value.trim()))throw Error("کد خصوصی ثبت دستگاه را وارد کنید");
 // Call subscribe directly inside the click before awaiting a network request.
 sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
 const p=await request("subscribe",sub);
 note(p.status==="SUBSCRIBED"?"ثبت دستگاه انجام شد؛ برای تأیید تحویل، اعلان آزمایشی بفرستید.":p.status);
});
test.onclick=()=>act(async()=>{const p=await request("test",sub);note("Test: "+p.status+" — دریافت روی گوشی را بررسی کنید.")});
remove.onclick=()=>act(async()=>{await request("unsubscribe",sub);await sub.unsubscribe();sub=null;note("اعلان پس‌زمینه لغو شد.")});
async function init(){
 try{
 const timer=new Promise((_,reject)=>setTimeout(()=>reject(Error("Service Worker timeout")),15000));
 reg=await Promise.race([navigator.serviceWorker.ready,timer]);
 sub=await reg.pushManager.getSubscription();
 const r=await fetch(api,{cache:"no-store",signal:AbortSignal.timeout(12000)}),p=await r.json();
 if(!r.ok||p.status!=="READY"||typeof p.publicKey!=="string")throw Error(p.error||"push registry unavailable");
 key=bytes(p.publicKey);if(key.length!==65)throw Error("invalid VAPID public key");
 note(sub?"اشتراک مرورگر موجود است؛ با کد خصوصی، ثبت دستگاه را تأیید یا تست کنید.":"آماده ثبت دستگاه؛ کد خصوصی را وارد کرده و فعال‌سازی را بزنید.");
 }catch(e){note("Web Push unavailable: "+String(e.message||e))}
 toggle();
}
if(window.Capacitor?.isNativePlatform?.()){prepare.disabled=true;note("Web Push در APK بومی پشتیبانی نمی‌شود؛ نسخه وب نصب‌شده در Chrome/Safari را استفاده کنید.");return}
if(!window.isSecureContext||!navigator.serviceWorker||!window.PushManager||!window.Notification){prepare.disabled=true;note("Web Push در این محیط پشتیبانی نمی‌شود؛ در آیفون از Safari و Add to Home Screen استفاده کنید.");return}
note("برای اتصال اختیاری به سرویس اعلان، آماده‌سازی Web Push را بزنید.");
prepare.onclick=()=>act(init);
})();
