const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),crypto=require('node:crypto');
const source=fs.readFileSync('assets/atlas-ui.js','utf8');
function fixture(){const payload=JSON.stringify({schema:'ATLAS_JEV_V3',tokens_used:0,supabase_reads:0,ts_utc:new Date().toISOString()});return {schema:'ATLAS_JEV_V3',payload,sha256:crypto.createHash('sha256').update(payload).digest('hex')};}
function harness(host,env=fixture()){
 const calls=[],window={addEventListener(){}};
 const context={window,document:{currentScript:{src:`https://${host}/assets/atlas-ui.js`},addEventListener(){},getElementById(){return null}},location:new URL(`https://${host}/desk/?tab=iran`),navigator:{onLine:true},URL,Response,AbortSignal,TextEncoder,crypto:crypto.webcrypto,fetch:async url=>{calls.push(String(url));return String(url).startsWith('https://raw.githubusercontent.com/')||String(url).startsWith('https://huggingface.co/')?Response.json(env):new Response('',{status:404});}};
 vm.runInNewContext(source,context);return {window,calls};
}
test('named Observatory preview loads verified remote feed without requesting nonexistent static JSON',async()=>{const h=harness('upgrade-opportunity-observat.atlas-quant-terminal.pages.dev');assert.equal((await h.window.atlasJevState()).schema,'ATLAS_JEV_V3');assert.equal(h.window.atlasJevTransport.status,'VERIFIED');assert.equal(h.calls.length,2);assert(h.calls.every(x=>!x.includes('pages.dev')));});
test('preview rejects tampered remote envelopes',async()=>{const e=fixture();e.payload+=' ';const h=harness('upgrade-opportunity-observat.atlas-quant-terminal.pages.dev',e);await assert.rejects(h.window.atlasJevState());assert.equal(h.window.atlasJevTransport.status,'STALE');});
test('unknown preview hosts do not acquire external feed permission',async()=>{const h=harness('unrelated.atlas-quant-terminal.pages.dev');await assert.rejects(h.window.atlasJevState());assert(h.calls.every(x=>new URL(x).hostname==='unrelated.atlas-quant-terminal.pages.dev'));});
