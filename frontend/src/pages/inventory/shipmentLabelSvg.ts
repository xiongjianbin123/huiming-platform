type LabelSource={box:{id:number;box_number:string;units:number;order_id:number;order_number:string;dispatch_id:number;dispatch_number:string;recipient:string;mode:string};origins:{box_id:number}[];checked_at:string}
const escape=(s:string)=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&apos;')
function lines(text:string,width:number){const result:string[]=[];let row='',length=0;for(const c of Array.from(text)){const n=(c.codePointAt(0)||0)>0xffff?2:1;if(length+n>width&&row){result.push(row);row='';length=0}row+=c;length+=n}result.push(row);return result}
export function shipmentLabelSvg(d:LabelSource,qr:string){
  // The QR fragment is the application's own rendered vector, never label input.
  if(!qr.startsWith('<svg ')||/<(?:script|foreignObject|image|use)\b|\son\w+\s*=|href\s*=/i.test(qr))throw new Error('标签二维码暂不能完整导出，请重新核对。')
  let y=8;const parts=[`<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="150mm" viewBox="0 0 100 150"><rect width="100" height="150" fill="white"/><g fill="black" font-family="Arial, PingFang SC, Microsoft YaHei, sans-serif">`]
  const text=(value:string,size:number,width=64,weight=400)=>{for(const row of lines(value,Math.min(width,Math.floor(88/size)))){parts.push(`<text x="5" y="${y}" font-size="${size}" font-weight="${weight}">${escape(row)}</text>`);y+=size*1.4}}
  text('汇铭智能',5,60,700);text(d.box.mode==='replacement'?'补发包装箱':'产品包装箱',3);y+=2;text(d.box.box_number,4,42,700)
  const qrY=y;parts.push(`<svg x="5" y="${qrY}" width="30" height="30" viewBox="0 0 116 116">${qr}</svg><text x="42" y="${qrY+8}" font-size="6" font-weight="700">${d.box.units} 件</text><text x="42" y="${qrY+17}" font-size="3">原箱 #${d.box.id}</text><text x="42" y="${qrY+24}" font-size="2.7">扫码核对当前履历</text>`);y+=35
  text(`生产订单 #${d.box.order_id}`,2.7);text(d.box.order_number,3.2);y+=2;text(`原出库行 #${d.box.dispatch_id}`,2.7);text(d.box.dispatch_number,3.2);y+=2;text('收货单位',2.7);text(d.box.recipient,3.2);y+=2
  if(d.origins.length)text(`补发 ${d.origins.length} 件，关联 ${new Set(d.origins.map(o=>o.box_id)).size} 个原箱。`,2.6)
  text('逐件清单及新旧件关系请在工作台扫箱码核对。',2.4,72);text('标签用于识别，不代替交接或签收凭证。',2.4,72);text(`核对时间 ${d.checked_at}`,2.1,76)
  if(y>146)throw new Error('字段较长，超出100×150mm标签，请核对排版后导出。')
  return parts.join('')+'</g></svg>'
}
