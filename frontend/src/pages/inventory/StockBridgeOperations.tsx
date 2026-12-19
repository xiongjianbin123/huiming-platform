import {useEffect,useState} from 'react'
import {Alert,Button,Empty,Input,Pagination,Select,Spin,Tag} from 'antd'
import client from '../../api/client'
import {issueError} from '../production/issueAmounts'
import {bridgeTime,operationLabels,runtimeLabels} from './bridgeOperations'
import type {BridgeRuntime} from './bridgeOperations'

type Item={id:number;state:string;kind:string|null;name:string|null;sku:string|null;warehouse:string|null;unit:string|null;erp_ids:number[];wms_id:number|null;mapping_id:number|null;reason:string;can_review:boolean;balances:{erp?:number;wms?:number;available?:number;frozen?:number;pending:number|null}|null}
type Report={items:Item[];counts:Record<string,number>;total:number;scope_total:number;page:number;page_size:number;active_groups:number;read_started_at:string;read_finished_at:string;basis:string;runtime:BridgeRuntime}

export default function StockBridgeOperations({onOpen,locked,refreshToken}:{onOpen:(id:number)=>void;locked:boolean;refreshToken:number}){
 const [category,setCategory]=useState('all'),[input,setInput]=useState(''),[query,setQuery]=useState(''),[page,setPage]=useState(1),[revision,setRevision]=useState(0)
 const [read,setRead]=useState<{key:string;value?:Report;error?:string}|null>(null)
 const key=JSON.stringify([category,query,page,revision,refreshToken])
 const current=read?.key===key?read:null
 useEffect(()=>{
  let alive=true,timer:ReturnType<typeof setTimeout>|undefined,controller:AbortController|undefined
  const load=async()=>{
   clearTimeout(timer);controller?.abort();controller=new AbortController();const active=controller
   if(!alive||document.hidden)return
   setRead(null)
   try{const r=await client.get<Report>('/api/stock-bridge/operations',{params:{state:category,q:query,page},signal:active.signal,timeout:15000,quietConnectionErrors:true});if(alive&&!active.signal.aborted)setRead({key,value:r.data})}
   catch(e:unknown){const response=(e as {response?:{data?:{detail?:unknown}}}).response;if(alive&&!active.signal.aborted)setRead({key,error:issueError(response?.data?.detail,'当前联动待办未能读取，旧结果已隐藏')})}
   finally{if(alive&&!active.signal.aborted&&!document.hidden)timer=setTimeout(()=>void load(),30000)}
  }
  const visibility=()=>{if(document.hidden){clearTimeout(timer);controller?.abort();setRead(null)}else void load()}
  const online=()=>{if(!document.hidden)void load()}
  void load();document.addEventListener('visibilitychange',visibility);window.addEventListener('online',online)
  return()=>{alive=false;clearTimeout(timer);controller?.abort();document.removeEventListener('visibilitychange',visibility);window.removeEventListener('online',online)}
 },[key,category,query,page])
 const report=current?.value
 const filter=(v:string)=>{setCategory(v);setPage(1)}
 return <section className="bridge-operations" aria-label="联动待办与运行状态">
  <div className="bridge-ops-heading"><div><h3>先处理停下来的业务</h3><p>原依据待核、待接收和独立核对集中呈现，点开回到原记录。</p></div><Button disabled={locked} onClick={()=>setRevision(v=>v+1)}>刷新待办</Button></div>
  <form className="bridge-ops-search" onSubmit={e=>{e.preventDefault();setQuery(input.trim());setPage(1);setRevision(v=>v+1)}}><Input aria-label="联动待办查询" placeholder="料号、品名、仓库或原位置编号" maxLength={100} value={input} onChange={e=>setInput(e.target.value)} disabled={locked}/><Select aria-label="联动待办分类" value={category} disabled={locked} options={Object.entries(operationLabels).map(([value,label])=>({value,label}))} onChange={filter}/><Button htmlType="submit" type="primary" disabled={locked}>查询</Button></form>
  {current?.error?<Alert type="error" title="当前联动待办待核查" description={current.error}/>:!report?<div className="bridge-ops-loading"><Spin/><p>正在核对当前联动范围…</p></div>:<>
   <aside className={`bridge-runtime ${report.runtime.state==='running'?'bridge-runtime-running':''}`}><div><strong>{runtimeLabels[report.runtime.state]||runtimeLabels.unknown}</strong><small>本次启动后最近完成：{bridgeTime(report.runtime.cycle_finished_at)}</small></div><p>{report.runtime.error||(!report.active_groups?'尚无已启用对应关系；核实位置后提交独立核对。':`已启用 ${report.active_groups} 组对应关系。${report.runtime.state==='running'?`后台约每 ${report.runtime.interval_seconds} 秒检查。`:'自动检查尚未确认正常；核查服务或到原记录手动补齐。'}`)}{report.runtime.cycle_finished_at&&<><br/>最近一轮检查 {report.runtime.groups??'待核'} 组 · 接收 {report.runtime.applied??'待核'} 项 · 暂停 {report.runtime.blocked??'待核'} 组</>}</p></aside>
   <div className="bridge-ops-counts" aria-label="当前搜索全部记录分类">{['blocked','unknown','stale','review','pending','consistent'].map(v=><button key={v} disabled={locked} aria-pressed={category===v} onClick={()=>filter(v)}><span>{operationLabels[v]}</span><strong>{report.counts[v]}</strong></button>)}</div>
   <p className="bridge-ops-basis">{report.basis}<br/>当前搜索 {report.scope_total} 条 · 当前分类 {report.total} 条 · 读取完成 {bridgeTime(report.read_finished_at)}；页面可见时每 30 秒重读。</p>
   <div className="bridge-ops-list" aria-label="联动待办记录">{report.items.map(item=><button key={item.id} disabled={locked} onClick={()=>onOpen(item.id)}><div className="bridge-ops-object"><span>#{item.id} {item.kind==='reconcile'?'差异核验':item.kind==='mapping'?'库存对应':'原记录待核'}</span><strong>{item.sku||'原料号待核'} · {item.name||'原品项待核'}</strong><small>{item.warehouse||'原仓库待核'} · ERP {item.erp_ids.length?item.erp_ids.join(' / '):'待核'} → WMS {item.wms_id??'待核'}</small></div><div className="bridge-ops-result"><Tag color={item.state==='consistent'?'success':item.state==='blocked'||item.state==='unknown'?'error':'warning'}>{operationLabels[item.state]}</Tag><p>{item.reason}</p>{item.balances?.erp!==undefined&&<small>ERP {item.balances.erp} / WMS {item.balances.wms} {item.unit} · 最近回执可用 {item.balances.available} / 冻结 {item.balances.frozen}{item.balances.pending?` · 待接收 ${item.balances.pending} 项`:''}</small>}<span>{item.can_review?'可独立核对':'查看原记录'} →</span></div></button>)}</div>
   {!report.items.length&&<Empty description={report.scope_total?'当前分类没有记录，可切换其他分类。':'当前搜索没有原联动记录；建立经核实的对应关系后，这里集中呈现待办。'}/>}
   <Pagination hideOnSinglePage current={page} total={report.total} pageSize={25} showSizeChanger={false} onChange={setPage}/>
  </>}
 </section>
}
