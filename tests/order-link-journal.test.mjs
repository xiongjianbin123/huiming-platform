import assert from 'node:assert/strict'
import test from 'node:test'
import {orderLinkPending,saveOrderLink,clearOrderLink} from '../frontend/src/pages/production/orderLinkJournal.ts'
function memory(){const map=new Map();return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)}}
const command={kind:'create',order_id:2,path:'/api/order-links/orders/2',request_key:'11111111-1111-4111-8111-111111111111',user_id:1,body:{request_key:'11111111-1111-4111-8111-111111111111',expected_fingerprint:'a'.repeat(64),on_hand:'9.0001',available:'7.0001',unit_confirmed:true,evidence:'SYN evidence'}}
test('disposition pending body survives reread with exact decimal and boolean input',()=>{
 const store=memory();saveOrderLink(command,1,store);assert.deepEqual(orderLinkPending(1,store),command);assert.equal(orderLinkPending(2,store),null);clearOrderLink(command,1,store);assert.equal(orderLinkPending(1,store),null)
})
test('pending application cannot be replaced by another action or a different login',()=>{
 const store=memory();saveOrderLink(command,1,store)
 const other={...command,kind:'action',path:'/api/order-links/1/actions',request_key:'22222222-2222-4222-8222-222222222222',body:{...command.body,request_key:'22222222-2222-4222-8222-222222222222'}}
 assert.throws(()=>saveOrderLink(other,1,store));assert.throws(()=>clearOrderLink(other,1,store));assert.throws(()=>clearOrderLink(command,2,store));assert.deepEqual(orderLinkPending(1,store),command)
})
test('bad local request remains intact and prevents unsafe new submission',()=>{
 const store=memory()
 for(const value of [null,{}, {...command,path:'/api/wms/products/1'},{...command,user_id:2},{...command,body:{...command.body,expected_fingerprint:'bad'}}]){
  store.setItem('hm-order-link:1',JSON.stringify(value));assert.throws(()=>orderLinkPending(1,store));assert.throws(()=>saveOrderLink(command,1,store));assert.equal(store.getItem('hm-order-link:1'),JSON.stringify(value))
 }
})
test('failed pending storage cannot be treated as a safely retained request',()=>{
 const store={getItem:()=>null,setItem:()=>{},removeItem:()=>{}}
 assert.throws(()=>saveOrderLink(command,1,store))
})

import {isStaffApi} from '../frontend/src/api/staffPaths.ts'
test('order source allocation and recovery routes carry staff authentication',()=>{
 for(const url of ['/api/order-links/orders/1','/api/order-links/sources?kind=forecast','/api/order-links/requests/create/abc','/api/order-links/1/actions'])assert.equal(isStaffApi(url),true)
 assert.equal(isStaffApi('/api/order-links-public'),false)
})
