import {lazy,Suspense,useEffect,useRef,useState} from 'react'
import {Alert,Button,Input} from 'antd'
import {ScanOutlined} from '@ant-design/icons'
import type {InputRef} from 'antd'
import client from '../../api/client'
import {issueError} from '../production/issueAmounts'
import {parseShippingCode,scanContextKey} from './shipmentScan'
import type {Candidate,BoxSummary} from './shipmentTypes'
const ShipmentCamera=lazy(()=>import('./ShipmentCamera'))
export type ScanResult={kind:'serial'|'box';item?:Candidate;box?:BoxSummary;warning?:string}
export default function ShipmentScanInput({purpose,params,onFound,disabled=false,title}:{purpose:'pack'|'receive'|'locate'|'contents';params:Record<string,number|undefined>;onFound:(value:ScanResult)=>void;disabled?:boolean;title:string}){
  const [raw,setRaw]=useState(''),[run,setRun]=useState<{key:string;id:number}|null>(null),[camera,setCamera]=useState(false),[message,setMessage]=useState<{type:'success'|'error'|'warning';text:string}|null>(null)
  const input=useRef<InputRef>(null),epoch=useRef(0),request=useRef<AbortController|null>(null),running=useRef(false)
  const key=scanContextKey(purpose,params),waiting=run?.key===key,current=useRef({key,disabled});current.current={key,disabled}
  useEffect(()=>()=>{epoch.current++;request.current?.abort()},[key])
  const scan=async(value:string)=>{
    if(running.current||disabled)return
    let code:string;try{code=parseShippingCode(value,purpose)}catch(e){setMessage({type:'error',text:(e as Error).message});return}
    const generation=++epoch.current,context=key;running.current=true;setRun({key,id:generation});setMessage(null)
    const abort=new AbortController();request.current=abort
    try{
      const r=await client.post<ScanResult>('/api/shipments/scan',{code,purpose,...params},{signal:abort.signal,timeout:20000,quietConnectionErrors:true})
      if(generation!==epoch.current||context!==current.current.key||current.current.disabled)return
      onFound(r.data);setRaw('');setMessage({type:r.data.warning?'warning':'success',text:r.data.warning|| (r.data.item?`${r.data.item.id} 已核对并加入本次清单。`:`已定位原箱 ${r.data.box?.box_number}。`)})
      input.current?.focus()
    }catch(e){if(generation===epoch.current&&!abort.signal.aborted){const err=e as {response?:{data?:{detail?:unknown}};message?:string};setMessage({type:'error',text:issueError(err.response?.data?.detail,err.message||'原依据暂不可核对，本次未加入清单。')});input.current?.focus()}}
    finally{running.current=false;if(generation===epoch.current)setRun(null)}
  }
  return <section className="ship-scan" aria-label={title}><header><strong><ScanOutlined/> {title}</strong><span>{purpose==='locate'?'扫描箱码、完整箱号或已装箱SN':'一件一扫 · 回车加入 · 最后明确提交'}</span></header><div className="ship-scan-input"><Input ref={input} aria-label={title+'编号'} placeholder={purpose==='locate'?'扫描或输入箱标签 / 已装箱SN':'扫码枪对准产品序列号，扫描后回车'} value={raw} maxLength={180} disabled={disabled||waiting} autoComplete="off" onChange={e=>setRaw(e.target.value)} onPressEnter={e=>{e.preventDefault();void scan(raw)}}/><Button disabled={disabled||waiting||!raw} loading={waiting} onClick={()=>void scan(raw)}>{purpose==='locate'?'查原箱':'核对并加入'}</Button><Button disabled={disabled||waiting} onClick={()=>setCamera(true)}>相机 / 图片</Button></div>{message&&<Alert type={message.type} title={message.text} role="status"/>}{camera&&<Suspense fallback={<p>正在准备标签识别…</p>}><ShipmentCamera onClose={()=>setCamera(false)} onCode={code=>{setCamera(false);setRaw(code);void scan(code)}}/></Suspense>}</section>
}
