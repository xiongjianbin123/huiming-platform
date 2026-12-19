import {boxStates,itemStates,type BoxDetail} from './shipmentTypes.ts'
export type ShipmentCollection={schema_version:number;purpose:string;box_ids:number[];boxes:BoxDetail[];related_boxes?:unknown[];labels:LabelData[];checked_at:string;fingerprint:string;basis:string}
export type LabelData={box:BoxDetail;code:string;origins:{box_id:number}[];checked_at:string}
export const xmlEscape=(s:string)=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
// Spreadsheet import must neither execute formulas nor round long numeric identifiers.
export function csvCell(value:unknown){let s=value==null?'':String(value);if(/^[\s\uFEFF]*[=+@-]/u.test(s)||typeof value==='string'&&/^\d+(?:[eE][+-]?\d+)?$/u.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'}
export function manifestCsv(data:ShipmentCollection){
 const rows:unknown[][]=[['箱ID','箱号','状态','订单ID','订单号','原出库行ID','原出库单号','客户','资料包ID','SN','单件状态','补发原箱ID','补发原SN','补发授权ID','后续补发箱ID','后续补发SN','拆箱来源','重装去向','签收时间','签收人','缺件SN','错件SN','快照指纹']]
 for(const b of data.boxes)for(const i of b.items)rows.push([b.id,b.box_number,boxStates[b.phase]||b.phase,b.order_id,b.order_number,b.dispatch_id,b.dispatch_number,b.recipient,b.package_id,i.serial,itemStates[i.state]||i.state,i.origin_box_id,i.origin_serial,i.authorization_id,i.replacement?.box_id,i.replacement?.serial,b.repacking.from.filter(x=>x.serials.includes(i.serial)).map(x=>`${x.id}:${x.box_number}`).join(' / '),b.repacking.into.filter(x=>x.serials.includes(i.serial)).map(x=>`${x.id}:${x.box_number}`).join(' / '),i.received_at,i.received_by,b.contents_difference.missing.join(' / '),b.contents_difference.unexpected.join(' / '),data.fingerprint])
 return '\uFEFF'+rows.map(row=>row.map(csvCell).join(',')).join('\r\n')+'\r\n'
}
export function labelsHtml(svgs:string[]){
 if(!svgs.length||svgs.length>20)throw new Error('请选择1至20箱')
 return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>汇铭智能 · 批量箱标签</title><style>@page{size:100mm 150mm;margin:0}body{margin:0;background:#e8ede9}section{width:100mm;height:150mm;margin:12px auto;background:white;break-after:page;page-break-after:always}section:last-child{break-after:auto;page-break-after:auto}section>svg{display:block;width:100mm;height:150mm}@media print{body{background:white}section{margin:0}}</style><body>'+svgs.map(s=>'<section>'+s+'</section>').join('')+'</body></html>'
}
export function downloadShipment(contents:string,name:string,type:string){const url=URL.createObjectURL(new Blob([contents],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)}
