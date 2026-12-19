import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const source = readFileSync(new URL('../frontend/src/components/common/recoveringReader.ts', import.meta.url), 'utf8')
const compiled = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext } }).outputText
const { createRecoveringReader, isTransientReadFailure } = await import('data:text/javascript;base64,' + Buffer.from(compiled).toString('base64'))
const deferred = () => { let resolve, reject; const promise = new Promise((a,b) => { resolve=a; reject=b }); return { promise, resolve, reject } }
const temporary = { response: { status: 503 } }

test('authorization, business errors, cancellation and programming faults never qualify for automatic retry', () => {
  for (const status of [400,401,403,404,409,422,429,500]) assert.equal(isTransientReadFailure({response:{status},code:'ERR_NETWORK'}),false)
  for (const status of [502,503,504]) assert.equal(isTransientReadFailure({response:{status}}),true)
  for (const code of ['ERR_NETWORK','ECONNABORTED','ETIMEDOUT']) assert.equal(isTransientReadFailure({code}),true)
  for (const error of [null, undefined, new Error('bug'), {code:'ERR_CANCELED'}]) assert.equal(isTransientReadFailure(error),false)
})
test('temporary failures recover within the finite read budget and cancel abandoned requests', async () => {
  const waits=[],states=[],signals=[]
  const reader=createRecoveringReader({wait:async ms=>waits.push(ms)})
  await reader.read(async signal=>{signals.push(signal);if(signals.length<3)throw temporary;return {revision:3}},s=>states.push(s))
  assert.deepEqual(waits,[2000,5000]);assert.equal(signals.length,3)
  assert.equal(signals.every(signal=>signal.aborted),true)
  assert.deepEqual(states.at(-1),{status:'ready',value:{revision:3}})
})
test('a continuing outage stops after three attempts without reusing old data', async () => {
  const reader=createRecoveringReader({wait:async()=>{}}),states=[];let reads=0
  await reader.read(async()=>({revision:1}),s=>states.push(s))
  await reader.read(async()=>{reads++;throw temporary},s=>states.push(s))
  assert.equal(reads,3);assert.equal(states.at(-1).status,'error');assert.equal(states.at(-1).transient,true)
  assert.equal(states.at(-1).attempts,3);assert.equal('value' in states.at(-1),false)
  assert.equal(states[2].status,'loading');assert.equal('value' in states[2],false)
})
test('a business error on a retry stops immediately rather than extending the budget', async () => {
  const states=[];let reads=0
  await createRecoveringReader({wait:async()=>{}}).read(async()=>{reads++;throw reads===1?temporary:{response:{status:403}}},s=>states.push(s))
  assert.equal(reads,2);assert.equal(states.at(-1).transient,false)
})
test('failed refresh clears the previous ready value and is never overwritten by a slow old success', async () => {
  const reader=createRecoveringReader(),old=deferred(),states=[];let oldSignal
  const pending=reader.read(signal=>{oldSignal=signal;return old.promise},s=>states.push(s))
  await reader.read(async()=>{throw {response:{status:500}}},s=>states.push(s))
  old.resolve({revision:1});await pending
  assert.equal(oldSignal.aborted,true);assert.equal(states.at(-1).status,'error')
  assert.equal(states.some(s=>s.status==='ready'),false)
})
test('late old failure cannot affect a newer successful read or schedule additional attempts', async () => {
  const reader=createRecoveringReader(),old=deferred(),states=[];let reads=0
  const pending=reader.read(()=>{reads++;return old.promise},s=>states.push(s))
  await reader.read(async()=>({revision:2}),s=>states.push(s))
  old.reject(temporary);await pending
  assert.equal(reads,1);assert.deepEqual(states.at(-1),{status:'ready',value:{revision:2}})
})
test('canceling a pending backoff prevents the next request and publishes no failure', async () => {
  const waiting=deferred(),entered=deferred(),states=[];let reads=0
  const reader=createRecoveringReader({wait:async()=>{entered.resolve();await waiting.promise}})
  const pending=reader.read(async()=>{reads++;throw temporary},s=>states.push(s))
  await entered.promise;reader.cancel();waiting.resolve();await pending
  assert.equal(reads,1);assert.equal(states.at(-1).status,'retrying')
  assert.equal(states.some(s=>s.status==='error'),false)
})
test('canceling a real long backoff releases its timer immediately', async () => {
  const reader=createRecoveringReader({delays:[60000]}),entered=deferred();let reads=0
  const pending=reader.read(async()=>{reads++;throw temporary},s=>{if(s.status==='retrying')entered.resolve()})
  await entered.promise;reader.cancel();await pending;assert.equal(reads,1)
})
test('the next manual read has a fresh retry budget after a terminal outage', async () => {
  const reader=createRecoveringReader({wait:async()=>{}}),states=[];let reads=0
  await reader.read(async()=>{throw temporary},s=>states.push(s))
  await reader.read(async()=>{reads++;if(reads===1)throw temporary;return {fresh:true}},s=>states.push(s))
  assert.equal(reads,2);assert.deepEqual(states.at(-1),{status:'ready',value:{fresh:true}})
})
