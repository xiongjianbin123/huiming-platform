import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import resources from './resources.json'
import { calculateKit, productReferences, scenarios, stepGuides } from './scenarios'
import type { ExperienceSystem } from './scenarios'
import './experience.css'

const MaintenanceBenchmark = lazy(() => import('./MaintenanceBenchmark.tsx'))

type Resource = typeof resources[number]
type Dataset = { id: string; title: string; source: string; attribution: string; boundary: string; license: string; license_url: string; retrieved: string; archive: string; sha256: string; count: number; labels: Record<string, number>; columns: string[]; rows: string[][]; transformation: string }
const datasetNames = [{ id: 'ai4i', name: '预测维护', sub: 'AI4I · 公开合成数据' }, { id: 'secom', name: '过程质量', sub: 'SECOM · 半导体过程' }, { id: 'steel', name: '缺陷分类', sub: 'Steel Plates · 钢板缺陷' }]

function ResourceCard({ item }: { item: Resource }) {
  return <article className="hm-resource-card"><div className="hm-resource-kind"><span>{item.category}</span><small>{item.kind}</small></div><h3>{item.title}</h3><p>{item.summary}</p><details><summary>在平台中如何使用</summary><p>{item.application}</p><p>{item.boundary}</p><small>许可：{item.license}<br />核查：{item.checked} · 本地中文摘要</small></details><a href={item.url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">打开官方资料 <span aria-hidden="true">↗</span></a></article>
}

function Library({ system }: { system: ExperienceSystem }) {
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('全部')
  const [scope, setScope] = useState('全部系统')
  const [page, setPage] = useState(0)
  const filtered = resources.filter(item => (category === '全部' || item.category === category) && (scope === '全部系统' || item.systems.includes(system)) && [item.title, item.summary, item.application, item.category].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  const categories = ['全部', ...new Set(resources.map(r => r.category))]
  return <div className="hm-library"><div className="hm-explore-tools"><label>搜索资料<input value={query} placeholder="例如：条码、采购、OPC、检验" onChange={e => { setQuery(e.target.value); setPage(0) }} /></label><label>适用系统<select value={scope} onChange={e => { setScope(e.target.value); setPage(0) }}><option>全部系统</option><option>{system}</option></select></label><a href="/knowledge/resources.json" download="汇铭-公开资料索引.json">下载资料索引</a></div><div className="hm-category-filter" aria-label="资料主题">{categories.map(c => <button key={c} aria-pressed={category === c} onClick={() => { setCategory(c); setPage(0) }}>{c}</button>)}</div><p className="hm-explore-meta">共 {filtered.length} 项 · 官方原文与本地用途说明 · 开源项目尚未安装集成</p><div className="hm-resource-grid">{filtered.slice(page * 6, page * 6 + 6).map(item => <ResourceCard item={item} key={item.id} />)}</div>{!filtered.length && <p className="hm-explore-empty">没有匹配资料。试试其他关键词或切换“全部”。</p>}<div className="hm-explore-pager"><button disabled={page === 0} onClick={() => setPage(p => p - 1)}>上一页</button><span>{page + 1} / {Math.max(1, Math.ceil(filtered.length / 6))}</span><button disabled={(page + 1) * 6 >= filtered.length} onClick={() => setPage(p => p + 1)}>下一页</button></div></div>
}

function ScenarioExplorer({ system }: { system: ExperienceSystem }) {
  const [selected, setSelected] = useState(scenarios.find(s => s.system === system)!.id)
  const [step, setStep] = useState(0)
  const [quantity, setQuantity] = useState(80)
  const scenario = scenarios.find(s => s.id === selected)!
  const product = productReferences[scenario.product]
  const kit = calculateKit(quantity)
  return <div className="hm-scenario"><aside className="hm-scenario-list" aria-label="演练场景">{scenarios.map(s => <button key={s.id} aria-pressed={selected === s.id} onClick={() => { setSelected(s.id); setStep(0) }}><small>{s.system}</small><strong>{s.title}</strong><span>{s.summary}</span></button>)}</aside><div className="hm-scenario-body"><div className="hm-scenario-heading"><div><span className="hm-demo-label">示例演练 · 数据不计入业务</span><h3>{scenario.title}</h3><p>产品参考：{product.name} / {product.id}</p></div><label>演练订单数量<select value={quantity} onChange={e => setQuantity(Number(e.target.value))}>{[40, 80, 120, 200].map(n => <option key={n} value={n}>{n} 台</option>)}</select></label></div><div className="hm-step-track" aria-label="演练步骤">{scenario.steps.map((title, i) => <button key={title} aria-pressed={step === i} onClick={() => setStep(i)}><span>{i + 1}</span><strong>{title}</strong>{scenario.processIds && <small>{scenario.processIds[i]}</small>}</button>)}</div><div className="hm-scenario-insight"><div><span>当前观察</span><h4>{scenario.steps[step]}</h4><p>{stepGuides[scenario.id][step]}</p></div><div className="hm-kit-numbers"><div><strong>{kit.readyUnits}<small> / {quantity}</small></strong><span>按演练物料可齐套台数</span></div><div><strong>{kit.missingKinds}<small> 种</small></strong><span>存在缺口的演练物料</span></div></div></div><div className="hm-explore-table"><table><caption>演练物料清单 · 用量为示例假设，非正式 BOM</caption><thead><tr><th>物料 / 示例库位</th><th>每台用量</th><th>可用</th><th>需求</th><th>缺口</th></tr></thead><tbody>{kit.materials.map(m => <tr key={m.id}><td><strong>{m.name}</strong><small>{m.bin} · {m.id}</small></td><td>{m.perUnit} {m.unit}</td><td>{m.available}</td><td>{m.required}</td><td><span className={m.shortage ? 'hm-shortage' : 'hm-covered'}>{m.shortage || '已覆盖'}</span></td></tr>)}</tbody></table></div><div className="hm-scenario-footer"><small>可用＝示例在库－已占用－隔离；缺口＝需求与可用的差额（最低为 0）。</small><Link to={scenario.route}>进入真实业务工作台 ↗</Link></div><div className="hm-related-resources">相关公开资料：{resources.filter(r => scenario.resources.includes(r.id)).map(r => <a key={r.id} href={r.url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{r.title} ↗</a>)}</div></div></div>
}

function DataExplorer() {
  const [id, setId] = useState('ai4i')
  const [data, setData] = useState<Dataset | null>(null)
  const [error, setError] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [label, setLabel] = useState('全部')
  const [page, setPage] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    fetch(`/knowledge/${id}.json`, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error('Dataset unavailable')
      const value = await response.json() as Dataset
      if (value.id !== id || !Array.isArray(value.rows) || value.count !== value.rows.length || !Array.isArray(value.columns) || !value.rows.every(r => Array.isArray(r) && r.length === value.columns.length)) throw new Error('Dataset invalid')
      if (!controller.signal.aborted) setData(value)
    }).catch(() => { if (!controller.signal.aborted) setError(true) })
    return () => controller.abort()
  }, [id, attempt])
  const current = data?.id === id ? data : null
  const filtered = current?.rows.filter(r => label === '全部' || r[r.length - 1] === label) || []
  return <div className="hm-data-lab"><div className="hm-dataset-tabs">{datasetNames.map(d => <button key={d.id} aria-pressed={id === d.id} onClick={() => { setId(d.id); setError(false); setData(null); setLabel('全部'); setPage(0); if (id === d.id) setAttempt(v => v + 1) }}><strong>{d.name}</strong><span>{d.sub}</span></button>)}</div>{error ? <div role="alert" className="hm-explore-empty">公开数据暂时无法读取。<button onClick={() => { setError(false); setData(null); setAttempt(v => v + 1) }}>重新读取</button></div> : !current ? <p role="status">正在读取本地公开数据…</p> : <><div className="hm-data-heading"><div><span className="hm-demo-label">公开数据实验 · 非本厂业务记录</span><h3>{current.title}</h3><p>{current.boundary}</p></div><div><strong>{current.count.toLocaleString()}</strong><span>条公开样本</span></div></div><div className="hm-label-bars" aria-label="原始标签分布">{Object.entries(current.labels).map(([name, count]) => <button key={name} aria-pressed={label === name} onClick={() => { setLabel(label === name ? '全部' : name); setPage(0) }}><span>{name}</span><i><b style={{ width: `${count / current.count * 100}%` }} /></i><strong>{count.toLocaleString()}</strong></button>)}</div><div className="hm-explore-tools"><label>原始标签<select value={label} onChange={e => { setLabel(e.target.value); setPage(0) }}><option>全部</option>{Object.keys(current.labels).map(k => <option key={k}>{k}</option>)}</select></label><span>匹配 {filtered.length.toLocaleString()} 条 · 每页 10 条</span><a href={current.archive} download>下载原始数据包</a><a href="/knowledge/ATTRIBUTION.txt" download>下载署名与许可说明</a></div><div className="hm-explore-table"><table><caption>原数据选列预览 · 标签取自原文件，未进行模型预测</caption><thead><tr>{current.columns.map(c => <th key={c}>{c}</th>)}</tr></thead><tbody>{filtered.slice(page * 10, page * 10 + 10).map(r => <tr key={r[0]}>{r.map((v, i) => <td key={i}>{v}</td>)}</tr>)}</tbody></table></div><div className="hm-explore-pager"><button disabled={page === 0} onClick={() => setPage(p => p - 1)}>上一页</button><span>{page + 1} / {Math.max(1, Math.ceil(filtered.length / 10))}</span><button disabled={(page + 1) * 10 >= filtered.length} onClick={() => setPage(p => p + 1)}>下一页</button></div><details className="hm-data-attribution"><summary>数据出处、许可与处理说明</summary><p>{current.attribution}</p><p>{current.transformation}</p><p><a href={current.source} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">UCI 原始资料</a> · <a href={current.license_url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{current.license}</a> · 下载日期 {current.retrieved}</p><small>原始包 SHA-256：{current.sha256}</small></details></>}</div>
}

export default function OperationsExperience({ system }: { system: ExperienceSystem }) {
  const [params, setParams] = useSearchParams()
  const requested = params.get('experience') || 'scenarios'
  const tab = ['scenarios', 'library', 'data', 'model'].includes(requested) ? requested : 'scenarios'
  const setTab = (key: string) => setParams(previous => { const next = new URLSearchParams(previous); next.set('experience', key); return next }, { replace: true })
  return <section className="hm-experience" aria-label="场景与知识中心"><header className="hm-experience-heading"><div><span>汇铭智造 · 能力探索</span><h2>把业务看明白，把协同练起来。</h2></div><p>连接经营、仓储与制造的实践资料。</p></header><div className="hm-experience-tabs" aria-label="探索内容">{[['scenarios', '业务场景', '6'], ['library', '公开资料', String(resources.length)], ['data', '数据实验', '3'], ['model', '模型评估', '1']].map(([key, name, count]) => <button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{name}<small>{count}</small></button>)}</div>{tab === 'scenarios' ? <ScenarioExplorer system={system} /> : tab === 'library' ? <Library system={system} /> : tab === 'data' ? <DataExplorer /> : <Suspense fallback={<p role="status">正在打开模型评价…</p>}><MaintenanceBenchmark /></Suspense>}</section>
}
