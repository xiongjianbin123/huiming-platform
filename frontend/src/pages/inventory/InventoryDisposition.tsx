import {useEffect,useRef,useState} from 'react'
import {Alert,Button,Checkbox,Empty,Input,Modal,Pagination,Select,Spin,Tag} from 'antd'
import client from '../../api/client'
import {getUser} from '../../api/wmsAuthStorage'
import MaterialIssueQuality from '../production/MaterialIssueQuality'
import type {QualityCheck} from '../production/MaterialIssueQuality'
import {amountText,issueError,scaledAmount} from '../production/issueAmounts'
import {ledgerQuantity} from './ledgerDisplay'
import {newCreationKey} from './stockCreationJournal'
import {clearDisposition,dispositionPending,saveDisposition} from './dispositionJournal'
import type {PendingDisposition} from './dispositionJournal'
import '../production/MaterialIssueModal.css'
import './InventoryCorrection.css'

type Stock=Record<string,string|number|null>&{id:number;现有数量:string|null;可用库存:string|null;冻结数量:string|null}
type Actor={id:number;username:string;name:string}
type Request={counterparty?:string;logistics_reference?:string;operation:string;hold_id:number;origin_id:number|null;quantity:string;id:number;inventory_id:number;document_number:string;actor:Actor;occurred_at:string;inventory_before:Stock;inventory_proposed:Stock;reason:string;evidence:string;quality:QualityCheck}
type Event={received_quantity?:string;received_by?:string;receipt_reference?:string;id:number;action:string;actor:Actor;evidence:string;occurred_at:string;inventory_before?:Stock;inventory_after?:Stock;quality:QualityCheck}
type History={state:string;total:number;items:Event[];receipt:Event|null}
type Source={inventory:Stock|null;quality:QualityCheck|null;source_fingerprint:string;request_key:string;eligible:boolean;reasons:string[];basis:string;checked_at:string}
type Detail={in_transit:string|null;rework_outstanding:string|null;frozen_remaining:string|null;checked_at:string;request:Request;history:History;current:Source;request_key:string;expected_fingerprint:string;eligible:boolean;can_review:boolean;can_apply:boolean;reasons:string[];basis:string}
type Item=Omit<Request,'reason'|'evidence'|'quality'>&{state:string;event_count:number}
type Directory={items:Item[];total:number;page:number;page_size:number;scope:string;checked_at:string}
type Resolved={request:Request;history:History;event:Event|null}
const labels:Record<string,string>={pending:'待独立核对',approved:'已核对 · 待确认',rejected:'已驳回',void:'已作废',applied:'已处置',approve:'核对通过',withdraw:'撤回核对',reject:'驳回申请',apply:'确认账面处置',acknowledge:'对方签收'}
const time=(value:string)=>new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
function Balances({before,after,caption='原申请数量方案'}:{before:Stock;after:Stock;caption?:string}){
  return <section aria-label={caption}><p className="correction-caption">{caption}</p><div className="correction-balances">{['现有数量','可用库存','冻结数量'].map(field=>{
    const a=scaledAmount(before[field]),b=scaledAmount(after[field]),delta=a===null||b===null?null:b-a
    return <article key={field}><span>{field}</span><div><strong>{ledgerQuantity(before[field])}</strong><i>→</i><strong>{ledgerQuantity(after[field])}</strong></div><small>{delta===null?'原差值待核':`差 ${delta>0n?'+':''}${amountText(delta)}`} · {before.单位||'单位待核'}</small></article>
  })}</div></section>
}
function Receipt({value}:{value:Event}){
  return value.inventory_before&&value.inventory_after?<section className="correction-receipt"><header><strong>处置回执 #{value.id}</strong><Tag color="success">已处置</Tag></header><Balances before={value.inventory_before} after={value.inventory_after} caption="实际处置前后数量"/><p>{value.actor.name||value.actor.username} · {time(value.occurred_at)}（北京时间）</p><p>确认依据：{value.evidence}</p><MaterialIssueQuality value={value.quality} frozen selectedIds={[value.inventory_before.id]} operation="冻结处置"/></section>:null
}

export default function InventoryDisposition({sourceId,correctionId,onClose,onDone}:{sourceId?:number;correctionId?:number;onClose:()=>void;onDone:()=>void}){
  const [mode,setMode]=useState<'new'|'directory'>(sourceId?'new':'directory'),[source,setSource]=useState(sourceId),[selected,setSelected]=useState(correctionId),[page,setPage]=useState(1),[attempt,setAttempt]=useState(0)
  const [read,setRead]=useState<{key:string;source?:Source;detail?:Detail;directory?:Directory;error:string}>({key:'',error:''})
  const [number,setNumber]=useState(''),[quantity,setQuantity]=useState(''),[operation,setOperation]=useState('freeze'),[hold,setHold]=useState(''),[origin,setOrigin]=useState(''),[reason,setReason]=useState(''),[evidence,setEvidence]=useState(''),[checked,setChecked]=useState(false),[error,setError]=useState(''),[journalError,setJournalError]=useState('')
  const [counterparty,setCounterparty]=useState(''),[logisticsReference,setLogisticsReference]=useState(''),[receivedQuantity,setReceivedQuantity]=useState(''),[receivedBy,setReceivedBy]=useState(''),[receiptReference,setReceiptReference]=useState('')
  const [pending,setPending]=useState<PendingDisposition|null>(null),[submitting,setSubmitting]=useState(false),[resolved,setResolved]=useState<Resolved|null>(null),[absent,setAbsent]=useState(false),[definitive,setDefinitive]=useState(false),[stale,setStale]=useState(false)
  const busy=useRef(false),active=useRef(true),initialized=useRef(false),userId=useRef(getUser()?.id)
  const readKey=JSON.stringify([mode,source,selected,page,attempt])
  const snapshot=read.key===readKey?read:null,preview=snapshot?.source,detail=snapshot?.detail,list=snapshot?.directory
  useEffect(()=>{active.current=true;return()=>{active.current=false}},[])
  useEffect(()=>{
    try{
      const saved=dispositionPending(getUser()?.id);if(!saved)return
      setPending(saved);initialized.current=true;setCounterparty(String(saved.body.counterparty||''));setLogisticsReference(String(saved.body.logistics_reference||''));setReceivedQuantity(String(saved.body.received_quantity||''));setReceivedBy(String(saved.body.received_by||''));setReceiptReference(String(saved.body.receipt_reference||''))
      if(saved.kind==='create'){
        setMode('new');setSource(Number(saved.path.split('/')[3]));setNumber(String(saved.body.document_number));setQuantity(String(saved.body.quantity));setOperation(String(saved.body.operation));setHold(String(saved.body.hold_id));setOrigin(saved.body.origin_id?String(saved.body.origin_id):'');setReason(String(saved.body.reason));setEvidence(String(saved.body.evidence));setChecked(saved.body.unit_confirmed===true)
      }else{setMode('directory');setSelected(Number(saved.path.split('/')[4]));setEvidence(String(saved.body.evidence));setChecked(saved.body.unit_confirmed===true)}
      setError('上次处置请求仍需核对，请查询原结果或人工重试原请求。')
    }catch{setJournalError('本地待核对处置请求无法读取，保留原记录，暂不提交。')}
  },[])
  useEffect(()=>{
    const controller=new AbortController()
    const options={signal:controller.signal,timeout:15000,quietConnectionErrors:true}
    if(mode==='new'&&source){
      client.get<Source>(`/api/inventory/${source}/disposition-preview`,options).then(r=>{
        if(controller.signal.aborted)return
        setRead({key:readKey,source:r.data,error:''})
        if(!initialized.current){initialized.current=true}
      }).catch(e=>{if(!controller.signal.aborted)setRead({key:readKey,error:issueError(e.response?.data?.detail,'原库存依据暂未读取，旧依据已隐藏')})})
    }else{
      Promise.all([client.get<Directory>('/api/inventory/dispositions',{...options,params:{page,page_size:25}}),selected?client.get<Detail>(`/api/inventory/dispositions/${selected}`,options):Promise.resolve(null)])
        .then(([directory,result])=>{if(!controller.signal.aborted)setRead({key:readKey,directory:directory.data,detail:result?.data,error:''})})
        .catch(e=>{if(!controller.signal.aborted)setRead({key:readKey,error:issueError(e.response?.data?.detail,'处置目录或原单暂未读取，旧结果已隐藏')})})
    }
    return()=>controller.abort()
  },[mode,source,selected,page,attempt,readKey])
  const reload=()=>{if(submitting||pending)return;setError('');setResolved(null);setStale(false);setChecked(false);setAttempt(v=>v+1)}
  const lookup=async(command:PendingDisposition)=>{
    const r=await client.get<Resolved>(`/api/inventory/disposition-requests/${command.kind}/${command.request_key}`,{timeout:15000,quietConnectionErrors:true})
    clearDisposition(command,getUser()?.id)
    if(active.current){setResolved(r.data);setPending(null);setStale(false);setError('');setAbsent(false);setChecked(false);setEvidence('');setMode('directory');setSelected(r.data.request.id);setAttempt(v=>v+1);onDone()}
  }
  const recover=async(retry=false)=>{
    if(busy.current||!pending)return
    busy.current=true;setSubmitting(true);setError('')
    try{
      if(getUser()?.id!==userId.current)throw new Error('登录身份已经变化，请重新打开')
      if(retry)await client.post(pending.path,pending.body,{headers:{'X-HM-Actor-ID':pending.user_id},timeout:15000,quietConnectionErrors:true})
      await lookup(pending)
    }catch(e:unknown){
      const r=(e as {response?:{status?:number;data?:{detail?:unknown}}}).response
      if(active.current){setAbsent(!retry&&r?.status===404);if(retry&&r?.status===409)setDefinitive(true);setError(issueError(r?.data?.detail,e instanceof Error?e.message:'原结果仍未确认'))}
    }finally{busy.current=false;if(active.current)setSubmitting(false)}
  }
  const submit=async(action?:string)=>{
    if(busy.current||pending||journalError||stale||getUser()?.id!==userId.current)return
    let path:string,body:Record<string,unknown>,kind:'create'|'action'
    if(mode==='new'){
      if(!preview?.eligible||!number.trim()||!reason.trim()||!evidence.trim()||!checked)return
      kind='create';path=`/api/inventory/${source}/dispositions`;body={request_key:newCreationKey(),expected_fingerprint:preview.source_fingerprint,document_number:number.trim(),on_hand:hand,available,frozen:frozenAfter,quantity,operation,...(['supplier_return','rework_send','rework_receive'].includes(operation)?{counterparty:counterparty.trim(),logistics_reference:logisticsReference.trim()}:{}),hold_id:Number(hold),origin_id:origin?Number(origin):null,reason:reason.trim(),evidence:evidence.trim(),unit_confirmed:checked}
    }else{
      if(!detail||!action||evidence.trim().length<4)return
      kind='action';path=`/api/inventory/dispositions/${selected}/actions`;body={request_key:newCreationKey(),expected_fingerprint:detail.expected_fingerprint,action,evidence:evidence.trim(),unit_confirmed:checked,...(action==='acknowledge'?{received_quantity:receivedQuantity,received_by:receivedBy.trim(),receipt_reference:receiptReference.trim()}:{})}
    }
    const command:PendingDisposition={kind,path,body,request_key:String(body.request_key),user_id:userId.current!}
    try{saveDisposition(command,getUser()?.id)}catch(e){setJournalError(e instanceof Error?e.message:'原请求未能保存');return}
    busy.current=true;setSubmitting(true);setPending(command);setResolved(null);setError('');setDefinitive(false);setAbsent(false)
    try{await client.post(path,body,{headers:{'X-HM-Actor-ID':command.user_id},timeout:15000,quietConnectionErrors:true});await lookup(command)}catch(e:unknown){
      const r=(e as {response?:{status?:number;data?:{detail?:unknown}}}).response
      if(active.current){
        if(r?.status===422||r?.status===403){try{clearDisposition(command,getUser()?.id);setPending(null);setStale(r.status===403)}catch{setJournalError('请求未能清理，请保留并核对')}}
        if(r?.status===409)setDefinitive(true)
        setError(!r||(r.status??500)>=500?'提交结果未确认，输入和原请求保留；没有自动重试。':issueError(r.data?.detail,'操作未完成，请核对原结果'))
      }
    }finally{busy.current=false;if(active.current)setSubmitting(false)}
  }
  const prepare=()=>{
    if(!pending||!absent||!definitive||submitting)return
    try{clearDisposition(pending,getUser()?.id);setPending(null);setAbsent(false);setDefinitive(false);setChecked(false);setError('原请求未登记，重新读取最新依据；原输入保留。');setAttempt(v=>v+1)}catch{setJournalError('原请求未能核对清理，未准备新提交')}
  }
  const locked=submitting||!!pending||!!journalError
  const before=preview?.inventory,q=scaledAmount(quantity),h=scaledAmount(before?.现有数量),a=scaledAmount(before?.可用库存),f=scaledAmount(before?.冻结数量)
  const next=h!==null&&a!==null&&f!==null&&q!==null?{h:['scrap','supplier_return','rework_send'].includes(operation)?h-q:operation==='rework_receive'?h+q:h,a:operation==='freeze'?a-q:operation==='release'?a+q:a,f:['freeze','rework_receive'].includes(operation)?f+q:f-q}:null
  const amountsValid=!!next&&q!==null&&q>0n&&next.h>=0n&&next.a>=0n&&next.f>=0n&&next.a+next.f<=next.h
  const amountsChanged=amountsValid&&Number(hold)>0&&(operation==='freeze'||Number(origin)>0)
  const hand=next?amountText(next.h):'',available=next?amountText(next.a):'',frozenAfter=next?amountText(next.f):''
  const proposal=before&&next?{...before,现有数量:hand,可用库存:available,冻结数量:frozenAfter}:null
  const selectedHold=preview?.quality?.positions.find(x=>x.inventory_id===source)?.holds.find(x=>String(x.id)===hold)
  const workflowReady=!!selectedHold&&selectedHold.history_readable&&(['freeze','rework_receive'].includes(operation)?selectedHold.status!=='closed':selectedHold.status==='closed')
  const prepareDisposition=(op:string)=>{if(!detail)return;setSource(detail.request.inventory_id);setHold(op==='rework_receive'?'':String(detail.request.hold_id));setCounterparty(detail.request.counterparty||'');setLogisticsReference('');setOrigin(String(detail.request.id));setOperation(op);setQuantity('');setNumber('');setReason('');setEvidence('');setChecked(false);setResolved(null);setMode('new')}
  const holdOptions=preview?.quality?.positions.find(x=>x.inventory_id===source)?.holds.filter(x=>x.association==='exact_erp').map(x=>({value:String(x.id),label:`隔离 #${x.id} · ${x.title} · ${x.status==='closed'?'已关闭':'未关闭'}`}))||[]
  return <Modal open title="冻结库存处置台" width={1060} footer={null} keyboard={!submitting} onCancel={()=>{if(!submitting)onClose()}} closable={!submitting} maskClosable={false} className="material-issue-modal correction-modal"><div className="material-issue correction">
    <header><div><span className="correction-eyebrow">原位置 · 独立核对 · 处置回执</span><h2>{mode==='new'?'核对这一次数量变化':'每次处置都有来处'}</h2><p>核对隔离依据，明确冻结去向，逐笔保留数量回执。</p></div><div className="material-issue-actions"><Button disabled={locked} onClick={()=>{setMode('directory');setSelected(undefined);setResolved(null);setPage(1)}}>处置目录</Button><Button disabled={locked} onClick={reload}>重新读取</Button></div></header>
    {journalError&&<Alert type="error" title="原请求需要核对" description={journalError}/>}{error&&<Alert type="warning" title="操作需要核对" description={error}/>}
    {pending&&<aside className="correction-pending"><strong>待核对{pending.kind==='create'?'申请':'动作'} · {pending.request_key}</strong><p>已保留原输入。查询只读结果；人工重试始终使用原编号和原内容。下方仅为读取依据回看，当前请求结果以查询为准。</p><div className="material-issue-actions"><Button onClick={()=>void recover()} disabled={submitting}>查询原请求结果</Button><Button onClick={()=>void recover(true)} disabled={submitting}>重试原请求</Button>{absent&&definitive&&<Button onClick={prepare}>重新核对后准备</Button>}</div></aside>}
    {resolved&&<Alert type="success" title={`原请求已核对 · ${resolved.request.document_number} · ${labels[resolved.history.state]}`} description={`申请 #${resolved.request.id} · ${resolved.history.total} 次后续操作${resolved.history.receipt?' · 处置回执已保存':' · 本动作未直接更改库存'}`}/>}
    {snapshot?.error?<Alert type="error" title="当前依据未能读取" description={snapshot.error}/>:!snapshot?<div className="material-issue-loading"><Spin/><p>正在核对原库存、隔离与处置履历…</p></div>:mode==='new'&&preview?.inventory?<>
      <aside className="material-issue-basis"><strong>原ERP库存 #{preview.inventory.id} · {preview.inventory.物料编码}</strong><p>{preview.inventory.物料名称} · {preview.inventory.仓库名称||preview.inventory.仓库编码} / {preview.inventory.库位||'原库位未登记'} · 单位 {preview.inventory.单位||'待核'}</p><small>当前依据读取于 {time(preview.checked_at)}（北京时间）</small></aside>
      {preview.reasons.length>0&&<Alert type="warning" title="当前位置不可直接处置" description={preview.reasons.join('；')}/>}
      <div className="correction-form"><label>实际处置单号<Input aria-label="实际处置单号" value={number} onChange={e=>setNumber(e.target.value)} disabled={locked} maxLength={100}/></label><label>处置方向<Select aria-label="处置方向" value={operation} onChange={v=>{setOperation(v);setChecked(false);if(v==='freeze')setOrigin('')}} disabled={locked} options={[{value:'freeze',label:'登记冻结'},{value:'release',label:'部分或全部解冻'},{value:'scrap',label:'冻结物料报废'},{value:'supplier_return',label:'退供发出'},{value:'rework_send',label:'返工发出'},{value:'rework_receive',label:'返工回收 · 冻结待复检'}]}/></label><label>关联物料隔离单<Select aria-label="关联物料隔离单" value={hold||undefined} onChange={setHold} disabled={locked} options={holdOptions} placeholder="选择明确关联的隔离单"/></label><label>本次处置数量<Input aria-label="本次处置数量" value={quantity} onChange={e=>setQuantity(e.target.value)} disabled={locked} inputMode="decimal"/></label>{operation!=='freeze'&&<label>原处置申请 ID<Input aria-label="原处置申请 ID" value={origin} onChange={e=>setOrigin(e.target.value)} disabled={locked} inputMode="numeric" placeholder="返工回收引用原返工发出 ID；其他引用冻结 ID"/></label>}{['supplier_return','rework_send','rework_receive'].includes(operation)&&<><label>往来单位<Input aria-label="往来单位" value={counterparty} onChange={e=>setCounterparty(e.target.value)} disabled={locked}/></label><label>物流凭证号<Input aria-label="物流凭证号" value={logisticsReference} onChange={e=>setLogisticsReference(e.target.value)} disabled={locked}/></label></>}<label>处置原因<Input.TextArea aria-label="处置原因" value={reason} onChange={e=>setReason(e.target.value)} disabled={locked} rows={2} maxLength={2000}/></label><label>检验报告及处置依据<Input.TextArea aria-label="检验报告及处置依据" value={evidence} onChange={e=>setEvidence(e.target.value)} disabled={locked} rows={3} maxLength={4000}/></label></div>
      {hold&&!workflowReady&&<Alert type="warning" title="隔离状态暂不允许本次处置" description="冻结与返工回收需未关闭隔离单，回收必须使用新的复检隔离单；解冻、报废、退供和返工发出需先完成独立核验。"/>}{proposal&&<Balances before={preview.inventory} after={proposal} caption="拟处置数量 · 申请不改账"/>}<details className="correction-basis"><summary>核对范围与账簿口径</summary><p>{preview.basis}</p></details><MaterialIssueQuality value={preview.quality} operation="冻结处置" compact/>
      <Checkbox checked={checked} disabled={locked} onChange={e=>setChecked(e.target.checked)}>已核对原位置、单位、隔离报告和本次处置数量。</Checkbox><div className="material-issue-actions"><Button type="primary" aria-label="提交处置申请" aria-busy={submitting} loading={submitting} disabled={locked||stale||!preview.eligible||!amountsValid||!amountsChanged||!workflowReady||(['supplier_return','rework_send','rework_receive'].includes(operation)&&(counterparty.trim().length<2||logisticsReference.trim().length<2))||!checked||number.trim().length<2||reason.trim().length<4||evidence.trim().length<4} onClick={()=>void submit()}>提交处置申请</Button></div>
    </>:<div className="correction-layout"><section className="correction-directory"><h3>{list?.scope||'处置申请目录'}</h3><small>共 {list?.total??0} 项，25项/页 · 核对不改变库存</small>{!!list?.total&&<Pagination simple current={list.page} total={list.total} pageSize={25} showSizeChanger={false} onChange={p=>{setPage(p);setResolved(null)}}/>}{list?.items.map(item=><button key={item.id} disabled={locked} className={selected===item.id?'selected':''} onClick={()=>{setSelected(item.id);setEvidence('');setChecked(false);setResolved(null);setStale(false)}}><div><strong>{item.document_number}</strong><Tag color={item.state==='applied'?'success':item.state==='pending'?'warning':'default'}>{labels[item.state]}</Tag></div><p>{({freeze:"冻结",release:"解冻",scrap:"报废",supplier_return:"退供发出",rework_send:"返工发出",rework_receive:"返工回收"} as Record<string,string>)[item.operation]} · {item.quantity} {item.inventory_before.单位}</p><p>{item.inventory_before.物料编码} · 原库存 #{item.inventory_id}</p><small>{item.actor.name||item.actor.username} · {time(item.occurred_at)}</small></button>)}{!list?.items.length&&<Empty description="尚无处置申请，可从原库存行发起；申请不会改变库存。"/>}</section><section className="correction-detail">{detail?<>
      <header><div><h3>{detail.request.document_number}</h3><p>申请 #{detail.request.id} · 原库存 #{detail.request.inventory_id}</p><p>{detail.request.inventory_before.物料编码} · {detail.request.inventory_before.仓库名称||detail.request.inventory_before.仓库编码} / {detail.request.inventory_before.库位||'原库位未登记'} · {detail.request.inventory_before.单位}</p><small>依据读取于 {time(detail.checked_at)}（北京时间）</small></div><Tag color={detail.history.state==='applied'?'success':['pending','approved'].includes(detail.history.state)?'warning':'default'}>{pending?'读取时状态 · ':''}{labels[detail.history.state]}</Tag></header>{['void','rejected'].includes(detail.history.state)&&<Alert type="info" title="原申请保留，本单没有确认处置" description="下方是原数量方案回看；实际库存没有按该方案改变。"/>}{!detail.history.receipt&&<Balances before={detail.request.inventory_before} after={detail.request.inventory_proposed}/>}<p className="correction-basis">原申请人 {detail.request.actor.name||detail.request.actor.username} · {time(detail.request.occurred_at)}</p><p>处置方向：{({freeze:"登记冻结",release:"解冻",scrap:"报废",supplier_return:"退供发出",rework_send:"返工发出",rework_receive:"返工回收 · 冻结待复检"} as Record<string,string>)[detail.request.operation]} · 数量 {detail.request.quantity} · 隔离 #{detail.request.hold_id}{detail.request.origin_id?` · 原处置申请 #${detail.request.origin_id}`:""}</p><p>处置原因：{detail.request.reason}</p>{detail.request.counterparty&&<p>往来单位：{detail.request.counterparty} · 物流凭证：{detail.request.logistics_reference}</p>}<p>原申请依据：{detail.request.evidence}</p><details className="correction-basis"><summary>核对范围与账簿口径</summary><p>{detail.basis}</p></details>
      {detail.history.receipt?<><Receipt value={detail.history.receipt}/>{detail.frozen_remaining!=null&&<aside className="correction-pending"><strong>本笔冻结尚未处置 {ledgerQuantity(detail.frozen_remaining)} {detail.request.inventory_before.单位}</strong><p>后续申请自动引用冻结申请 #{detail.request.id}；提交前仍需核对当前库存及隔离结论。</p><div className="material-issue-actions"><Button disabled={locked||scaledAmount(detail.frozen_remaining)===0n} onClick={()=>prepareDisposition('release')}>从本笔冻结申请解冻</Button><Button disabled={locked||scaledAmount(detail.frozen_remaining)===0n} onClick={()=>prepareDisposition('scrap')}>从本笔冻结申请报废</Button>{(['supplier_return','rework_send'] as const).map(op=><Button key={op} disabled={locked||scaledAmount(detail.frozen_remaining)===0n} onClick={()=>prepareDisposition(op)}>{op==='supplier_return'?'退供发出':'返工发出'}</Button>)}</div></aside>}</>:<>
        {detail.reasons.length>0&&<Alert type="warning" title="当前确认条件待核对" description={detail.reasons.join('；')}/>}
        <MaterialIssueQuality value={detail.current.quality} operation="冻结处置" compact/>
        {['pending','approved'].includes(detail.history.state)&&<><label className="correction-action-evidence">本次操作依据<Input.TextArea aria-label="本次操作依据" value={evidence} onChange={e=>setEvidence(e.target.value)} disabled={locked} rows={3} maxLength={4000}/></label><Checkbox checked={checked} disabled={locked} onChange={e=>setChecked(e.target.checked)}>已核对原位置、单位和处置前后数量。</Checkbox><div className="material-issue-actions">
          {detail.can_review&&detail.history.state==='pending'&&<><Button type="primary" disabled={locked||stale||!detail.eligible||!checked||evidence.trim().length<4} onClick={()=>void submit('approve')}>核对通过</Button><Button danger disabled={locked||stale||evidence.trim().length<4} onClick={()=>void submit('reject')}>驳回申请</Button></>}
          {detail.can_review&&detail.history.state==='approved'&&<Button disabled={locked||stale||evidence.trim().length<4} onClick={()=>void submit('withdraw')}>撤回核对</Button>}
          {detail.can_apply&&detail.history.state==='approved'&&<Button type="primary" aria-label="确认账面处置" aria-busy={submitting} loading={submitting} disabled={locked||stale||!detail.eligible||!checked||evidence.trim().length<4} onClick={()=>void submit('apply')}>确认账面处置</Button>}
          {detail.can_apply&&<Button danger disabled={locked||stale||evidence.trim().length<4} onClick={()=>void submit('void')}>作废申请</Button>}
        </div>{!detail.can_review&&detail.history.state==='pending'&&<p className="correction-basis">等待另一名有效管理员独立核对；申请人不能核对自己的申请。</p>}</>}
      </>}
      {detail.in_transit!=null&&<aside className="correction-pending"><strong>在途待签收 {ledgerQuantity(detail.in_transit)} {detail.request.inventory_before.单位}</strong>{detail.rework_outstanding!=null&&<p>返工尚未回收 {ledgerQuantity(detail.rework_outstanding)} {detail.request.inventory_before.单位} · 回收后冻结，等待复检</p>}{detail.request.operation==='rework_send'&&<Button disabled={locked||scaledAmount(detail.rework_outstanding)===0n} onClick={()=>prepareDisposition('rework_receive')}>登记返工回收</Button>}{detail.can_review&&(scaledAmount(detail.in_transit)??0n)>0n&&<><div className="correction-form"><label>本次签收数量<Input aria-label="本次签收数量" value={receivedQuantity} onChange={e=>setReceivedQuantity(e.target.value)} disabled={locked}/></label><label>实际签收人<Input aria-label="实际签收人" value={receivedBy} onChange={e=>setReceivedBy(e.target.value)} disabled={locked}/></label><label>签收凭证号<Input aria-label="签收凭证号" value={receiptReference} onChange={e=>setReceiptReference(e.target.value)} disabled={locked}/></label><label>本次签收依据<Input.TextArea aria-label="本次签收依据" value={evidence} onChange={e=>setEvidence(e.target.value)} disabled={locked}/></label></div><Checkbox checked={checked} disabled={locked} onChange={e=>setChecked(e.target.checked)}>已独立核对对方签收凭证、数量和单位；签收不重复扣库存。</Checkbox><Button type="primary" disabled={locked||stale||!checked||(scaledAmount(receivedQuantity)??0n)<=0n||(scaledAmount(receivedQuantity)??0n)>(scaledAmount(detail.in_transit)??0n)||receivedBy.trim().length<2||receiptReference.trim().length<2||evidence.trim().length<4} onClick={()=>void submit('acknowledge')}>登记对方签收</Button></>}</aside>}
      <details className="material-issue-history" open><summary>完整履历 · 创建申请 + {detail.history.total} 次后续操作</summary><div><strong>建立申请</strong><span>{detail.request.actor.name||detail.request.actor.username} · {time(detail.request.occurred_at)}</span><p>{detail.request.evidence}</p></div>{detail.history.items.map(item=><div key={item.id}><strong>#{item.id} {labels[item.action]||'作废申请'}</strong><span>{item.actor.name||item.actor.username} · {time(item.occurred_at)}</span><p>{item.evidence}</p>{item.received_quantity&&<p>签收 {item.received_quantity} · {item.received_by} · 凭证 {item.receipt_reference}</p>}</div>)}</details>
    </>:<aside className="correction-guide"><span>原库存 · 有据可查</span><h3>四步完成一次处置</h3><ol><li><strong>选择原位置</strong><p>返回即时库存，从对应记录的“冻结处置”进入。</p></li><li><strong>登记处置与依据</strong><p>填写实际单号和数量方案，确认单位；申请不改账。</p></li><li><strong>另一管理员核对</strong><p>核对人读取同一原版本与依据，申请人不能自审。</p></li><li><strong>原申请人明确确认</strong><p>再次检查来源与隔离，保存前后数量回执。</p></li></ol></aside>}</section></div>}
  </div></Modal>
}
