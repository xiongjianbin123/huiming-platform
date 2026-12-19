import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const base = new URL('../frontend/', import.meta.url)
const source=readFileSync(new URL('src/components/experience/scenarios.ts',base),'utf8')
const compiled=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {calculateKit,productReferences,scenarios,stepGuides}=await import('data:text/javascript;base64,'+Buffer.from(compiled).toString('base64'))
const catalog=JSON.parse(readFileSync(new URL('../backend/app/manufacturing/catalog.json',import.meta.url),'utf8'))
const resources=JSON.parse(readFileSync(new URL('src/components/experience/resources.json',base),'utf8'))
test('quantity changes shortages using available stock after reservations and holds',()=>{
 assert.deepEqual([calculateKit(40).readyUnits,calculateKit(40).missingKinds],[40,0])
 assert.deepEqual([calculateKit(80).readyUnits,calculateKit(80).missingKinds],[60,1])
 assert.deepEqual(calculateKit(120).materials.map(x=>x.shortage),[40,60,0,100])
 assert.deepEqual([calculateKit(200).readyUnits,calculateKit(200).missingKinds],[60,4])
 for(const n of [NaN,Infinity,-1,0,1.5,501]) assert.throws(()=>calculateKit(n))
})
test('every product and process reference agrees with the original factory catalog',()=>{
 for(const p of productReferences) assert.equal(catalog.products.find(x=>x.id===p.id)?.name,p.name)
 for(const s of scenarios){assert.equal(stepGuides[s.id].length,s.steps.length);s.processIds?.forEach((id,i)=>assert.equal(catalog.processes.find(p=>p.id===id)?.name,s.steps[i]))}
})
test('every scenario has verified resource links and safe local business destination',()=>{
 assert.equal(new Set(resources.map(r=>r.id)).size,24)
 for(const s of scenarios){assert.match(s.route,/^\/(?!\/)/);for(const id of s.resources)assert.ok(resources.some(r=>r.id===id))}
 for(const r of resources){assert.equal(new URL(r.url).protocol,'https:');assert.ok(r.license&&r.boundary&&r.checked)}
 assert.deepEqual(resources,JSON.parse(readFileSync(new URL('public/knowledge/resources.json',base),'utf8')))
})
for(const [id,count] of [['ai4i',10000],['secom',1567],['steel',1941]]){
 test(`${id} derived rows reconcile with labels and preserved licensed archive`,()=>{
  const d=JSON.parse(readFileSync(new URL(`public/knowledge/${id}.json`,base),'utf8'))
  assert.equal(d.count,count);assert.equal(d.rows.length,count);assert.equal(d.license,'CC BY 4.0')
  assert.ok(d.attribution&&d.boundary&&d.transformation)
  const labels={};for(const r of d.rows){assert.equal(r.length,d.columns.length);labels[r.at(-1)]=(labels[r.at(-1)]||0)+1}
  assert.deepEqual(labels,d.labels)
  assert.equal(new Set(d.rows.map(r=>r[0])).size,count)
  assert.equal(createHash('sha256').update(readFileSync(new URL(`public/knowledge/${id}.zip`,base))).digest('hex'),d.sha256)
 })
}
test('read-only exploration contains no business write transports or persistence',()=>{
 const ui=readFileSync(new URL('src/components/experience/OperationsExperience.tsx',base),'utf8')
 assert.doesNotMatch(ui,/localStorage|sessionStorage|axios|client\.|method\s*:/)
 assert.match(ui,/fetch\(`\/knowledge\//)
 assert.match(ui,/controller\.abort\(\)/)
})
