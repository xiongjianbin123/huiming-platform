import assert from 'node:assert/strict'
import test from 'node:test'
import {correctionPending,saveCorrection,clearCorrection} from '../frontend/src/pages/inventory/correctionJournal.ts'
function memory(){const map=new Map();return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)}}
const command={kind:'create',path:'/api/inventory/2/corrections',request_key:'11111111-1111-4111-8111-111111111111',user_id:1,body:{request_key:'11111111-1111-4111-8111-111111111111',expected_fingerprint:'a'.repeat(64),on_hand:'9.0001',available:'7.0001',unit_confirmed:true,evidence:'SYN evidence'}}
test('correction pending body survives reread with exact decimal and boolean input',()=>{
 const store=memory();saveCorrection(command,1,store);assert.deepEqual(correctionPending(1,store),command);assert.equal(correctionPending(2,store),null);clearCorrection(command,1,store);assert.equal(correctionPending(1,store),null)
})
test('pending application cannot be replaced by another action or a different login',()=>{
 const store=memory();saveCorrection(command,1,store)
 const other={...command,kind:'action',path:'/api/inventory/corrections/1/actions',request_key:'22222222-2222-4222-8222-222222222222',body:{...command.body,request_key:'22222222-2222-4222-8222-222222222222'}}
 assert.throws(()=>saveCorrection(other,1,store));assert.throws(()=>clearCorrection(other,1,store));assert.throws(()=>clearCorrection(command,2,store));assert.deepEqual(correctionPending(1,store),command)
})
test('bad local request remains intact and prevents unsafe new submission',()=>{
 const store=memory()
 for(const value of [null,{}, {...command,path:'/api/wms/products/1'},{...command,user_id:2},{...command,body:{...command.body,expected_fingerprint:'bad'}}]){
  store.setItem('hm-inventory-correction:1',JSON.stringify(value));assert.throws(()=>correctionPending(1,store));assert.throws(()=>saveCorrection(command,1,store));assert.equal(store.getItem('hm-inventory-correction:1'),JSON.stringify(value))
 }
})
test('failed pending storage cannot be treated as a safely retained request',()=>{
 const store={getItem:()=>null,setItem:()=>{},removeItem:()=>{}}
 assert.throws(()=>saveCorrection(command,1,store))
})
