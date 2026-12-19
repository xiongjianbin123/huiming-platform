import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const source=readFileSync(new URL('../frontend/src/pages/manufacturing/atlasRelations.ts',import.meta.url),'utf8')
const js=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {processAtlas,atlasEquipment}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))
const catalog=JSON.parse(readFileSync(new URL('../backend/app/manufacturing/catalog.json',import.meta.url),'utf8'))
test('all 76 base assets appear exactly once across all 11 processes and unassigned group',()=>{
 const groups=processAtlas(catalog),assets=groups.flatMap(g=>g.equipment.map(e=>e.id))
 assert.equal(groups.length,12);assert.equal(assets.length,76);assert.equal(new Set(assets).size,76)
 assert.deepEqual([...assets].sort(),catalog.equipment.map(e=>e.id).sort())
 assert.equal(groups.find(g=>g.id==='unassigned').equipment.length,34)
 assert.equal(groups.find(g=>g.id==='H-SOP-09').equipment.length,24)
 assert.equal(groups.find(g=>g.id==='H-SOP-08').equipment.length,0)
})
test('association comes from exact IDs rather than matching names or guessed factory zones',()=>{
 const c=structuredClone(catalog),a=c.equipment[0];a.sopId='UNKNOWN';a.name=c.processes[0].name
 const groups=processAtlas(c)
 assert.ok(groups.find(g=>g.id==='unassigned').equipment.some(e=>e.id===a.id))
 assert.ok(!groups.find(g=>g.id===c.processes[0].id).equipment.some(e=>e.id===a.id))
 assert.equal(catalog.equipment[0].sopId,'H-SOP-01')
})
test('multi-token equipment lookup stays inside selected group; retains production/inspection categories',()=>{
 const groups=processAtlas(catalog),fct=groups.find(g=>g.id==='H-SOP-09'),u=groups.find(g=>g.id==='unassigned')
 assert.deepEqual(atlasEquipment(fct,'sz-prod-029 治具',catalog).map(e=>e.id),['SZ-PROD-029'])
 assert.equal(atlasEquipment(fct,'SZ-INSP-043',catalog).length,0)
 assert.equal(atlasEquipment(u,'SZ-INSP-043',catalog).length,1)
 assert.equal(u.inspection,34);assert.equal(u.production,0)
 assert.deepEqual(atlasEquipment(fct,'%',catalog).map(e=>e.id),['SZ-PROD-030'])
})
