import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const source=readFileSync(new URL('../frontend/src/api/staffPaths.ts',import.meta.url),'utf8')
const compiled=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {staffReturn,isStaffApi}=await import('data:text/javascript;base64,'+Buffer.from(compiled).toString('base64'))
test('employee authentication covers ERP paths while customer requests stay separate',()=>{
 for(const path of ['/api/production-orders/','/api/bom/by-product/P-01','/api/dashboard/stats','/api/forecasts?offset=0','/api/wms/auth/me','/api/manufacturing/customer-identities'])assert.equal(isStaffApi(path),true,path)
 for(const path of ['/api/customer/me','/api/customer/login','/api/production-orders-other','/api/dashboard-other','https://remote.invalid/api/wms/auth/me'])assert.equal(isStaffApi(path),false,path)
})
test('login resumes approved internal routes and rejects ambiguous or external destinations',()=>{
 for(const path of ['/dashboard','/production/orders?search=ABC','/manufacturing?section=customerAccess','/wms/inventory'])assert.equal(staffReturn(path),path)
 for(const path of [null,'//remote.invalid/path','https://remote.invalid','/wms/login','/manufacturing-other','/dashboard-other','/wms/\\remote.invalid','/customer'])assert.equal(staffReturn(path),'/wms/outbound',String(path))
})
