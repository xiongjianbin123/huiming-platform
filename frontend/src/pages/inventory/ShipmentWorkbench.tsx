import {lazy,Suspense,useEffect,useRef,useState} from 'react'
import {Alert,Button,Checkbox,Empty,Input,Modal,Pagination,Select,Spin,Tag} from 'antd'
import {Link} from 'react-router-dom'
import client from '../../api/client'
import {getUser} from '../../api/wmsAuthStorage'
import {issueError} from '../production/issueAmounts'
import {shipmentPending,saveShipment,clearShipment,type ShipmentPending} from './shipmentJournal'
import {boxStates,itemStates,shipmentActions,type BoxList,type BoxDetail,type PackingPlan,type ShipmentEvent} from './shipmentTypes'
import PackingEditor from './PackingEditor'
import ShipmentActionForm from './ShipmentActionForm'
import './ShipmentWorkbench.css'
import ShipmentScanInput from './ShipmentScanInput'
const ShipmentBatchPanel=lazy(()=>import('./ShipmentBatchPanel'))
const ShipmentCollectionPanel=lazy(()=>import('./ShipmentCollection'))
const ShipmentLabel=lazy(()=>import('./ShipmentLabel'))
const OriginalDispatch=lazy(()=>import('./StockDocumentModal'))

const time=(value:string)=>new Date(value).toLocaleString('zh-CN',{hour12:false})
export default function ShipmentWorkbench({orderId,dispatchId,initialBox,onDone,onNavigate}:{orderId?:number;dispatchId?:number;initialBox?:number;onDone?:()=>void;onNavigate?:()=>void}){
  const [journal]=useState(()=>{try{return {pending:shipmentPending(getUser()?.id),error:''}}catch(e){return {pending:null,error:e instanceof Error?e.message:'原请求待核查'}}})
  const [pending,setPending]=useState<ShipmentPending|null>(journal.pending),[journalError,setJournalError]=useState(journal.error),[busy,setBusy]=useState(false)
  const [selected,setSelected]=useState<number|undefined>(initialBox),[page,setPage]=useState(1),[state,setState]=useState(''),[q,setQ]=useState(''),[query,setQuery]=useState(''),[revision,setRevision]=useState(0)
  const [editor,setEditor]=useState(false),[recoveryPlan,setRecoveryPlan]=useState<PackingPlan>(),[operation,setOperation]=useState<{action:string;box:BoxDetail;initial?:Record<string,unknown>}|null>(null),[notice,setNotice]=useState('')
  const [batchIds,setBatchIds]=useState<number[]>([]),[batch,setBatch]=useState<'pack'|'selected'|null>(null),[collection,setCollection]=useState(false)
  const [historyPage,setHistoryPage]=useState(1)
  const [labelId,setLabelId]=useState<number|null>(null),[originalDispatch,setOriginalDispatch]=useState<number|null>(null)
  const [history,setHistory]=useState<{key:string;items?:ShipmentEvent[];error?:string}>({key:''})
  const actor=useRef(getUser()?.id),posting=useRef(false),active=useRef(true)
  const listKey=JSON.stringify([orderId,dispatchId,page,state,query,revision]),detailKey=JSON.stringify([selected,revision]),historyKey=JSON.stringify([selected,historyPage,revision])
  const [list,setList]=useState<{key:string;data?:BoxList;error?:string}>({key:''}),[record,setRecord]=useState<{key:string;data?:BoxDetail;error?:string}>({key:''})
  const rows=list.key===listKey?list.data:undefined,listError=list.key===listKey?list.error:undefined,d=record.key===detailKey?record.data:undefined,detailError=record.key===detailKey?record.error:undefined
  const locked=busy||!!pending||!!journalError
  useEffect(()=>{active.current=true;return()=>{active.current=false}},[])
  useEffect(()=>{const c=new AbortController();client.get<BoxList>('/api/shipments',{params:{order_id:orderId,dispatch_id:dispatchId,page,state,q:query},signal:c.signal,timeout:20000,quietConnectionErrors:true}).then(r=>{if(!c.signal.aborted)setList({key:listKey,data:r.data})}).catch(e=>{if(!c.signal.aborted)setList({key:listKey,error:issueError(e.response?.data?.detail,'装箱目录暂不可读取，旧结果已隐藏')})});return()=>c.abort()},[orderId,dispatchId,page,state,query,listKey])
  useEffect(()=>{if(!selected)return;const c=new AbortController();client.get<BoxDetail>('/api/shipments/'+selected,{signal:c.signal,timeout:20000,quietConnectionErrors:true}).then(r=>{if(!c.signal.aborted)setRecord({key:detailKey,data:r.data})}).catch(e=>{if(!c.signal.aborted)setRecord({key:detailKey,error:issueError(e.response?.data?.detail,'原箱暂不可读取，旧结果已隐藏')})});return()=>c.abort()},[selected,detailKey])
  useEffect(()=>{if(!selected)return;const c=new AbortController();client.get<{items:ShipmentEvent[]}>(`/api/shipments/${selected}/events`,{params:{page:historyPage},signal:c.signal,timeout:20000,quietConnectionErrors:true}).then(r=>{if(!c.signal.aborted)setHistory({key:historyKey,items:r.data.items})}).catch(()=>{if(!c.signal.aborted)setHistory({key:historyKey,error:'原动作履历暂不可读取，未回退旧记录'})});return()=>c.abort()},[selected,historyPage,historyKey])
  useEffect(()=>{const refresh=()=>{if(document.visibilityState==='visible')setRevision(x=>x+1)};const timer=setInterval(refresh,30000);window.addEventListener('focus',refresh);document.addEventListener('visibilitychange',refresh);return()=>{clearInterval(timer);window.removeEventListener('focus',refresh);document.removeEventListener('visibilitychange',refresh)}},[])
  const resolved=(id:number)=>{setSelected(id);setHistoryPage(1);setEditor(false);setBatch(null);setBatchIds([]);setOperation(null);setRecoveryPlan(undefined);setRevision(x=>x+1);onDone?.()}
  const post=async(path:string,body:Record<string,unknown>,order:number)=>{
    if(posting.current||getUser()?.id!==actor.current)throw new Error('当前登录身份或请求状态已变化')
    posting.current=true;setBusy(true);setNotice('')
    const request:ShipmentPending={path,body,user_id:actor.current!,order_id:order,request_key:String(body.request_key)}
    try{
      saveShipment(request,getUser()?.id);setPending(request)
      const r=await client.post<{id:number}>(path,body,{headers:{'X-HM-Actor-ID':request.user_id},timeout:20000,quietConnectionErrors:true})
      clearShipment(request,getUser()?.id)
      if(active.current&&getUser()?.id===actor.current){setPending(null);resolved(r.data.id);setNotice('已保存原请求回执，未重复扣库。')}
    }catch(e){
      const cause=e as {response?:{status?:number;data?:{detail?:unknown}};message?:string},status=cause.response?.status
      if(status&&[400,403,404,409,422].includes(status)){
        try{clearShipment(request,getUser()?.id);if(active.current)setPending(null)}catch(c){if(active.current)setJournalError(c instanceof Error?c.message:'原请求待核对')}
      }
      throw new Error(issueError(cause.response?.data?.detail,cause.message||'结果尚未确认，请保留请求并查询原回执'))
    }finally{posting.current=false;if(active.current)setBusy(false)}
  }
  const recover=async(retry=false)=>{
    if(!pending||posting.current)return
    if(retry){try{await post(pending.path,pending.body,pending.order_id)}catch(e){setNotice(e instanceof Error?e.message:'原请求仍待核对');if(!shipmentPending(getUser()?.id)&&pending.path==='/api/shipments'){setRecoveryPlan(pending.body as unknown as PackingPlan);setEditor(true)}};return}
    posting.current=true;setBusy(true)
    try{const r=await client.get<{id:number}>('/api/shipments/requests/'+pending.request_key,{timeout:20000});clearShipment(pending,getUser()?.id);if(active.current){setPending(null);resolved(r.data.id);setNotice('已找回原请求回执。')}}catch(e){const err=e as {response?:{data?:{detail?:unknown}}};setNotice(issueError(err.response?.data?.detail,'原请求仍待核对，可按原内容安全重试。'))}finally{posting.current=false;if(active.current)setBusy(false)}
  }
  return <section className="shipment-workbench" aria-label="装箱与逐件交付"><header className="ship-heading"><div><h2>让每一箱，都能追溯到每一件</h2><p>出库原行、冻结装箱清单、承运交接与客户逐件签收在同一条链上。</p></div><div><Button onClick={()=>{setRecoveryPlan(undefined);setEditor(true);setOperation(null)}} disabled={locked}>登记包装箱</Button> <Button type="primary" disabled={locked} onClick={()=>{setBatch('pack');setEditor(false);setOperation(null)}}>多箱统一装箱</Button> <Button onClick={()=>setRevision(x=>x+1)} disabled={busy}>重新核对</Button></div></header>
    <ol className="ship-flow"><li><b>装箱登记</b><span>占用实际序列号</span></li><li><b>独立核对封箱</b><span>同人不可自审</span></li><li><b>承运交接</b><span>保留实际运单</span></li><li><b>逐件签收</b><span>支持分批与补发追溯</span></li></ol>
    {journalError&&<Alert type="error" title="本地原请求待核查，本次不继续提交" description={journalError}/>}{pending&&<Alert type="warning" title="上次交付请求结果待核对" description={<><p>原请求 {pending.request_key}，原订单 #{pending.order_id}。没有自动再次提交；其他写入已暂停。</p><details><summary>查看原请求与输入</summary><pre>{JSON.stringify(pending.body,null,2)}</pre></details><Button disabled={busy} onClick={()=>void recover()}>查询原请求</Button> <Button disabled={busy} onClick={()=>void recover(true)}>按原内容重试</Button></>}/>}{notice&&<Alert type="info" title={notice} closable onClose={()=>setNotice('')}/>}
    <ShipmentScanInput key={`locate:${orderId}:${dispatchId}`} title="扫码查箱与原单" purpose="locate" params={{order_id:orderId,dispatch_id:dispatchId}} disabled={locked||editor||!!operation} onFound={r=>{if(!r.box)throw new Error('原箱暂不可核对');setSelected(r.box.id);setHistoryPage(1);setOperation(null);setRevision(v=>v+1)}}/>
    {labelId!==null&&<Suspense fallback={<Spin/>}><ShipmentLabel id={labelId} onClose={()=>setLabelId(null)}/></Suspense>}
    {originalDispatch!==null&&<Suspense fallback={<Spin/>}><OriginalDispatch kind="dispatch" id={originalDispatch} onDone={()=>setRevision(v=>v+1)} onClose={()=>setOriginalDispatch(null)}/></Suspense>}
    {editor&&<PackingEditor key={recoveryPlan?'recovered':'new'} orderId={orderId} dispatchId={dispatchId} busy={locked} onPost={post} onCancel={()=>setEditor(false)} initial={recoveryPlan}/>}
    {batch&&<Suspense fallback={<Spin/>}><ShipmentBatchPanel key={JSON.stringify([batch,batchIds])} kind={batch} ids={batchIds} orderId={orderId} dispatchId={dispatchId} busy={locked} onClose={()=>setBatch(null)} onPost={post}/></Suspense>}
    {collection&&<Suspense fallback={<Spin/>}><ShipmentCollectionPanel ids={batchIds} onClose={()=>setCollection(false)}/></Suspense>}
    <div className="ship-bulkbar"><div><small>MULTI-BOX WORKSPACE</small><strong>已选 {batchIds.length} / 20 箱</strong><span>跨页保留明确选择，处理同一订单与客户。</span></div><div><Button disabled={locked||!batchIds.length} onClick={()=>{setBatch('selected');setEditor(false);setOperation(null)}}>批量处理 / 拆箱重装</Button><Button disabled={locked||!batchIds.length} onClick={()=>setCollection(true)}>批量标签 / 导出</Button><Button disabled={busy||!batchIds.length} onClick={()=>{setBatchIds([]);setBatch(null)}}>清空选择</Button></div></div>
    <div className="ship-filter"><Input aria-label="查找包装箱或序列号" placeholder="箱号、序列号、客户或原单号" value={q} maxLength={120} onChange={e=>setQ(e.target.value)} onPressEnter={()=>{setPage(1);setQuery(q.trim());setRevision(x=>x+1)}}/><Select aria-label="包装箱状态" value={state} onChange={v=>{setState(v);setPage(1)}} options={[{value:'',label:'全部状态'},...Object.entries(boxStates).map(([value,label])=>({value,label}))]}/><Button onClick={()=>{setPage(1);setQuery(q.trim());setRevision(x=>x+1)}}>查找</Button></div>
    <div className="ship-layout"><aside aria-label="包装箱目录"><header><h3>包装箱 {rows?.total??'待核对'} 箱</h3></header>{listError?<Alert type="error" title={listError}/>:!rows?<Spin/>:rows.items.length?rows.items.map(b=><div className="ship-directory-row" key={b.id}><Checkbox aria-label={`选择包装箱 ${b.box_number}`} checked={batchIds.includes(b.id)} disabled={locked||!!batch||(!batchIds.includes(b.id)&&batchIds.length>=20)} onChange={e=>setBatchIds(v=>e.target.checked?[...v,b.id]:v.filter(i=>i!==b.id))}/><button className={selected===b.id?'selected':''} onClick={()=>{setSelected(b.id);setHistoryPage(1);setOperation(null)}} disabled={busy}><strong>{b.box_number}</strong><span>{b.recipient}</span><small>{b.dispatch_number} / {b.mode==='replacement'?'补发':'首次交付'}</small><span>{b.received_units} / {b.units} 件已签收</span><Tag>{boxStates[b.phase]}</Tag></button></div>):<Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="尚无明确装箱记录。请先核对原出库回执、订单关联和逐件放行资料。"/>}{!!rows?.total&&<Pagination simple current={page} pageSize={25} total={rows.total} showSizeChanger={false} onChange={setPage}/>}</aside>
    <section className="ship-detail" aria-label="包装箱逐件履历">{operation&&operation.box.id===selected&&<ShipmentActionForm key={`${operation.box.id}:${operation.action}`} box={d||operation.box} action={operation.action} busy={locked||!d} initial={operation.initial} onPost={post} onCancel={()=>setOperation(null)}/>}{selected?detailError?<Alert type="error" title={detailError}/>:!d?<Spin/>:<><header><div><small>{d.order_number} / 原出库行 #{d.dispatch_id}</small><h3>{d.box_number}</h3><p>{d.recipient} · {d.units} 件 · {d.mode==='replacement'?'补发包装箱':'首次交付'}</p></div><Tag color={d.phase==='delivered'?'success':d.phase==='shipped'?'processing':undefined}>{boxStates[d.phase]}</Tag></header>{!d.source_current&&d.phase!=='void'&&<Alert type="warning" title="当前原依据需处理" description={<><p>{d.source_problems.join('；')}</p><small>原交接/签收事实保持，继续封箱或交接须核对当前依据。</small></>}/>}
      <div className="ship-contents-status"><strong>{d.contents_difference.checked?(d.contents_difference.missing.length||d.contents_difference.unexpected.length?'实物差异待处理':'实物点验完整'):d.contents_required?'等待逐件实物点验':'尚未登记实物点验'}</strong>{d.contents_difference.checked&&<p>缺件 {d.contents_difference.missing.join(' / ')||'无'} · 错件 {d.contents_difference.unexpected.join(' / ')||'无'}</p>}{d.repacking.from.map(b=><Button key={b.id} size="small" onClick={()=>{setSelected(b.id);setOperation(null);setHistoryPage(1)}}>拆箱来源 {b.box_number}</Button>)}{d.repacking.into.map(b=><Button key={b.id} size="small" onClick={()=>{setSelected(b.id);setOperation(null);setHistoryPage(1)}}>重装去向 {b.box_number}</Button>)}</div>
      {d.shipment&&<div className="ship-waybill"><span>承运交接</span><strong>{d.shipment.fields.carrier}</strong><span>{d.shipment.fields.tracking_number}</span><small>{time(d.shipment.occurred_at)}</small></div>}
      <div className="ship-actions"><Button onClick={()=>setOriginalDispatch(d.dispatch_id)}>查看原出库单 #{d.dispatch_id}</Button><Button disabled={locked||d.phase==='void'||!d.source_current||!!d.contents_difference.missing.length||!!d.contents_difference.unexpected.length} onClick={()=>setLabelId(d.id)}>箱标签 / 打印</Button>{d.allowed_actions.map(a=><Button key={a} disabled={locked} onClick={()=>{setOperation({action:a,box:d});setEditor(false)}}>{shipmentActions[a]}</Button>)}</div>
      <div className="ship-units">{d.items.map(i=><article key={i.serial}><header><Link to={i.trace_href} onClick={onNavigate}>{i.serial}</Link><Tag color={i.state==='received'?'success':undefined}>{itemStates[i.state]}</Tag></header><p>{i.received_at?`${time(i.received_at)} / ${i.received_by}`:'尚无本件实际签收凭证'}</p>{i.origin_box_id&&<button onClick={()=>{setSelected(i.origin_box_id!);setOperation(null);setHistoryPage(1)}}>补发原件 {i.origin_serial} / 原箱 #{i.origin_box_id}</button>}{i.replacement&&<button onClick={()=>{setSelected(i.replacement!.box_id);setOperation(null);setHistoryPage(1)}}>查看补发单件 {i.replacement.serial} / 包装箱 #{i.replacement.box_id}</button>}</article>)}</div>
      {d.incidents.length>0&&<section className="ship-incidents"><h4>原单件异常与补发核对</h4>{d.incidents.map(i=><article key={i.id}><strong>#{i.id} / {i.serial}</strong><Tag>{{pending:'待独立核对',approved:'已核对补发',rejected:'已退回',revoked:'已撤回'}[i.state]}</Tag><p>{i.report.fields.reference} / {i.report.fields.evidence}</p>{i.approval&&<small>原独立核对动作 #{i.approval.id} / {time(i.approval.occurred_at)}</small>}</article>)}</section>}
      <section className="ship-history"><h4>完整交付履历</h4><article><strong>装箱登记</strong><span>{d.creator.username} / {time(d.created_at)}</span></article>{history.key!==historyKey?<Spin size="small"/>:history.error?<Alert type="warning" title={history.error}/>:history.items?.map(e=><article key={e.id}><strong>{shipmentActions[e.fields.action]}</strong><span>{e.actor_role.name} / {time(e.occurred_at)}</span><p>{e.fields.observed_serials?`实物观察：${e.fields.observed_serials.join('、')||'未见实物'}`:e.fields.serials.join('、')}{e.fields.incident_id?` / 原异常 #${e.fields.incident_id}`:''}</p><p>{e.fields.reference} / {e.fields.evidence}</p></article>)}{d.event_total>25&&<Pagination simple current={historyPage} pageSize={25} total={d.event_total} showSizeChanger={false} onChange={setHistoryPage}/>}</section><footer>{d.basis}<p>当前依据读取于 {time(d.checked_at)}。页面可见时每30秒更新，操作表单保留原核对版本。</p></footer>
    </>:<section className="ship-empty"><h3>先选原箱，再核对实际交付</h3><p>首次交付需已有独立发货关联、实际出库回执与逐件放行资料。补发需原异常、独立补发核对和新的出库回执。</p><Link to="/manufacturing?section=delivery" onClick={onNavigate}>核对原交付资料</Link></section>}</section></div>
  </section>
}

export function ShipmentDialog({onClose,...props}:Parameters<typeof ShipmentWorkbench>[0]&{onClose:()=>void}){
  return <Modal open title="装箱与逐件交付" width={1220} footer={null} onCancel={onClose} maskClosable={false}><ShipmentWorkbench {...props} onNavigate={onClose}/></Modal>
}
