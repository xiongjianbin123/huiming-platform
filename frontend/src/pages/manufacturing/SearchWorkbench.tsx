import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { FileSearchOutlined, ArrowRightOutlined } from '@ant-design/icons'
import { manufacturingApi } from '../../api/manufacturing'
import { submissionError } from './recordUtils'
import type { SearchResult, SearchItem } from './searchTypes'
import './SearchWorkbench.css'

const ScanLookupDialog = lazy(()=>import('./ScanLookupDialog'))

const sources: Record<string,string> = { factory_catalog:'三维基地目录', manufacturing:'制造登记', erp:'ERP 当前记录', engineering_register:'工程登记目录' }
const states: Record<string,string> = { handling_indexed:'原包装索引，查看处理依据', signal_indexed:'原记录索引，查看来源与当前有效性',tooling_pending:'实物与寿命依据待核对',tooling_verified:'实物与寿命依据已核对', mapping_pending:'映射待核对', mapping_verified:'映射已核对', recording:'记录中', held:'待处置', released:'已核验决定，查看当前有效性', pending_review:'等待核验', planned:'已计划', active:'执行中', running:'执行中', closed:'已关闭', draft:'草案', reviewed:'已核验版本', approved:'已核验', retired:'已停用', open:'待调查', investigating:'调查中', resolved:'已核验关闭', canceled:'已取消', rejected:'已退回', revoked:'已撤回', superseded:'已有替换', submitted:'等待核验', ready:'待执行', pass:'通过记录', fail:'不合格记录', process:'工序记录', inspection:'检验记录', material:'物料记录', note:'说明记录', candidate:'候选资料', conflict:'适用关系有冲突' }
const signalOrigins:Record<string,string>={import:'接口导入',manual:'现场观察',simulation:'演示记录'}
const types = [['signal','设备状态原记录'],['tooling','治具与工装实物'],['energy_meter','能源计量点'],['equipment','设备'],['product','产品'],['process','工序'],['zone','区域'],['order','ERP 生产订单'],['unit','整机档案'],['event','过程与检验记录'],['lot','物料批次'],['handling_package','物料实物包装'],['board','板件'],['package','包装'],['issue','质量异常'],['care','设备维护任务'],['hold','物料隔离单'],['route','工艺版本'],['lab','实验室任务'],['rework','返工计划'],['first_article','首件范围'],['release','放行档案'],['document','工程原件目录']]
const time = (value:string) => new Date(value).toLocaleString('zh-CN',{hour12:false})
function context(item: SearchItem) {
  // Prefer matched labels, while retaining identity context. The full text remains visible.
  return [...item.context].sort((a,b)=>Number(item.matched_fields.includes(b.label))-Number(item.matched_fields.includes(a.label))).slice(0,4)
}

export default function SearchWorkbench() {
  const [params,setParams] = useSearchParams()
  const q = params.get('search_q') || ''
  const kind = params.get('search_kind') || ''
  const rawOffset = Number(params.get('search_offset') || 0)
  const offset = Number.isInteger(rawOffset) && rawOffset >= 0 && rawOffset <= 5000 ? rawOffset : 0
  const [draft,setDraft] = useState({query:q,value:q})
  const [result,setResult] = useState<SearchResult | null>(null)
  const [scanOpen,setScanOpen] = useState(false)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const request = useRef(0)
  const load = useCallback(async () => {
    const current = ++request.current
    setBusy(true);setError('');setResult(null)
    try {
      const response = await manufacturingApi.search(q,kind,offset)
      if (current === request.current) setResult(response.data)
    } catch (cause) { if (current === request.current) setError(submissionError(cause,'全局查找暂时不可用，请重试。')) }
    finally { if (current === request.current) setBusy(false) }
  },[q,kind,offset])
  const cancel = useCallback(()=>{++request.current},[])
  useEffect(()=>{void load();return cancel},[load,cancel])
  const go = (query:string,type=kind,nextOffset=0) => setParams({section:'search',...(query.trim()?{search_q:query.trim()}:{}),...(type?{search_kind:type}:{}),...(nextOffset?{search_offset:String(nextOffset)}:{})})
  const submit = (event:React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const value=String(new FormData(event.currentTarget).get('search_q') || '').trim()
    if (value===q && offset===0) void load(); else go(value)
  }
  const selectedScope = result?.scopes.find(scope=>scope.kind===kind)
  return <div className="mf-search-workbench">
    {scanOpen && <Suspense fallback={<p role="status">正在打开识别工作台…</p>}><ScanLookupDialog onClose={()=>setScanOpen(false)} onLookup={({code,kind:type})=>{setScanOpen(false);setDraft({query:code,value:code});if(code===q && type===kind && offset===0)void load();else go(code,type)}}/></Suspense>}
    <section className="mf-search-entry" aria-label="全局对象查找">
      <div><FileSearchOutlined /><h2>从一个编号，找到全过程。</h2></div>
      <p>查设备、产品、订单、批次与单件，沿已登记的关联查看原始记录。</p>
      <form onSubmit={submit}>
        <label className="mf-search-input"><span className="mf-search-hidden">全局查找关键词</span><input key={q} name="search_q" maxLength={120} defaultValue={q} onChange={e=>setDraft({query:q,value:e.target.value})} placeholder="输入序列号、订单号、设备名或物料批次" /></label>
        <label className="mf-search-type"><span className="mf-search-hidden">查找对象类型</span><select value={kind} onChange={e=>{const input=e.currentTarget.form?.elements.namedItem('search_q') as HTMLInputElement | null;go(input?.value || '',e.target.value)}}><option value="">全部可访问对象</option>{types.map(([value,label])=><option value={value} key={value}>{label}</option>)}</select></label>
        <button className="mf-primary" disabled={busy}>查找</button>
      </form>
      {(draft.query===q?draft.value:q).trim()!==q && <small className="mf-search-draft">关键词已修改，点击查找更新结果。</small>}
      <div className="mf-search-suggestions"><button className="mf-search-scan-entry" onClick={()=>setScanOpen(true)}>扫码查找对象</button><span>按基地目录查找</span>{['SZ-PROD-001','H-SOP-01','玄锜'].map(term=><button key={term} onClick={()=>{setDraft({query:term,value:term});go(term,'')}}>{term}</button>)}</div>
    </section>
    {error && <div className="mf-error" role="alert">{error}<button onClick={()=>void load()}>重新查找</button></div>}
    {busy && <section className="mf-search-empty" role="status"><h3>正在查询当前记录</h3><p>核对目录、制造记录与 ERP 订单。</p></section>}
    {result && <>
      <header className="mf-search-summary" aria-live="polite"><div><h2>{q ? `“${q}” 的查找结果` : '当前可访问对象'} <span>{result.total} 项</span></h2><p>{result.total ? `显示 ${offset+1}–${Math.min(offset+result.items.length,result.total)} 项` : '当前范围没有匹配记录'} / {kind?types.find(t=>t[0]===kind)?.[1]:'全部可访问对象'}</p></div><button onClick={()=>void load()}>重新读取</button></header>
      {selectedScope?.state==='restricted' && <p className="mf-source-warning" role="status">此查询范围仅对管理员开放，当前账号不能查阅。</p>}
      {result.partial && <p className="mf-source-warning" role="alert">以下范围暂不可读取：{result.scopes.filter(scope=>scope.state==='unavailable' && (!kind || scope.kind===kind)).map(scope=>scope.label).join('、')}。当前结果不完整，请核查来源后重新查找。</p>}
      <details className="mf-search-coverage"><summary>查看查询范围与记录数量</summary><div>{result.scopes.map(scope=><button key={scope.kind} onClick={()=>go(q,scope.kind)} disabled={scope.state!=='available'} aria-pressed={kind===scope.kind}><strong>{scope.label}</strong><span>{scope.state==='restricted'?'需管理员权限':scope.state==='unavailable'?'暂不可读取':`${scope.matches} 项匹配 / ${scope.records} 项记录`}</span></button>)}</div><p>工艺草案、工程原件和物料实物包装仅对管理员开放。这里检索登记目录中的标题和编号；原件是否现行、资料是否适用请进入档案核对。</p></details>
      <section className="mf-search-results" aria-label="查找结果">
        {result.items.map(item=><article key={item.kind+':'+item.id} className="mf-search-result"><div className="mf-search-kind"><span>{types.find(t=>t[0]===item.kind)?.[1]}</span><small>{sources[item.source]}</small></div><div className="mf-search-object"><h3><Link to={item.href}>{item.title}</Link>{item.exact && <small>编号或名称一致</small>}</h3><p className="mf-search-ident">{item.id}</p><dl>{context(item).map(field=><div key={field.label}><dt>{field.label}</dt><dd>{item.kind==='signal'&&field.label==='来源类型'?(signalOrigins[field.value]||field.value):field.value}</dd></div>)}</dl>{item.matched_fields.length>0 && <p className="mf-search-matches">匹配于 {item.matched_fields.join('、')}</p>}<footer>{item.status && <span className={item.status==='fail'||item.status==='held'||item.status==='open'?'warning':''}>{states[item.status]||item.status}</span>}{item.recorded_at && <time>登记 {time(item.recorded_at)}</time>}</footer></div><Link className="mf-search-open" to={item.href} aria-label={`打开${types.find(t=>t[0]===item.kind)?.[1]}：${item.title}`}>查看记录 <ArrowRightOutlined /></Link></article>)}
        {!result.items.length && <div className="mf-search-empty"><h3>{offset?'这一页没有记录':'没有匹配对象'}</h3><p>{offset?'返回第一页或重新查找当前记录。':'检查实际编号，或选择全部可访问对象。未登记记录和未接入设备数据不会生成查找结果。'}</p><button onClick={()=>{setDraft({query:'',value:''});go('','')}}>查看全部可访问对象</button></div>}
      </section>
      {(offset>0||result.has_more) && <nav className="mf-search-pages" aria-label="查找结果分页"><button disabled={busy||offset===0} onClick={()=>go(q,kind,Math.max(0,offset-result.limit))}>上一页</button><span>第 {Math.floor(offset/result.limit)+1} 页</span><button disabled={busy||!result.has_more||offset+result.limit>5000} onClick={()=>go(q,kind,offset+result.limit)}>下一页</button>{offset+result.limit>5000 && result.has_more && <p>请按对象类型或更完整的编号缩小查询范围。</p>}</nav>}
      <p className="mf-search-basis">读取于 {time(result.checked_at)}。{result.basis}</p>
    </>}
  </div>
}
