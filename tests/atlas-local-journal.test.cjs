const {test}=require('node:test'),assert=require('node:assert/strict'),{create,KEY}=require('../docs/atlas-local-journal.js');
function fixture(){const mem=new Map(),storage={getItem:k=>mem.get(k)??null,setItem:(k,v)=>mem.set(k,v)};return {mem,storage,j:create(storage)}}
const paper={type:'paper',symbol:'BTC',side:'LONG',entry:100,sl:90,tp1:120,tp2:125,equity_usdt:1000,risk_pct:1,leverage:3,qty:1,planned_risk:10,mmr_pct:.5,fee_pct:.05,status:'OPEN'};
test('paper risk, close and statistics',()=>{const {j}=fixture();const x=j.add(paper)[0];assert.throws(()=>j.add({...paper,leverage:10}));assert.throws(()=>j.add({...paper,sl:60}));j.close(x.id,120,1);assert.equal(j.load()[0].pnl,19);assert.equal(j.stats().meanR,1.9);assert.equal(j.stats().winRate,1)});
test('merge backup idempotent and rejects conflict atomically',()=>{const {j}=fixture();j.add({type:'note',note:'test'});const raw=j.exportJSON();j.importJSON(raw);assert.equal(j.load().length,1);const conflict=JSON.parse(raw);conflict.records[0].note='other';assert.throws(()=>j.importJSON(JSON.stringify(conflict)));assert.equal(j.load()[0].note,'test');const other=fixture().j;other.importJSON(raw);assert.equal(other.load()[0].note,'test')});
test('negative spot balance and corrupt storage fail closed',()=>{const {j,mem}=fixture();assert.throws(()=>j.add({type:'spot',symbol:'BTC',side:'SELL',qty:1,price:100}));j.add({type:'spot',symbol:'BTC',side:'BUY',qty:1,price:100});j.add({type:'spot',symbol:'BTC',side:'SELL',qty:1,price:120});mem.set(KEY,'invalid');assert.throws(()=>j.add({type:'note',note:'x'}));assert.equal(mem.get(KEY),'invalid')});

test('migration preview, backup, conflict resolution and safe rollback',()=>{
 const {j,mem}=fixture();const before=j.add({type:'note',note:'existing'})[0];
 const incoming={id:'new-id',ts:'2026-12-11T00:00:00Z',type:'note',note:'new'};
 const raw=JSON.stringify({schema:'ATLAS_LOCAL_JOURNAL_V1',records:[{...before,note:'conflict'},incoming]});
 const p=j.previewImport(raw);assert.equal(p.canCommit,false);assert.equal(p.conflicts.length,1);assert.equal(j.load().length,1);
 assert.throws(()=>j.commitImport(p));assert.equal(j.load()[0].note,'existing');
 const q=j.previewImport(raw,true);assert.equal(q.added,1);j.commitImport(q);assert.equal(j.load().length,2);
 assert.equal(j.load()[0].note,'existing');assert.ok(mem.get('atlas_personal_journal_migration_backup_v1'));
 j.rollbackImport();assert.deepEqual(j.load(),[before]);assert.throws(()=>j.rollbackImport());
 const next=j.previewImport(raw,true);j.add({type:'note',note:'later'});assert.throws(()=>j.commitImport(next),/changed/);
 j.commitImport(j.previewImport(raw,true));j.add({type:'note',note:'after import'});assert.throws(()=>j.rollbackImport(),/changed/);
 assert.ok(j.load().some(x=>x.note==='after import'));
});
