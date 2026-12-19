import assert from 'node:assert/strict'
import test from 'node:test'
import {bridgePending,saveBridge,clearBridge} from '../frontend/src/pages/inventory/bridgeJournal.ts'
function memory(){const map=new Map();return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)}}
const command={kind:'create',path:'/api/stock-bridge',request_key:'11111111-1111-4111-8111-111111111111',user_id:1,body:{request_key:'11111111-1111-4111-8111-111111111111',expected_fingerprint:'a'.repeat(64),kind:'mapping',erp_ids:[2,3],wms_id:1,mapping_id:null,confirmed:true,evidence:'SYN evidence'}}
test('bridge pending body preserves selected bins, destination and confirmation',()=>{
 const store=memory();saveBridge(command,1,store);assert.deepEqual(bridgePending(1,store),command);assert.equal(bridgePending(2,store),null);clearBridge(command,1,store);assert.equal(bridgePending(1,store),null)
})
test('pending application cannot be replaced by another action or a different login',()=>{
 const store=memory();saveBridge(command,1,store)
 const other={...command,kind:'action',path:'/api/stock-bridge/1/review',request_key:'22222222-2222-4222-8222-222222222222',body:{...command.body,request_key:'22222222-2222-4222-8222-222222222222'}}
 assert.throws(()=>saveBridge(other,1,store));assert.throws(()=>clearBridge(other,1,store));assert.throws(()=>clearBridge(command,2,store));assert.deepEqual(bridgePending(1,store),command)
})
test('bad local request remains intact and prevents unsafe new submission',()=>{
 const store=memory()
 for(const value of [null,{}, {...command,path:'/api/wms/products/1'},{...command,user_id:2},{...command,body:{...command.body,expected_fingerprint:'bad'}},{...command,body:{...command.body,erp_ids:undefined}}]){
  store.setItem('hm-stock-bridge:1',JSON.stringify(value));assert.throws(()=>bridgePending(1,store));assert.throws(()=>saveBridge(command,1,store));assert.equal(store.getItem('hm-stock-bridge:1'),JSON.stringify(value))
 }
})
test('failed pending storage cannot be treated as a safely retained request',()=>{
 const store={getItem:()=>null,setItem:()=>{},removeItem:()=>{}}
 assert.throws(()=>saveBridge(command,1,store))
})

import {isStaffApi} from '../frontend/src/api/staffPaths.ts'
test('bridge APIs preserve staff authentication',()=>assert.equal(isStaffApi('/api/stock-bridge/1/review'),true))
