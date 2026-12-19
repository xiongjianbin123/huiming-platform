import {lazy,Suspense,useEffect,useState} from 'react'
import {Alert,Button,Empty,Modal,Pagination,Spin,Tag} from 'antd'
import {Link,useSearchParams} from 'react-router-dom'
import {getUser} from '../../api/wmsAuthStorage'
import client from '../../api/client'
import {issueError} from './issueAmounts'
import './OrderJourney.css'
const OrderLinks=lazy(()=>import('./OrderLinks'))
const OrderControl=lazy(()=>import('./OrderControl'))
const ShipmentWorkbench=lazy(()=>import('../inventory/ShipmentWorkbench'))
type Stage={approved?:number;quantities?:{code:string;unit:string;quantity:string}[];key:string;title:string;total:number;path:string;basis:string}
type View={order:Record<string,string|number|null>;checked_at:string;stage:string;page:number;page_size:number;stages:Stage[];items:{id:number;number:string|null;state:string|null;date:string|null;fields:Record<string,string|number|null>}[];manufacturing:{readable:boolean;units:number|null;open_issues:number|null;reason:string};gaps:{title:string;reason:string;path:string}[];basis:string}
export default function OrderJourney({id,onClose}:{id:number;onClose:()=>void}){
 const [links,setLinks]=useState(false)
 const [params]=useSearchParams()
 const [view,setView]=useState(params.get('journey_view')==='shipments'&&getUser()?.isAdmin?'shipments':'control')
 const boxValue=Number(params.get('shipment_box'));const initialBox=Number.isSafeInteger(boxValue)&&boxValue>0?boxValue:undefined
 const [shipBox,setShipBox]=useState(initialBox)
 const [stage,setStage]=useState('materials'),[page,setPage]=useState(1),[attempt,setAttempt]=useState(0)
 const key=`${id}:${stage}:${page}:${attempt}`
 const [read,setRead]=useState<{key:string;value?:View;error?:string}>({key:''})
 const current=read.key===key?read:null,v=current?.value,selected=v?.stages.find(x=>x.key===stage)
 useEffect(()=>{const c=new AbortController();client.get<View>(`/api/production-orders/${id}/journey`,{params:{stage,page},signal:c.signal,timeout:15000}).then(r=>{if(!c.signal.aborted)setRead({key,value:r.data})}).catch(e=>{if(!c.signal.aborted)setRead({key,error:issueError(e.response?.data?.detail,'订单关联暂未读取，旧结果已隐藏')})});return()=>c.abort()},[id,stage,page,key])
 return <><Modal open width={1120} title="订单全过程" footer={null} onCancel={onClose} className="journey-modal"><div className="order-journey"><header><div><h2>{v?.order.生产订单号||`生产订单 #${id}`}</h2><p>{v?.order.产品名称||'核对需求、生产与交付的原始关联'}</p></div><div><Button type="primary" onClick={()=>setLinks(true)}>原单关联与签收</Button> <Button onClick={()=>setAttempt(a=>a+1)}>重新核对</Button></div></header>
 <div className="journey-view-tabs" aria-label="全过程视图"><button aria-pressed={view==='control'} onClick={()=>setView('control')}>联动核查</button><button aria-pressed={view==='documents'} onClick={()=>setView('documents')}>原单导航</button>{getUser()?.isAdmin&&<button aria-pressed={view==='shipments'} onClick={()=>setView('shipments')}>装箱与逐件交付</button>}</div>
 {view==='shipments'?<Suspense fallback={<Spin/>}><ShipmentWorkbench orderId={id} initialBox={shipBox} onNavigate={onClose} onDone={()=>setAttempt(a=>a+1)}/></Suspense>:view==='control'?<Suspense fallback={<Spin/>}><OrderControl id={id} revision={attempt} onClose={onClose} onLinks={()=>setLinks(true)} onShipping={box=>{setShipBox(box);setView('shipments')}}/></Suspense>:!current?<Spin/>:current.error?<Alert type="error" title="订单依据待核实" description={current.error}/>:v&&<>
 <p className="journey-observed">读取于 {new Date(v.checked_at).toLocaleString('zh-CN')} · 原订单状态 {v.order.生产状态||'待核实'}</p>
 <nav aria-label="订单阶段">{v.stages.map((s,i)=><button key={s.key} aria-current={stage===s.key?'step':undefined} onClick={()=>{setStage(s.key);setPage(1)}}><small>0{i+1}</small><strong>{s.title}</strong><span>{s.total} 条原记录{s.approved!==undefined?` · 有效 ${s.approved}`:""}</span></button>)}</nav>
 <div className="journey-body"><section><header><div><h3>{selected?.title}</h3><p>{selected?.basis}</p></div><Link to={selected?.path||'/production/orders'} onClick={onClose}>打开原业务台账</Link></header>{selected?.quantities?.map(q=><div className="journey-quantity" key={`${q.code}:${q.unit}`}><span>{q.code} · 已核对关联数量</span><strong>{q.quantity} <small>{q.unit}</small></strong></div>)}{v.items.map(item=><details key={item.id}><summary><strong>{item.number||`原记录 #${item.id}`}</strong><Tag>{item.state||'状态待核实'}</Tag><span>{item.date?(item.date.includes('T')?new Date(item.date).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):item.date):'日期待核实'}</span><small>行 #{item.id}</small></summary><dl>{Object.entries(item.fields).map(([field,value])=><div key={field}><dt>{field}</dt><dd>{value===null?'未登记':String(value)}</dd></div>)}</dl></details>)}{!v.items.length&&<Empty description="尚无明确关联记录；未把未登记当成已完成。"/>}{!!selected?.total&&<Pagination current={page} pageSize={25} total={selected.total} showSizeChanger={false} onChange={setPage}/>}</section>
 <aside><h3>当前核查重点</h3><article><strong>制造与检验</strong><p>{v.manufacturing.readable?`明确关联 ${v.manufacturing.units} 台单件，${v.manufacturing.open_issues} 项未关闭异常。`:'制造原依据未能读取。'}</p><small>{v.manufacturing.reason}</small><Link to={`/manufacturing?section=orders&order=${id}`} onClick={onClose}>查看单件与制造依据</Link></article>{v.gaps.map(g=><article key={g.title}><strong>{g.title}</strong><Tag color="warning">关联待补</Tag><p>{g.reason}</p><Link to={g.path} onClick={onClose}>核对原台账</Link></article>)}</aside></div><footer>{v.basis}</footer></>}</div></Modal>{links&&<Suspense fallback={null}><OrderLinks orderId={id} onClose={()=>setLinks(false)} onDone={()=>setAttempt(a=>a+1)}/></Suspense>}</>
}
