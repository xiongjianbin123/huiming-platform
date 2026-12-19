import {useEffect, useState} from 'react'
import {Alert, Button, Empty, Pagination, Select, Spin, Tag} from 'antd'
import {Link} from 'react-router-dom'
import client from '../../api/client'
import {issueError} from './issueAmounts'
import {executionStages, type ExecutionItem, type ExecutionStage} from '../manufacturing/orderExecutionApi'
import './OrderControl.css'

type Quantity = {code:string; unit:string; quantity:string}
type Check = {key:string; title:string; state:string; detail:string; href:string}
type View = {
  checked_at:string; manufacturing_at:string|null; manufacturing_readable:boolean; registered_units:number|null
  counts:Record<ExecutionStage,number|null>; delivery_visible:boolean; packaged_released_units:number|null
  physical_delivery?:{readable:boolean;recorded_units:number|null;counts:Record<string,number>|null};unreadable_packages:number|null; checks:Check[]; actions:{key?:string; title:string; reason:string; href:string}[]; action_total:number
  commercial:{key:string; title:string; total:number; active:number; inactive:number; unknown:number; quantities:Quantity[]; posted_quantities:Quantity[]}[]
  units:(ExecutionItem & {shipping?:{box_id:number;box_number:string;state:string;mode:string;origin_serial:string|null}|null;packages?:{id:number; reference:string; state:string; current:boolean; href:string}[]})[]
  unit_total:number|null; page:number; page_size:number; basis:string
}
const states:Record<string,{label:string;color?:string}> = {
  recorded:{label:'已有核查依据',color:'success'}, attention:{label:'待处理',color:'warning'},
  missing:{label:'待补依据'}, in_progress:{label:'推进中',color:'processing'}, unknown:{label:'待核实',color:'error'}, restricted:{label:'管理员核对'},
}
const packageStates:Record<string,string> = {draft:'编制中',submitted:'待独立核对',reviewed:'已核对',withdrawn:'已撤回',source_changed:'原放行已变化'}

export default function OrderControl({id,revision,onClose,onLinks,onShipping}:{id:number;revision:number;onClose:()=>void;onLinks:()=>void;onShipping?:(box?:number)=>void}) {
  const [state,setState]=useState(''),[page,setPage]=useState(1),[refresh,setRefresh]=useState(0)
  const key=`${id}:${state}:${page}:${revision}:${refresh}`
  const [result,setResult]=useState<{key:string;value?:View;error?:string}>({key:''})
  const current=result.key===key?result:null,v=current?.value
  useEffect(()=>{
    const controller=new AbortController()
    client.get<View>(`/api/production-orders/${id}/control`,{params:{state,page},signal:controller.signal,timeout:20000})
      .then(r=>{if(!controller.signal.aborted)setResult({key,value:r.data})})
      .catch(e=>{if(!controller.signal.aborted)setResult({key,error:issueError(e.response?.data?.detail,'联动依据暂不可读取，请重新核对')})})
    return()=>controller.abort()
  },[id,state,page,key])
  useEffect(()=>{
    let timer:ReturnType<typeof setInterval>|undefined
    const update=()=>{if(document.visibilityState==='visible')setRefresh(x=>x+1)}
    const visibility=()=>{clearInterval(timer);if(document.visibilityState==='visible'){update();timer=setInterval(update,30000)}}
    if(document.visibilityState==='visible')timer=setInterval(update,30000)
    window.addEventListener('focus',update);document.addEventListener('visibilitychange',visibility)
    return()=>{clearInterval(timer);window.removeEventListener('focus',update);document.removeEventListener('visibilitychange',visibility)}
  },[])
  return <section className="order-control" aria-label="订单联动核查">
    <div className="oc-heading"><div><h3>从订单到客户，每一步都有依据</h3><p>同时核对工序、质量放行、出库回执与客户签收。</p></div><Button onClick={()=>setRefresh(x=>x+1)}>更新核查</Button></div>
    {!current?<div className="oc-loading" role="status"><Spin/><span>正在核对原始依据…</span></div>:current.error?<Alert type="error" title="联动依据待核实" description={current.error} action={<Button onClick={()=>setRefresh(x=>x+1)}>重试</Button>}/>:v&&<>
      <ol className="oc-checks">{v.checks.map((c,index)=><li key={c.key} data-state={c.state}><div><span className="oc-step">{index+1}</span><Tag color={states[c.state]?.color}>{states[c.state]?.label||'待核实'}</Tag></div><h4>{c.title}</h4><p>{c.detail}</p>{c.state==='restricted'?<span className="oc-restricted">按账号权限展示</span>:c.key==='demand'?<button onClick={onLinks}>核对原单关联</button>:<Link to={c.href} onClick={onClose}>进入处理台账</Link>}</li>)}</ol>
      {v.delivery_visible&&<section className="oc-physical"><div><h4>实物交付链</h4><p>{v.physical_delivery?.readable?`明确装箱 ${v.physical_delivery.recorded_units} 件，已交接 ${Number(v.physical_delivery.counts?.in_transit||0)+Number(v.physical_delivery.counts?.received||0)} 件，逐件签收 ${v.physical_delivery.counts?.received||0} 件`:'实物交付原履历待核对'}</p></div><Button onClick={()=>onShipping?.()}>装箱、签收与补发追溯</Button></section>}<div className="oc-work"><section className="oc-next"><header><h4>优先处理</h4><span>{v.action_total} 项核查提示</span></header>{v.actions.length?v.actions.map((a,i)=><article key={`${a.href}:${i}`}><span>{i+1}</span><div><strong>{a.title}</strong><p>{a.reason}</p>{a.key==='demand'?<button onClick={onLinks}>核对原单关联</button>:<Link to={a.href} onClick={onClose}>查看依据与处理</Link>}</div></article>):<p>当前已登记依据未发现待处理项；仍需核对现场交付范围。</p>}{v.action_total>v.actions.length&&<small>先展示前 {v.actions.length} 项；单件问题可在下方逐件核对。</small>}</section>
      <section className="oc-commercial"><header><h4>原单数量链</h4><Button size="small" onClick={onLinks}>关联与签收</Button></header><p>按物料和单位分别核对，不将单件数换算成出库量。</p>{v.commercial.map(s=><article key={s.key}><strong>{s.title}</strong><div>{s.quantities.length?s.quantities.map(q=><span className="oc-quantity" key={`${q.code}:${q.unit}`}><span>{q.code}</span><b>{q.quantity} <small>{q.unit}</small></b></span>):<span className="oc-muted">暂无有效数量依据</span>}{s.key==='dispatch'&&s.posted_quantities.map(q=><small className="oc-posted" key={`${q.code}:${q.unit}`}>原库存回执覆盖 {q.quantity} {q.unit}（{q.code}）</small>)}{(s.inactive>0||s.unknown>0)&&<small className="oc-alert">待核对或已失效 {s.inactive} 条，原记录不可核实 {s.unknown} 条</small>}</div></article>)}</section></div>
      <section className="oc-units"><header><div><h4>逐件制造与交付依据</h4><p>明确关联 {v.registered_units??'待核实'} 件 · 当前有效放行 {v.counts.released??'待核实'} 件</p></div><Select aria-label="筛选单件状态" value={state} onChange={s=>{setState(s);setPage(1)}} options={[{value:'',label:'全部单件'},...Object.entries(executionStages).map(([value,label])=>({value,label:`${label}（${v.counts[value as ExecutionStage]??'待核实'}）`}))]}/></header>
      {!v.manufacturing_readable?<Alert type="warning" title="制造依据暂不可读取，未将未知状态计为零"/>:v.units.length?v.units.map(u=><article key={u.serial} className="oc-unit"><div className="oc-unit-title"><Link to={u.trace_href} onClick={onClose}>{u.serial}</Link><Tag color={u.stage==='released'?'success':u.stage==='attention'?'warning':u.stage==='unknown'?'error':undefined}>{executionStages[u.stage]}</Tag></div><div className="oc-unit-detail"><div><span>冻结工艺</span><strong>{u.route?`${u.route.completed_steps} / ${u.route.total_steps} 节点`:u.stage==='unknown'?'待核实':'待关联工艺'}</strong><p>{u.next_step?`下一工序：${u.next_step.name}`:u.route?.completed?'路线节点已完成，继续核对质量与放行':'进入单件档案补齐依据'}</p></div><div><span>放行与交付资料</span>{u.release_href&&<Link to={u.release_href} onClick={onClose}>查看{u.release?'原放行档案':'放行核查'}</Link>}{v.delivery_visible?(u.packages?.length?u.packages.map(p=><Link key={p.id} to={p.href} onClick={onClose}>{p.reference} · {packageStates[p.state]||'待核实'}{!p.current&&p.state!=='source_changed'?' · 来源待核查':''}</Link>):<p>尚无关联交付资料包</p>):<p>交付资料由管理员核对</p>}</div></div>{u.problem&&<p className="oc-alert">{u.problem}</p>}{u.issues.length>0&&<ul className="oc-unit-issues">{u.issues.map((issue,i)=><li key={`${issue.kind}:${i}`}><Link to={issue.href} onClick={onClose}>{issue.label}</Link><span>{issue.reason}</span></li>)}</ul>}{u.shipping&&<p className="oc-shipping"><button onClick={()=>onShipping?.(u.shipping!.box_id)}>{u.shipping.box_number} · {{packed:'待封箱',sealed:'已封箱待交接',in_transit:'在途待签收',received:'已签收'}[u.shipping.state]||'待核对'}{u.shipping.mode==='replacement'?` · 补发原件 ${u.shipping.origin_serial}`:''}</button></p>}<Link className="oc-timeline" to={u.timeline_href} onClick={onClose}>查看全过程履历</Link></article>):<Empty description={state?'当前状态没有匹配单件，可切换“全部单件”。':'尚未登记订单与实际序列号。先进入制造订单关联产品，再记录工序与检验。'} image={Empty.PRESENTED_IMAGE_SIMPLE}/>}
      {!!v.unit_total&&<Pagination current={page} total={v.unit_total} pageSize={25} showSizeChanger={false} onChange={setPage}/>}</section>
      <footer><p>{v.basis}</p><span>订单及账号核查 {new Date(v.checked_at).toLocaleString('zh-CN')}{v.manufacturing_at?`；制造核查 ${new Date(v.manufacturing_at).toLocaleTimeString('zh-CN')}`:''}。页面可见时每30秒更新，回到窗口时重新核对。</span></footer>
    </>}
  </section>
}
