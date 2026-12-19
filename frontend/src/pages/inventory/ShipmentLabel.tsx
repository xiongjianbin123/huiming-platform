import {useEffect,useRef,useState} from 'react'
import {createPortal,flushSync} from 'react-dom'
import {Alert,Button,Modal,QRCode,Spin} from 'antd'
import client from '../../api/client'
import {boxStates,type BoxSummary} from './shipmentTypes'
import './ShipmentLabel.css'
import {shipmentLabelSvg} from './shipmentLabelSvg'
type Label={box:BoxSummary;code:string;serials:string[];origins:{serial:string;origin_serial:string;box_id:number;box_number:string;dispatch_id:number;dispatch_number:string}[];checked_at:string;basis:string}
export default function ShipmentLabel({id,onClose}:{id:number;onClose:()=>void}){
  const [revision,setRevision]=useState(0),key=`${id}:${revision}`
  const [result,setResult]=useState<{key:string;data?:Label;error?:string}>({key:''}),[printing,setPrinting]=useState(false),[notice,setNotice]=useState('')
  const current=useRef({key,active:true});current.current={key,active:true};const paper=useRef<HTMLDivElement>(null)
  const [host]=useState(()=>{const e=document.createElement('div');e.className='shipment-print-root';return e})
  const value=result.key===key?result:undefined
  useEffect(()=>{document.body.append(host);return()=>{host.remove();current.current.active=false}},[host])
  useEffect(()=>{const c=new AbortController();client.get<Label>(`/api/shipments/${id}/label`,{signal:c.signal,timeout:20000,quietConnectionErrors:true}).then(r=>{if(!c.signal.aborted)setResult({key,data:r.data})}).catch(()=>{if(!c.signal.aborted)setResult({key,error:'当前箱标签依据暂不可读取或已失效，请核对原箱后重试。'})});return()=>c.abort()},[id,key])
  useEffect(()=>{const update=()=>{if(document.visibilityState==='visible')setRevision(x=>x+1)};const t=setInterval(update,15000);window.addEventListener('focus',update);return()=>{clearInterval(t);window.removeEventListener('focus',update)}},[])
  const print=async(download=false)=>{
    if(printing)return;setPrinting(true);setNotice('');const run=current.current.key
    try{const r=await client.get<Label>(`/api/shipments/${id}/label`,{timeout:20000,quietConnectionErrors:true});if(!current.current.active||current.current.key!==run)return
      flushSync(()=>setResult({key:run,data:r.data}));await document.fonts.ready
      if(!current.current.active||current.current.key!==run)return
      if(paper.current&&paper.current.scrollHeight>paper.current.clientHeight+2)throw new Error('字段较长，超出100×150mm标签，请核对标签排版后再打印。')
      if(download){
        const qr=paper.current?.querySelector('svg');if(!qr)throw new Error('二维码尚未准备完成')
        const svg=shipmentLabelSvg(r.data,new XMLSerializer().serializeToString(qr)),url=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml;charset=utf-8'}))
        const a=document.createElement('a');a.href=url;a.download=`汇铭箱标签-${r.data.box.id}.svg`;a.click();window.setTimeout(()=>URL.revokeObjectURL(url),30000);setNotice('已生成100×150mm矢量标签，可在普通浏览器或打印软件中打印；未登记为已打印。')
      }else{window.print();setNotice('已请求打开打印对话框；是否打印成功请以设备结果为准。')}
    }catch(e){if(current.current.active&&current.current.key===run){setResult({key:run,error:e instanceof Error&&(e.message.startsWith('字段较长')||e.message.startsWith('标签二维码'))?e.message:'打印前原箱核对未通过，标签已收起，请重新核对。'})}}finally{if(current.current.active)setPrinting(false)}
  }
  const sheet=(d:Label,preview=false)=><div className="shipment-label-paper" ref={!preview?paper:undefined} aria-label={preview?'100乘150毫米箱标签预览':undefined}><header><strong>汇铭智能</strong><span>{d.box.mode==='replacement'?'补发包装箱':'产品包装箱'}</span></header><h2>{d.box.box_number}</h2><div className="shipment-label-code"><QRCode type="svg" value={d.code} size={116} bordered={false} errorLevel="M" color="#000000" bgColor="#ffffff"/><div><b>{d.box.units} 件</b><span>{boxStates[d.box.phase]}</span><small>原箱 #{d.box.id}<br/>扫码查当前履历</small></div></div><dl><div><dt>生产订单 #{d.box.order_id}</dt><dd>{d.box.order_number}</dd></div><div><dt>原出库行 #{d.box.dispatch_id}</dt><dd>{d.box.dispatch_number}</dd></div><div><dt>收货单位</dt><dd>{d.box.recipient}</dd></div></dl><p className="shipment-label-origin">{d.origins.length?`补发 ${d.origins.length} 件，关联 ${new Set(d.origins.map(o=>o.box_id)).size} 个原箱。逐件新旧SN与原出库单请扫码核对。`:'箱内逐件清单、放行与原出库回执请在工作台扫码核对。'}</p><footer>标签用于识别，不代替交接或签收凭证。<br/>核对于 {new Date(d.checked_at).toLocaleString('zh-CN',{hour12:false})}</footer></div>
  return <><Modal open title="包装箱标签" footer={null} width={760} onCancel={onClose} styles={{body:{maxHeight:'calc(100dvh - 180px)',overflowY:'auto'}}}><section className="shipment-label-preview"><div className="shipment-label-guide"><h3>一箱一码，回到原单。</h3><p>100 × 150 mm · 黑白标签</p><p>箱码保留固定原箱身份；地址变化后仍可在本平台扫码查箱。</p><Button type="primary" disabled={!value?.data||printing} loading={printing} onClick={()=>void print(true)}>下载可打印标签</Button> <Button disabled={!value?.data||printing} onClick={()=>void print()}>浏览器打印 / PDF</Button> <Button disabled={printing} onClick={()=>setRevision(v=>v+1)}>重新核对标签</Button><p>内嵌浏览器建议下载标签后打印。打印比例选100%，关闭页眉页脚；单件仍需逐件扫描。</p>{notice&&<p role="status">{notice}</p>}</div>{!value?<Spin/>:value.error?<Alert type="error" title={value.error}/>:value.data&&sheet(value.data,true)}</section></Modal>{createPortal(<><style>{'@media print{@page{size:100mm 150mm;margin:0}body:has(>.shipment-print-root)>*:not(.shipment-print-root){display:none!important}body:has(>.shipment-print-root){margin:0!important;background:white!important}.shipment-print-root{display:block!important}.shipment-label-paper{margin:0!important;border:0!important;box-shadow:none!important}}'}</style>{value?.data&&sheet(value.data)}</>,host)}</>
}
