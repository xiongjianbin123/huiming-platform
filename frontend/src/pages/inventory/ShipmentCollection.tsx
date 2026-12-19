import {useEffect,useRef,useState} from 'react'
import {flushSync} from 'react-dom'
import {Alert,Button,Modal,QRCode,Tag} from 'antd'
import client from '../../api/client'
import {getUser} from '../../api/wmsAuthStorage'
import {issueError} from '../production/issueAmounts'
import {downloadShipment,labelsHtml,manifestCsv,type ShipmentCollection} from './shipmentManifest'
import {shipmentLabelSvg} from './shipmentLabelSvg'
export default function ShipmentCollectionPanel({ids,onClose}:{ids:number[];onClose:()=>void}){
 const [data,setData]=useState<ShipmentCollection|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');const qrs=useRef<HTMLDivElement>(null),alive=useRef(true),actor=useRef(getUser()?.id)
 useEffect(()=>{alive.current=true;return()=>{alive.current=false}},[])
 const exportFile=async(kind:'html'|'csv'|'json')=>{if(busy)return;setBusy(true);setError('');setNotice('');setData(null)
  try{const r=await client.post<ShipmentCollection>('/api/shipments/collection',{box_ids:ids,purpose:kind==='html'?'labels':'manifest'},{timeout:20000});if(!alive.current||getUser()?.id!==actor.current)return;flushSync(()=>setData(r.data));const stem=`汇铭装箱清单-${ids.length}箱-${Date.now()}`
   if(kind==='html'){const nodes=qrs.current?.querySelectorAll('svg');if(!nodes||nodes.length!==r.data.labels.length)throw new Error('批量二维码尚未准备完成');const svgs=r.data.labels.map((label,i)=>shipmentLabelSvg(label,new XMLSerializer().serializeToString(nodes[i])));downloadShipment(labelsHtml(svgs),stem+'-标签.html','text/html;charset=utf-8');setNotice(`已生成 ${svgs.length} 页100×150mm标签文件。请在普通浏览器中打开并批量打印；未登记为已打印。`)}
   else{downloadShipment(kind==='csv'?manifestCsv(r.data):JSON.stringify(r.data,null,2),stem+'.'+kind,kind==='csv'?'text/csv;charset=utf-8':'application/json;charset=utf-8');setNotice(kind==='csv'?'已生成逐件装箱清单，包含原出库与新旧SN关系。':'已生成完整追溯档案，保留全部动作、冻结来源与关联箱完整谱系。')}
  }catch(e){if(alive.current){setData(null);setError(issueError((e as {response?:{data?:{detail?:unknown}}}).response?.data?.detail,(e as Error).message||'所选箱核对失败，未生成部分文件'))}}finally{if(alive.current)setBusy(false)}
 }
 return <Modal open title="所选箱 · 标签与装箱清单" width={820} footer={null} onCancel={()=>{alive.current=false;onClose()}} mask={{closable:!busy}}><section className="ship-collection"><small>DOCUMENTS / TRACEABILITY</small><h3>{ids.length} 箱，完整交付凭据。</h3><p>每次生成前重新核对所选原箱。任一箱失效或标签排版超限，整批标签均不生成。</p><div className="ship-batch-controls"><Button type="primary" disabled={busy} loading={busy} onClick={()=>void exportFile('html')}>批量标签打印文件</Button><Button disabled={busy} onClick={()=>void exportFile('csv')}>导出装箱清单 CSV</Button><Button disabled={busy} onClick={()=>void exportFile('json')}>导出完整追溯 JSON</Button></div><p>标签一箱一页，100×150 mm。打开下载文件后选择100%比例并关闭页眉页脚。CSV按单件展开；完整JSON包含所选箱及关联箱的完整历史。</p>{notice&&<Alert type="success" title={notice} role="status"/>}{error&&<Alert type="error" title="未生成本批文件" description={error}/>}<div className="ship-export-boxes">{data?.boxes.map(b=><article key={b.id}><strong>{b.box_number}</strong><Tag>{b.units} 件</Tag><p>{b.dispatch_number} · {b.items.map(i=>i.serial).join(' / ')}</p>{!b.source_current&&<Tag color="warning">原依据待处理，保留历史导出</Tag>}</article>)}</div><div ref={qrs} className="ship-batch-qrs" aria-hidden="true">{data?.labels.map(d=><QRCode key={d.box.id} type="svg" value={d.code} size={116} bordered={false} errorLevel="M" color="#000000" bgColor="#ffffff"/>)}</div></section></Modal>
}
