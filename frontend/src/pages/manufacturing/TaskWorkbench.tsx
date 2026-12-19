import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { TaskQueue } from './taskTypes'
import { submissionError } from './recordUtils'
import './TaskWorkbench.css'

const modes=[['all','全部待办'],['assigned','负责人为我'],['created','我创建或触发'],['review','待管理员核验'],['eligible_review','我可进入核验'],['overdue','期限或计划已过'],['unassigned','负责人待指派']]
const types=[['issue','质量异常'],['care','设备维护'],['hold','物料隔离'],['lab','实验室任务'],['rework','返工计划'],['first_article','首件关口'],['release','最终放行'],['route','工艺版本'],['tooling','工装核对'],['signal','状态来源核对'],['spare_mapping','备件适用核对'],['spare_plan','维护备件发料'],['spare_stock','备件库存核查'],['environment_point','环境点位核对'],['environment_observation','环境原读数核对'],['environment_condition','环境条件核查']]
const entryLabels={not_review:'',administrator_required:'需授权管理员',other_reviewer:'需另一位核验人',source_unreadable:'原提交依据待核查',eligible:'我可进入核验'}
const states:Record<string,string>={open:'待调查',investigating:'调查中',planned:'待执行',in_progress:'执行中',pending_review:'待核验',submitted:'待核验',draft:'待编制',ready:'待开始',executing:'返工中',pending_verification:'结果待核验',revoked:'已撤回，需处理',evidence_changed:'依据变化，需核查',stock_unknown:'库存待核查',stock_low:'低于登记预警数量',stock_below_demand:'账面少于登记需求',linked:'发料凭据待核对',source_changed:'原依据已变化',unreadable:'原记录待核查',time_conflict:'同刻原读数冲突',criteria_unknown:'限值依据待核对',criteria_outside_date:'超出限值适用日期',calibration_unknown:'校准依据待核对',calibration_expired:'校准期限已过',source_quality:'原质量待核查',voided:'最新原读数已作废',point_review_after_observation:'点位核对晚于测量',outside_limits:'超出登记限值',expired:'原读数已过期'}
const time=(v:string)=>new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
const day=(v:string)=>new Date(v).toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai'})

export default function TaskWorkbench({refreshKey=0}:{refreshKey?:number}) {
  const [params,setParams]=useSearchParams()
  const q=params.get('task_q')||'', kind=params.get('task_kind')||'', mode=params.get('task_mode')||'all'
  const raw=Number(params.get('task_offset')||0)
  const offset=Number.isInteger(raw)&&raw>=0&&raw<=5000?raw:0
  const [draft,setDraft]=useState({q,value:q})
  const [queue,setQueue]=useState<TaskQueue|null>(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const requests=useRef(0)
  const inFlight=useRef(false)
  const load=useCallback(async(clear=true)=>{
    if(!clear&&inFlight.current)return
    inFlight.current=true
    const request=++requests.current;if(clear)setQueue(null);setBusy(true);setError('')
    try{const r=await manufacturingApi.tasks(q,kind,mode,offset);if(request===requests.current&&!document.hidden)setQueue(r.data)}
    catch(cause){if(request===requests.current){setQueue(null);setError(submissionError(cause,'运营待办暂不可读取，旧清单已清除，请重试。'))}}
    finally{if(request===requests.current){inFlight.current=false;setBusy(false)}}
  },[q,kind,mode,offset])
  const cancel=useCallback(()=>{++requests.current;inFlight.current=false},[])
  useEffect(()=>{
    if(!document.hidden)void load()
    const visibility=()=>{cancel();setQueue(null);setBusy(false);if(!document.hidden)void load()}
    const reread=()=>{if(!document.hidden)void load()}
    const timer=window.setInterval(()=>{if(!document.hidden)void load(false)},15000)
    document.addEventListener('visibilitychange',visibility);window.addEventListener('focus',reread);window.addEventListener('pageshow',reread)
    return()=>{cancel();window.clearInterval(timer);document.removeEventListener('visibilitychange',visibility);window.removeEventListener('focus',reread);window.removeEventListener('pageshow',reread)}
  },[load,cancel,refreshKey])
  const go=(nextMode=mode,nextKind=kind,nextQ=draft.q===q?draft.value:q,nextOffset=0)=>setParams({section:'tasks',...(nextMode!=='all'?{task_mode:nextMode}:{}),...(nextKind?{task_kind:nextKind}:{}),...(nextQ.trim()?{task_q:nextQ.trim()}:{}),...(nextOffset?{task_offset:String(nextOffset)}:{})})
  const submit=(e:React.FormEvent<HTMLFormElement>)=>{e.preventDefault();const value=String(new FormData(e.currentTarget).get('task_q')||'').trim();if(value===q&&!offset)void load();else go(mode,kind,value)}
  const inputValue=draft.q===q?draft.value:q
  const emptyTitle=offset?'这一页没有待办':queue?.partial?'先核查来源完整性':mode==='assigned'?'当前没有负责人账号匹配的待办':mode==='eligible_review'?'当前没有符合入口条件的核验任务':'当前范围没有待办'
  const emptyText=mode==='assigned'?'登录用户名与负责人姓名不是自动映射关系，可查看全部待办并在责任分派工作台选择有效员工账号。':mode==='eligible_review'?(queue?.viewer.is_admin?'本人登记或当前提交的独立核验任务，须交由另一位授权管理员核验。可查看全部待办核查原记录。':'请由已获授权的管理员核验；可切换到负责人视角查看自己的执行任务。'):'已完成或取消的任务不会继续列出；未登记或未接入的工作不在清单内；备件仅汇总原适用关系、需求和库存核查。'
  return <div className="mf-task-workbench">
    <section className="mft-entry"><div><small>制造协同 · 运营待办</small><h2>让每一项工作，有明确的下一步。</h2></div><p>沿原工作流查看负责人、期限、证据与核验要求。</p><form onSubmit={submit}><label><span className="mft-hidden">查找待办关键词</span><input key={q} name="task_q" defaultValue={q} maxLength={120} onChange={e=>setDraft({q,value:e.target.value})} placeholder="查设备、单件、负责人或任务名称" /></label><label><span className="mft-hidden">待办类型</span><select value={kind} onChange={e=>{const input=e.currentTarget.form?.elements.namedItem('task_q') as HTMLInputElement|null;go(mode,e.target.value,input?.value||'')}}><option value="">全部工作流</option>{types.map(([value,label])=><option value={value} key={value} disabled={queue?.scopes.find(s=>s.kind===value)?.state==='restricted'}>{label}{queue?.scopes.find(s=>s.kind===value)?.state==='restricted'?'（管理员）':''}</option>)}</select></label><button className="mf-primary" disabled={busy}>查找</button></form>{inputValue.trim()!==q&&<small className="mft-draft">关键词已修改，点击查找更新结果。</small>}</section>
    <nav className="mft-modes" aria-label="待办视角">{modes.map(([value,label])=><button key={value} aria-pressed={mode===value} className={mode===value?'selected':''} onClick={()=>go(value)}>{label}{queue&&<span>{queue.summary[value]}</span>}</button>)}</nav>
    {error&&<div className="mf-error" role="alert">{error}<button onClick={()=>void load()}>重新读取</button></div>}
    {busy&&!queue&&<section className="mft-empty" role="status"><h3>正在核对当前工作流</h3><p>读取原任务状态、计划时间和证据变化。</p></section>}
    {queue&&<>
      <div className="mft-metrics"><button onClick={()=>go('all')}><span>当前可读待办</span><strong>{queue.summary.all}</strong><small>当前类型与关键词范围</small></button><button onClick={()=>go('overdue')}><span>期限或计划已过</span><strong className={queue.summary.overdue?'mft-amber':''}>{queue.summary.overdue}</strong><small>按已登记期限或计划结束判断</small></button><button onClick={()=>go('review')}><span>等待管理员核验</span><strong>{queue.summary.review}</strong><small>回原工作台核对准备条件</small></button><button onClick={()=>go('unassigned')}><span>负责人待指派</span><strong className={queue.summary.unassigned?'mft-amber':''}>{queue.summary.unassigned}</strong><small>有负责人字段，当前尚未登记</small></button></div>
      <header className="mft-context"><div><h3>{modes.find(([value])=>value===mode)?.[1]} <span>{queue.total} 项</span></h3><p>{queue.as_of_day} · 当前登录账号 {queue.viewer.username}{mode==='assigned'?'；仅精确匹配负责人账号，不按姓名或创建人推定。':''}{mode==='created'?'；创建或触发记录不代表本人负责执行。':''}</p></div><button onClick={()=>void load()}>重新读取</button></header>
      {mode==='eligible_review'&&<section className="mft-entry-rule" role="note"><strong>{queue.viewer.is_admin?'按当前账号检查核验入口':'当前账号没有管理员核验权限'}</strong><p>入口视角按原流程的权限与编审分离规则计算。可进入核验仍须检查原证据、指纹、版本与实际准备条件；在此不执行批准。</p></section>}
      {queue.partial&&<section className="mft-warning" role="alert"><strong>待办来源存在缺项，请核查</strong><p>{queue.problems_total} 项来源检查的状态、日期、关联、库存或核对依据待核查。{queue.scopes.filter(s=>s.state==='unavailable'&&(!kind||s.kind===kind)).map(s=>s.label).join('、')} {queue.scopes.some(s=>s.state==='unavailable'&&(!kind||s.kind===kind))?'暂不可读取。':''}数量覆盖可列出的登记项，坏原记录可能未列出；依据不足的任务不计入“我可进入核验”。</p>{queue.problems.map(p=><Link key={p.kind+p.id} to={p.href}>{types.find(([id])=>id===p.kind)?.[1]} #{p.id}：{p.reason}</Link>)}{queue.problems_total>queue.problems.length&&<p>这里只展示前 {queue.problems.length} 条，请继续核查原工作台。</p>}</section>}
      {queue.scopes.find(s=>s.kind===kind)?.state==='restricted'&&<p className="mft-warning">{types.find(([id])=>id===kind)?.[1]}原资料及处理仅对管理员开放。当前账号不能查阅该范围。</p>}
      <section className="mft-list" aria-label="运营待办清单">{queue.items.map(task=><article key={task.kind+task.id}>
        <div className="mft-task-type"><span>{types.find(([id])=>id===task.kind)?.[1]}</span><small>#{task.id}</small><b className={task.evidence_changed||task.kind==='spare_stock'||task.kind==='environment_condition'?'mft-amber':''}>{task.kind==='tooling'||task.kind==='signal'||task.kind==='spare_mapping'&&!task.evidence_changed?'待核对':task.kind==='spare_plan'&&task.status==='planned'&&!task.evidence_changed?'需求待发料':states[task.effective_status]||task.effective_status}</b></div>
        <div className="mft-task-main"><h4><Link to={task.href}>{task.title}</Link></h4><div className="mft-relations">{task.context.slice(0,3).map(text=><span key={text}>{text}</span>)}</div>{task.context.length>3&&<details><summary>查看全部 {task.context.length} 项关联</summary>{task.context.map(text=><p key={text}>{text}</p>)}</details>}<p className="mft-next">下一步：{task.next_step}</p><footer><span>{task.responsibility==='named'?`当前负责人 ${task.owner}`:task.responsibility==='unknown'?'当前责任待核查':task.responsibility==='unassigned'?'负责人待指派':'处理岗位：管理员，未指定人员'}</span><span>创建/触发 {task.created_by}</span>{task.permission!=='workflow'&&<b>{task.permission==='other_administrator'?'需另一位授权管理员':'需授权管理员处理'}</b>}{task.original_href&&<Link to={task.original_href}>{task.kind==='spare_plan'?'查看原维护任务':task.kind.startsWith('environment_')?'查看对应原读数':'查看原失败证据'}</Link>}</footer></div>
        <div className="mft-task-deadline"><strong className={task.past_due?'mft-amber':''}>{task.deadline?`${task.deadline_label} ${['维护期限','备件需求日期'].includes(task.deadline_label)?day(task.deadline):time(task.deadline)}`:task.kind.startsWith('environment_')?'未登记工作期限':'期限未登记'}</strong>{task.past_due?<small className="mft-amber">{task.deadline_label==='计划结束'?'计划时段已结束，请核查实际进度':'登记期限已过'}</small>:task.due_today?<small>登记日期为今天</small>:null}{task.review&&<small className={task.review_entry.state==='eligible'?'mft-entry-eligible':'mft-amber'} title={task.review_entry.reason}>{entryLabels[task.review_entry.state]}</small>}<Link to={task.href}>进入原工作台 →</Link><Link to={`/manufacturing?section=attention&attention_target_kind=${task.kind}&attention_target_id=${task.id}`}>个人关注与提醒</Link>{['issue','care','hold','lab','rework','first_article'].includes(task.kind)&&<Link to={`/manufacturing?section=responsibility&responsibility_kind=${task.kind}&responsibility_id=${task.id}`}>当前管理责任</Link>}{task.assignment?.inherited_from&&<Link to={`/manufacturing?section=responsibility&responsibility_kind=${task.assignment.inherited_from.kind}&responsibility_id=${task.assignment.inherited_from.id}`}>维护任务管理责任</Link>}</div>
      </article>)}{!queue.items.length&&<div className="mft-empty"><h3>{emptyTitle}</h3><p>{emptyText}</p><button onClick={()=>{setDraft({q:'',value:''});go('all','','')}}>查看全部可读待办</button><Link to="/manufacturing?section=care">设备维护</Link><Link to="/manufacturing?section=laboratory">实验室任务</Link></div>}</section>
      {(offset>0||queue.has_more)&&<nav className="mft-pages" aria-label="运营待办分页"><button disabled={!offset} onClick={()=>go(mode,kind,q,Math.max(0,offset-queue.limit))}>上一页</button><span>第 {Math.floor(offset/queue.limit)+1} 页 · {queue.total} 项</span><button disabled={!queue.has_more||offset+queue.limit>5000} onClick={()=>go(mode,kind,q,offset+queue.limit)}>下一页</button>{queue.has_more&&offset+queue.limit>5000&&<p>请按工作流、负责人或编号缩小查询范围。</p>}</nav>}
      <p className="mft-sync" role="status">{busy?'正在重读原工作流…':`读取于 ${time(queue.checked_at)} · 页面可见时每15秒核对；返回页面重新读取。`}</p>
      <details className="mft-coverage"><summary>查看纳入范围与统计口径</summary><div>{queue.scopes.map(s=><button key={s.kind} disabled={s.state!=='available'} onClick={()=>go(mode,s.kind)}><strong>{s.label}</strong><small>{s.state==='restricted'?'需管理员权限':s.state==='unavailable'?'暂不可读取':`${s.active} 项当前待办 / ${s.records===null?'登记总数待核查':s.records+' 项登记'}`}</small></button>)}</div><p>{queue.basis}</p><p>首页数字和视角数量使用当前类型与关键词范围，分页不会改变数量。负责人视角仅便于筛选，不能替代服务端授权。</p></details>
    </>}
  </div>
}
