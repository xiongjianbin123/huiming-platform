import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { Catalog, UnitRoute } from '../../api/manufacturing'
import type { LabDetail, LabTask } from './laboratoryTypes'
import type { FirstArticleDetail, FirstArticleGate } from './firstArticleTypes'
import { getUser } from '../../api/wmsAuthStorage'
import { submissionError } from './recordUtils'
import './LaboratoryWorkbench.css'
import './ReworkWorkbench.css'
import './FirstArticleWorkbench.css'

const statuses:Record<string,string>={planned:'首件执行中',pending_review:'范围待核验',released:'首件已核验',revoked:'已撤回核验',superseded:'已有替换计划'}
const actions:Record<string,string>={submit:'提交首件范围核验',approve:'核验首件范围',reject:'退回首件核验',revoke:'撤回首件核验',supersede:'替换首件计划'}
const triggers:Record<string,string>={production_start:'生产开工',version_change:'版本变更',equipment_change:'设备变更',restart:'恢复生产',other:'其他正式触发'}
const date=(s:string)=>new Date(s).toLocaleString('zh-CN',{hour12:false})

const ResponsibilityPanel=lazy(()=>import('./ResponsibilityPanel'))

export default function FirstArticleWorkbench({catalog,onChange}:{catalog:Catalog;onChange:()=>void}){
 const [params,setParams]=useSearchParams();const selected=Number(params.get('first_article'))||null;const user=getUser()
 const [list,setList]=useState<FirstArticleGate[]>([]);const [labs,setLabs]=useState<LabTask[]>([]);const [detail,setDetail]=useState<FirstArticleDetail|null>(null)
 const [query,setQuery]=useState('');const [error,setError]=useState('');const [formError,setFormError]=useState('');const [busy,setBusy]=useState(false)
 const [modal,setModal]=useState<'create'|'action'|null>(null);const [action,setAction]=useState('');const [lab,setLab]=useState<LabDetail|null>(null);const [route,setRoute]=useState<UnitRoute|null>(null)
 const [members,setMembers]=useState('');const [stepId,setStepId]=useState('');const [equipment,setEquipment]=useState('');const [previous,setPrevious]=useState<number|null>(null)
 const dialog=useRef<HTMLDialogElement>(null);const attempt=useRef<{hash:string;id:string}|null>(null)
 const load=useCallback(async()=>{try{const [g,l]=await Promise.all([manufacturingApi.firstArticles(),manufacturingApi.laboratory()]);setList(g.data.items);setLabs(l.data.items.filter(t=>t.status==='planned'&&['individual','sampling'].includes(t.scope)));setError('')}catch{setError('首件任务暂时无法读取，请刷新。')}},[])
 useEffect(()=>{void load()},[load])
 useEffect(()=>{if(!selected)return;let active=true;manufacturingApi.firstArticle(selected).then(r=>{if(active)setDetail(r.data)}).catch(()=>{if(active)setError('首件详情无法读取，请重新选择。')});return()=>{active=false}},[selected])
 useEffect(()=>{if(modal&&dialog.current&&!dialog.current.open)dialog.current.showModal()},[modal])
 const current=detail?.id===selected?detail:null
 const choose=(id:number)=>setParams({section:'firstArticles',first_article:String(id)})
 const refresh=async()=>{await load();if(selected)setDetail((await manufacturingApi.firstArticle(selected)).data)}
 const openCreate=(replace=false)=>{setPrevious(replace&&current?current.id:null);setMembers(replace&&current?Object.keys(current.plan.members).join('\n'):'');setLab(null);setRoute(null);setStepId('');setEquipment('');setFormError('');setModal('create')}
 const chooseLab=async(id:string)=>{setLab(null);setRoute(null);setStepId('');setEquipment('');setFormError('');if(!id)return;try{const l=(await manufacturingApi.labTask(Number(id))).data;setLab(l);if(!previous)setMembers(l.plan.samples.map(s=>s.unit_id).join('\n'));const u=l.plan.samples[0].unit_id;if(u)setRoute((await manufacturingApi.unit(u)).data.route||null)}catch{setFormError('关联试验任务或样品路线无法读取，请重新选择。')}}
 const step=route?.snapshot.content.steps.find(s=>s.id===stepId)
 const submitted=current?.actions.filter(a=>a.action==='submit').at(-1)
 const save=async(e:React.FormEvent<HTMLFormElement>)=>{
  e.preventDefault();setBusy(true);setFormError('');const f=new FormData(e.currentTarget)
  try{
   let fields:object
   if(modal==='create'){
    if(!lab||!route)throw new Error('先读取首件样品的已关联工艺版本')
    const ids=members.split(/[\s,，]+/).filter(Boolean);if(!ids.length||new Set(ids).size!==ids.length)throw new Error('适用单件不能为空或重复')
    const units=await Promise.all(ids.map(id=>manufacturingApi.unit(id)))
    fields={title:String(f.get('title')),owner:String(f.get('owner')),trigger:String(f.get('trigger')),trigger_basis:String(f.get('trigger_basis')),lab_task_id:lab.id,gate_step_id:stepId,equipment_id:equipment,member_revisions:Object.fromEntries(units.map(u=>[u.data.id,u.data.revision])),previous_id:previous,evidence:String(f.get('evidence'))}
   }else{if(!current)throw new Error('先选择首件任务');fields={revision:current.revision,member_revisions:Object.fromEntries(Object.entries(current.unit_states).map(([u,s])=>[u,s.revision])),action,evidence:String(f.get('evidence')),report_sha256:action==='approve'?submitted?.payload.report_sha256:''}}
   const hash=JSON.stringify({modal,selected:modal==='create'?null:selected,fields});if(attempt.current?.hash!==hash)attempt.current={hash,id:crypto.randomUUID()}
   const body={...fields,request_id:attempt.current!.id};const r=modal==='create'?await manufacturingApi.createFirstArticle(body):await manufacturingApi.actFirstArticle(selected!,body)
   setDetail(r.data);choose(r.data.id);onChange();attempt.current=null;setModal(null);await load()
  }catch(cause){setFormError(submissionError(cause,'首件记录未保存，请核对适用范围和最新状态。'))}finally{setBusy(false)}
 }
 const filtered=list.filter(g=>(g.title+' '+g.owner+' '+statuses[g.status]).includes(query))
 return <>
  <div className="mf-lab-summary"><div><span>未核验范围</span><strong>{list.filter(g=>['planned','pending_review','revoked'].includes(g.status)).length}</strong></div><div><span>等待首件核验</span><strong>{list.filter(g=>g.status==='pending_review').length}</strong></div><div><span>已核验范围</span><strong>{list.filter(g=>g.status==='released').length}</strong></div><p>最近200项登记范围<br/>只适用于冻结清单中的单件、版本与设备。</p></div>
  <div className="mf-lab-toolbar mf-rework-toolbar"><input aria-label="搜索首件任务" placeholder="搜索首件任务、负责人或状态" value={query} onChange={e=>setQuery(e.target.value)}/><div><button className="mf-text" onClick={()=>void refresh().catch(()=>setError('首件状态读取失败'))}>刷新首件任务</button>{user?.isAdmin&&<button className="mf-primary" onClick={()=>openCreate()}>建立首件关口</button>}</div></div>
  {error&&<p className="mf-error" role="alert">{error}</p>}
  <div className="mf-lab-layout"><section className="mf-panel mf-lab-register"><header><h2>首件范围</h2><small>{filtered.length}项</small></header>{filtered.map(g=><button key={g.id} className={selected===g.id?'selected':''} aria-pressed={selected===g.id} onClick={()=>choose(g.id)}><small>首件 #{g.id} / {g.owner}</small><strong>{g.title}</strong><span>{statuses[g.status]}</span></button>)}{!filtered.length&&<div className="mf-empty"><h3>尚无匹配首件任务</h3><p>先预约首件样品试验，再限定适用生产范围。</p></div>}</section>
  <section className="mf-panel mf-lab-detail">{current?<>
   <header><div><small>首件关口 #{current.id}</small><h2>{current.title}</h2><p>原计划负责人 {current.owner} / {statuses[current.status]}</p></div><div className="mf-rework-actions">{current.status==='planned'&&<button className="mf-primary" onClick={()=>{setAction('submit');setFormError('');setModal('action')}}>提交首件范围核验</button>}{current.status==='pending_review'&&user?.isAdmin&&['approve','reject'].map(a=><button key={a} className={a==='approve'?'mf-primary':'mf-text'} onClick={()=>{setAction(a);setFormError('');setModal('action')}}>{actions[a]}</button>)}{current.status==='released'&&user?.isAdmin&&<button className="mf-text" onClick={()=>{setAction('revoke');setFormError('');setModal('action')}}>撤回首件核验</button>}{['planned','released','revoked'].includes(current.status)&&user?.isAdmin&&<button className="mf-text" onClick={()=>openCreate(true)}>新建替换计划</button>}</div></header><Suspense fallback={<p>正在读取当前责任…</p>}><ResponsibilityPanel key={current.id} kind="first_article" id={String(current.id)} refreshKey={current.revision} /></Suspense>
   <div className="mf-rework-content"><div className="mf-reference-note"><strong>{triggers[current.plan.trigger]} / {current.plan.gate_step.name}</strong><p>{current.plan.trigger_basis}</p><p>{catalog.equipment.find(e=>e.id===current.plan.equipment_id)?.name} / {current.plan.equipment_id}</p><p>原版本 <Link to={'/manufacturing?section=routes&version='+current.plan.route_snapshot.id}>{current.plan.route_snapshot.version_label}</Link> / 批次 {Object.values(current.plan.members)[0].lot}</p></div><p>{current.plan.evidence}</p><p className="mf-source-warning">首件未核验或撤回时，适用单件的关口及后续工序暂停登记；仅首件样品可完成关口作业。核验后仍需逐件原路线检验与最终出厂放行。</p>
    <h3>冻结适用单件（{Object.keys(current.plan.members).length}台）</h3><ul className="mf-fai-members">{Object.keys(current.plan.members).map(u=><li key={u}><Link to={'/manufacturing?section=trace&serial='+encodeURIComponent(u)}>{u}</Link><span>{current.plan.samples.includes(u)?'首件样品':'适用单件'} / {current.unit_states[u].status==='held'?'质量待处置':'过程记录'}</span></li>)}</ul><p className="mf-muted">没有列出的单件不自动继承此首件核验，不能据此声称整个批次已核验。</p>
    <h3>首件检验依据与结果</h3><p><Link to={'/manufacturing?section=laboratory&lab_task='+current.lab_task_id}>{current.plan.laboratory.title} / 打开试验与报告</Link></p><p>登记 {current.laboratory.latest_results.length}/{current.laboratory.expected_results} 项 / 保留 {current.laboratory.failure_history} 次失败 / {current.laboratory.status==='closed'?'试验报告已核验':'试验报告尚未核验'}</p><ol className="mf-rework-steps">{current.plan.laboratory.plan.tests.map(t=><li key={t.id}><strong>{t.name}</strong><p>{catalog.equipment.find(e=>e.id===t.equipment_id)?.name} / {t.equipment_id}</p><p>{t.basis}</p>{t.lower!==null&&<p>冻结范围 {t.lower}～{t.upper} {t.unit}</p>}{current.laboratory.latest_results.filter(r=>r.test_id===t.id).map(r=><p key={r.id}>{r.sample_id} / {r.payload.measured??'定性记录'} {t.unit} / {r.payload.result==='pass'?'满足条件':'未满足条件'} / {date(r.payload.occurred_at)}</p>)}</li>)}</ol><p><Link to="/manufacturing?section=issues">查看质量异常调查与独立核验</Link></p>
    <details><summary>冻结首件计划指纹</summary><code className="mf-rework-hash">{current.plan_sha256}</code></details><h3>范围核验历史</h3>{current.actions.map(a=><article className="mf-rework-record" key={a.id}><strong>{actions[a.action]}</strong><p>{a.payload.evidence}</p>{a.payload.replacement_id&&<Link to={'/manufacturing?section=firstArticles&first_article='+a.payload.replacement_id}>打开替换首件计划 #{a.payload.replacement_id}</Link>}{a.payload.report&&<p>冻结试验报告 {a.payload.report.laboratory_report.report_reference} / 保留 {a.payload.report.laboratory_report.failure_history} 次失败</p>}{a.payload.report_sha256&&<details><summary>本次首件范围报告指纹</summary><code className="mf-rework-hash">{a.payload.report_sha256}</code></details>}<small>{a.actor} / {date(a.created_at)}</small></article>)}
   </div>
  </>:<div className="mf-empty"><h3>选择首件范围</h3><p>从具体样品、设备和版本核对生产条件。</p></div>}</section></div>
  {modal&&<dialog className="mf-modal mf-lab-editor" ref={dialog} aria-labelledby="mf-fai-title" onCancel={e=>{if(busy)e.preventDefault();else setModal(null)}}><header><h2 id="mf-fai-title">{modal==='create'?'建立首件关口':actions[action]}</h2><button type="button" aria-label="关闭首件表单" disabled={busy} onClick={()=>setModal(null)}>×</button></header><form onSubmit={save}>
   {modal==='create'?<><p><Link to="/manufacturing?section=laboratory">先到实验室预约逐件或抽样首件任务</Link></p>{previous&&<p className="mf-source-warning">替换首件 #{previous}，必须包含原全部单件并登记尚未过站的新样品；历史核验保留。</p>}<div className="mf-form-grid"><label>首件任务名称<input name="title" required minLength={2} maxLength={120}/></label><label>负责人<input name="owner" required maxLength={80} defaultValue={user?.displayName||user?.username}/></label></div><label>首件触发<select name="trigger">{Object.entries(triggers).map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label><label>触发与作业正式依据<textarea name="trigger_basis" required minLength={4} maxLength={2000} rows={3}/></label><label>尚未执行的首件试验任务<select value={lab?.id||''} onChange={e=>void chooseLab(e.target.value)} required><option value="">选择已预约逐件或抽样任务</option>{labs.map(t=><option key={t.id} value={t.id}>{t.title} / #{t.id}</option>)}</select></label>{lab&&<p>首件样品：{lab.plan.samples.map(s=>s.unit_id).join('、')}</p>}{lab&&!route&&<p className="mf-source-warning">首件样品尚未关联已核验工艺版本，请先到产品追溯关联。</p>}<label>保护生产关口<select required value={stepId} onChange={e=>{setStepId(e.target.value);setEquipment('')}}><option value="">选择原路线工序</option>{route?.snapshot.content.steps.filter(s=>s.kind==='process').map(s=><option key={s.id} value={s.id}>{s.name} / {s.process_id}</option>)}</select></label><label>本次核验生产设备<select required value={equipment} onChange={e=>setEquipment(e.target.value)}><option value="">选择关口允许设备</option>{step?.equipment_ids.map(id=><option key={id} value={id}>{catalog.equipment.find(e=>e.id===id)?.name} / {id}</option>)}</select></label><label>明确适用单件清单<textarea required value={members} rows={5} onChange={e=>setMembers(e.target.value)} placeholder="每行一个已绑定同批次、同版本的产品序列号"/></label><p className="mf-muted">首件样品必须列入。范围冻结后不能缩小或覆盖；计划生效即拦截范围内后续工序。触发依据须按公司现行规范核实。</p></>:<><p>{current?.title} / {current&&statuses[current.status]}</p>{action==='approve'&&<p>核对冻结单件范围、实际样品制造、全部项目及当前试验报告；此核验只允许继续原路线，不代表出厂放行。</p>}{action==='revoke'&&<p className="mf-source-warning">撤回会暂停本范围后续工序登记，已有生产历史保留。恢复需建立替换首件计划和新样品。</p>}</>}
   <label>首件作业或核验证据<textarea name="evidence" required minLength={4} maxLength={4000} rows={4}/></label>{formError&&<div className="mf-error" role="alert">{formError}<button className="mf-text" type="button" onClick={()=>void refresh().catch(()=>setFormError('状态读取失败，请重试'))}>重新读取首件状态</button></div>}<button className="mf-primary" disabled={busy||modal==='create'&&!route}>{busy?'保存中…':modal==='create'?'保存冻结首件计划':actions[action]}</button>
  </form></dialog>}
 </>
}
