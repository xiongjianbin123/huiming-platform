import { isAxiosError } from 'axios'
import { useCallback,useEffect,useRef,useState } from 'react'
import { Link,useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type {DeliveryList,DeliveryDetail,DeliveryCandidates} from './deliveryTypes'
import RecordDialog from './RecordDialog'
import {submissionError,useSubmission} from './recordUtils'
import './DeliveryWorkbench.css'

const statuses:Record<string,string>={draft:'待编制核对',submitted:'等待内容核对',reviewed:'资料内容已核对',withdrawn:'已撤回',source_changed:'原放行依据已变化'}
const actionNames={submit:'提交内容核对',review:'独立核对资料内容',reject:'退回资料包',withdraw:'撤回资料包'}
type Action=keyof typeof actionNames
const time=(v:string)=>new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
const offsetValue=(v:string|null)=>{const n=Number(v||0);return Number.isInteger(n)&&n>=0&&n<=5000?n:0}

export default function DeliveryWorkbench({refreshKey=0}:{refreshKey?:number}) {
 const [params,setParams]=useSearchParams(),q=params.get('delivery_q')||'',state=params.get('delivery_state')||'',offset=offsetValue(params.get('delivery_offset')),selected=params.get('delivery_id')||''
 const [list,setList]=useState<DeliveryList|null>(null),[detail,setDetail]=useState<DeliveryDetail|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(false)
 const [modal,setModal]=useState<'create'|'action'|null>(null),[busy,setBusy]=useState(false),[formError,setFormError]=useState(''),[frozen,setFrozen]=useState<{record:DeliveryDetail;action:Action}|null>(null)
 const [candidates,setCandidates]=useState<DeliveryCandidates|null>(null),[candidateError,setCandidateError]=useState(''),[candidateQ,setCandidateQ]=useState(''),[candidateOffset,setCandidateOffset]=useState(0),[releaseIds,setReleaseIds]=useState<number[]>([])
 const [candidateRefresh,setCandidateRefresh]=useState(0),requests=useRef(0),inFlight=useRef(false),submission=useSubmission()
 const update=(changes:Record<string,string>)=>{const next=new URLSearchParams(params);next.set('section','delivery');Object.entries(changes).forEach(([k,v])=>v?next.set(k,v):next.delete(k));setParams(next)}
 const load=useCallback(async(clear=true)=>{
  if(!clear&&inFlight.current)return
  const selectedId=/^\d+$/.test(selected)&&Number.isSafeInteger(Number(selected))&&Number(selected)>0?Number(selected):null
  const request=++requests.current;inFlight.current=true;setLoading(true);setError('');if(clear){setList(null);setDetail(null)}
  const reads=await Promise.allSettled([manufacturingApi.delivery(q,state,offset),selectedId?manufacturingApi.deliveryDetail(selectedId):Promise.resolve(null)])
  if(request!==requests.current)return
  inFlight.current=false;setLoading(false);if(document.hidden){setList(null);setDetail(null);return}
  const [a,b]=reads
  if(a.status==='fulfilled')setList(a.value.data);else{setList(null);setDetail(null);if(isAxiosError(a.reason)&&[401,403].includes(a.reason.response?.status||0)){setModal(null);setFrozen(null);setCandidates(null);setReleaseIds([])}setError(submissionError(a.reason,'交付准备暂不可读取；仅授权管理员可查阅。'));return}
  if(b.status==='fulfilled')setDetail(b.value?.data||null);else{setDetail(null);setError(submissionError(b.reason,'原资料包暂不可核对。'))}
  if(selected&&!selectedId)setError('资料包编号无效，请重新选择原记录。')
 },[q,state,offset,selected])
 useEffect(()=>{
  const cancel=()=>{++requests.current;inFlight.current=false;setList(null);setDetail(null);setLoading(false)}
  const visible=()=>{cancel();if(!document.hidden)void load()}
  const reread=()=>{if(!document.hidden)void load()}
  if(!document.hidden)void load()
  const timer=window.setInterval(()=>{if(!document.hidden)void load(false)},15000)
  document.addEventListener('visibilitychange',visible);window.addEventListener('pageshow',reread);window.addEventListener('focus',reread)
  return()=>{cancel();window.clearInterval(timer);document.removeEventListener('visibilitychange',visible);window.removeEventListener('pageshow',reread);window.removeEventListener('focus',reread)}
 },[load,refreshKey])
 useEffect(()=>{
  if(modal!=='create'){setCandidates(null);return}
  let active=true;setCandidates(null);setCandidateError('')
  manufacturingApi.deliveryCandidates(candidateQ,candidateOffset).then(r=>{if(active)setCandidates(r.data)}).catch(c=>{if(active)setCandidateError(submissionError(c,'放行候选暂不可读取。'))})
  return()=>{active=false}
 },[modal,candidateQ,candidateOffset,candidateRefresh])
 const create=()=>{setReleaseIds([]);setCandidateQ('');setCandidateOffset(0);setFormError('');setModal('create')}
 const act=(action:Action)=>{if(detail){setFrozen({record:detail,action});setFormError('');setModal('action')}}
 const latest=async()=>{if(!frozen)return;setBusy(true);try{const r=await manufacturingApi.deliveryDetail(frozen.record.id);setFrozen({action:frozen.action,record:r.data});setDetail(r.data);setFormError('已重读原依据；填写内容保留，请核对当前状态和资料预览后选择下一步。')}catch(c){setFormError(submissionError(c,'最新依据暂不可读取。'))}finally{setBusy(false)}}
 const save=async(e:React.FormEvent<HTMLFormElement>)=>{
  e.preventDefault();const data=new FormData(e.currentTarget);setFormError('');setBusy(true)
  try{
   if(modal==='create'){
    if(!releaseIds.length)throw new Error('selection')
    const fields=Object.fromEntries(['title','recipient_label','document_reference','public_note'].map(k=>[k,String(data.get(k)||'')]))
    const r=await manufacturingApi.createDelivery(submission({...fields,release_ids:releaseIds}));update({delivery_id:String(r.data.id)})
   }else if(frozen){
    await manufacturingApi.actDelivery(frozen.record.id,submission({revision:frozen.record.revision,action:frozen.action,content_sha256:frozen.action==='withdraw'?'':frozen.record.content_sha256,reference:String(data.get('reference')||''),evidence:String(data.get('evidence')||'')}));void load()
   }
   setModal(null)
  }catch(c){setFormError(c instanceof Error&&c.message==='selection'?'至少选择一个当前可核对的放行对象。':submissionError(c,'资料包保存失败，请保留输入并重新核对原依据。'))}
  finally{setBusy(false)}
 }
 const actionUnavailable=frozen?(frozen.action==='withdraw'&&frozen.record.status==='withdrawn'?'资料包已撤回，原输入保留供核查；不能重复撤回。':frozen.action!=='withdraw'&&frozen.record.status!==(frozen.action==='submit'?'draft':'submitted')?'当前资料包状态不允许此操作，请回原记录核查。':(frozen.action==='submit'||frozen.action==='review')&&!frozen.record.source_current?'原放行依据已变化，请核查原放行并重新编制资料包。':frozen.action==='review'&&[frozen.record.created_by,frozen.record.latest_submitter].includes(frozen.record.viewer_username)?'请由不同于编制人与当前提交人的授权管理员核对内容。':''):''
 const reviewBlocked=!!detail&&[detail.created_by,detail.latest_submitter].includes(detail.viewer_username)
 return <div className="mdel-workbench">
  <section className="mdel-entry"><div><h2>先核对内容，再交付资料。</h2><p>把明确对象与客户预览一起冻结，沿原放行记录核查每一次交付准备。</p></div><button className="mf-primary" disabled={!list} onClick={create}>编制交付资料包</button></section>
  <p className="mdel-boundary">资料内容核对完成后，请到客户授权空间明确访问对象和期限，并由独立人员核对发布。 <Link to="/manufacturing?section=customerAccess">管理客户授权</Link></p>
  <form className="mdel-filter" onSubmit={e=>{e.preventDefault();const value=String(new FormData(e.currentTarget).get('q')||'').trim();if(value===q&&!offset)void load();else update({delivery_q:value,delivery_offset:''})}}><label><span>查找资料包</span><input key={q} name="q" defaultValue={q} maxLength={120} placeholder="客户、资料编号、产品或序列号"/></label><label><span>资料状态</span><select value={state} onChange={e=>{const form=e.currentTarget.form;update({delivery_state:e.target.value,delivery_q:form?String(new FormData(form).get('q')||'').trim():q,delivery_offset:''})}}><option value="">全部状态</option>{Object.entries(statuses).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label><button>查找</button><button type="button" onClick={()=>void load()}>重新读取</button></form>
  {error&&<div className="mf-error" role="alert">{error}</div>}{loading&&!list&&<p role="status">正在核对原资料与放行依据…</p>}
  {list?.partial&&<section className="mdel-warning" role="alert"><strong>部分资料包原记录不可核对</strong>{list.problems.map(p=><p key={p.package_id}><button onClick={()=>update({delivery_id:String(p.package_id)})}>原资料包 #{p.package_id}</button> {p.reason}</p>)}</section>}
  {list&&<div className="mdel-layout"><section className="mdel-list" aria-label="交付资料包清单"><h3>资料包 {list.total} 份</h3>{list.items.map(p=><button key={p.id} aria-pressed={selected===String(p.id)} onClick={()=>update({delivery_id:String(p.id)})}><small>#{p.id} / {statuses[p.effective_status]}</small><strong>{p.title}</strong><span>{p.recipient_label}</span><span>{p.document_reference} / {p.units} 个单件</span></button>)}{!list.items.length&&<p>{offset?'本页没有资料包，请缩小筛选或返回上一页。':'尚未编制资料包。从已登记并核验的放行对象开始，准备明确的客户预览内容。'}</p>}{(offset>0||list.has_more)&&<nav aria-label="交付资料分页"><button disabled={!offset} onClick={()=>update({delivery_offset:String(Math.max(0,offset-list.limit))})}>上一页</button><span>第 {Math.floor(offset/list.limit)+1} 页</span><button disabled={!list.has_more||offset+list.limit>5000} onClick={()=>update({delivery_offset:String(offset+list.limit)})}>下一页</button></nav>}</section>
   <section className="mdel-detail" aria-label="交付资料包详情">{detail?<><header><div><small>原资料包 #{detail.id} / {statuses[detail.effective_status]}</small><h2>{detail.title}</h2><p>编制人 {detail.created_by} / {time(detail.created_at)}</p></div><div>{detail.status==='draft'&&<button disabled={!detail.source_current} onClick={()=>act('submit')}>提交内容核对</button>}{detail.status==='submitted'&&<><button disabled={reviewBlocked||!detail.source_current} onClick={()=>act('review')}>独立核对内容</button><button onClick={()=>act('reject')}>退回编制</button></>}{detail.status!=='withdrawn'&&<button onClick={()=>act('withdraw')}>撤回资料包</button>}</div></header>
    {!detail.source_current&&<section className="mdel-warning" role="alert"><strong>原放行依据已变化，当前资料包不能继续核对或用于交付</strong>{detail.source_problems.map(p=><p key={p.release_id}><Link to={'/manufacturing?section=releases&release='+p.release_id}>原放行 #{p.release_id}</Link> {p.reason}</p>)}<p>原预览和核对历史保留；核查原放行后编制新资料包。</p></section>}{reviewBlocked&&detail.status==='submitted'&&<p className="mdel-warning">请由不同于编制人与当前提交人的授权管理员核对内容。</p>}
    <article className="mdel-preview" aria-label="客户资料内容预览"><header><span>汇铭 · 制造交付资料</span><small>内部预览</small></header><h2>{detail.public_preview.title}</h2><dl><div><dt>交付对象</dt><dd>{detail.public_preview.recipient_label}</dd></div><div><dt>资料编号</dt><dd>{detail.public_preview.document_reference}</dd></div></dl>{detail.public_preview.note&&<p className="mdel-note">{detail.public_preview.note}</p>}<div className="mdel-units">{detail.public_preview.units.map(u=><section key={u.serial}><h3>{u.product_family} · {u.product_name}</h3><dl><div><dt>产品编号</dt><dd>{u.product_id}</dd></div><div><dt>产品序列号</dt><dd>{u.serial}</dd></div><div><dt>放行核验日期</dt><dd>{u.release_date}</dd></div></dl></section>)}</div></article>
    <details className="mdel-evidence"><summary>核对原放行依据与冻结指纹</summary>{detail.sources.map(s=><p key={s.release_id}><Link to={'/manufacturing?section=releases&release='+s.release_id}>放行 #{s.release_id} / {s.unit.serial}</Link><code>{s.snapshot_sha256}</code></p>)}<strong>资料包内容指纹</strong><code>{detail.content_sha256}</code><p>{detail.basis}</p></details>
    <section className="mdel-history"><h3>资料包核对履历</h3>{detail.actions.map(a=><article key={a.id}><strong>{actionNames[a.action as Action]}</strong><small>{a.actor} / {time(a.created_at)}</small><p>{a.payload.reference}</p><p>{a.payload.evidence}</p></article>)}{!detail.actions.length&&<p>尚未提交内容核对。</p>}</section><small className="mdel-sync">原依据读取于 {time(detail.checked_at)}，页面可见时每15秒重读。</small>
   </>:<div className="mdel-empty"><h2>一份资料包，对应明确的产品。</h2><p>选择原资料包，查看客户将看到的字段、原放行依据与核对履历。</p><Link to="/manufacturing?section=releases">查看最终放行档案</Link></div>}</section>
  </div>}
  {modal&&<RecordDialog className="mdel-dialog" title={modal==='create'?'编制交付资料包':frozen? actionNames[frozen.action]:'资料内容核对'} busy={busy} onClose={()=>setModal(null)}><form className="mdel-form" onSubmit={save}>{modal==='create'?<><label>资料包标题<input name="title" required minLength={2} maxLength={120}/></label><label>交付对象名称<input name="recipient_label" required minLength={2} maxLength={120}/></label><label>对外资料编号<input name="document_reference" required minLength={4} maxLength={120}/></label><label>客户预览说明<textarea name="public_note" maxLength={2000} rows={3}/></label><fieldset><legend>选择当前可核对的放行对象</legend><label>查找放行对象<input defaultValue={candidateQ} maxLength={120} onBlur={e=>{setCandidateQ(e.target.value.trim());setCandidateOffset(0)}} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();setCandidateQ(e.currentTarget.value.trim());setCandidateOffset(0);setCandidateRefresh(v=>v+1)}}} placeholder="序列号、产品或放行编号"/></label><button type="button" onClick={()=>setCandidateRefresh(v=>v+1)}>重新核对候选</button>{candidateError&&<p role="alert">{candidateError}</p>}{candidates?.partial&&<p className="mdel-warning">部分原放行依据变化或不可核对，未列为候选。{candidates.problems.map(p=><Link key={p.release_id} to={'/manufacturing?section=releases&release='+p.release_id}>核查原放行 #{p.release_id}</Link>)}</p>}{candidates?.items.map(c=><label className="mdel-choice" key={c.release_id}><input type="checkbox" checked={releaseIds.includes(c.release_id)} disabled={!releaseIds.includes(c.release_id)&&releaseIds.length>=100} onChange={e=>setReleaseIds(ids=>e.target.checked?[...ids,c.release_id]:ids.filter(i=>i!==c.release_id))}/><span>放行 #{c.release_id} / {c.unit.serial}<small>{c.unit.product_name} / {c.unit.release_date}</small></span></label>)}{candidates&&!candidates.items.length&&<p>当前没有符合筛选且证据一致的放行对象；请先完成原放行核验。</p>}{!candidates&&!candidateError&&<p role="status">正在读取原放行依据…</p>}{candidates&&(candidateOffset>0||candidates.has_more)&&<div className="mdel-candidate-pages"><button type="button" disabled={!candidateOffset} onClick={()=>setCandidateOffset(v=>Math.max(0,v-candidates.limit))}>上一页候选</button><span>{candidates.total} 项</span><button type="button" disabled={!candidates.has_more||candidateOffset+candidates.limit>5000} onClick={()=>setCandidateOffset(v=>v+candidates.limit)}>下一页候选</button></div>}<p>已选 {releaseIds.length} 项，跨页选择保留。</p>{releaseIds.map(id=><button className="mdel-selected" key={id} type="button" onClick={()=>setReleaseIds(ids=>ids.filter(i=>i!==id))}>移除放行 #{id}</button>)}</fieldset><p>仅保留明确客户文案、产品身份、序列号和放行核验日期。内部工艺与审批详情不进入预览。</p></>:<><p>原资料包 #{frozen?.record.id} / {frozen&&statuses[frozen.record.effective_status]}。本操作记录内部资料准备，不发布或授权客户访问。</p><label>内容核对或撤回依据编号<input name="reference" required minLength={4} maxLength={300}/></label><label>核对内容与证据<textarea name="evidence" required minLength={4} maxLength={4000} rows={4}/></label></>}{formError&&<div className="mf-error" role="alert">{formError}{modal==='action'&&<button type="button" disabled={busy} onClick={()=>void latest()}>按最新依据准备重试</button>}</div>}{modal==='action'&&actionUnavailable&&<p className="mdel-warning" role="status">{actionUnavailable}</p>}<button className="mf-primary" disabled={busy||modal==='create'&&!releaseIds.length||modal==='action'&&!!actionUnavailable}>{busy?'保存中…':modal==='create'?'冻结内容并建立资料包':'保存资料核对记录'}</button></form></RecordDialog>}
 </div>
}
