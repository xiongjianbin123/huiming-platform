import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from '../frontend/node_modules/typescript/lib/typescript.js'
const base = new URL('../frontend/src/pages/', import.meta.url)
const compile = text => ts.transpileModule(text, {compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const url = text => 'data:text/javascript;base64,'+Buffer.from(text).toString('base64')
const amounts = url(compile(readFileSync(new URL('production/issueAmounts.ts',base),'utf8')))
const code = compile(readFileSync(new URL('inventory/ledgerDisplay.ts',base),'utf8')).replace('../production/issueAmounts',amounts)
const {ledgerQuantity,candidateDifference}=await import(url(code))
test('unknown inventory is never formatted as zero',()=>{
 for(const value of [null,undefined,NaN,Infinity,-1,'not-a-number'])assert.equal(ledgerQuantity(value),'待核实')
 assert.equal(ledgerQuantity('0.0000'),'0');assert.equal(ledgerQuantity('2.9999'),'2.9999')
})
test('signed candidate difference remains exact and rejects incomplete values',()=>{
 assert.equal(candidateDifference('-0.0001'),'−0.0001');assert.equal(candidateDifference('3.0000'),'3')
 for(const value of [null,'NaN','-','0.00001'])assert.equal(candidateDifference(value),'暂不计算')
 assert.equal(candidateDifference('-0'),'0')
})
test('aggregate totals above single-position limits stay exact',()=>{
 assert.equal(ledgerQuantity('199999999999998.0000'),'199999999999998')
 assert.equal(ledgerQuantity('46116860184273879035000'),'46116860184273879035000')
 assert.equal(candidateDifference('-9223172036854775809.0000'),'−9223172036854775809')
 assert.equal(ledgerQuantity(Number.MAX_SAFE_INTEGER+1),'待核实')
})
