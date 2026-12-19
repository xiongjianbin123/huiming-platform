import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const source=readFileSync(new URL('../frontend/src/pages/manufacturing/scanLookup.ts',import.meta.url),'utf8')
const js=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {parseScanIdentity,createScanSession}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}}
const stream=()=>{let stopped=0;return {getTracks:()=>[{stop:()=>stopped++}],count:()=>stopped}}
test('plain and typed labels preserve exact identity; no URL or control characters accepted',()=>{
 assert.deepEqual(parseScanIdentity('HM1|lot|1'),{code:'1',kind:'lot'})
 assert.deepEqual(parseScanIdentity(' SZ-PROD-001 '),{code:'SZ-PROD-001',kind:''})
 assert.deepEqual(parseScanIdentity('HM1|handling_package|JAR-001'),{code:'JAR-001',kind:'handling_package'})
 for(const raw of ['https://evil.example/SZ-PROD-001','javascript:alert(1)','HM1|admin|ABC','HM1|unit|A/B','A\nB','A\0B','A B','A'.repeat(121),''])assert.throws(()=>parseScanIdentity(raw))
})
test('closing while camera permission is pending stops late stream without decoding',async()=>{
 const s=createScanSession(),d=deferred(),media=stream();let decoded=0
 const pending=s.start(()=>d.promise,async()=>{decoded++;return {stop(){}}},()=>assert.fail(),()=>assert.fail())
 s.stop();d.resolve(media);await pending;assert.equal(media.count(),1);assert.equal(decoded,0)
})
test('recognition before controls resolve stops all resources and suppresses duplicate results',async()=>{
 const s=createScanSession(),d=deferred(),media=stream();let callback,stops=0,values=[]
 const pending=s.start(async()=>media,(_,found)=>{callback=found;return d.promise},text=>values.push(text),()=>assert.fail())
 await Promise.resolve();callback('SZ-PROD-001');callback('SECOND');d.resolve({stop:()=>stops++});await pending
 assert.deepEqual(values,['SZ-PROD-001']);assert.equal(media.count(),1);assert.equal(stops,1)
})
test('decoder rejection releases camera and reports failure once',async()=>{
 const s=createScanSession(),media=stream();let failures=0
 await s.start(async()=>media,async()=>{throw Error()},()=>assert.fail(),()=>failures++)
 assert.equal(media.count(),1);assert.equal(failures,1);s.stop();assert.equal(media.count(),1)
})
test('replacement session ignores old permission failure and old callbacks',async()=>{
 const s=createScanSession(),d=deferred(),media=stream();let callback,controls=0
 const old=s.start(()=>d.promise,async()=>({stop(){}}),()=>assert.fail(),()=>assert.fail())
 await s.start(async()=>media,async(_,found)=>{callback=found;return {stop:()=>controls++}},()=>assert.fail(),()=>assert.fail())
 d.reject(Error());await old;s.stop();callback('late');assert.equal(controls,1);assert.equal(media.count(),1)
})
