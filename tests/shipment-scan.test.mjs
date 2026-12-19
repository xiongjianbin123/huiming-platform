import test from 'node:test'
import assert from 'node:assert/strict'
import {parseShippingCode,appendScannedSerial,scanContextKey} from '../frontend/src/pages/inventory/shipmentScan.ts'
test('shipping codes retain exact case and stable box fingerprint without executing URLs',()=>{
 for(const code of ['EXEC-001','exec-001','HM1|unit|EXEC-001','HM1|shipping_box|1|'+'a'.repeat(64)])assert.equal(parseShippingCode(code),code)
 for(const code of ['https://evil.example','EXEC-001\nEXEC-002','EXEC-001\r','HM1|equipment|EXEC-001','HM1|unit|EXEC-001|other','HM1|shipping_box|0|'+'a'.repeat(64),'HM1|shipping_box|9223372036854775808|'+'a'.repeat(64),'a'.repeat(181)])assert.throws(()=>parseShippingCode(code))
})
test('exact duplicate serial cannot increment a batch; 100 units is a hard local cap',()=>{
 const original=['EXEC-001'];assert.throws(()=>appendScannedSerial(original,'EXEC-001'));assert.deepEqual(original,['EXEC-001']);assert.deepEqual(appendScannedSerial(original,'EXEC-002'),['EXEC-001','EXEC-002']);assert.throws(()=>appendScannedSerial(Array.from({length:100},(_,i)=>'SN-'+i),'EXTRA'))
})
test('scan contexts bind role, original box, order and packet; no previous-context result reuse',()=>{
 const a=scanContextKey('pack',{order_id:1,package_id:2});assert.notEqual(a,scanContextKey('pack',{order_id:1,package_id:3}));assert.notEqual(a,scanContextKey('receive',{box_id:2}));assert.notEqual(scanContextKey('receive',{box_id:1}),scanContextKey('receive',{box_id:2}))
})

test('literal complete box labels may include spaces and slashes without becoming navigation',()=>{const code='合成箱 / '+'A'.repeat(105);assert.equal(parseShippingCode(code,'locate'),code);assert.throws(()=>parseShippingCode(code,'pack'));assert.throws(()=>parseShippingCode('https://example.test/box','locate'))})
