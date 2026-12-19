import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
async function moduleAt(file){const source=readFileSync(new URL(file,import.meta.url),'utf8');const js=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText;return import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))}
const {erpInsights,wmsInsights,manufacturingInsights}=await moduleAt('../frontend/src/components/experience/insightRules.ts')
const {navigationGroups,matchNavigation}=await moduleAt('../frontend/src/pages/manufacturing/navigationGroups.ts')
test('ERP drafts are described as drafts and attention follows explicit positive counts',()=>{
 const input={pending_purchase_requests:454,low_stock_materials:0,pending_dispatches:2,active_production_orders:9}
 const list=erpInsights(input)
 assert.equal(list[0].id,'erp-purchase');assert.equal(list[1].id,'erp-dispatch')
 assert.equal(list.find(x=>x.id==='erp-stock').tone,'neutral')
 assert.match(list[0].basis,/草稿不等同于已发起审批/)
 assert.match(list.find(x=>x.id==='erp-stock').basis,/不能直接判断某订单缺料/)
 assert.equal(input.pending_purchase_requests,454)
})
test('missing, fractional, negative, string and nonfinite counts stay unknown',()=>{
 for(const v of [undefined,null,-1,0.5,Infinity,NaN,'4']){
  const e=erpInsights({pending_purchase_requests:v}).find(x=>x.id==='erp-purchase')
  assert.equal(e.value,'—');assert.equal(e.tone,'neutral');assert.match(e.summary,/尚不可用/)
 }
})
test('WMS threshold counts stay separate and zero is not labelled all inventory safe',()=>{
 const list=wmsInsights({lowStockCount:2,highStockCount:2,warehouses:[]})
 assert.equal(list[0].value,'2');assert.equal(list[1].value,'2')
 assert.match(list[0].href,/active_only=true/);assert.match(list[1].href,/active_only=true/);assert.match(list[0].basis,/序列号身份明细不另加数量/);assert.match(list[1].basis,/同时满足/)
 const zero=wmsInsights({lowStockCount:0,highStockCount:0,warehouses:[]})
 assert.match(zero[0].summary,/配置覆盖/);assert.ok(zero.every(x=>x.tone==='neutral'))
})
test('zero-value warehouse check only uses positive quantity and exact zero amount',()=>{
 const list=wmsInsights({warehouses:[{quantity:1,value:0},{quantity:0,value:0},{quantity:3,value:100},{quantity:4,value:-10}]})
 const value=list.find(x=>x.id==='wms-value');assert.equal(value.value,'1');assert.match(value.basis,/不自动判定/)
 for(const warehouses of [undefined,[{quantity:1}], [{quantity:1,value:NaN}]])assert.equal(wmsInsights({warehouses}).find(x=>x.id==='wms-value').value,'—')
})
test('manufacturing never derives online state or quality pass from empty overview',()=>{
 const list=manufacturingInsights({open_issues:0,units:0,connected_equipment:76})
 assert.match(list[0].basis,/不等于已检验合格/);assert.equal(list[1].title,'建立第一份过程档案')
 assert.equal(list[2].value,'待核对');assert.match(list[2].basis,/不能.*推断在线/)
 for(const x of list)assert.match(x.href,/^\/manufacturing\?section=/)
})
test('navigation groups cover every original section exactly once',()=>{
 const source=readFileSync(new URL('../frontend/src/pages/manufacturing/Manufacturing.tsx',import.meta.url),'utf8')
 const sectionSource=source.slice(source.indexOf('const sections:'),source.indexOf('const statusLabel'))
 const ids=[...sectionSource.matchAll(/id: '([^']+)'/g)].map(m=>m[1])
 const grouped=navigationGroups.flatMap(g=>g.sections)
 assert.equal(new Set(grouped).size,grouped.length);assert.deepEqual(grouped.toSorted(),ids.toSorted())
})
test('navigation supports Chinese topic, section ID and group searches',()=>{
 assert.ok(matchNavigation('治具与工装','tooling','设备与现场','工装'))
 assert.ok(matchNavigation('治具与工装','tooling','设备与现场','TOOLING'))
 assert.ok(matchNavigation('治具与工装','tooling','设备与现场',' 设备 '))
 assert.equal(matchNavigation('治具与工装','tooling','设备与现场','不存在'),false)
})
test('every suggested search word resolves, with familiar business aliases',()=>{
 assert.ok(matchNavigation('质量研判','quality','质量与交付','检验'))
 assert.ok(matchNavigation('现场监控','monitoring','设备与现场','摄像头'))
 assert.ok(matchNavigation('工序目录','processes','产品与生产','SPI'))
 assert.ok(matchNavigation('工装','tooling','设备与现场','设备 夹具'))
 assert.equal(matchNavigation('现场监控','monitoring','设备与现场','摄像头 缺料'),false)
})
