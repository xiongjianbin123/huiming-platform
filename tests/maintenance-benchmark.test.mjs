import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const source=readFileSync(new URL('../frontend/src/components/experience/benchmarkValidation.ts',import.meta.url),'utf8')
const js=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {validateBenchmark,consistentEvaluation}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))
const report=JSON.parse(readFileSync(new URL('../frontend/public/knowledge/maintenance-benchmark.json',import.meta.url),'utf8'))
test('actual report has consistent counts, partitions and validation-selected threshold',()=>assert.equal(validateBenchmark(report),report))
test('unknown or changed counts cannot masquerade as a measured result',()=>{
 for(const change of [{tp:-1},{fn:NaN},{fp:1.5},{total:0},{precision:.999},{alerted:0}])assert.equal(consistentEvaluation({...report.test,...change}),false)
 for(const path of ['test','baseline']){const r=structuredClone(report);r[path].positives++;assert.throws(()=>validateBenchmark(r))}
})
test('test overlap, invalid threshold and contradictory error samples reject the report',()=>{
 const changes=[r=>r.partitions.test.start_udi--,r=>r.threshold=.63,r=>r.validation_curve.pop(),r=>r.error_examples[0].actual=1-r.error_examples[0].actual,r=>r.source.rows=9999]
 for(const change of changes){const r=structuredClone(report);change(r);assert.throws(()=>validateBenchmark(r))}
})
test('experiment slider selects validation metrics only; no business writes or persistence',()=>{
 const ui=readFileSync(new URL('../frontend/src/components/experience/MaintenanceBenchmark.tsx',import.meta.url),'utf8')
 assert.match(ui,/const trial=report.validation_curve\[thresholdIndex\]/)
 assert.match(ui,/<Matrix value=\{report.test\}/)
 assert.match(ui,/<Matrix value=\{trial\}/)
 assert.doesNotMatch(ui,/localStorage|sessionStorage|axios|client\.|method\s*:/)
})
test('model UI remains an on-demand module and does not bundle the scored dataset',()=>{
 const manifest=JSON.parse(readFileSync(new URL('../frontend/dist/.vite/manifest.json',import.meta.url),'utf8'))
 const key='src/components/experience/MaintenanceBenchmark.tsx'
 assert.ok(manifest[key]?.isDynamicEntry)
 const seen=new Set(),pending=['index.html','src/pages/manufacturing/Manufacturing.tsx','src/pages/dashboard/Dashboard.tsx','src/pages/wms/WmsDashboard.tsx']
 while(pending.length){const id=pending.pop();if(seen.has(id))continue;seen.add(id);pending.push(...(manifest[id]?.imports||[]))}
 assert.equal(seen.has(key),false)
 assert.ok(readFileSync(new URL('../frontend/public/knowledge/maintenance-benchmark.json',import.meta.url)).length<50000)
})
