const test=require("node:test"),assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
test("push setup has no network or permission requests before deliberate opt-in",async()=>{
 const nodes=Object.fromEntries(["pushStatus","pushPrepare","pushSubscribe","pushTest","pushUnsubscribe","pushEnrollCode"].map(id=>[id,{disabled:true,textContent:"",value:""}]));
 let network=0,subscriptions=0;
 const registration={pushManager:{getSubscription:async()=>null,subscribe:async()=>{subscriptions++;return {toJSON:()=>({endpoint:"fixture"})}}}};
 const key=Buffer.concat([Buffer.from([4]),Buffer.alloc(64)]).toString("base64url");
 const ctx={document:{getElementById:id=>nodes[id]},window:{isSecureContext:true,PushManager:function(){},Notification:function(){}},navigator:{serviceWorker:{ready:Promise.resolve(registration)}},fetch:async()=>{network++;return {ok:true,json:async()=>({status:"READY",publicKey:key})}},AbortSignal,Uint8Array,atob,setTimeout:()=>0};
 vm.runInNewContext(fs.readFileSync("docs/atlas-web-push.js","utf8"),ctx);
 assert.equal(network,0);assert.equal(subscriptions,0);assert.equal(nodes.pushSubscribe.disabled,true);
 await nodes.pushPrepare.onclick();assert.equal(network,1);assert.equal(nodes.pushSubscribe.disabled,false);
 await nodes.pushSubscribe.onclick();assert.equal(subscriptions,0,"invalid enrollment code must not request permission");
});
test("push event shows notification via service worker without a page",async()=>{
 const handlers={},shown=[];
 const self={registration:{scope:"https://example.test/desk/",showNotification:async(...a)=>shown.push(a)},addEventListener:(name,f)=>handlers[name]=f};
 vm.runInNewContext(fs.readFileSync("docs/sw.js","utf8"),{self,URL,Set,Array,encodeURIComponent});
 let pending;handlers.push({data:{json:()=>({title:"ATLAS research test",body:"Not an order",tag:"test"})},waitUntil:p=>pending=p});await pending;
 assert.equal(shown.length,1);assert.equal(shown[0][0],"ATLAS research test");assert.equal(shown[0][1].body,"Not an order");
 assert.equal(shown[0][1].data.type,"atlas-research");
});
