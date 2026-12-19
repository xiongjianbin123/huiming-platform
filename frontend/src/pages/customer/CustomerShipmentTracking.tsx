import {useEffect,useState} from 'react'
import {customerRequest} from '../../api/customer'
import './CustomerShipmentTracking.css'

type Tracking={items:{serial:string;box_number:string;state:string;carrier:string|null;tracking_number:string|null;shipped_at:string|null;received_at:string|null;replacement_arranged:boolean;replacement_shipped:boolean}[];checked_at:string;basis:string}
const states:Record<string,string>={packed:'装箱核对中',sealed:'已封箱待交接',in_transit:'在途待签收',received:'已签收'}
const time=(s:string)=>new Date(s).toLocaleString('zh-CN',{hour12:false})
export default function CustomerShipmentTracking({documentId}:{documentId:string}){
  const [refresh,setRefresh]=useState(0),key=`${documentId}:${refresh}`
  const [result,setResult]=useState<{key:string;value?:Tracking;error?:string}>({key:''})
  const current=result.key===key?result:null
  useEffect(()=>{let active=true;customerRequest<Tracking>(`/documents/${documentId}/shipments`).then(value=>{if(active)setResult({key,value})}).catch(()=>{if(active)setResult({key,error:'当前逐件物流依据暂不可查阅，请重新读取或联系服务人员。'})});return()=>{active=false}},[documentId,key])
  useEffect(()=>{const update=()=>{if(document.visibilityState==='visible')setRefresh(v=>v+1)};const timer=setInterval(update,15000);window.addEventListener('focus',update);document.addEventListener('visibilitychange',update);return()=>{clearInterval(timer);window.removeEventListener('focus',update);document.removeEventListener('visibilitychange',update)}},[])
  return <section className="hmc-tracking" aria-label="已授权逐件物流追溯"><header><h3>逐件交付进展</h3><button onClick={()=>setRefresh(v=>v+1)}>更新进展</button></header>{!current?<p role="status">正在核对当前授权与交付记录…</p>:current.error?<p role="alert">{current.error}</p>:current.value&&<>{!current.value.items.length?<p>这份资料尚无明确关联的装箱与交付记录，请联系服务人员核对安排。</p>:current.value.items.map(i=><article key={`${i.serial}:${i.box_number}`}><header><strong>{i.serial}</strong><span>{states[i.state]||'当前状态待核对'}</span></header><dl><div><dt>包装箱号</dt><dd>{i.box_number}</dd></div>{i.carrier&&<div><dt>承运方</dt><dd>{i.carrier}</dd></div>}{i.tracking_number&&<div><dt>运单编号</dt><dd>{i.tracking_number}</dd></div>}{i.shipped_at&&<div><dt>承运交接</dt><dd>{time(i.shipped_at)}</dd></div>}{i.received_at&&<div><dt>本件签收</dt><dd>{time(i.received_at)}</dd></div>}</dl>{i.replacement_arranged&&<p>{i.replacement_shipped?'本件已有补发交接记录':'本件已安排补发，尚未交接'}；新产品请在对应授权资料中查阅。</p>}</article>)}<small>{current.value.basis}<br/>核对于 {time(current.value.checked_at)}</small></>}</section>
}
