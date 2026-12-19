import { useCallback,useEffect,useRef,useState } from 'react'
import { Link,useSearchParams } from 'react-router-dom'
import ResponsibilityPanel from './ResponsibilityPanel'
import { responsibilityApi,responsibilityKinds,responsibilityStates } from './responsibilityApi'
import type { ResponsibilityQueue } from './responsibilityApi'
import { submissionError } from './recordUtils'
import './ResponsibilityWorkbench.css'

const modes=[['all','全部原工作'],['assigned','已分派账号'],['registered','沿原登记'],['unassigned','已撤回分派'],['unknown','责任待核查']]

export default function ResponsibilityWorkbench({refreshKey=0}:{refreshKey?:number}) {
  const [params,setParams]=useSearchParams()
  const kind=params.get('responsibility_filter')||'',mode=params.get('responsibility_mode')||'all',q=params.get('responsibility_q')||''
  const raw=Number(params.get('responsibility_offset')||0),offset=Number.isInteger(raw)&&raw>=0&&raw<=5000?raw:0
  const selectedKind=params.get('responsibility_kind')||'',selected=params.get('responsibility_id')||''
  const [queue,setQueue]=useState<ResponsibilityQueue|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false)
  const epoch=useRef(0)
  const cancel=useCallback(()=>{++epoch.current},[])
  const load=useCallback(async()=>{
    const id=++epoch.current;setBusy(true);setError('')
    try{const r=await responsibilityApi.listing(kind,mode,q,offset);if(id===epoch.current&&!document.hidden)setQueue(r.data)}
    catch(cause){if(id===epoch.current){setQueue(null);setError(submissionError(cause,'责任清单暂不可读取，旧内容已清除。'))}}
    finally{if(id===epoch.current)setBusy(false)}
  },[kind,mode,q,offset])
  useEffect(()=>{
    void load()
    const reread=()=>{if(!document.hidden)void load()}
    const visibility=()=>{++epoch.current;setQueue(null);if(!document.hidden)void load()}
    const timer=window.setInterval(reread,15000);document.addEventListener('visibilitychange',visibility);window.addEventListener('focus',reread)
    return()=>{cancel();window.clearInterval(timer);document.removeEventListener('visibilitychange',visibility);window.removeEventListener('focus',reread)}
  },[load,cancel,refreshKey])
  const go=(changes:Record<string,string|null>)=>{const next=new URLSearchParams(params);for(const [key,value] of Object.entries(changes)){if(value)next.set(key,value);else next.delete(key)}setParams(next)}
  const taskHref=(kind:string,id:string)=>{const next=new URLSearchParams(params);next.set('responsibility_kind',kind);next.set('responsibility_id',id);return '/manufacturing?'+next.toString()}
  return <div className="mfr-workbench"><section className="mfr-intro"><small>制造协同 / 责任分派</small><h2>把工作交给明确的员工。</h2><p>沿六类原任务登记当前责任，保留批准时的负责人和每一次管理变更。</p><Link to="/manufacturing?section=tasks">查看全部运营待办</Link></section>
    <form className="mfr-search" onSubmit={e=>{e.preventDefault();go({responsibility_q:String(new FormData(e.currentTarget).get('query')||'').trim(),responsibility_offset:null})}}><label>查找工作<input key={q} name="query" defaultValue={q} maxLength={120} placeholder="工作、设备、员工账号" /></label><label>原工作范围<select value={kind} onChange={e=>go({responsibility_filter:e.target.value,responsibility_offset:null})}><option value="">全部六类工作</option>{responsibilityKinds.map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label><button>查找工作</button><button type="button" disabled={busy} onClick={()=>void load()}>重读责任清单</button></form>
    <nav className="mfr-modes" aria-label="管理责任视角">{modes.map(([key,label])=><button key={key} aria-pressed={mode===key} onClick={()=>go({responsibility_mode:key,responsibility_offset:null})}>{label}<b>{queue?.counts[key]??'—'}</b></button>)}</nav>
    {error&&<p className="mfr-warning" role="alert">{error}</p>}
    <div className="mfr-layout"><section className="mfr-list" aria-label="任务责任清单">{queue?.partial&&<p className="mfr-warning">部分原工作或分派来源待核查；数量仅覆盖当前可列出的记录。</p>}{queue?.items.map(t=><Link key={t.kind+t.id} className={t.kind===selectedKind&&t.id===selected?'selected':''} aria-current={t.kind===selectedKind&&t.id===selected?'true':undefined} to={taskHref(t.kind,t.id)}><small>{responsibilityKinds.find(([key])=>key===t.kind)?.[1]} #{t.id}</small><h3>{t.title}</h3><strong>{t.assignment?.account?.display_name||t.owner||'当前人员待确定'}</strong><p>{responsibilityStates[t.assignment?.state||'registered']||'责任待核查'}{t.assignment?.account?' / '+t.assignment.account.username:''}</p></Link>)}{queue&&!queue.items.length&&<div className="mfr-empty"><h3>{offset?'本页没有工作':'当前范围没有任务'}</h3><p>先在原工作台登记实际维护、质量或检验工作；已完成或取消的原任务不列入活动清单。</p></div>}{busy&&!queue&&<p role="status">正在读取原工作责任…</p>}{queue&&(offset>0||queue.has_more)&&<nav className="mfr-pages" aria-label="责任清单分页"><button disabled={!offset} onClick={()=>go({responsibility_offset:String(Math.max(0,offset-25))})}>上一页工作</button><span>第 {Math.floor(offset/25)+1} 页 / {queue.total} 项</span><button disabled={!queue.has_more||offset+25>5000} onClick={()=>go({responsibility_offset:String(offset+25)})}>下一页工作</button></nav>}</section>
    {selected&&selectedKind?<ResponsibilityPanel key={selectedKind+selected} kind={selectedKind} id={selected} refreshKey={refreshKey} onChange={()=>void load()}/>:<aside className="mfr-empty"><h3>选择原工作，查看当前责任。</h3><p>当前员工账号、原计划负责人和分派履历分别展示。分派不会完成业务或授予权限。</p></aside>}</div>
    {queue&&<details className="mfr-basis"><summary>责任来源与管理边界</summary><p>{queue.basis}</p>{queue.problems.map(p=><p key={p.kind+p.id}><Link to={p.href}>原工作 #{p.id}</Link>：{p.reason}</p>)}<small>读取于 {new Date(queue.checked_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})} · 页面可见时每15秒核对</small></details>}
  </div>
}
