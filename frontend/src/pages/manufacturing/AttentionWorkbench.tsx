import { useCallback, useEffect, useRef, useState } from 'react'
import { isAxiosError } from 'axios'
import { Link, useSearchParams } from 'react-router-dom'
import { attentionApi, type AttentionAction, type AttentionItem, type AttentionQueue, type AttentionTarget } from './attentionApi'
import RecordDialog from './RecordDialog'
import { submissionError, useSubmission } from './recordUtils'
import './AttentionWorkbench.css'
import { reminderDue } from './attentionFreshness'

const modes=[['new','需要查看'],['watched','我关注的'],['snoozed','稍后提醒'],['seen','已查看'],['all','全部关联']]
const labels={new:'需要查看',seen:'已查看当前版本',snoozed:'稍后提醒',source_unknown:'原工作待核查',preference_unknown:'个人确认待核查'}
const originalStates:Record<string,string>={planned:'待执行',in_progress:'执行中',pending_review:'待核验',open:'待调查',investigating:'调查中',submitted:'待核验',draft:'待编制',ready:'待开始',executing:'返工中',pending_verification:'结果待核验',revoked:'已撤回',evidence_changed:'原依据变化',stock_unknown:'库存待核查',stock_low:'低于登记预警',stock_below_demand:'账面少于登记需求',linked:'发料待核对',unreadable:'原记录待核查',time_conflict:'原读数冲突',criteria_unknown:'限值待核查',criteria_outside_date:'限值适用日期已过',calibration_expired:'校准期限已过',source_quality:'原质量待核查',voided:'原读数作废',point_review_after_observation:'点位核对晚于测量',outside_limits:'超出登记限值',expired:'原读数已过期'}
const actions:Record<AttentionAction,string>={watch:'关注此项',unwatch:'取消关注',ack:'登记已查看',snooze:'稍后提醒'}
const time=(v:string)=>new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
const bounded=(raw:string|null)=>{const n=Number(raw||0);return Number.isSafeInteger(n)&&n>=0&&n<=5000?n:0}
type Frozen={target:AttentionTarget;action:AttentionAction;note:string;minutes:string;error:string}

export default function AttentionWorkbench({refreshKey=0}:{refreshKey?:number}) {
  const [params,setParams]=useSearchParams()
  const mode=params.get('attention_mode')||'new',kind=params.get('attention_kind')||'',q=params.get('attention_q')||'',offset=bounded(params.get('attention_offset'))
  const targetKind=params.get('attention_target_kind')||'',targetId=params.get('attention_target_id')||'',historyOffset=bounded(params.get('attention_history_offset'))
  const [queue,setQueue]=useState<AttentionQueue|null>(null),[target,setTarget]=useState<AttentionTarget|null>(null)
  const [error,setError]=useState(''),[targetError,setTargetError]=useState(''),[busy,setBusy]=useState(false)
  const [frozen,setFrozen]=useState<Frozen|null>(null),[saving,setSaving]=useState(false)
  const epoch=useRef(0),inFlight=useRef(false),dialogEpoch=useRef(0),submitPayload=useSubmission()
  const nextReminder=useRef<{checkedAt:string;deadline:string|null;started:number}|null>(null)
  const cancel=useCallback(()=>{++epoch.current;inFlight.current=false},[])
  const stopDialog=useCallback(()=>{++dialogEpoch.current},[])
  const load=useCallback(async(clear=true)=>{
    if(!clear&&inFlight.current)return
    const started=performance.now(),request=++epoch.current;inFlight.current=true;setBusy(true);setError('');setTargetError('')
    if(clear){setQueue(null);setTarget(null)}
    const [listing,original]=await Promise.allSettled([attentionApi.listing(mode,q,kind,offset),targetKind&&targetId?attentionApi.target(targetKind,targetId,historyOffset):Promise.resolve(null)])
    if(request!==epoch.current||document.hidden)return
    if(listing.status==='fulfilled')setQueue(listing.value.data)
    else {setQueue(null);setError(submissionError(listing.reason,'个人提醒暂不可读取，旧清单已清除。'))}
    if(original.status==='fulfilled')setTarget(original.value?.data||null)
    else {setTarget(null);setTargetError(submissionError(original.reason,'对应原工作暂不可读取。'))}
    const failed=[listing,original].find(r=>r.status==='rejected'&&isAxiosError(r.reason)&&[401,403,404].includes(r.reason.response?.status||0))
    if(failed){stopDialog();setFrozen(null)}
    nextReminder.current=listing.status==='fulfilled'?{checkedAt:listing.value.data.checked_at,deadline:listing.value.data.next_reminder_at,started}:null
    if(listing.status==='fulfilled'&&original.status==='fulfilled'&&original.value&&listing.value.data.viewer.username!==original.value.data.viewer_username){setQueue(null);setTarget(null);stopDialog();setFrozen(null);setError('登录身份已变化，请重新读取个人提醒。')}
    if(listing.status==='fulfilled')setFrozen(current=>current&&current.target.viewer_username!==listing.value.data.viewer.username?null:current)
    setBusy(false);inFlight.current=false
  },[mode,q,kind,offset,targetKind,targetId,historyOffset,stopDialog])
  useEffect(()=>{
    if(!document.hidden)void load()
    const visible=()=>{cancel();setQueue(null);setTarget(null);setBusy(false);if(!document.hidden)void load()}
    const reread=()=>{if(!document.hidden)void load()}
    const timer=window.setInterval(()=>{if(!document.hidden)void load(false)},15000)
    const reminder=window.setInterval(()=>{const next=nextReminder.current;if(!document.hidden&&!inFlight.current&&next&&reminderDue(next.checkedAt,next.deadline,performance.now()-next.started)){nextReminder.current=null;void load()}},1000)
    document.addEventListener('visibilitychange',visible);window.addEventListener('focus',reread);window.addEventListener('pageshow',reread)
    return()=>{cancel();stopDialog();window.clearInterval(timer);window.clearInterval(reminder);document.removeEventListener('visibilitychange',visible);window.removeEventListener('focus',reread);window.removeEventListener('pageshow',reread)}
  },[load,cancel,stopDialog,refreshKey])
  const go=(changes:Record<string,string|null>)=>{const next=new URLSearchParams(params);next.set('section','attention');for(const [key,value] of Object.entries(changes)){if(value)next.set(key,value);else next.delete(key)}setParams(next)}
  const select=(item:AttentionItem)=>go({attention_target_kind:item.kind,attention_target_id:item.id,attention_history_offset:null})
  const open=async(item:AttentionItem,action:AttentionAction)=>{
    const request=++dialogEpoch.current;setTargetError('');setSaving(true)
    try {const r=await attentionApi.target(item.kind,item.id);if(request===dialogEpoch.current)setFrozen({target:r.data,action,note:'',minutes:'15',error:''})}
    catch(cause){if(request===dialogEpoch.current)setTargetError(submissionError(cause,'原工作暂不可读取，请重试。'))}
    finally {if(request===dialogEpoch.current)setSaving(false)}
  }
  const refreshFrozen=async()=>{
    if(!frozen)return
    const request=++dialogEpoch.current;setSaving(true)
    try {const r=await attentionApi.target(frozen.target.kind,frozen.target.id);if(request===dialogEpoch.current)setFrozen({...frozen,target:r.data,error:'已保留备注并重新读取，请核查当前原状态后提交。'})}
    catch(cause){if(request===dialogEpoch.current){if(isAxiosError(cause)&&[401,403,404].includes(cause.response?.status||0))setFrozen(null);else setFrozen({...frozen,error:submissionError(cause,'原工作暂不可读取。')})}}
    finally {if(request===dialogEpoch.current)setSaving(false)}
  }
  const save=async(e:React.FormEvent)=>{
    e.preventDefault();if(!frozen||saving)return
    const revision=frozen.target.personal.revision;if(revision===null)return
    const request=++dialogEpoch.current;setSaving(true)
    const f=frozen,until=new Date(Date.parse(f.target.checked_at)+Number(f.minutes)*60000).toISOString()
    const body={kind:f.target.kind,object_id:Number(f.target.id),revision,source_sha256:f.target.source_sha256,action:f.action,note:f.note,...(f.action==='snooze'?{snooze_until:until}:{})}
    const payload={...body,...submitPayload(body)}
    try {await attentionApi.action(payload);if(request===dialogEpoch.current){setFrozen(null);void load()}}
    catch(cause){if(request===dialogEpoch.current){if(isAxiosError(cause)&&[401,403,404].includes(cause.response?.status||0))setFrozen(null);else setFrozen({...f,error:submissionError(cause,'提交未确认，请保留输入后重试。')})}}
    finally {if(request===dialogEpoch.current)setSaving(false)}
  }
  const title=(item:AttentionItem)=>item.task?.title||`${queue?.scopes.find(s=>s.kind===item.kind)?.label||'原工作'} #${item.id}`
  const buttons=(item:AttentionItem)=><div className="mfn-actions"><button disabled={saving||item.personal.revision===null||!Number.isSafeInteger(Number(item.id))||!item.task&&!item.personal.associated} onClick={()=>void open(item,item.personal.watched||!item.task?'unwatch':'watch')}>{item.personal.watched?'取消关注':!item.task?'移出个人关联':'关注此项'}</button>{item.task&&item.personal.associated&&!item.personal.watched&&<button disabled={saving||item.personal.revision===null} onClick={()=>void open(item,'unwatch')}>移出个人关联</button>}<button disabled={saving||!item.task||item.personal.revision===null} onClick={()=>void open(item,'ack')}>登记已查看</button><button disabled={saving||!item.task||item.personal.revision===null} onClick={()=>void open(item,'snooze')}>稍后提醒</button></div>
  const card=(item:AttentionItem)=><article className={'mfn-card mfn-'+item.status} key={item.kind+item.id}><div className="mfn-card-heading"><span>{labels[item.status]}</span>{item.personal.watched&&<small>个人关注</small>}</div><h3><Link to={item.href}>{title(item)}</Link></h3><p>{item.reason}</p>{item.task&&<><p className="mfn-next">下一步：{item.task.next_step}</p><div className="mfn-meta"><span>{item.task.owner?`当前负责人 ${item.task.owner}`:'原工作未指定人员'}</span><span>原阶段 {originalStates[item.task.effective_status]||'原阶段待核查'}</span>{item.task.deadline&&<span>{item.task.deadline_label} {time(item.task.deadline)}</span>}</div></>}{item.status==='snoozed'&&item.personal.snooze_until&&<p className="mfn-reminder">下次提醒（北京）{time(item.personal.snooze_until)}</p>}{buttons(item)}<footer><Link to={item.href}>进入原工作台</Link><button onClick={()=>select(item)}>查看个人履历（{item.personal.history_total}）</button></footer></article>
  return <div className="mfn-workbench"><section className="mfn-intro"><h2>关注变化，把处理留在原记录。</h2><p>已查看仅代表个人确认。原状态、版本或期限变化后，会重新提示。</p><Link to="/manufacturing?section=tasks">查看运营待办</Link></section>
    <form className="mfn-search" onSubmit={e=>{e.preventDefault();const form=new FormData(e.currentTarget);go({attention_q:String(form.get('query')||'').trim(),attention_offset:null})}}><label>查找原工作<input key={q} name="query" defaultValue={q} maxLength={120} placeholder="任务、设备或编号" /></label><label>工作范围<select value={kind} onChange={e=>go({attention_kind:e.target.value,attention_offset:null})}><option value="">全部可读范围</option>{queue?.scopes.map(s=><option key={s.kind} value={s.kind} disabled={s.state==='restricted'}>{s.label}{s.state==='restricted'?'（受限）':''}</option>)}</select></label><button>查找</button><button type="button" disabled={busy} onClick={()=>void load()}>重新读取</button></form>
    {error&&<p className="mfn-warning" role="alert">{error}</p>}{targetError&&<p className="mfn-warning" role="alert">{targetError}<button onClick={()=>go({attention_target_kind:null,attention_target_id:null,attention_history_offset:null})}>返回个人提醒</button></p>}
    {target&&<section className="mfn-original" aria-label="对应个人关注原工作"><header><h2>对应原工作与个人履历</h2><button onClick={()=>go({attention_target_kind:null,attention_target_id:null,attention_history_offset:null})}>收起</button></header>{card(target)}<details open><summary>个人动作 {target.personal.history_total} 条</summary>{target.history.length?<ol>{target.history.map(a=><li key={a.id}><strong>{actions[a.action as AttentionAction]}</strong><time>{time(a.created_at)}</time>{a.note&&<p>{a.note}</p>}{a.snooze_until&&<p>提醒时间 {time(a.snooze_until)}</p>}<small>确认原版本 {a.source_sha256.slice(0,12)||'待核查'} · 个人修订 {a.revision}</small></li>)}</ol>:<p>尚无可读取的个人动作。</p>}<nav aria-label="个人履历分页"><button disabled={!historyOffset} onClick={()=>go({attention_history_offset:String(Math.max(0,historyOffset-25))})}>上一页履历</button><span>{target.history.length?historyOffset+1:0}–{historyOffset+target.history.length} / {target.personal.history_total}</span><button disabled={!target.history_has_more||historyOffset+25>5000} onClick={()=>go({attention_history_offset:String(historyOffset+25)})}>下一页履历</button></nav></details></section>}
    <nav className="mfn-modes" aria-label="个人提醒视角">{modes.map(([value,label])=><button key={value} aria-pressed={value===mode} onClick={()=>go({attention_mode:value,attention_offset:null})}>{label}<b>{queue?.counts[value]??'—'}</b></button>)}</nav>
    {queue&&<><p className="mfn-asof" role="status">{busy?'正在核对原记录…':`读取于 ${time(queue.checked_at)} · 页面可见时每15秒核对，返回页面重新读取。`}</p>{queue.partial&&<p className="mfn-warning">部分原工作或个人确认待核查，请回原工作台读取；数量只包含当前可读范围。</p>}<section className="mfn-list" aria-label="个人提醒清单">{queue.items.map(card)}{!queue.items.length&&<div className="mfn-empty"><h3>{mode==='new'?'当前没有需要查看的个人提醒':'当前筛选范围没有记录'}</h3><p>从运营待办选择原工作，查看后可关注；原工作仍按自己的业务流程处理。</p><Link to="/manufacturing?section=tasks">进入运营待办</Link></div>}</section>{(offset>0||queue.has_more)&&<nav className="mfn-pages" aria-label="个人提醒分页"><button disabled={!offset} onClick={()=>go({attention_offset:String(Math.max(0,offset-25))})}>上一页</button><span>第 {Math.floor(offset/25)+1} 页 · {queue.total} 项</span><button disabled={!queue.has_more||offset+25>5000} onClick={()=>go({attention_offset:String(offset+25)})}>下一页</button></nav>}<details className="mfn-basis"><summary>提醒来源与个人确认口径</summary><p>{queue.basis}</p><div>{queue.scopes.map(s=><p key={s.kind}>{s.label}：{s.state==='available'?'可读取':s.state==='restricted'?'当前账号受限':'来源暂不可读取'}</p>)}</div>{queue.source_problems.map(p=><p key={p.kind+p.id}><Link to={p.href}>原工作 #{p.id}</Link>：{p.reason}</p>)}</details></>}
    {frozen&&<RecordDialog title={actions[frozen.action]} busy={saving} className="mfn-dialog" onClose={()=>{++dialogEpoch.current;setFrozen(null);setSaving(false)}}><form onSubmit={save}><p><strong>{title(frozen.target)}</strong></p><p>{frozen.target.task?.next_step||frozen.target.reason}</p><p className="mfn-confirm">本次只保存你的个人关注或确认，原业务状态由原工作流处理。</p>{frozen.action==='snooze'&&<label>提醒间隔<select value={frozen.minutes} onChange={e=>setFrozen({...frozen,minutes:e.target.value})}><option value="15">15分钟后</option><option value="60">1小时后</option><option value="1440">明天同一时间</option></select><small>按读取时的服务端时间计算：{time(new Date(Date.parse(frozen.target.checked_at)+Number(frozen.minutes)*60000).toISOString())}</small></label>}<label>个人备注<textarea maxLength={300} value={frozen.note} onChange={e=>setFrozen({...frozen,note:e.target.value})} /></label>{frozen.error&&<p role="alert" className="mfn-warning">{frozen.error}</p>}<p className="mfn-fingerprint">原版本 {frozen.target.source_sha256.slice(0,12)||'待核查'} · 个人修订 {frozen.target.personal.revision??'待核查'}</p><div className="mfn-actions"><button type="button" disabled={saving} onClick={()=>void refreshFrozen()}>重新核对提交依据</button><button className="mfn-save" disabled={saving||frozen.target.personal.revision===null||frozen.action!=='unwatch'&&!frozen.target.task}>{saving?'正在保存…':'保存个人记录'}</button></div></form></RecordDialog>}
  </div>
}
