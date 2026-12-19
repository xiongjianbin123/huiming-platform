import assert from 'node:assert/strict'
import test from 'node:test'
import {journalKey,readCreation,saveCreation,clearCreation,newCreationKey} from '../frontend/src/pages/inventory/stockCreationJournal.ts'
const request={request_key:'11111111-1111-4111-8111-111111111111',fields:{采购入库单号:'SYN-ONLY',合格数量:'2.0001',物料名称:null}}
function memory(){const map=new Map();return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)}}
test('pending creation survives reopening with exact original fields and nonce',()=>{
  const store=memory(),key=journalKey(1,'purchase');assert.equal(readCreation(store,key),null)
  saveCreation(store,key,request);assert.deepEqual(readCreation(store,key),request)
  saveCreation(store,key,request);clearCreation(store,key,request.request_key);assert.equal(readCreation(store,key),null)
})
test('separate authenticated users and document types keep separate pending requests',()=>{
  const store=memory();saveCreation(store,journalKey(1,'purchase'),request)
  assert.equal(readCreation(store,journalKey(2,'purchase')),null);assert.equal(readCreation(store,journalKey(1,'dispatch')),null)
  for(const args of [[0,'purchase'],[NaN,'purchase'],[1,'unknown']])assert.throws(()=>journalKey(...args))
})
test('other tab request cannot be overwritten or cleared with different nonce',()=>{
  const store=memory(),key=journalKey(1,'purchase');saveCreation(store,key,request)
  const another={...request,request_key:'22222222-2222-4222-8222-222222222222'}
  assert.throws(()=>saveCreation(store,key,another));assert.throws(()=>clearCreation(store,key,another.request_key));assert.deepEqual(readCreation(store,key),request)
})
test('malformed local record refuses reconstruction and keeps original bytes',()=>{
  const store=memory(),key=journalKey(1,'purchase')
  for(const raw of ['{','null','[]',JSON.stringify({request_key:'bad',fields:{}}),JSON.stringify({...request,fields:[]}),JSON.stringify({...request,fields:{quantity:2}})]){
    store.setItem(key,raw);assert.throws(()=>readCreation(store,key));assert.throws(()=>saveCreation(store,key,request));assert.equal(store.getItem(key),raw)
  }
})
test('write denial or discarded write prevents request from being treated as persisted',()=>{
  const denied={getItem:()=>null,setItem:()=>{throw new Error('quota')},removeItem:()=>{}}
  assert.throws(()=>saveCreation(denied,journalKey(1,'purchase'),request))
  assert.throws(()=>saveCreation({...denied,setItem:()=>{}},journalKey(1,'purchase'),request))
})
test('LAN HTTP UUID uses cryptographic bytes without secure-context randomUUID',()=>{
  const source={getRandomValues:a=>{a.fill(255);return a}}
  assert.equal(newCreationKey(source),'ffffffff-ffff-4fff-bfff-ffffffffffff')
  assert.match(newCreationKey(),/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/)
})
