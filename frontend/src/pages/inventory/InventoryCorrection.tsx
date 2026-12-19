import {useEffect,useRef,useState} from 'react'
import {Alert,Button,Checkbox,Empty,Input,Modal,Pagination,Spin,Tag} from 'antd'
import client from '../../api/client'
import {getUser} from '../../api/wmsAuthStorage'
import MaterialIssueQuality from '../production/MaterialIssueQuality'
import type {QualityCheck} from '../production/MaterialIssueQuality'
import {amountText,issueError,scaledAmount} from '../production/issueAmounts'
import {ledgerQuantity} from './ledgerDisplay'
import {newCreationKey} from './stockCreationJournal'
import {clearCorrection,correctionPending,saveCorrection} from './correctionJournal'
import type {PendingCorrection} from './correctionJournal'
import '../production/MaterialIssueModal.css'
import './InventoryCorrection.css'

type Stock=Record<string,string|number|null>&{id:number;现有数量:string|null;可用库存:string|null;冻结数量:string|null}
type Actor={id:number;username:string;name:string}
type Request={id:number;inventory_id:number;document_number:string;actor:Actor;occurred_at:string;inventory_before:Stock;inventory_proposed:Stock;reason:string;evidence:string;quality:QualityCheck}
type Event={id:number;action:string;actor:Actor;evidence:string;occurred_at:string;inventory_before?:Stock;inventory_after?:Stock;quality:QualityCheck}
type History={state:string;total:number;items:Event[];receipt:Event|null}
type Source={inventory:Stock|null;quality:QualityCheck|null;source_fingerprint:string;request_key:string;eligible:boolean;reasons:string[];basis:string;checked_at:string}
type Detail={checked_at:string;request:Request;history:History;current:Source;request_key:string;expected_fingerprint:string;eligible:boolean;can_review:boolean;can_apply:boolean;reasons:string[];basis:string}
type Item=Omit<Request,'reason'|'evidence'|'quality'>&{state:string;event_count:number}
type Directory={items:Item[];total:number;page:number;page_size:number;scope:string;checked_at:string}
type Resolved={request:Request;history:History;event:Event|null}
const labels:Record<string,string>={pending:'待独立核对',approved:'已核对 · 待确认',rejected:'已驳回',void:'已作废',applied:'已更正',approve:'核对通过',withdraw:'撤回核对',reject:'驳回申请',apply:'确认账面更正'}
const time=(value:string)=>new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
function Balances({before,after,caption='原申请数量方案'}:{before:Stock;after:Stock;caption?:string}){
  return <section aria-label={caption}><p className="correction-caption">{caption}</p><div className="correction-balances">{['现有数量','可用库存','冻结数量'].map(field=>{
    const a=scaledAmount(before[field]),b=scaledAmount(after[field]),delta=a===null||b===null?null:b-a
    return <article key={field}><span>{field}</span><div><strong>{ledgerQuantity(before[field])}</strong><i>→</i><strong>{ledgerQuantity(after[field])}</strong></div><small>{field==='冻结数量'?'保留原冻结':delta===null?'原差值待核':`差 ${delta>0n?'+':''}${amountText(delta)}`} · {before.单位||'单位待核'}</small></article>
  })}</div></section>
}
function Receipt({value}:{value:Event}){
  return value.inventory_before&&value.inventory_after?<section className="correction-receipt"><header><strong>更正回执 #{value.id}</strong><Tag color="success">已更正</Tag></header><Balances before={value.inventory_before} after={value.inventory_after} caption="实际更正前后数量"/><p>{value.actor.name||value.actor.username} · {time(value.occurred_at)}（北京时间）</p><p>确认依据：{value.evidence}</p><MaterialIssueQuality value={value.quality} frozen selectedIds={[value.inventory_before.id]} operation="库存更正"/></section>:null
}

export default function InventoryCorrection({sourceId,correctionId,onClose,onDone}:{sourceId?:number;correctionId?:number;onClose:()=>void;onDone:()=>void}){
  const [mode,setMode]=useState<'new'|'directory'>(sourceId?'new':'directory'),[source,setSource]=useState(sourceId),[selected,setSelected]=useState(correctionId),[page,setPage]=useState(1),[attempt,setAttempt]=useState(0)
  const [read,setRead]=useState<{key:string;source?:Source;detail?:Detail;directory?:Directory;error:string}>({key:'',error:''})
  const [number,setNumber]=useState(''),[hand,setHand]=useState(''),[available,setAvailable]=useState(''),[reason,setReason]=useState(''),[evidence,setEvidence]=useState(''),[checked,setChecked]=useState(false),[error,setError]=useState(''),[journalError,setJournalError]=useState('')
  const [pending,setPending]=useState<PendingCorrection|null>(null),[submitting,setSubmitting]=useState(false),[resolved,setResolved]=useState<Resolved|null>(null),[absent,setAbsent]=useState(false),[definitive,setDefinitive]=useState(false),[stale,setStale]=useState(false)
  const busy=useRef(false),active=useRef(true),initialized=useRef(false),userId=useRef(getUser()?.id)
  const readKey=JSON.stringify([mode,source,selected,page,attempt])
  const snapshot=read.key===readKey?read:null,preview=snapshot?.source,detail=snapshot?.detail,list=snapshot?.directory
  useEffect(()=>{active.current=true;return()=>{active.current=false}},[])
  useEffect(()=>{
    try{
      const saved=correctionPending(getUser()?.id);if(!saved)return
      setPending(saved);initialized.current=true
      if(saved.kind==='create'){
        setMode('new');setSource(Number(saved.path.split('/')[3]));setNumber(String(saved.body.document_number));setHand(String(saved.body.on_hand));setAvailable(String(saved.body.available));setReason(String(saved.body.reason));setEvidence(String(saved.body.evidence));setChecked(saved.body.unit_confirmed===true)
      }else{setMode('directory');setSelected(Number(saved.path.split('/')[4]));setEvidence(String(saved.body.evidence));setChecked(saved.body.unit_confirmed===true)}
      setError('上次更正请求仍需核对，请查询原结果或人工重试原请求。')
    }catch{setJournalError('本地待核对更正请求无法读取，保留原记录，暂不提交。')}
  },[])
  useEffect(()=>{
    const controller=new AbortController()
    const options={signal:controller.signal,timeout:15000,quietConnectionErrors:true}
    if(mode==='new'&&source){
      client.get<Source>(`/api/inventory/${source}/correction-preview`,options).then(r=>{
        if(controller.signal.aborted)return
        setRead({key:readKey,source:r.data,error:''})
        if(!initialized.current){setHand(r.data.inventory?.现有数量??'');setAvailable(r.data.inventory?.可用库存??'');initialized.current=true}
      }).catch(e=>{if(!controller.signal.aborted)setRead({key:readKey,error:issueError(e.response?.data?.detail,'原库存依据暂未读取，旧依据已隐藏')})})
    }else{
      Promise.all([client.get<Directory>('/api/inventory/corrections',{...options,params:{page,page_size:25}}),selected?client.get<Detail>(`/api/inventory/corrections/${selected}`,options):Promise.resolve(null)])
        .then(([directory,result])=>{if(!controller.signal.aborted)setRead({key:readKey,directory:directory.data,detail:result?.data,error:''})})
        .catch(e=>{if(!controller.signal.aborted)setRead({key:readKey,error:issueError(e.response?.data?.detail,'更正目录或原单暂未读取，旧结果已隐藏')})})
    }
    return()=>controller.abort()
  },[mode,source,selected,page,attempt,readKey])
  const reload=()=>{if(submitting||pending)return;setError('');setStale(false);setChecked(false);setAttempt(v=>v+1)}
  const lookup=async(command:PendingCorrection)=>{
    const r=await client.get<Resolved>(`/api/inventory/correction-requests/${command.kind}/${command.request_key}`,{timeout:15000,quietConnectionErrors:true})
    clearCorrection(command,getUser()?.id)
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
      kind='create';path=`/api/inventory/${source}/corrections`;body={request_key:newCreationKey(),expected_fingerprint:preview.source_fingerprint,document_number:number.trim(),on_hand:hand,available,reason:reason.trim(),evidence:evidence.trim(),unit_confirmed:checked}
    }else{
      if(!detail||!action||evidence.trim().length<4)return
      kind='action';path=`/api/inventory/corrections/${selected}/actions`;body={request_key:newCreationKey(),expected_fingerprint:detail.expected_fingerprint,action,evidence:evidence.trim(),unit_confirmed:checked}
    }
    const command:PendingCorrection={kind,path,body,request_key:String(body.request_key),user_id:userId.current!}
    try{saveCorrection(command,getUser()?.id)}catch(e){setJournalError(e instanceof Error?e.message:'原请求未能保存');return}
    busy.current=true;setSubmitting(true);setPending(command);setResolved(null);setError('');setDefinitive(false);setAbsent(false)
    try{await client.post(path,body,{headers:{'X-HM-Actor-ID':command.user_id},timeout:15000,quietConnectionErrors:true});await lookup(command)}catch(e:unknown){
      const r=(e as {response?:{status?:number;data?:{detail?:unknown}}}).response
      if(active.current){
        if(r?.status===422||r?.status===403){try{clearCorrection(command,getUser()?.id);setPending(null);setStale(r.status===403)}catch{setJournalError('请求未能清理，请保留并核对')}}
        if(r?.status===409)setDefinitive(true)
        setError(!r||(r.status??500)>=500?'提交结果未确认，输入和原请求保留；没有自动重试。':issueError(r.data?.detail,'操作未完成，请核对原结果'))
      }
    }finally{busy.current=false;if(active.current)setSubmitting(false)}
  }
  const prepare=()=>{
    if(!pending||!absent||!definitive||submitting)return
    try{clearCorrection(pending,getUser()?.id);setPending(null);setAbsent(false);setDefinitive(false);setChecked(false);setError('原请求未登记，重新读取最新依据；原输入保留。');setAttempt(v=>v+1)}catch{setJournalError('原请求未能核对清理，未准备新提交')}
  }
  const locked=submitting||!!pending||!!journalError
  const inputHand=scaledAmount(hand),inputAvailable=scaledAmount(available),frozen=scaledAmount(preview?.inventory?.冻结数量)
  const amountsValid=inputHand!==null&&inputAvailable!==null&&frozen!==null&&inputHand>=frozen&&inputAvailable<=inputHand-frozen
  const amountsChanged=inputHand!==scaledAmount(preview?.inventory?.现有数量)||inputAvailable!==scaledAmount(preview?.inventory?.可用库存)
  const proposal=preview?.inventory?{...preview.inventory,现有数量:hand,可用库存:available}:null
  return <Modal open title="库存更正工作台" width={1060} footer={null} keyboard={!submitting} onCancel={()=>{if(!submitting)onClose()}} closable={!submitting} maskClosable={false} className="material-issue-modal correction-modal"><div className="material-issue correction">
    <header><div><span className="correction-eyebrow">原位置 · 独立核对 · 更正回执</span><h2>{mode==='new'?'核对这一次数量变化':'每次更正都有来处'}</h2><p>更正账面数量，保留原单和冻结；不代替质量放行。</p></div><div className="material-issue-actions"><Button disabled={locked} onClick={()=>{setMode('directory');setSelected(undefined);setResolved(null);setPage(1)}}>更正目录</Button><Button disabled={locked} onClick={reload}>重新读取</Button></div></header>
    {journalError&&<Alert type="error" title="原请求需要核对" description={journalError}/>}{error&&<Alert type="warning" title="操作需要核对" description={error}/>}
    {pending&&<aside className="correction-pending"><strong>待核对{pending.kind==='create'?'申请':'动作'} · {pending.request_key}</strong><p>已保留原输入。查询只读结果；人工重试始终使用原编号和原内容。下方仅为读取依据回看，当前请求结果以查询为准。</p><div className="material-issue-actions"><Button onClick={()=>void recover()} disabled={submitting}>查询原请求结果</Button><Button onClick={()=>void recover(true)} disabled={submitting}>重试原请求</Button>{absent&&definitive&&<Button onClick={prepare}>重新核对后准备</Button>}</div></aside>}
    {resolved&&<Alert type="success" title={`原请求已核对 · ${resolved.request.document_number} · ${labels[resolved.history.state]}`} description={`申请 #${resolved.request.id} · ${resolved.history.total} 次后续操作${resolved.history.receipt?' · 更正回执已保存':' · 本动作未直接更改库存'}`}/>}
    {snapshot?.error?<Alert type="error" title="当前依据未能读取" description={snapshot.error}/>:!snapshot?<div className="material-issue-loading"><Spin/><p>正在核对原库存、隔离与更正履历…</p></div>:mode==='new'&&preview?.inventory?<>
      <aside className="material-issue-basis"><strong>原ERP库存 #{preview.inventory.id} · {preview.inventory.物料编码}</strong><p>{preview.inventory.物料名称} · {preview.inventory.仓库名称||preview.inventory.仓库编码} / {preview.inventory.库位||'原库位未登记'} · 单位 {preview.inventory.单位||'待核'}</p><small>当前依据读取于 {time(preview.checked_at)}（北京时间）</small></aside>
      {preview.reasons.length>0&&<Alert type="warning" title="当前位置不可直接更正" description={preview.reasons.join('；')}/>}
      <div className="correction-form"><label>实际更正单号<Input aria-label="实际更正单号" value={number} onChange={e=>setNumber(e.target.value)} disabled={locked} maxLength={100}/></label><label>更正后现有数量<Input aria-label="更正后现有数量" value={hand} onChange={e=>setHand(e.target.value)} disabled={locked} inputMode="decimal"/></label><label>更正后可用库存<Input aria-label="更正后可用库存" value={available} onChange={e=>setAvailable(e.target.value)} disabled={locked} inputMode="decimal"/></label><label>差异原因<Input.TextArea aria-label="差异原因" value={reason} onChange={e=>setReason(e.target.value)} disabled={locked} rows={2} maxLength={2000}/></label><label>原盘点或调查依据<Input.TextArea aria-label="原盘点或调查依据" value={evidence} onChange={e=>setEvidence(e.target.value)} disabled={locked} rows={3} maxLength={4000}/></label></div>
      {proposal&&<Balances before={preview.inventory} after={proposal} caption="拟更正数量 · 申请不改账"/>}<details className="correction-basis"><summary>核对范围与账簿口径</summary><p>{preview.basis}</p></details><MaterialIssueQuality value={preview.quality} operation="库存更正" compact/>
      <Checkbox checked={checked} disabled={locked} onChange={e=>setChecked(e.target.checked)}>已核对原位置、单位和更正依据；冻结及原入出库单保持。</Checkbox><div className="material-issue-actions"><Button type="primary" aria-label="提交更正申请" aria-busy={submitting} loading={submitting} disabled={locked||stale||!preview.eligible||!amountsValid||!amountsChanged||!checked||number.trim().length<2||reason.trim().length<4||evidence.trim().length<4} onClick={()=>void submit()}>提交更正申请</Button></div>
    </>:<div className="correction-layout"><section className="correction-directory"><h3>{list?.scope||'更正申请目录'}</h3><small>共 {list?.total??0} 项，25项/页 · 核对不改变库存</small>{!!list?.total&&<Pagination simple current={list.page} total={list.total} pageSize={25} showSizeChanger={false} onChange={p=>{setPage(p);setResolved(null)}}/>}{list?.items.map(item=><button key={item.id} disabled={locked} className={selected===item.id?'selected':''} onClick={()=>{setSelected(item.id);setEvidence('');setChecked(false);setResolved(null);setStale(false)}}><div><strong>{item.document_number}</strong><Tag color={item.state==='applied'?'success':item.state==='pending'?'warning':'default'}>{labels[item.state]}</Tag></div><p>{item.inventory_before.物料编码} · 原库存 #{item.inventory_id}</p><small>{item.actor.name||item.actor.username} · {time(item.occurred_at)}</small></button>)}{!list?.items.length&&<Empty description="尚无更正申请，可从原库存行发起；申请不会改变库存。"/>}</section><section className="correction-detail">{detail?<>
      <header><div><h3>{detail.request.document_number}</h3><p>申请 #{detail.request.id} · 原库存 #{detail.request.inventory_id}</p><p>{detail.request.inventory_before.物料编码} · {detail.request.inventory_before.仓库名称||detail.request.inventory_before.仓库编码} / {detail.request.inventory_before.库位||'原库位未登记'} · {detail.request.inventory_before.单位}</p><small>依据读取于 {time(detail.checked_at)}（北京时间）</small></div><Tag color={detail.history.state==='applied'?'success':['pending','approved'].includes(detail.history.state)?'warning':'default'}>{pending?'读取时状态 · ':''}{labels[detail.history.state]}</Tag></header>{['void','rejected'].includes(detail.history.state)&&<Alert type="info" title="原申请保留，本单没有确认更正" description="下方是原数量方案回看；实际库存没有按该方案改变。"/>}{!detail.history.receipt&&<Balances before={detail.request.inventory_before} after={detail.request.inventory_proposed}/>}<p className="correction-basis">原申请人 {detail.request.actor.name||detail.request.actor.username} · {time(detail.request.occurred_at)}</p><p>差异原因：{detail.request.reason}</p><p>原申请依据：{detail.request.evidence}</p><details className="correction-basis"><summary>核对范围与账簿口径</summary><p>{detail.basis}</p></details>
      {detail.history.receipt?<Receipt value={detail.history.receipt}/>:<>
        {detail.reasons.length>0&&<Alert type="warning" title="当前确认条件待核对" description={detail.reasons.join('；')}/>}
        <MaterialIssueQuality value={detail.current.quality} operation="库存更正" compact/>
        {['pending','approved'].includes(detail.history.state)&&<><label className="correction-action-evidence">本次操作依据<Input.TextArea aria-label="本次操作依据" value={evidence} onChange={e=>setEvidence(e.target.value)} disabled={locked} rows={3} maxLength={4000}/></label><Checkbox checked={checked} disabled={locked} onChange={e=>setChecked(e.target.checked)}>已核对原位置、单位和更正前后数量。</Checkbox><div className="material-issue-actions">
          {detail.can_review&&detail.history.state==='pending'&&<><Button type="primary" disabled={locked||stale||!detail.eligible||!checked||evidence.trim().length<4} onClick={()=>void submit('approve')}>核对通过</Button><Button danger disabled={locked||stale||evidence.trim().length<4} onClick={()=>void submit('reject')}>驳回申请</Button></>}
          {detail.can_review&&detail.history.state==='approved'&&<Button disabled={locked||stale||evidence.trim().length<4} onClick={()=>void submit('withdraw')}>撤回核对</Button>}
          {detail.can_apply&&detail.history.state==='approved'&&<Button type="primary" aria-label="确认账面更正" aria-busy={submitting} loading={submitting} disabled={locked||stale||!detail.eligible||!checked||evidence.trim().length<4} onClick={()=>void submit('apply')}>确认账面更正</Button>}
          {detail.can_apply&&<Button danger disabled={locked||stale||evidence.trim().length<4} onClick={()=>void submit('void')}>作废申请</Button>}
        </div>{!detail.can_review&&detail.history.state==='pending'&&<p className="correction-basis">等待另一名有效管理员独立核对；申请人不能核对自己的申请。</p>}</>}
      </>}
      <details className="material-issue-history" open><summary>完整履历 · 创建申请 + {detail.history.total} 次后续操作</summary><div><strong>建立申请</strong><span>{detail.request.actor.name||detail.request.actor.username} · {time(detail.request.occurred_at)}</span><p>{detail.request.evidence}</p></div>{detail.history.items.map(item=><div key={item.id}><strong>#{item.id} {labels[item.action]||'作废申请'}</strong><span>{item.actor.name||item.actor.username} · {time(item.occurred_at)}</span><p>{item.evidence}</p></div>)}</details>
    </>:<aside className="correction-guide"><span>原库存 · 有据可查</span><h3>四步完成一次更正</h3><ol><li><strong>选择原位置</strong><p>返回即时库存，从对应记录的“更正申请”进入。</p></li><li><strong>登记差异与依据</strong><p>填写实际单号和数量方案，确认单位；申请不改账。</p></li><li><strong>另一管理员核对</strong><p>核对人读取同一原版本与依据，申请人不能自审。</p></li><li><strong>原申请人明确确认</strong><p>再次检查来源与隔离，保存前后数量回执。</p></li></ol></aside>}</section></div>}
  </div></Modal>
}
