import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const source=readFileSync(new URL('../frontend/src/pages/manufacturing/materialSourceSelection.ts',import.meta.url),'utf8')
const compiled=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {materialSourceMatches,materialSourceNeedsReload,materialSourceLocation}=await import('data:text/javascript;base64,'+Buffer.from(compiled).toString('base64'))
const record={source:'erp',id:132,code:'SAME',name:'测试',unit:'个',location:'合成库',quantity:'4',fingerprint:'a'.repeat(64)}
test('only the requested source record with a readable fingerprint can be saved',()=>{
 assert.equal(materialSourceMatches({source:'erp',id:132},record),true)
 for(const target of [null,{source:'wms',id:132},{source:'erp',id:131},{source:'erp',id:0}])assert.equal(materialSourceMatches(target,record),false)
 for(const changed of [null,{...record,fingerprint:undefined},{...record,fingerprint:'bad'},{...record,id:'132'}])assert.equal(materialSourceMatches({source:'erp',id:132},changed),false)
})
test('source conflicts and unreadable records require a fresh read, not automatic write retry',()=>{
 for(const status of [403,404,409,503])assert.equal(materialSourceNeedsReload({response:{status}}),true)
 for(const status of [422,500,undefined])assert.equal(materialSourceNeedsReload({response:{status}}),false)
 assert.equal(materialSourceNeedsReload(new Error('network')),false)
})
test('same material code keeps distinct warehouse and bin identities; unknown stays unknown',()=>{
 assert.equal(materialSourceLocation({...record,warehouse_code:'W1',warehouse_name:'测试库',bin:'A1'}),'测试库 / 仓库 W1 / 库位 A1')
 assert.equal(materialSourceLocation({...record,warehouse_code:'W2',bin:'A2'}),'合成库 / 仓库 W2 / 库位 A2')
 assert.equal(materialSourceLocation({...record,location:''}),'仓库与库位未提供')
 assert.equal(materialSourceLocation({...record,source:'wms',location:''}),'台账库位未提供')
 assert.equal(materialSourceLocation({...record,warehouse_name:{},location:[],warehouse_code:9,bin:{}}),'仓库与库位未提供')
 assert.equal(materialSourceLocation({...record,source:'unknown'}),'原物料位置待核查')
})
