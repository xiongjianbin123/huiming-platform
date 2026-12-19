import { useCallback,useEffect,useRef,useState } from 'react'
import { isAxiosError } from 'axios'
import { Link } from 'react-router-dom'
import RecordDialog from './RecordDialog'
import { submissionError,useSubmission } from './recordUtils'
import { responsibilityApi,responsibilityStates,responsibilityKinds } from './responsibilityApi'
import type { ResponsibilityTarget,ResponsibilityAccount,AccountDirectory,ResponsibilityCommand } from './responsibilityApi'
import './ResponsibilityWorkbench.css'

const time=(value:string)=>new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
interface Frozen {target:ResponsibilityTarget;action:'assign'|'unassign';reference:string;reason:string;account:ResponsibilityAccount|null;error:string}

export default function ResponsibilityPanel({kind,id,refreshKey=0,onChange}:{kind:string;id:string;refreshKey?:number;onChange?:()=>void}) {
  const [target,setTarget]=useState<ResponsibilityTarget|null>(null),[offset,setOffset]=useState(0)
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),[saving,setSaving]=useState(false)
  const [frozen,setFrozen]=useState<Frozen|null>(null),[directory,setDirectory]=useState<AccountDirectory|null>(null),[accountError,setAccountError]=useState('')
  const [accountQuery,setAccountQuery]=useState(''),[accountOffset,setAccountOffset]=useState(0)
  const request=useRef(0),formRequest=useRef(0),accountRequest=useRef(0),viewer=useRef('')
  const submitPayload=useSubmission()
  const clearForm=useCallback(()=>{++formRequest.current;++accountRequest.current;setFrozen(null);setDirectory(null);setSaving(false);setAccountError('')},[])
  const cancel=useCallback(()=>{++request.current;++formRequest.current;++accountRequest.current},[])
  const invalidateBasis=(f:Frozen,message:string)=>{
    ++accountRequest.current;setTarget(null);setDirectory(null);setAccountError('提交依据待核查，请先重新核对提交依据。')
    setFrozen({...f,account:null,target:{...f.target,task:null,source_sha256:'',can_assign:false,assignment:{...f.target.assignment,owner:'',account:null,revision:null}},error:message})
  }
  const load=useCallback(async()=>{
    const epoch=++request.current;setBusy(true);setError('')
    try {const r=await responsibilityApi.target(kind,id,offset);if(epoch!==request.current||document.hidden)return
      if(viewer.current&&viewer.current!==r.data.viewer.username||!r.data.viewer.is_admin)clearForm()
      viewer.current=r.data.viewer.username;setTarget(r.data)
    } catch(cause){if(epoch===request.current){setTarget(null);setError(submissionError(cause,'当前责任暂不可读取，旧内容已清除。'));clearForm()}}
    finally {if(epoch===request.current)setBusy(false)}
  },[kind,id,offset,clearForm])
  useEffect(()=>{
    void load()
    const reread=()=>{if(!document.hidden)void load()}
    const visibility=()=>{++request.current;setTarget(null);clearForm();if(!document.hidden)void load()}
    const timer=window.setInterval(reread,15000)
    document.addEventListener('visibilitychange',visibility);window.addEventListener('focus',reread);window.addEventListener('pageshow',reread)
    return()=>{cancel();window.clearInterval(timer);document.removeEventListener('visibilitychange',visibility);window.removeEventListener('focus',reread);window.removeEventListener('pageshow',reread)}
  },[load,clearForm,cancel,refreshKey])
  const accounts=useCallback(async(q:string,start:number)=>{
    const epoch=++accountRequest.current;setDirectory(null);setAccountError('')
    try{const r=await responsibilityApi.accounts(q,start);if(epoch===accountRequest.current&&!document.hidden)setDirectory(r.data)}
    catch(cause){if(epoch===accountRequest.current){setAccountError(submissionError(cause,'员工目录暂不可读取。'));if(isAxiosError(cause)&&[401,403].includes(cause.response?.status||0)){setTarget(null);clearForm()}}}
  },[clearForm])
  const open=async(action:'assign'|'unassign')=>{
    const epoch=++formRequest.current;setSaving(true)
    try {const r=await responsibilityApi.target(kind,id);if(epoch!==formRequest.current||document.hidden)return
      setTarget(r.data);if(!r.data.viewer.is_admin||!r.data.can_assign){setError('当前不能分派，请核查原工作与分派依据。');return}
      setFrozen({target:r.data,action,reference:'',reason:'',account:null,error:''});setAccountQuery('');setAccountOffset(0)
      if(action==='assign')void accounts('',0)
    }catch(cause){if(epoch===formRequest.current){setTarget(null);setError(submissionError(cause,'原工作暂不可读取。'))}}
    finally {if(epoch===formRequest.current)setSaving(false)}
  }
  const refreshFrozen=async()=>{
    if(!frozen)return
    const f=frozen,epoch=++formRequest.current;setSaving(true)
    try{const r=await responsibilityApi.target(kind,id);if(epoch!==formRequest.current||document.hidden)return
      if(!r.data.viewer.is_admin||r.data.viewer.username!==f.target.viewer.username){clearForm();setTarget(null);return}
      setTarget(r.data);setFrozen({...f,target:r.data,account:null,error:'已保留依据与理由。请核查当前原工作，并重新选择有效员工账号。'})
      if(f.action==='assign')void accounts(accountQuery,accountOffset)
    }catch(cause){if(epoch===formRequest.current){if(isAxiosError(cause)&&[401,403,404].includes(cause.response?.status||0)){setTarget(null);clearForm()}else invalidateBasis(f,submissionError(cause,'当前依据暂不可读取，已清除旧依据并保留输入。'))}}
    finally {if(epoch===formRequest.current)setSaving(false)}
  }
  const save=async(event:React.FormEvent)=>{
    event.preventDefault();if(!frozen||saving)return
    const f=frozen,revision=f.target.assignment.revision
    if(revision===null||!f.target.can_assign||f.action==='assign'&&!f.account)return
    const epoch=++formRequest.current;setSaving(true)
    const body:ResponsibilityCommand={kind,object_id:Number(id),revision,source_sha256:f.target.source_sha256,action:f.action,reference:f.reference,reason:f.reason,...(f.action==='assign'&&f.account?{assignee_id:f.account.id,assignee_sha256:f.account.source_sha256}:{})}
    try{await responsibilityApi.action({...body,...submitPayload(body)});if(epoch===formRequest.current){clearForm();void load();onChange?.()}}
    catch(cause){if(epoch===formRequest.current){if(isAxiosError(cause)&&[401,403,404].includes(cause.response?.status||0)){setTarget(null);clearForm()}else if(isAxiosError(cause)&&[409,503].includes(cause.response?.status||0))invalidateBasis(f,submissionError(cause,'提交依据已失效，请重新核对；已保留输入。'));else setFrozen({...f,error:submissionError(cause,'提交未确认，请保留输入后重试。')})}}
    finally {if(epoch===formRequest.current)setSaving(false)}
  }
  const label=responsibilityKinds.find(([key])=>key===kind)?.[1]||'原工作'
  return <section className="mfr-panel" aria-label="当前管理责任"><header><div><small>{label} #{id} · 责任与履历</small><h3>当前由谁负责</h3></div><button disabled={busy} onClick={()=>void load()}>重读当前责任</button></header>
    {error&&<p role="alert" className="mfr-warning">{error}</p>}{busy&&!target&&<p role="status">正在核对原任务与员工身份…</p>}
    {target&&<><div className="mfr-owner"><span>{responsibilityStates[target.assignment.state]||'当前责任待核查'}</span><strong>{target.assignment.account?.display_name||target.assignment.owner||'当前人员待确定'}</strong>{target.assignment.account&&<small>员工账号 {target.assignment.account.username}</small>}</div>
      <p className="mfr-original">原登记 / 计划负责人：{target.assignment.original_owner||'未登记或当前来源不可读'}</p>
      {target.assignment.problem&&<p className="mfr-warning" role="alert">{target.assignment.problem}</p>}
      {!target.can_assign&&target.task&&<p className="mfr-warning">当前原记录或冻结依据不能支持新的管理分派，请回原工作台核查。</p>}
      <div className="mfr-actions">{target.viewer.is_admin&&<><button disabled={saving||!target.can_assign} onClick={()=>void open('assign')}>分派员工账号</button><button disabled={saving||!target.can_assign||!target.assignment.record_id||target.assignment.state==='unassigned'} onClick={()=>void open('unassign')}>撤回管理分派</button></>}<Link to={target.href}>查看原工作</Link><Link to={`/manufacturing?section=attention&attention_target_kind=${kind}&attention_target_id=${id}`}>个人关注与提醒</Link></div>
      {!target.viewer.is_admin&&<p className="mfr-note">由已有授权管理员登记分派。任务责任不会改变员工权限或核验资格。</p>}
      <details open><summary>管理分派履历 {target.assignment.history_total??'待核查'} 条</summary>{target.history.length?<ol>{target.history.map(a=><li key={a.id}><div><strong>{a.fields.command.action==='assign'?'分派员工账号':'撤回管理分派'}</strong><span>修订 {a.revision}</span></div>{a.fields.assignee&&<p>{a.fields.assignee.display_name} / {a.fields.assignee.username}</p>}<p>{a.fields.command.reason}</p><p>依据 {a.fields.command.reference}</p><small>{a.actor} · {time(a.created_at)}</small></li>)}</ol>:<p className="mfr-note">尚无可核对的管理分派履历。</p>}
      <nav className="mfr-pages" aria-label="管理履历分页"><button disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-25))}>上一页履历</button><span>{target.history.length?offset+1:0}–{offset+target.history.length} / {target.assignment.history_total??'待核查'}</span><button disabled={!target.history_has_more||offset+25>5000} onClick={()=>setOffset(offset+25)}>下一页履历</button></nav></details>
      <p className="mfr-note">{target.basis}</p><small className="mfr-asof">读取于 {time(target.checked_at)} · 页面可见时每15秒核对</small>
    </>}
    {frozen&&<RecordDialog title={frozen.action==='assign'?'分派员工账号':'撤回管理分派'} busy={saving} onClose={clearForm} className="mfr-dialog"><form onSubmit={save}><p><strong>{frozen.target.task?.title||label+' #'+id}</strong></p><p className="mfr-confirm">此次登记管理责任。原登记负责人、冻结计划、原阶段和核验人沿原流程处理。</p>
      {frozen.action==='assign'&&<><div className="mfr-account-search"><label>查找员工<input value={accountQuery} maxLength={120} onChange={e=>setAccountQuery(e.target.value)} placeholder="员工账号或显示名称" /></label><button type="button" disabled={saving} onClick={()=>{setAccountOffset(0);void accounts(accountQuery,0)}}>查找员工</button></div>{accountError&&<p className="mfr-warning" role="alert">{accountError}</p>}
      <fieldset className="mfr-accounts"><legend>选择既有有效员工账号</legend>{directory?.items.map(a=><label key={a.id}><input type="radio" name="assignee" checked={frozen.account?.id===a.id} onChange={()=>setFrozen({...frozen,account:a})}/><span><strong>{a.display_name||a.username}</strong><small>{a.username}</small></span></label>)}{directory&&!directory.items.length&&<p>当前范围没有有效员工账号。</p>}{!directory&&!accountError&&<p>正在核对员工目录…</p>}</fieldset>
      {directory&&<nav className="mfr-pages" aria-label="员工目录分页"><button type="button" disabled={!accountOffset||saving} onClick={()=>{setAccountOffset(accountOffset-25);void accounts(directory.q,accountOffset-25)}}>上一页员工</button><span>{directory.total} 个有效账号</span><button type="button" disabled={!directory.has_more||accountOffset+25>5000||saving} onClick={()=>{setAccountOffset(accountOffset+25);void accounts(directory.q,accountOffset+25)}}>下一页员工</button></nav>}
      <p className="mfr-selected">本次选择：{frozen.account?`${frozen.account.display_name} / ${frozen.account.username}`:'尚未选择'}</p></>}
      <label>分派依据或批准编号<input required minLength={4} maxLength={300} value={frozen.reference} onChange={e=>setFrozen({...frozen,reference:e.target.value})}/></label><label>分派 / 撤回理由<textarea required minLength={4} maxLength={1000} rows={3} value={frozen.reason} onChange={e=>setFrozen({...frozen,reason:e.target.value})}/></label>
      {frozen.error&&<p role="alert" className="mfr-warning">{frozen.error}</p>}<small>原工作版本 {frozen.target.source_sha256.slice(0,12)||'待核查'} · 分派修订 {frozen.target.assignment.revision??'待核查'}</small>
      <div className="mfr-actions"><button type="button" disabled={saving} onClick={()=>void refreshFrozen()}>重新核对提交依据</button><button className="mfr-save" disabled={saving||!frozen.target.can_assign||frozen.target.assignment.revision===null||frozen.action==='assign'&&!frozen.account}>{saving?'正在保存…':'保存管理分派'}</button></div>
    </form></RecordDialog>}
  </section>
}
