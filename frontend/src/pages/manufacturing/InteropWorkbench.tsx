import {useCallback,useEffect,useRef,useState} from 'react'
import {Link,useSearchParams} from 'react-router-dom'
import {manufacturingApi} from '../../api/manufacturing'
import {getUser} from '../../api/wmsAuthStorage'
import type {InteropIndex,InteropDetail,InteropCheck,InteropCandidate,InteropProblem} from './interopTypes'
import {submissionError} from './recordUtils'
import './InteropWorkbench.css'
const contractName=(title:string)=>title.replace(/^A\.[\d.]+\s*/, '').replace(/数据采集接口.*$/, '').replace(/信息维护接口.*$/, '')||title
const problemList=(items:InteropProblem[])=>items.map((p,i)=><li key={i}><code>{p.field}</code><span>{p.reason}</span></li>)
export default function InteropWorkbench({refreshKey=0}:{refreshKey?:number}){
 const admin=!!getUser()?.isAdmin;const [params,setParams]=useSearchParams();const id=params.get('interop_contract')||'common:A.12'
 const [index,setIndex]=useState<InteropIndex|null>(null),[detail,setDetail]=useState<InteropDetail|null>(null),[report,setReport]=useState<InteropCheck|null>(null),[candidate,setCandidate]=useState<InteropCandidate|null>(null)
 const [error,setError]=useState(''),[busy,setBusy]=useState(false),[query,setQuery]=useState(''),[document,setDocument]=useState(''),[payload,setPayload]=useState('{}'),[order,setOrder]=useState(params.get('interop_order')||''),[refresh,setRefresh]=useState(0)
 const checkEpoch=useRef(0),candidateEpoch=useRef(0)
 const invalidate=useCallback(()=>{++checkEpoch.current;++candidateEpoch.current},[])
 useEffect(()=>{if(!admin)return;let active=true;setIndex(null);setError('');manufacturingApi.interopIndex().then(r=>{if(active)setIndex(r.data)}).catch(c=>{if(active)setError(submissionError(c,'接口资料暂不可读取'))});return()=>{active=false}},[admin,refresh,refreshKey])
 useEffect(()=>{if(!admin)return;let active=true;invalidate();setDetail(null);setReport(null);setCandidate(null);setError('');setBusy(false)
  manufacturingApi.interopContract(id).then(r=>{if(active)setDetail(r.data)}).catch(c=>{if(active)setError(submissionError(c,'当前契约暂不可读取，请核对原件'))});return()=>{active=false;invalidate()}
 },[admin,id,refresh,refreshKey,invalidate])
 const select=(value:string)=>{const p=new URLSearchParams(params);p.set('section','interop');p.set('interop_contract',value);setParams(p)}
 const check=async(event:React.FormEvent)=>{event.preventDefault();if(!detail)return;const n=++checkEpoch.current;setBusy(true);setError('');setReport(null)
  try{const r=await manufacturingApi.interopCheck(id,detail.contract_sha256,payload);if(n===checkEpoch.current)setReport(r.data)}catch(c){if(n===checkEpoch.current)setError(submissionError(c,'报文预检失败，请核对JSON内容和原件状态'))}finally{if(n===checkEpoch.current)setBusy(false)}
 }
 const edit=(text:string)=>{++checkEpoch.current;setBusy(false);setPayload(text);setReport(null)}
 const readCandidate=async(event:React.FormEvent)=>{event.preventDefault();const n=++candidateEpoch.current;setCandidate(null);setError('')
  try{const r=await manufacturingApi.interopOrder(Number(order));if(n===candidateEpoch.current)setCandidate(r.data)}catch(c){if(n===candidateEpoch.current)setError(submissionError(c,'ERP候选字段暂不可读取'))}
 }
 const download=async()=>{if(!detail)return;setError('');try{const r=await manufacturingApi.interopFile(detail.document_id);const url=URL.createObjectURL(r.data);const a=window.document.createElement('a');a.href=url;a.download=detail.document.filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(c){setError(submissionError(c,'原件下载失败，请刷新核对文件版本'))}}
 if(!admin)return <section className="mf-reference-note"><strong>接口原件与字段契约目前由管理员查看</strong><p>岗位范围和对外接入授权待配置，请联系工程资料管理员。</p></section>
 const visible=index?.contracts.filter(c=>(!document||c.document_id===document)&&[c.id,c.title,...c.equipment_ids].join(' ').toLowerCase().includes(query.toLowerCase()))||[]
 return <div className="mf-interop">
  <section className="mi-heading"><h2>把现场记录，准备成可核对的数据。</h2><p>沿原件核对业务字段，定位缺项，再讨论实际接入。</p><strong>当前仅本地预检 / 对外连接尚未配置</strong></section>
  <div className="mi-toolbar"><label>查找业务或表号<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="生产订单、回流焊、A.8…" /></label><label>原件范围<select value={document} onChange={e=>setDocument(e.target.value)}><option value="">全部已登记原件</option><option value="common">通用业务数据</option><option value="electric">用电信息采集设备</option></select></label><button onClick={()=>setRefresh(v=>v+1)}>刷新原件</button></div>
  {error&&<p className="mf-source-warning" role="alert">{error}</p>}
  {index&&index.documents.filter(d=>d.source_state!=='available').map(d=><p className="mf-source-warning" key={d.id}>原件已变化或不可读：{d.filename}。旧字段已隐藏，请重新核对版本。</p>)}
  <div className="mi-layout"><nav className="mi-contracts" aria-label="接口字段契约"><header><h3>字段契约</h3><small>{visible.length} 组</small></header>{!index&&!error&&<p role="status">正在核对原件…</p>}{visible.map(c=><button key={c.id} aria-current={c.id===id?'page':undefined} onClick={()=>select(c.id)}><small>{c.document_id==='common'?'通用':'专用'} / {c.table_code}</small><strong>{contractName(c.title)}</strong><span>{c.field_count} 字段 / {c.required_count} 必选{c.problems.length?' / 原件待核对':''}</span></button>)}{index&&!visible.length&&<p>当前范围没有可读契约，调整搜索或核对原件后重试。</p>}</nav>
  <section className="mi-detail">{detail?<>
   <header><small>{detail.table_code}</small><h2>{contractName(detail.title)}</h2><p>{detail.title}</p><p>{detail.document.filename}</p><p>{detail.document.version}</p><button onClick={()=>void download()}>下载对应原件</button></header>
   {!!detail.links.length&&<section className="mi-links"><h3>候选设备关联</h3><p>{detail.association}</p>{detail.links.map(l=><Link key={l.id} to={l.href}>{l.name} / {l.id}</Link>)}</section>}
   {!!detail.problems.length&&<details className="mi-source-problems"><summary>原件有 {detail.problems.length} 项待核对说明</summary><ul>{problemList(detail.problems)}</ul></details>}
   <div className="mi-table-wrap"><table><thead><tr><th>原字段</th><th>类型 / 长度</th><th>选项</th><th>说明与原件定位</th></tr></thead><tbody>{detail.fields.map((f,i)=><tr key={i}><td><code>{f.name}</code></td><td>{f.type}<small>{f.length||'未明确'}</small></td><td>{f.requirement||'未明确'}</td><td>{f.description}<small>原件第 {f.table_index} 个表 / 第 {f.row_index} 行 / {f.caption}</small></td></tr>)}</tbody></table></div>
   {id==='common:A.12'&&<section className="mi-candidate"><h3>从 ERP 读取候选对应</h3><form onSubmit={readCandidate}><label>ERP生产订单记录ID<input type="number" min="1" step="1" required value={order} onChange={e=>{++candidateEpoch.current;setOrder(e.target.value);setCandidate(null)}} /></label><button>读取 ERP 候选</button></form>{candidate&&<><p>{candidate.order_no} / {candidate.basis}</p><dl>{candidate.fields.map(f=><div key={f.field}><dt>{f.field}</dt><dd>{f.value}<small>来源字段 {f.source_field} / 候选对应</small></dd></div>)}</dl><button onClick={()=>edit(candidate.candidate_json)}>{payload==='{}'?'将候选填入预检报文':'用候选替换当前预检报文'}</button><details><summary>查看源快照指纹</summary><code>{candidate.source_fingerprint}</code></details></>}</section>}
   <section className="mi-check"><h3>本地报文预检</h3><p>提交当前表的字段对象。表头、业务编码、嵌套成员及现场映射另行核对；没有外部发送动作。</p><form onSubmit={event=>void check(event)}><label>JSON字段对象<textarea value={payload} maxLength={65536} rows={10} spellCheck={false} onChange={e=>edit(e.target.value)} /></label><button className="mf-primary" disabled={busy}>{busy?'正在核对字段…':'核对当前报文'}</button></form>
   {report&&<section className="mi-result" aria-label="报文预检结果"><h3>{report.status==='invalid'?'发现字段缺项或格式问题':report.status==='needs_review'?'基础字段已检查，仍有待核对项':'当前表基础字段检查通过'}</h3><p>提供 {report.provided_fields} 项 / 原表 {report.declared_fields} 项 / 基础检查通过 {report.checked_fields.length} 项</p><p>{report.basis}</p><h4>缺项与格式问题：{report.errors.length} 项</h4><ul>{problemList(report.errors)}</ul><details><summary>语义与原件待核对：{report.review.length+report.source_problems.length} 项</summary><ul>{problemList([...report.review,...report.source_problems])}</ul></details><details><summary>查看已检查字段及契约指纹</summary><p>{report.checked_fields.join('、')||'暂无'}</p><code>{report.contract_sha256}</code></details></section>}
   </section>
  </>:!error&&<p role="status">正在读取所选字段契约…</p>}</section></div>
 </div>
}
