import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const source=readFileSync(new URL('../frontend/src/pages/manufacturing/latestReader.ts',import.meta.url),'utf8')
const compiled=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {createLatestReader}=await import('data:text/javascript;base64,'+Buffer.from(compiled).toString('base64'))
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}}
test('a slow original read cannot overwrite the refreshed order',async()=>{
 const reader=createLatestReader(),a=deferred(),b=deferred(),states=[]
 const old=reader.read(()=>a.promise,s=>states.push(s)),fresh=reader.read(()=>b.promise,s=>states.push(s))
 b.resolve({order:9,revision:2});await fresh;a.resolve({order:9,revision:1});await old
 assert.deepEqual(states,[{status:'loading'},{status:'loading'},{status:'ready',value:{order:9,revision:2}}])
})
test('late errors from another selection cannot replace the selected order',async()=>{
 const reader=createLatestReader(),a=deferred(),states=[]
 const old=reader.read(()=>a.promise,s=>states.push(s));await reader.read(async()=>({order:10}),s=>states.push(s))
 a.reject(new Error('old selection failed'));await old
 assert.equal(states.at(-1).value.order,10);assert.equal(states.filter(s=>s.status==='error').length,0)
})
test('failed current refresh clears old ready data before reporting error',async()=>{
 const reader=createLatestReader(),states=[];await reader.read(async()=>({order:9}),s=>states.push(s))
 const pending=deferred(),run=reader.read(()=>pending.promise,s=>states.push(s));assert.deepEqual(states.at(-1),{status:'loading'})
 pending.reject(new Error('source unavailable'));await run;assert.equal(states.at(-1).status,'error');assert.equal('value' in states.at(-1),false)
})
test('closing a form cancels pending publication, and reopening accepts a fresh request',async()=>{
 const reader=createLatestReader(),a=deferred(),states=[];const old=reader.read(()=>a.promise,s=>states.push(s));reader.cancel()
 await reader.read(async()=>({order:2}),s=>states.push(s));a.resolve({order:1});await old
 assert.equal(states.at(-1).value.order,2);assert.equal(states.filter(s=>s.status==='ready').length,1)
})
