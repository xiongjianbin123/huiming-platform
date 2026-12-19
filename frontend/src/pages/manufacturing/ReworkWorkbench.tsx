import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { Catalog, Issue, RouteStep, UnitDetail } from '../../api/manufacturing'
import type { ReworkCase, ReworkDetail } from './reworkTypes'
import { getUser } from '../../api/wmsAuthStorage'
import { submissionError } from './recordUtils'
import { CalibrationField } from './CalibrationEvidence'
import './LaboratoryWorkbench.css'
import './ReworkWorkbench.css'

const states:Record<string,string>={draft:'计划草案',pending_review:'计划待核验',ready:'已核验待执行',executing:'执行中',pending_verification:'结果待核验',closed:'返工已核验',canceled:'计划已取消'}
const actions:Record<string,string>={submit_plan:'提交计划',approve:'核验计划',reject:'退回计划',cancel:'取消计划',start:'开始返工',submit_result:'提交返工结果',close:'核验并结束返工',return_result:'退回结果'}
const date=(s:string)=>new Date(s).toLocaleString('zh-CN',{hour12:false})
const localTime=()=>{const d=new Date();return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,19)}
const repair=():RouteStep=>({id:'R-'+crypto.randomUUID().slice(0,8),name:'',kind:'process',process_id:'',equipment_ids:[],basis:'',document_ids:[],inspection_scope:null,calibration_required:false,measurement:null})

const ResponsibilityPanel=lazy(()=>import('./ResponsibilityPanel'))

export default function ReworkWorkbench({catalog,onChange}:{catalog:Catalog;onChange?:()=>void}){
 const [params,setParams]=useSearchParams();const selected=Number(params.get('rework'))||null;const user=getUser()
 const [list,setList]=useState<ReworkCase[]>([]);const [detail,setDetail]=useState<ReworkDetail|null>(null);const [issues,setIssues]=useState<Issue[]>([])
 const [query,setQuery]=useState('');const [error,setError]=useState('');const [formError,setFormError]=useState('');const [busy,setBusy]=useState(false)
 const [modal,setModal]=useState<'create'|'action'|'record'|'quality'|null>(null);const [action,setAction]=useState('');const [quality,setQuality]=useState<Issue|null>(null)
 const [issueId,setIssueId]=useState('');const [unit,setUnit]=useState<UnitDetail|null>(null);const [repairs,setRepairs]=useState<RouteStep[]>([])
 const [stepId,setStepId]=useState('');const [measured,setMeasured]=useState('');const [result,setResult]=useState('pass')
 const dialog=useRef<HTMLDialogElement>(null);const attempt=useRef<{hash:string;id:string}|null>(null)
 const load=useCallback(async()=>{try{const [r,i]=await Promise.all([manufacturingApi.reworks(),manufacturingApi.issues()]);setList(r.data.items);setIssues(i.data.filter(i=>i.status!=='resolved'));setError('')}catch{setError('返工任务暂时无法读取，请重试。')}},[])
 useEffect(()=>{void load()},[load])
 useEffect(()=>{if(!selected)return;let active=true;manufacturingApi.rework(selected).then(r=>{if(active)setDetail(r.data)}).catch(()=>{if(active)setError('返工详情无法读取，请重新选择任务。')});return()=>{active=false}},[selected])
 useEffect(()=>{if(modal&&dialog.current&&!dialog.current.open)dialog.current.showModal()},[modal])
 const current=detail?.id===selected?detail:null
 const equipment=(id:string)=>catalog.equipment.find(e=>e.id===id)?.name||id
 const refresh=async()=>{await load();if(selected)try{setDetail((await manufacturingApi.rework(selected)).data)}catch{setError('任务状态读取失败，请重试。')}}
 const choose=(id:number)=>setParams({section:'reworks',rework:String(id)})
 const selectIssue=async(value:string)=>{setIssueId(value);setUnit(null);setFormError('');const i=issues.find(i=>i.id===Number(value));if(i)try{setUnit((await manufacturingApi.unit(i.unit_id)).data)}catch{setFormError('关联产品档案无法读取，请重新选择异常。')}}
 const openCreate=()=>{setRepairs([repair()]);setIssueId('');setUnit(null);setFormError('');setModal('create')}
 const openAction=(value:string)=>{setAction(value);setFormError('');setModal('action')}
 const openRecord=()=>{const s=current?.next_step||current?.plan.steps.filter(s=>s.kind==='inspection').at(-1);if(!s)return;setStepId(s.id);setMeasured('');setResult('pass');setFormError('');setModal('record')}
 const step=current?.plan.steps.find(s=>s.id===stepId)
 const verdict=step?.measurement&&measured!==''?(Number(measured)>=step.measurement.lower&&Number(measured)<=step.measurement.upper?'pass':'fail'):result
 const submitted=current?.actions.filter(a=>a.action==='submit_result').at(-1)
 const patchRepair=(i:number,p:Partial<RouteStep>)=>setRepairs(old=>old.map((s,j)=>j===i?{...s,...p}:s))
 const save=async(event:React.FormEvent<HTMLFormElement>)=>{
  event.preventDefault();setBusy(true);setFormError('');const form=new FormData(event.currentTarget)
  try{
   if(modal==='quality'&&quality){await manufacturingApi.actIssue(quality.id,{revision:quality.revision,action:quality.status==='open'?'start':'resolve',owner:String(form.get('owner')),evidence:String(form.get('evidence'))});await refresh();onChange?.();setModal(null);return}
   let fields:object
   if(modal==='create'){if(!unit)throw new Error('请先读取关联产品档案');fields={unit_revision:unit.revision,issue_id:Number(issueId),owner:String(form.get('owner')),repairs,evidence:String(form.get('evidence'))}}
   else if(!current)throw new Error('请选择返工计划')
   else if(modal==='record'){if(!step)throw new Error('请选择返工节点');fields={revision:current.revision,unit_revision:current.unit_state.revision,step_id:stepId,equipment_id:String(form.get('equipment_id')),occurred_at:new Date(String(form.get('occurred_at'))).toISOString(),measured:step.measurement?Number(measured):null,result:step.kind==='inspection'?verdict:null,calibration_approval_id:form.get('calibration_approval_id')?Number(form.get('calibration_approval_id')):null,evidence:String(form.get('evidence'))}}
   else fields={revision:current.revision,unit_revision:current.unit_state.revision,action,evidence:String(form.get('evidence')),authorization_reference:action==='approve'?String(form.get('authorization_reference')):'',authorized_on:action==='approve'?String(form.get('authorized_on')):null,plan_sha256:action==='approve'?current.plan_sha256:'',occurred_at:['start','submit_result'].includes(action)?new Date(String(form.get('occurred_at'))).toISOString():null,report_reference:action==='submit_result'?String(form.get('report_reference')):'',report_sha256:action==='close'?submitted?.payload.report_sha256:''}
   const hash=JSON.stringify({modal,selected:modal==='create'?null:selected,fields});if(attempt.current?.hash!==hash)attempt.current={hash,id:crypto.randomUUID()}
   const body={...fields,request_id:attempt.current!.id};const response=modal==='create'?await manufacturingApi.createRework(body):modal==='record'?await manufacturingApi.recordRework(selected!,body):await manufacturingApi.actRework(selected!,body)
   setDetail(response.data);choose(response.data.id);onChange?.();attempt.current=null;setModal(null);await load()
  }catch(cause){setFormError(submissionError(cause,'未保存，请核对内容与最新任务状态。'))}finally{setBusy(false)}
 }
 const filtered=list.filter(c=>(c.unit_id+' '+c.owner+' '+states[c.status]).toLowerCase().includes(query.toLowerCase()))
 return <>
  <div className="mf-lab-summary"><div><span>未结返工计划</span><strong>{list.filter(c=>!['closed','canceled'].includes(c.status)).length}</strong></div><div><span>计划待核验</span><strong>{list.filter(c=>c.status==='pending_review').length}</strong></div><div><span>结果待核验</span><strong>{list.filter(c=>c.status==='pending_verification').length}</strong></div><p>最近200项登记范围<br/>原始路线、失败与每次复检均保留。</p></div>
  <div className="mf-lab-toolbar mf-rework-toolbar"><input aria-label="搜索返工任务" placeholder="搜索产品序列号、负责人或状态" value={query} onChange={e=>setQuery(e.target.value)}/><div><button className="mf-text" onClick={()=>void refresh()}>刷新返工任务</button>{user?.isAdmin&&<button className="mf-primary" onClick={openCreate}>编制返工计划</button>}</div></div>
  {error&&<p className="mf-error" role="alert">{error}</p>}
  <div className="mf-lab-layout"><section className="mf-panel mf-lab-register"><header><h2>返工任务</h2><small>{filtered.length}项</small></header>{filtered.map(c=><button key={c.id} className={selected===c.id?'selected':''} aria-pressed={selected===c.id} onClick={()=>choose(c.id)}><small>返工 #{c.id} / {c.owner}</small><strong>{c.unit_id}</strong><span>{states[c.status]}</span></button>)}{!filtered.length&&<div className="mf-empty"><h3>尚无匹配返工任务</h3><p>从原工艺节点的检验失败建立修复计划。</p></div>}</section>
  <section className="mf-panel mf-lab-detail">{current?<>
   <header><div><small>单件返工 #{current.id}</small><h2>{current.unit_id}</h2><p>原计划负责人 {current.owner} / {states[current.status]}</p></div><div className="mf-rework-actions">
    {current.status==='draft'&&<button className="mf-primary" onClick={()=>openAction('submit_plan')}>提交计划</button>}
    {current.status==='pending_review'&&user?.isAdmin&&<><button className="mf-primary" onClick={()=>openAction('approve')}>核验计划</button><button className="mf-text" onClick={()=>openAction('reject')}>退回计划</button></>}
    {['draft','pending_review','ready'].includes(current.status)&&(user?.isAdmin||current.created_by===user?.username)&&<button className="mf-text" onClick={()=>openAction('cancel')}>取消计划</button>}
    {current.status==='ready'&&<button className="mf-primary" onClick={()=>openAction('start')}>开始返工</button>}
    {current.status==='executing'&&<><button className="mf-primary" onClick={openRecord}>{current.next_step?'登记返工节点':'追加原项目复检'}</button><button className="mf-text" onClick={()=>openAction('submit_result')}>提交返工结果</button></>}
    {current.status==='pending_verification'&&user?.isAdmin&&<><button className="mf-primary" onClick={()=>openAction('close')}>核验并结束返工</button><button className="mf-text" onClick={()=>openAction('return_result')}>退回结果</button></>}
   </div></header><Suspense fallback={<p>正在读取当前责任…</p>}><ResponsibilityPanel key={current.id} kind="rework" id={String(current.id)} refreshKey={current.revision} /></Suspense>
   <div className="mf-rework-content"><p><Link to={'/manufacturing?section=trace&serial='+encodeURIComponent(current.unit_id)}>查看产品档案</Link> / 原路线 <Link to={'/manufacturing?section=routes&version='+current.plan.route_snapshot.id}>{current.plan.route_snapshot.version_label}</Link></p>
    <div className="mf-reference-note"><strong>原失败：{current.plan.failure.payload.title}</strong>{current.plan.failure.payload.measured!==null&&<p>原始测量 {current.plan.failure.payload.measured} {current.plan.failure.payload.unit} / 冻结范围 {current.plan.failure.payload.lower}～{current.plan.failure.payload.upper} {current.plan.failure.payload.unit}</p>}<p>{current.plan.failure.payload.evidence}</p><p>{date(current.plan.failure.payload.occurred_at||current.plan.failure.created_at)} / {current.plan.failure.payload.equipment_id}</p></div>
    <p>{current.plan.evidence}</p><p className="mf-source-warning">复检满足条件后，仍需独立核验质量异常与返工结果，才可继续原路线。返工核验不代表出厂放行。</p>
    <h3>冻结返工路线</h3><ol className="mf-rework-steps">{current.plan.steps.map((s,i)=><li key={s.id}><div><strong>{i+1}. {s.name}</strong><span>{current.progress.find(p=>p.step_id===s.id)?.completed?'已记录':current.next_step?.id===s.id?'当前节点':'待记录'}</span></div><p>{s.kind==='inspection'?'原项目同条件复检':'修复工序'} / {s.process_id||'独立检验'} / {s.equipment_ids.map(equipment).join('、')}</p>{s.measurement&&<p>冻结范围 {s.measurement.lower}～{s.measurement.upper} {s.measurement.unit}</p>}<details><summary>作业与判定依据</summary><p>{s.basis}</p>{s.measurement&&<p>{s.measurement.basis}</p>}<p>{s.calibration_required?'要求覆盖实际时间的已核验校准证书':'校准要求以原核验项目为依据'}</p></details></li>)}</ol>
    <h3>关联质量异常</h3><ul className="mf-rework-quality">{current.issues.map(i=><li key={i.id}><span>#{i.id} {i.title} / {i.status==='resolved'?'已核验':i.status==='open'?'待调查':'调查中'}</span>{i.status!=='resolved'&&(i.status==='open'||user?.isAdmin)&&<button className="mf-text" onClick={()=>{setQuality(i);setFormError('');setModal('quality')}}>{i.status==='open'?'登记异常调查':'核验质量异常'}</button>}</li>)}</ul>
    <details><summary>全部返工记录（{current.records.length}条，保留{current.failure_history}次复检失败）</summary>{current.records.map(r=><article className="mf-rework-record" key={r.id}><strong>{r.payload.title} / {r.payload.result==='fail'?'未满足原条件':r.payload.result==='pass'?'满足原条件':'作业登记'}</strong><p>{r.payload.measured!==null&&`${r.payload.measured} ${r.payload.unit} / `}{date(r.payload.occurred_at||r.created_at)} / {r.payload.equipment_id}</p><p>{r.payload.evidence}</p>{r.payload.calibration_reference&&<p>校准证书 {r.payload.calibration_reference.certificate}</p>}</article>)}</details>
    <details><summary>冻结计划指纹</summary><code className="mf-rework-hash">{current.plan_sha256}</code></details>
    <h3>计划与结果核验历史</h3>{current.actions.map(a=><article className="mf-rework-record" key={a.id}><strong>{actions[a.action]}</strong><p>{a.payload.evidence}</p>{a.payload.authorization_reference&&<p>作业授权 {a.payload.authorization_reference} / {a.payload.authorized_on}</p>}{a.payload.occurred_at&&<p>实际时间 {date(a.payload.occurred_at)}</p>}{a.payload.report&&<p>{a.payload.report_reference} / {a.payload.report.records.length}条返工记录 / {a.payload.report.failure_history}次复检失败</p>}{a.payload.report_sha256&&<details><summary>本次报告指纹</summary><code className="mf-rework-hash">{a.payload.report_sha256}</code></details>}<small>{a.actor} / {date(a.created_at)}</small></article>)}
   </div>
  </>:<div className="mf-empty"><h3>选择返工任务</h3><p>查看原失败、冻结修复计划、复检与核验历史。</p></div>}</section></div>
  {modal&&<dialog className="mf-modal mf-lab-editor" ref={dialog} aria-labelledby="mf-rework-title" onCancel={e=>{if(busy)e.preventDefault();else setModal(null)}}><header><h2 id="mf-rework-title">{modal==='create'?'编制返工计划':modal==='record'?'登记返工节点':modal==='quality'?quality?.status==='open'?'登记异常调查':'核验质量异常':actions[action]}</h2><button type="button" aria-label="关闭返工表单" disabled={busy} onClick={()=>setModal(null)}>×</button></header><form onSubmit={save}>
   {modal==='create'?<>
    <label>原检验失败<select required value={issueId} onChange={e=>void selectIssue(e.target.value)}><option value="">选择未核验质量异常</option>{issues.map(i=><option key={i.id} value={i.id}>{i.unit_id} / #{i.id} {i.title}</option>)}</select></label>
    {unit&&<p>{unit.id} / {unit.product_id} / {unit.route?.snapshot.version_label||'尚未关联工艺路线'}</p>}<p className="mf-muted">须为原冻结路线中的逐件或抽样检验失败，独立实验室异常按对应任务处置。原失败条件由系统生成复检节点，不能放宽。</p>
    <label>返工负责人<input name="owner" required maxLength={80} defaultValue={user?.displayName||user?.username}/></label>
    <div className="mf-lab-editor-section"><h3>修复工序</h3><button type="button" className="mf-text" disabled={repairs.length>=16} onClick={()=>setRepairs(old=>[...old,repair()])}>添加修复工序</button></div>{repairs.map((s,i)=><fieldset key={s.id}><legend>修复节点 {i+1}</legend><label>修复作业名称<input required minLength={2} maxLength={120} value={s.name} onChange={e=>patchRepair(i,{name:e.target.value})}/></label><label>对应三维工序<select required value={s.process_id} onChange={e=>patchRepair(i,{process_id:e.target.value,equipment_ids:[]})}><option value="">选择工序目录</option>{catalog.processes.map(p=><option key={p.id} value={p.id}>{p.id} / {p.name}</option>)}</select></label><label>修复设备<select required value={s.equipment_ids[0]||''} onChange={e=>patchRepair(i,{equipment_ids:[e.target.value]})}><option value="">选择该工序的目录设备</option>{catalog.equipment.filter(e=>e.sopId===s.process_id).map(e=><option key={e.id} value={e.id}>{e.name} / {e.id}</option>)}</select></label>{s.process_id&&!catalog.equipment.some(e=>e.sopId===s.process_id)&&<p className="mf-source-warning">三维目录中该工序尚无已映射设备，请先核实设备对应关系。</p>}<label>修复作业依据<textarea required minLength={4} maxLength={2000} value={s.basis} onChange={e=>patchRepair(i,{basis:e.target.value})}/></label>{repairs.length>1&&<button type="button" className="mf-text" onClick={()=>setRepairs(old=>old.filter((_,j)=>i!==j))}>移除此修复节点</button>}</fieldset>)}
    <p className="mf-muted">计划保存后冻结；核验前须核对正式作业依据。需要修订时取消未开始计划后重新编制，原计划保留。</p>
   </>:modal==='quality'&&quality?<><p>{quality.unit_id} / #{quality.id} {quality.title}</p><label>异常负责人<input name="owner" required maxLength={80} defaultValue={quality.owner||current?.owner}/></label><p className="mf-muted">质量核验需要同条件通过复检；已核验返工计划的修复节点不能跳过。</p></>:modal==='record'&&current?<>
    <label>返工节点<select value={stepId} onChange={e=>{setStepId(e.target.value);setMeasured('')}}>{(current.next_step?[current.next_step]:current.plan.steps.filter(s=>s.kind==='inspection')).map(s=><option key={s.id} value={s.id}>{s.name} / {s.id}</option>)}</select></label><label>实际设备<select name="equipment_id" key={stepId} required>{step?.equipment_ids.map(id=><option key={id} value={id}>{equipment(id)} / {id}</option>)}</select></label><p>{step?.basis}</p>
    {step?.kind==='inspection'&&<>{step.measurement&&<><p>原冻结范围 {step.measurement.lower}～{step.measurement.upper} {step.measurement.unit}</p><label>实际复检测量值<input required type="number" step="any" value={measured} onChange={e=>setMeasured(e.target.value)}/></label></>}<label>原项目复检结果<select disabled={!!step.measurement} value={verdict} onChange={e=>setResult(e.target.value)}><option value="pass">满足原项目条件</option><option value="fail">未满足原项目条件</option></select></label><CalibrationField key={stepId} equipmentId={step.equipment_ids[0]} required={step.calibration_required}/></>}
    <label>实际作业时间<input name="occurred_at" type="datetime-local" step="1" required defaultValue={localTime()}/></label>
   </>:current?<><p>{current.unit_id} / {states[current.status]}</p>{action==='approve'&&<><label>返工作业授权依据<input name="authorization_reference" required minLength={4} maxLength={300}/></label><label>实际授权日期<input name="authorized_on" required type="date"/></label><p className="mf-muted">核对冻结工序、设备、原项目复检条件和作业依据后登记核验。</p></>}{['start','submit_result'].includes(action)&&<label>{action==='start'?'实际返工开始时间':'返工报告完成时间'}<input name="occurred_at" required type="datetime-local" step="1" defaultValue={localTime()}/></label>}{action==='submit_result'&&<label>返工记录或报告定位<input name="report_reference" required minLength={4} maxLength={160}/></label>}{action==='close'&&<p>核验本次提交 {submitted?.payload.report_reference}，结束后可继续原路线，不代表出厂放行。</p>}</>:null}
   <label>作业或核验证据<textarea name="evidence" required minLength={4} maxLength={4000} rows={4}/></label>{formError&&<div className="mf-error" role="alert">{formError}<button type="button" className="mf-text" onClick={()=>{if(modal==='create')void selectIssue(issueId);else if(modal==='quality'&&quality)void refresh().then(()=>manufacturingApi.issues().then(r=>setQuality(r.data.find(i=>i.id===quality.id)||null)));else void refresh()}}>重新读取任务状态</button></div>}
   <button className="mf-primary" disabled={busy||modal==='create'&&!unit}>{busy?'保存中…':modal==='create'?'保存返工草案':modal==='record'?'保存返工记录':modal==='quality'?'保存异常处置':actions[action]}</button>
  </form></dialog>}
 </>
}
