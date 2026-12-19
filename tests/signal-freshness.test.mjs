import fs from 'node:fs'
import test from 'node:test'
import assert from 'node:assert/strict'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const source=fs.readFileSync(new URL('../frontend/src/pages/manufacturing/signalFreshness.ts',import.meta.url),'utf8')
const javascript=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext}}).outputText
const {shownAssessment}=await import('data:text/javascript;base64,'+Buffer.from(javascript).toString('base64'))
const a={state:'fresh',effective_state:'running',expires_at:'2026-10-10T12:01:00Z',observed_at:'2026-10-10T12:00:00Z',origin:'import',operational_connection:false}
test('expiry clears effective running at exact boundary using server time and monotonic elapsed, regardless of browser wall clock',()=>{
 assert.equal(shownAssessment(a,'2026-10-10T12:00:59Z',999).effective_state,'running')
 assert.equal(shownAssessment(a,'2026-10-10T12:00:59Z',1000).state,'expired')
 assert.equal(shownAssessment(a,'2026-10-10T12:00:59Z',1000).effective_state,'unknown')
})
test('uncertain source or invalid timing never projects a valid state, and pending record also expires',()=>{
 for(const args of [[a,'invalid',0],[a,'2026-10-10T12:00:00Z',-1],[{...a,expires_at:null},'2026-10-10T12:00:00Z',0]])assert.equal(shownAssessment(...args).effective_state,'unknown')
 assert.equal(shownAssessment({...a,state:'unreviewed',effective_state:'unknown'},'2026-10-10T12:00:59Z',1000).state,'expired')
 for(const state of ['quality_unknown','conflict','void','unreadable'])assert.deepEqual(shownAssessment({...a,state,effective_state:'unknown'},'2026-10-10T12:00:59Z',1000),{...a,state,effective_state:'unknown'})
})
