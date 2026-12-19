import { useCallback,useEffect,useRef,useState } from 'react'
import { Link,useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { ReleaseCheck,ReleaseDetail,ReleaseDeclarations } from './releaseTypes'
import { getUser } from '../../api/wmsAuthStorage'
import { submissionError } from './recordUtils'
import './LaboratoryWorkbench.css'
import './ReworkWorkbench.css'
import './ReleaseWorkbench.css'
import './OrderDirectory.css'
import ReleaseUnitDirectory from './ReleaseUnitDirectory'
import {createLatestReader} from './latestReader'
import type {ReadState} from './latestReader'
const statuses:Record<string,string>={pending_review:'等待独立核验',released:'当前放行有效',evidence_changed:'证据变化，需重新核验',rejected:'已退回',revoked:'已撤回放行'}
const actions:Record<string,string>={approve:'核验并登记放行',reject:'退回放行申请',revoke:'撤回放行'}
const declarations:[keyof Omit<ReleaseDeclarations,'first_article_required'>,string][]=[['bom_material','BOM与物料符合性'],['assembly_configuration','装配与配置符合性'],['labels_packaging','标识与包装符合性'],['final_test','最终检验正式报告'],['first_article_basis','首件适用规范或豁免依据']]
const date=(s:string)=>new Date(s).toLocaleString('zh-CN',{hour12:false})
export default function ReleaseWorkbench({onChange}:{onChange:()=>void}){
 const [params,setParams]=useSearchParams();const selected=Number(params.get('release'))||null;const unitParam=params.get('release_unit')||'';const user=getUser()
 const q=params.get('release_q')||'',rawOffset=params.get('release_offset')||'0',offset=/^\d+$/.test(rawOffset)?Number(rawOffset):-1
 const [refreshVersion,setRefreshVersion]=useState(0)
 type Page=Awaited<ReturnType<typeof manufacturingApi.releaseDirectory>>['data']
 const scope=JSON.stringify([q,offset,refreshVersion])
 const [directory,setDirectory]=useState<{scope:string;data?:Page;error?:string}|null>(null)
 const page=directory?.scope===scope?directory:null,items=page?.data?.items||[]
 const identity=JSON.stringify([selected,unitParam]),readKey=JSON.stringify([identity,refreshVersion])
 const [reading,setReading]=useState<{key:string;state:ReadState<{detail:ReleaseDetail|null;check:ReleaseCheck}>}|null>(null)
 const reader=useRef(createLatestReader<{detail:ReleaseDetail|null;check:ReleaseCheck}>())
 const result=reading?.key===readKey?reading.state:null
 const current=result?.status==='ready'?result.value.detail:null,candidate=result?.status==='ready'?result.value.check:null
 const [serial,setSerial]=useState(unitParam);const [formError,setFormError]=useState('');const [modalState,setModalState]=useState<{identity:string;mode:'submit'|'action';sha:string}|null>(null);const [action,setAction]=useState('');const [busy,setBusy]=useState(false),[showCandidates,setShowCandidates]=useState(false)
 const modal=modalState?.identity===identity?modalState.mode:null
 const setModal=(mode:'submit'|'action'|null)=>setModalState(mode?{identity,mode,sha:candidate?.snapshot_sha256||''}:null)
 const dialog=useRef<HTMLDialogElement>(null);const attempt=useRef<{hash:string;id:string}|null>(null)
 const load=useCallback(async()=>{setRefreshVersion(v=>v+1)},[])
 useEffect(()=>{let active=true;manufacturingApi.releaseDirectory(q,offset).then(r=>{if(active)setDirectory({scope,data:r.data})}).catch(()=>{if(active)setDirectory({scope,error:'放行档案目录暂不可读取，请重新查询。'})});return()=>{active=false}},[q,offset,scope])
 useEffect(()=>{
  const controller=reader.current
  if(selected||unitParam)void controller.read(async()=>{const detail=selected?(await manufacturingApi.release(selected)).data:null;const check=(await manufacturingApi.releaseCheck(detail?.unit_id||unitParam)).data;return {detail,check}},state=>setReading({key:readKey,state}))
  return()=>controller.cancel()
 },[selected,unitParam,readKey])
 useEffect(()=>{if(modal&&dialog.current&&!dialog.current.open)dialog.current.showModal()},[modal])
 const chooseUnit=(s:string)=>{if(busy)return;setSerial(s);const next=new URLSearchParams(params);next.delete('release');next.set('release_unit',s);setParams(next);setRefreshVersion(v=>v+1)}
 const choose=(id:number)=>{if(busy)return;const next=new URLSearchParams(params);next.delete('release_unit');next.set('release',String(id));setParams(next);setRefreshVersion(v=>v+1)}
 const queryDirectory=(query:string,nextOffset:number)=>{const next=new URLSearchParams(params);next.set('release_q',query);next.set('release_offset',String(nextOffset));setParams(next);setRefreshVersion(v=>v+1)}
 const refresh=load
 const error=page?.error||(result?.status==='error'?'放行档案或当前证据暂不可读取，请重新读取。':'')
 const save=async(e:React.FormEvent<HTMLFormElement>)=>{
  e.preventDefault();setBusy(true);setFormError('');const f=new FormData(e.currentTarget)
  try{
   let fields:object
   if(modal==='submit'){
    if(!candidate)throw new Error('先读取当前单件放行检查')
    if(modalState?.sha!==candidate.snapshot_sha256)throw new Error('当前证据已变化，请关闭表单重新核对后提交')
    const values=Object.fromEntries(declarations.map(([key])=>[key,{reference:String(f.get(key+'_reference')),evidence:String(f.get(key+'_evidence'))}]))
    fields={unit_id:candidate.snapshot.unit.id,unit_revision:candidate.snapshot.unit.revision,snapshot_sha256:candidate.snapshot_sha256,declarations:{...values,first_article_required:f.get('first_article_required')==='yes'},authorization_reference:String(f.get('authorization_reference')),authorized_on:String(f.get('authorized_on')),evidence:String(f.get('evidence'))}
   }else{if(!current)throw new Error('先选择放行档案');fields={revision:current.revision,action,evidence:String(f.get('evidence')),snapshot_sha256:action==='approve'?current.snapshot_sha256:''}}
   const hash=JSON.stringify({modal,selected,fields});if(attempt.current?.hash!==hash)attempt.current={hash,id:crypto.randomUUID()}
   const body={...fields,request_id:attempt.current!.id};const r=modal==='submit'?await manufacturingApi.submitRelease(body):await manufacturingApi.actRelease(selected!,body)
   const next=new URLSearchParams(params);next.delete('release_unit');next.set('release',String(r.data.id));setParams(next);attempt.current=null;setModal(null);onChange();await load()
  }catch(cause){setFormError(submissionError(cause,'放行记录未保存，请检查当前证据和核验权限'))}finally{setBusy(false)}
 }
 return <>
  <div className="mf-lab-summary"><div><span>等待独立核验</span><strong>{page?.data?items.filter(i=>i.effective_status==='pending_review').length:'—'}</strong></div><div><span>当前放行有效</span><strong>{page?.data?items.filter(i=>i.effective_status==='released').length:'—'}</strong></div><div><span>证据变化待核查</span><strong>{page?.data?items.filter(i=>i.effective_status==='evidence_changed').length:'—'}</strong></div><p>本页放行状态 / 完整目录共 {page?.data?.total??'—'} 份<br/>按当前证据读取，不自动发货或扣库。</p></div>
  <form className="mf-lab-toolbar mf-release-search" onSubmit={e=>{e.preventDefault();if(serial.trim())chooseUnit(serial.trim())}}><input aria-label="待放行产品序列号" value={serial} onChange={e=>setSerial(e.target.value)} placeholder="输入完整序列号读取放行检查" required/><button className="mf-primary">读取单件检查</button><button type="button" className="mf-text" onClick={()=>void refresh()}>刷新当前证据</button></form>
  {error&&<p className="mf-error" role="alert">{error}</p>}{result?.status==='loading'&&<p role="status">正在读取当前放行依据…</p>}
  <div className={'mf-lab-layout mf-release-layout'+(candidate?' has-selection':'')}><section className="mf-panel mf-lab-register"><header><h2>放行档案</h2><small>{page?.data?.total??'—'}份</small></header>
   <form className="od-query mf-release-directory-query" onSubmit={e=>{e.preventDefault();queryDirectory(String(new FormData(e.currentTarget).get('release_query')||'').trim(),0)}}><label>查询放行档案<input name="release_query" key={q} defaultValue={q} maxLength={100} disabled={busy} placeholder="序列号、依据编号或提交人"/></label><button disabled={busy}>查询档案</button></form>
   {!page&&<p role="status">正在读取放行档案目录…</p>}{page?.error&&<button className="mf-text" disabled={busy} onClick={()=>void load()}>重读放行目录</button>}
   {items.map(i=><button disabled={busy} key={i.id} className={selected===i.id?'selected':''} onClick={()=>choose(i.id)} aria-pressed={selected===i.id}><small>放行 #{i.id} / {date(i.created_at)}</small><strong>{i.unit_id}</strong><span>{statuses[i.effective_status]}</span></button>)}{page?.data&&!items.length&&<div className="mf-empty"><h3>{page.data.total?'当前页没有放行档案':q?'没有符合查询的档案':'尚无放行档案'}</h3><p>查询正式依据，或读取实际产品与生产证据。</p></div>}
   {page?.data&&<nav className="od-pagination" aria-label="放行档案分页"><button type="button" disabled={busy||offset<=0} onClick={()=>queryDirectory(q,Math.max(0,offset-25))}>上一页档案</button><span>{items.length?offset+1:0}–{items.length?offset+items.length:0} / {page.data.total}</span><button type="button" disabled={busy||!page.data.has_more} onClick={()=>queryDirectory(q,offset+25)}>下一页档案</button></nav>}
   <details className="mf-release-candidates" onToggle={e=>setShowCandidates(e.currentTarget.open)}><summary>选择已登记产品</summary>{showCandidates&&<ReleaseUnitDirectory selected={candidate?.snapshot.unit.id||unitParam} busy={busy} onSelect={chooseUnit}/>}</details></section>
  <section className="mf-panel mf-lab-detail"><header><div><small>最终放行核验</small><h2>{candidate?.snapshot.unit.id||'读取一台产品'}</h2>{candidate&&<p>{candidate.snapshot.unit.product_id} / 批次 {candidate.snapshot.unit.lot}</p>}</div><div className="mf-rework-actions">{candidate&&!current&&<button className="mf-primary" disabled={busy||!candidate.software_ready} onClick={()=>{attempt.current=null;setFormError('');setModal('submit')}}>提交放行申请</button>}{current?.status==='pending_review'&&user?.isAdmin&&user.username!==current.created_by&&['approve','reject'].map(a=><button key={a} disabled={busy||(a==='approve'&&!current.evidence_current)} className={a==='approve'?'mf-primary':'mf-text'} onClick={()=>{setAction(a);setFormError('');setModal('action')}}>{actions[a]}</button>)}{current?.status==='released'&&user?.isAdmin&&<button className="mf-text" disabled={busy} onClick={()=>{setAction('revoke');setFormError('');setModal('action')}}>撤回放行</button>}</div></header>
   <div className="mf-rework-content">{candidate?<>
    {current&&<div className={current.evidence_current?'mf-reference-note':'mf-source-warning'}><strong>放行 #{current.id} / {statuses[current.effective_status]}</strong><p>提交人 {current.created_by} / {date(current.created_at)}</p>{current.effective_status==='evidence_changed'&&<p>原核验历史保留，当前证据已变化。需先退回或撤回，再读取单件检查重新提交。</p>}{current.status==='pending_review'&&user?.username===current.created_by&&<p>请由另一位授权管理员独立核验，提交人不能核验自己的申请。</p>}</div>}
    <div className="mf-release-links"><Link to={'/manufacturing?section=trace&serial='+encodeURIComponent(candidate.snapshot.unit.id)}>完整产品追溯</Link><Link to={'/manufacturing?section=genealogy&node_kind=unit&node='+encodeURIComponent(candidate.snapshot.unit.id)}>装配与物料谱系</Link>{candidate.snapshot.route&&<Link to={'/manufacturing?section=routes&version='+candidate.snapshot.route.version_id}>{candidate.snapshot.route.snapshot.version_label}</Link>}</div>
    <h3>当前软件检查</h3><p className="mf-muted">读取于 {date(candidate.captured_at)}。通过只说明已登记记录满足检查，正式符合性仍需人员核验。</p><ul className="mf-release-checks">{candidate.checks.map(c=><li key={c.id} className={c.state==='no_records'?'no-records':c.passed?'pass':'blocked'}><span>{c.state==='no_records'?'—':c.passed?'✓':'!'}</span><div><strong>{c.label}</strong><p>{c.detail}</p></div></li>)}</ul>{!candidate.first_article_registered&&<p className="mf-source-warning">未登记首件适用范围。需按正式规范确认首件适用；如不适用，必须提交豁免或不适用依据，不能自动视为已做首件。</p>}
    <p className="mf-muted">当前保留 {candidate.snapshot.events.length} 条过程记录、{candidate.snapshot.issues.length} 条失败调查；谱系 {candidate.snapshot.genealogy.nodes.length} 个对象 / {candidate.snapshot.genealogy.materials.length} 条用料关联。物料记录完整性不能代替正式BOM数量、型号与版本符合性核验。</p>
    {current?<><h3>冻结人工核验证据</h3><p>正式依据 {current.authorization_reference} / {current.authorized_on}</p><p>{current.evidence}</p>{declarations.map(([k,label])=><article className="mf-rework-record" key={k}><strong>{label}</strong><p>{current.declarations[k].reference}</p><p>{current.declarations[k].evidence}</p>{k==='first_article_basis'&&<small>{current.declarations.first_article_required?'声明首件适用':'声明不适用，依据需由核验人核实'}</small>}</article>)}<details><summary>冻结证据范围与指纹</summary><p>冻结 {current.snapshot.events.length} 条原过程 / {current.snapshot.issues.length} 条失败调查 / {current.snapshot.genealogy.nodes.length} 个谱系对象。</p><code className="mf-rework-hash">{current.snapshot_sha256}</code></details><h3>放行核验历史</h3>{current.actions.map(a=><article className="mf-rework-record" key={a.id}><strong>{actions[a.action]}</strong><p>{a.payload.evidence}</p><small>{a.actor} / {date(a.created_at)}</small></article>)}{['rejected','revoked'].includes(current.status)&&<button className="mf-text" onClick={()=>chooseUnit(current.unit_id)}>读取当前检查并建立新申请</button>}</>:<div className="mf-reference-note"><strong>仍需正式人工核验</strong><p>BOM/物料、装配配置、标识包装、最终检验报告及首件适用依据分别提供记录定位和核验证据。平台无法从缺失规范自动判定符合性。</p></div>}
   </>:<div className="mf-empty"><h3>核对全过程后再放行</h3><p>输入完整序列号，或选择左侧已登记产品。</p></div>}</div>
  </section></div>
  {modal&&<dialog key={identity} ref={dialog} className="mf-modal mf-lab-editor" aria-labelledby="mf-release-title" onCancel={e=>{if(busy)e.preventDefault();else setModal(null)}}><header><h2 id="mf-release-title">{modal==='submit'?'提交最终放行核验':actions[action]}</h2><button type="button" aria-label="关闭放行表单" disabled={busy} onClick={()=>setModal(null)}>×</button></header><form onSubmit={save}>{modal==='submit'?<><p>{candidate?.snapshot.unit.id} / 当前检查证据将冻结保存。</p><label>正式放行依据编号<input name="authorization_reference" required minLength={4} maxLength={300}/></label><label>依据生效日期<input name="authorized_on" type="date" required/></label><label>首件规范适用性<select name="first_article_required" defaultValue="yes"><option value="yes">本单件需要已核验首件范围</option><option value="no">正式规范确认不适用，提交依据</option></select></label>{declarations.map(([key,label])=><fieldset key={key} className="mf-release-declaration"><legend>{label}</legend><label>记录定位或报告编号<input name={key+'_reference'} required minLength={4} maxLength={300}/></label><label>核验内容与证据<textarea name={key+'_evidence'} required minLength={4} maxLength={2000} rows={3}/></label></fieldset>)}<p className="mf-source-warning">以上为人工核验声明，需查阅对应正式资料。提交后由不同的授权管理员核验；本操作不发货、不扣库存。</p></>:<p>{current?.unit_id} / {current&&statuses[current.effective_status]}。{action==='approve'?'核对冻结证据及每项正式资料，登记当前放行决定。':'历史记录保留，后续申请另行核验。'}</p>}<label>{modal==='submit'?'申请说明与完整证据':'核验或撤回证据'}<textarea name="evidence" required minLength={4} maxLength={4000} rows={4}/></label>{candidate&&modalState?.sha!==candidate.snapshot_sha256&&<p role="alert" className="mf-error">当前证据已变化，请关闭表单重新核对后再提交。</p>}{formError&&<div className="mf-error" role="alert">{formError}<button className="mf-text" type="button" onClick={()=>void refresh().catch(()=>setFormError('当前证据读取失败'))}>重新读取当前证据</button></div>}<button className="mf-primary" disabled={busy||!candidate||!modalState||modalState.sha!==candidate.snapshot_sha256}>{busy?'保存中…':modal==='submit'?'冻结证据并提交':actions[action]}</button></form></dialog>}
 </>
}
