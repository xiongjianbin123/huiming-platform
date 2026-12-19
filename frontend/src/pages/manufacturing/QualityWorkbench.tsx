import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { Catalog } from '../../api/manufacturing'
import type { QualityAnalysis, QualityFilters } from './qualityTypes'
import { submissionError } from './recordUtils'
import './QualityWorkbench.css'

const scopes = [['individual','逐件检验'],['sampling','抽样检验'],['type','型式试验'],['research','研发试验']]
const issueStates:Record<string,string> = {open:'待调查',investigating:'调查中',resolved:'已核验关闭'}
const timestamp=(value:string)=>new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
const keys:(keyof QualityFilters)[]=['scope','product','equipment','process','start','end']
export default function QualityWorkbench({catalog}:{catalog:Catalog}) {
  const [params,setParams]=useSearchParams()
  const encoded=JSON.stringify(Object.fromEntries(keys.map(key=>[key,params.get('quality_'+key)||(key==='scope'?'individual':'')])))
  const filters:QualityFilters=JSON.parse(encoded)
  const rawOffset=Number(params.get('quality_offset')||0)
  const offset=Number.isInteger(rawOffset)&&rawOffset>=0&&rawOffset<=5000?rawOffset:0
  const [analysis,setAnalysis]=useState<QualityAnalysis|null>(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [draft,setDraft]=useState({encoded,value:filters})
  const current=draft.encoded===encoded?draft.value:filters
  const sequence=useRef(0)
  const load=useCallback(async()=>{
    const request=++sequence.current
    setAnalysis(null);setBusy(true);setError('')
    try {const r=await manufacturingApi.quality(JSON.parse(encoded),offset);if(sequence.current===request)setAnalysis(r.data)}
    catch(cause){if(sequence.current===request)setError(submissionError(cause,'质量记录暂不可读取，请重新读取。'))}
    finally{if(sequence.current===request)setBusy(false)}
  },[encoded,offset])
  const cancel=useCallback(()=>{++sequence.current},[])
  useEffect(()=>{void load();return cancel},[load,cancel])
  const go=(value:QualityFilters,next=0)=>setParams({section:'quality',...Object.fromEntries(keys.filter(key=>value[key]).map(key=>['quality_'+key,value[key]])),...(next?{quality_offset:String(next)}:{})})
  const submit=(e:React.FormEvent<HTMLFormElement>)=>{e.preventDefault();if(JSON.stringify(current)===encoded&&offset===0)void load();else go(current)}
  const set=(key:keyof QualityFilters,value:string)=>setDraft({encoded,value:{...current,[key]:value}})
  const equipment=(id:string)=>catalog.equipment.find(e=>e.id===id)?.name||id
  const process=(id:string)=>catalog.processes.find(p=>p.id===id)?.name||'未关联工序'
  const dirty=JSON.stringify(current)!==encoded
  const s=analysis?.summary
  const dailyMax=Math.max(1,...(analysis?.daily.map(x=>x.attempts)||[]))
  return <div className="mf-quality">
    <section className="mq-filter">
      <div className="mq-filter-heading"><div><small>检验历史 · 证据研判</small><h2>从失败记录，找到改善起点。</h2></div><Link to="/manufacturing?section=laboratory">进入实验室 →</Link></div>
      <form onSubmit={submit}>
        <label>检验范围<select value={current.scope} onChange={e=>set('scope',e.target.value)}>{scopes.map(([id,label])=><option value={id} key={id}>{label}</option>)}</select></label>
        <label>产品型号<select value={current.product} onChange={e=>set('product',e.target.value)}><option value="">全部产品</option>{catalog.products.map(p=><option key={p.id} value={p.id}>{p.name} · {p.id}</option>)}</select></label>
        <label>检验设备<select value={current.equipment} onChange={e=>set('equipment',e.target.value)}><option value="">全部设备</option>{catalog.equipment.map(e=><option value={e.id} key={e.id}>{e.name} · {e.id}</option>)}</select></label>
        <label>工序<select value={current.process} onChange={e=>set('process',e.target.value)}><option value="">全部工序（含未关联）</option>{catalog.processes.map(p=><option value={p.id} key={p.id}>{p.name} · {p.id}</option>)}</select></label>
        <label>开始日期<input type="date" value={current.start} max={current.end||undefined} onChange={e=>set('start',e.target.value)} /></label>
        <label>结束日期<input type="date" value={current.end} min={current.start||undefined} onChange={e=>set('end',e.target.value)} /></label>
        <div className="mq-filter-actions"><button className="mf-primary" disabled={busy}>查看分析</button><button type="button" onClick={()=>{setDraft({encoded:'',value:filters});go({scope:'individual',product:'',equipment:'',process:'',start:'',end:''})}}>重置范围</button></div>
      </form>
      <p>{dirty?'筛选已修改，点击查看分析更新结果。':'按北京时间实际检验日期分析。逐件、抽样、型式与研发分别查看。'}</p>
    </section>
    {error&&<div className="mf-error" role="alert">{error}<button onClick={()=>void load()}>重新读取</button></div>}
    {busy&&<div className="mq-empty" role="status"><h3>正在核对检验历史</h3><p>保留原失败，识别同条件首次与复测。</p></div>}
    {analysis&&s&&<>
      <header className="mq-context"><strong>{scopes.find(([id])=>id===filters.scope)?.[1]} · {filters.start||'最早记录'} — {filters.end||'最新记录'}</strong><button onClick={()=>void load()}>重新读取</button></header>
      {analysis.partial&&<section className="mq-warning" role="alert"><h3>数据不完整，比例暂不计算</h3><p>{analysis.problems_total} 条记录需核查；{analysis.sources.filter(x=>x.state==='unavailable').map(x=>({events:'过程记录',laboratory:'试验结果',issues:'质量异常'}[x.kind])).join('、')||'现有来源'}{analysis.sources.some(x=>x.state==='unavailable')?'暂不可读取。':'包含缺失或无效的实际时间、条件或关联。'}当前数量仅覆盖可读取记录。</p>{analysis.problems.map(p=><Link key={p.kind+p.id} to={p.href}>#{p.id} {p.reason}</Link>)}{analysis.problems_total>analysis.problems.length&&<p>这里只展示前 {analysis.problems.length} 条，请逐项核查原始记录。</p>}</section>}
      <div className="mq-metrics" aria-label="当前范围检验统计">
        <article><span>首次结果通过率</span><strong>{s.first_pass_percent===null?'—':s.first_pass_percent+'%'} </strong><p>首次通过 {s.first_pass} / 首次检验 {s.first}</p></article>
        <article><span>原始失败</span><strong className={s.fail?'mq-amber':''}>{s.fail}<small>次</small></strong><p>{s.recovered_failures} 次原失败已有同条件最新通过</p></article>
        <article><span>复测记录</span><strong>{s.retests}<small>次</small></strong><p>同对象与条件的第 2 次及以后检验</p></article>
        <article><span>失败异常待核验</span><strong className={s.unresolved?'mq-amber':''}>{s.unresolved}<small>项</small></strong><p>当前异常状态；复测通过不自动关闭</p></article>
      </div>
      <details className="mq-basis"><summary>统计口径与读取范围</summary><p>{analysis.basis}</p><p>当前范围 {s.attempts} 次结果、{s.objects} 个对象与条件组合。实验室已关联副本全库去重 {analysis.linked_duplicates} 条。分组条件不同的检验分别计数，不能据此推断整机或整批合格。</p><p>无实际时间的历史记录不纳入日期统计；任一来源损坏或不可读时首次比例留空。缺失清单覆盖全库，可能在当前筛选外。</p><p>读取于 {timestamp(analysis.checked_at)}。{analysis.sources.map(x=>`${({events:'过程记录',laboratory:'试验结果',issues:'质量异常'} as Record<string,string>)[x.kind]}：${x.rows??'未知'} 条${x.state==='unavailable'?'（不可读）':''}`).join('；')}。</p></details>
      {s.attempts===0?<section className="mq-empty"><h3>{analysis.partial?'请先核查记录完整性':'当前范围尚无有效检验记录'}</h3><p>登记实际检验时间与判定条件后，设备分布、复测和证据链会出现在这里。</p><Link className="mf-primary" to="/manufacturing?section=trace">查看产品追溯</Link></section>:<>
        <div className="mq-charts">
          <section className="mq-panel"><header><h3>检验时间线</h3><span>通过 / 失败，次数</span></header><p>点击一天查看原始结果；完整历史用于识别首次。</p><div className="mq-days">{analysis.daily.map(d=><button key={d.day} title={`${d.day} 通过 ${d.pass} / 失败 ${d.fail} / 复测 ${d.retests}`} onClick={()=>go({...filters,start:d.day,end:d.day})}><span>{d.day}</span><div className="mq-bar"><i style={{width:100*d.pass/dailyMax+'%'}} /><b style={{width:100*d.fail/dailyMax+'%'}} /></div><small>{d.pass} / {d.fail}</small></button>)}</div></section>
          <section className="mq-panel"><header><h3>设备失败分布</h3><span>按原始失败次数排序</span></header><p>设备集中度用于定位调查范围，不能认定设备造成缺陷。</p><div className="mq-devices">{analysis.equipment.map(e=><button key={e.id} onClick={()=>go({...filters,equipment:e.id})}><div><strong>{equipment(e.id)}</strong><small>{e.id} · {e.attempts} 次检验</small></div><span>{e.fail}<small>失败</small></span></button>)}</div></section>
        </div>
        <section className="mq-panel mq-signals"><header><h3>值得核查的线索</h3><span>可复算规则 · 人工研判</span></header><div>{analysis.signals.filter(signal=>signal.count>0).map(signal=><details key={signal.code}><summary>{signal.title}<b>{signal.count}</b></summary><p>{signal.rule}</p>{signal.evidence.map(r=><Link key={r.kind+r.id} to={r.href}>{r.serial} · {r.title} · {timestamp(r.occurred_at)} → 原始记录</Link>)}{signal.count>signal.evidence.length&&<p>展示前 {signal.evidence.length} 条，全部记录见下方明细。</p>}</details>)}{!analysis.signals.some(signal=>signal.count>0)&&<p>当前登记记录未触发这些规则。不能据此推断无其他风险。</p>}</div></section>
        <section className="mq-panel mq-records"><header><h3>检验证据明细</h3><span>{offset+1}–{offset+analysis.items.length} / {analysis.total} 次</span></header>{analysis.items.map(r=><article key={r.kind+r.id}><div className="mq-record-result"><strong className={r.result==='fail'?'mq-amber':''}>{r.result==='fail'?'失败':'通过'}</strong><span>{r.attempt===1?'首次':`第 ${r.attempt} 次`}</span></div><div className="mq-record-main"><h4><Link to={r.href}>{r.title}</Link></h4><p>{r.serial} · {r.product_id||'未指定产品'} · {timestamp(r.occurred_at)}</p><p>{equipment(r.equipment_id)} · {process(r.process_id)}{r.lab&&` · 试验 #${r.lab.task_id} / ${r.lab.sample_id}`}</p><p>{r.measured!==null?`实测 ${r.measured} ${r.unit} · 限值 ${r.lower}–${r.upper} ${r.unit}`:'按已登记结论；未登记数值限值'} · {r.calibration?'证书 '+r.calibration.certificate:'校准证据未关联'}</p><footer>{r.issue&&<span>原异常 #{r.issue.id} {issueStates[r.issue.status]||r.issue.status}</span>}<small>条件 {r.condition_id}</small>{r.attempt>1&&<Link to={r.first_href}>查看首次记录</Link>}</footer></div><Link className="mq-record-open" to={r.href}>查看证据 →</Link></article>)}<nav aria-label="检验明细分页"><button disabled={!offset} onClick={()=>go(filters,Math.max(0,offset-analysis.limit))}>上一页</button><span>第 {Math.floor(offset/analysis.limit)+1} 页</span><button disabled={!analysis.has_more||offset+analysis.limit>5000} onClick={()=>go(filters,offset+analysis.limit)}>下一页</button>{analysis.has_more&&offset+analysis.limit>5000&&<p>请缩小产品、设备或日期范围后查看其余记录。</p>}</nav></section>
      </>}
    </>}
  </div>
}
