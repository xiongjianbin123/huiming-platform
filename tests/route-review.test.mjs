import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const source=readFileSync(new URL('../frontend/src/pages/manufacturing/routeReview.ts',import.meta.url),'utf8')
const compiled=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {routeReviewReason,routeActionChanged,routeActionNeedsReload}=await import('data:text/javascript;base64,'+Buffer.from(compiled).toString('base64'))
const eligible={id:1,revision:3,content_sha256:'hash-a',status:'pending_review',review_eligibility:{current_account:'reviewer',can_approve:true,reason:''}}
test('authorization, version conflict and unavailable source stop submission until a fresh read',()=>{
 for(const status of [403,409,503])assert.equal(routeActionNeedsReload({response:{status}}),true)
 for(const error of [null,new Error('network'),{code:'ERR_NETWORK'},... [400,422,500].map(status=>({response:{status}}))])assert.equal(routeActionNeedsReload(error),false)
})
test('only the current server-checked independent identity can open an approval',()=>{
 assert.equal(routeReviewReason(eligible,'reviewer'),'')
 for(const detail of [null,{...eligible,review_eligibility:undefined},{...eligible,status:'reviewed'},{...eligible,review_eligibility:{...eligible.review_eligibility,can_approve:false,reason:'参与过编制'}}])assert.notEqual(routeReviewReason(detail,'reviewer'),'')
 assert.notEqual(routeReviewReason(eligible,'author'),'');assert.notEqual(routeReviewReason(eligible,''),'')
})
test('an explicit exclusion reason is retained even when names look the same',()=>{
 const detail={...eligible,review_eligibility:{current_account:'author',can_approve:false,reason:'参与过本版本修订'}}
 assert.equal(routeReviewReason(detail,'author'),'参与过本版本修订')
})
test('changing selected version or clearing its source disables an open action',()=>{
 const target={id:1,revision:3,content_sha256:'hash-a'}
 assert.equal(routeActionChanged(eligible,target,1),false)
 for(const [detail,bound,selected] of [[null,target,1],[eligible,null,1],[eligible,target,2],[{...eligible,id:2},target,2]])assert.equal(routeActionChanged(detail,bound,selected),true)
})
test('a newer revision or changed content fingerprint cannot reuse an open approval',()=>{
 const target={id:1,revision:3,content_sha256:'hash-a'}
 assert.equal(routeActionChanged({...eligible,revision:4},target,1),true)
 assert.equal(routeActionChanged({...eligible,content_sha256:'hash-b'},target,1),true)
 assert.equal(routeActionChanged({...eligible},target,1),false)
})
