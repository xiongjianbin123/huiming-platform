import {useEffect,useState} from 'react'
import {Alert,Button,Input,Pagination,Select,Spin} from 'antd'
import client from '../../api/client'
import type {Candidate} from './shipmentTypes'

type Page={items:Candidate[];total:number;page:number;partial:boolean;unreadable:number}
export default function ShipmentPicker({kind,params,label,selected,onChange,multiple=false,disabled=false}:{kind:string;params:Record<string,string|number|undefined>;label:string;selected:Candidate[];onChange:(value:Candidate[])=>void;multiple?:boolean;disabled?:boolean}){
  const [text,setText]=useState(''),[query,setQuery]=useState(''),[page,setPage]=useState(1),[refresh,setRefresh]=useState(0)
  const key=JSON.stringify({kind,...params,q:query,page,refresh})
  const [loaded,setLoaded]=useState<{key:string;data?:Page;error?:string}>({key:''})
  const result=loaded.key===key?loaded:null,data=result?.data
  useEffect(()=>{const c=new AbortController();const p=JSON.parse(key);delete p.refresh
    client.get<Page>('/api/shipments/candidates',{params:p,signal:c.signal,timeout:20000}).then(r=>{if(!c.signal.aborted)setLoaded({key,data:r.data})}).catch(()=>{if(!c.signal.aborted)setLoaded({key,error:'候选原依据暂不可读取，未把空白当作没有记录。'})});return()=>c.abort()
  },[key])
  const combined=new Map([...selected,...data?.items||[]].map(v=>[String(v.id),v]))
  return <div className="ship-picker"><label>{label}</label><div className="ship-search"><Input aria-label={`查找${label}`} value={text} maxLength={120} onChange={e=>setText(e.target.value)} onPressEnter={()=>{setPage(1);setQuery(text.trim());setRefresh(x=>x+1)}} disabled={disabled}/><Button onClick={()=>{setPage(1);setQuery(text.trim());setRefresh(x=>x+1)}} disabled={disabled}>查找</Button></div>
    {result?.error?<Alert type="error" title={result.error} action={<Button onClick={()=>setRefresh(x=>x+1)}>重试</Button>}/>:!result?<Spin size="small"/>:<Select aria-label={label} mode={multiple?'multiple':undefined} value={multiple?selected.map(v=>String(v.id)):selected[0]?String(selected[0].id):undefined} style={{width:'100%'}} disabled={disabled} allowClear options={[...combined.values()].map(v=>({value:String(v.id),label:v.label+(v.remaining!==undefined?` · 剩余 ${v.remaining} ${v.unit}`:''),disabled:typeof v.id==='number'&&!Number.isSafeInteger(v.id)}))} onChange={v=>{const ids=Array.isArray(v)?v:v?[v]:[];onChange(ids.map(id=>combined.get(id)).filter((a):a is Candidate=>!!a))}} placeholder="选择已核对的原记录"/>}
    {data?.partial&&<small className="ship-warning">{data.unreadable} 项原候选待核查，当前仅列出可确认范围。</small>}{data&&!data.items.length&&<small>当前无匹配且可使用的原依据。请先核对出库回执、订单关联与独立放行资料。</small>}{data&&data.total>25&&<Pagination simple size="small" pageSize={25} current={page} total={data.total} showSizeChanger={false} onChange={setPage} disabled={disabled}/>}
  </div>
}
