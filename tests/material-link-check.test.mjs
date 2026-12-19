import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const source=readFileSync(new URL('../frontend/src/pages/manufacturing/materialLinkCheck.ts',import.meta.url),'utf8')
const compiled=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {materialLinkCheck}=await import('data:text/javascript;base64,'+Buffer.from(compiled).toString('base64'))
const lot={expires_on:'2026-10-10',holds:[]}
test('expiry applies to actual assembly date, including the expiry boundary',()=>{
 assert.equal(materialLinkCheck(lot,'2026-10-11','2026-10-11').blocked,true)
 const historical=materialLinkCheck(lot,'2026-10-10','2026-10-11');assert.equal(historical.blocked,false);assert.equal(historical.notes.length,1)
 assert.equal(materialLinkCheck(lot,'2026-10-09','2026-10-11').blocked,false)
})
test('open isolation blocks historical dates and points to original hold',()=>{
 const b=materialLinkCheck({...lot,holds:[{id:1,status:'closed'},{id:2,status:'investigating'}]},'2026-10-09','2026-10-11')
 assert.equal(b.blocked,true);assert.deepEqual(b.holdIds,[2])
})
test('missing and malformed evidence cannot enable saving',()=>{
 assert.equal(materialLinkCheck(null,'2026-10-09','2026-10-11').blocked,true)
 assert.equal(materialLinkCheck({expires_on:null},'2026-10-09','2026-10-11').blocked,true)
 for(const date of ['2026-02-30','2026-13-01','invalid'])assert.equal(materialLinkCheck({...lot,expires_on:date},'2026-10-09','2026-10-11').blocked,true)
})
test('unknown expiry is clearly noted; invalid or future occurrence is blocked',()=>{
 const unknown=materialLinkCheck({expires_on:null,holds:[]},'2026-10-11','2026-10-11');assert.equal(unknown.blocked,false);assert.equal(unknown.notes.length,1)
 for(const date of ['','2026-02-30','2026-10-12'])assert.equal(materialLinkCheck({expires_on:null,holds:[]},date,'2026-10-11').blocked,true)
})
