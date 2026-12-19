import test from 'node:test'
import assert from 'node:assert/strict'
import {shipmentLabelSvg} from '../frontend/src/pages/inventory/shipmentLabelSvg.ts'
const label={box:{id:1,box_number:'SYN-BOX-001',units:2,order_id:1,order_number:'SYN-MO-001',dispatch_id:2,dispatch_number:'SYN-D-002',recipient:'隔离客户',mode:'initial'},origins:[],checked_at:'2026-10-17T14:00:00+00:00'}
const qr='<svg height="116" width="116" viewBox="0 0 37 37"><path d="M0 0h7v7H0z"/></svg>'
test('portable vector label keeps physical size, original IDs, identity QR and replacement indication',()=>{const svg=shipmentLabelSvg({...label,box:{...label.box,mode:'replacement'},origins:[{box_id:9}]},qr);for(const text of ['width="100mm" height="150mm"','原出库行 #2','SYN-D-002','补发 1 件，关联 1 个原箱。',qr])assert.ok(svg.includes(text));assert.ok(!svg.includes('script'));assert.ok(!svg.includes('href='))})
test('printed text is escaped and oversized fields fail before any clipped label download',()=>{const svg=shipmentLabelSvg({...label,box:{...label.box,recipient:'客户<&"'}},qr);assert.ok(svg.includes('客户&lt;&amp;&quot;'));assert.throws(()=>shipmentLabelSvg({...label,box:{...label.box,box_number:'超长'.repeat(400)}},qr))})
test('vector exporter refuses active image links or executable QR markup',()=>{for(const bad of ['<script/>','<svg onload="evil()"/>','<svg ><image href="https://evil"/></svg>','<svg ><foreignObject/></svg>'])assert.throws(()=>shipmentLabelSvg(label,bad))})
