import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import { getUser } from '../../api/wmsAuthStorage'
import type { Catalog, EngineeringDocument, EngineeringEvidence } from '../../api/manufacturing'
import './EngineeringWorkbench.css'

const kindNames: Record<string, string> = { sop: '作业指导', manual: '设备手册', calibration: '校准证书', incoming: '来料规范', asset: '资产台账' }
const stateName = (d: EngineeringDocument) => d.source_state === 'changed' ? '原件已变化' : d.source_state === 'unavailable' ? '原件不可用' : d.state === 'conflict' ? '资料冲突' : '待核验'
export default function EngineeringWorkbench({ catalog }: { catalog: Catalog }) {
  const admin = !!getUser()?.isAdmin
  const [params, setParams] = useSearchParams()
  const equipmentId = params.get('equipment') || ''
  const processId = params.get('process') || ''
  const selectedId = params.get('document') || ''
  const view = params.get('engineering_view') === 'tour' ? 'tour' : 'documents'
  const [data, setData] = useState<EngineeringEvidence | null>(null)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [kind, setKind] = useState('all')
  const [busy, setBusy] = useState(false)
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    if (!admin) return
    let active = true
    setData(null); setError('')
    manufacturingApi.engineering(equipmentId, processId).then(r => { if (active) setData(r.data) }).catch(() => { if (active) setError('工程资料暂时无法加载，请重试。') })
    return () => { active = false }
  }, [admin, equipmentId, processId, refresh])
  const change = (key: string, value: string) => { const next = new URLSearchParams(params); if (value) next.set(key, value); else next.delete(key); setParams(next) }
  const documents = data?.documents.filter(d => (kind === 'all' || d.kind === kind) && [d.title, d.filename, ...d.process_ids, ...d.equipment_ids].join(' ').toLowerCase().includes(query.toLowerCase())) || []
  const selected = documents.find(d => d.id === selectedId) || (!selectedId ? documents[0] : null)
  const processName = (id: string) => catalog.processes.find(p => p.id === id)?.name || id
  const equipmentName = (id: string) => catalog.equipment.find(e => e.id === id)?.name || id
  const download = async (document: EngineeringDocument) => {
    setBusy(true); setError('')
    try {
      const response = await manufacturingApi.engineeringFile(document.id)
      const url = URL.createObjectURL(response.data)
      const link = window.document.createElement('a'); link.href = url; link.download = document.filename; link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch { setError('原件下载失败。请刷新资料状态；原件变化后需重新登记版本。') } finally { setBusy(false) }
  }
  if (!admin) return <div className="mf-reference-note"><strong>工程原件目前由管理员查看</strong><p>岗位适用范围与文件版本核验仍在配置中。请联系工程资料管理员。</p></div>
  return <div className="mf-engineering">
    <div className="mf-engineering-head"><div className="mf-filter" aria-label="工程资料视图">{[['documents', '工程原件'], ['tour', '三维与工序对应']].map(([id, name]) => <button key={id} aria-pressed={view === id} className={view === id ? 'active' : ''} onClick={() => change('engineering_view', id)}>{name}</button>)}</div><button className="mf-text" onClick={() => setRefresh(v => v + 1)}>刷新原件状态</button></div>
    {(equipmentId || processId) && <div className="mf-engineering-scope"><span>当前对象：{equipmentId ? `${equipmentName(equipmentId)} / ${equipmentId}` : `${processName(processId)} / ${processId}`}</span><Link to="/manufacturing?section=engineering">查看全部工程资料</Link></div>}
    <div className="mf-reference-note"><strong>与三维基地使用同一套对象编号</strong><p>资料已登记来源与版本，适用范围和批准状态待核验。设备手册不等于实际联网，导览顺序不等于批准生产路线。</p></div>
    {error && <div className="mf-error" role="alert">{error} <button onClick={() => setRefresh(v => v + 1)}>重试</button></div>}
    {!data && !error && <p role="status">正在核对工程原件…</p>}
    {data && view === 'documents' && <>
      <div className="mf-toolbar"><label><input aria-label="搜索工程资料" placeholder="搜索文件、型号或工序编号" value={query} onChange={e => setQuery(e.target.value)} /></label><select aria-label="工程资料类型" value={kind} onChange={e => setKind(e.target.value)}><option value="all">全部类型</option>{Object.entries(kindNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></div>
      <div className="mf-engineering-layout"><section className="mf-panel mf-engineering-register"><header><h2>资料登记册</h2><small>{documents.length} 份</small></header><div>{documents.map(d => <button key={d.id} aria-pressed={selected?.id === d.id} className={selected?.id === d.id ? 'selected' : ''} onClick={() => change('document', d.id)}><div><span>{kindNames[d.kind]}</span><b className={`mf-badge ${d.state === 'conflict' || d.source_state !== 'available' ? 'warning' : 'neutral'}`}>{stateName(d)}</b></div><strong>{d.title}</strong><small>{d.process_ids.concat(d.equipment_ids).join(' / ') || '基础参考资料'}</small></button>)}</div>{!documents.length && <p className="mf-empty">没有匹配资料，调整搜索或类型后重试。</p>}</section>
      <section className="mf-panel mf-engineering-detail">{selected ? <><header><div><span>{kindNames[selected.kind]}</span><h2>{selected.title}</h2></div><span className={`mf-badge ${selected.state === 'conflict' || selected.source_state !== 'available' ? 'warning' : 'neutral'}`}>{stateName(selected)}</span></header><div className="mf-engineering-content">
        <dl className="mf-source-fields"><div><dt>原件版本</dt><dd>{selected.version || '未明确'}</dd></div><div><dt>原件日期</dt><dd>{selected.issued_on || '待核验'}</dd></div><div><dt>正文编号</dt><dd>{selected.declared_id || '见原件'}</dd></div></dl>
        {selected.notes.map(note => <p key={note} className={selected.state === 'conflict' ? 'mf-source-warning' : ''}>{note}</p>)}
        <h3>关联对象</h3><div className="mf-engineering-links">{selected.process_ids.map(id => <Link key={id} to={`/manufacturing?section=processes&process=${id}`}>{id} / {processName(id)}</Link>)}{selected.equipment_ids.map(id => <Link key={id} to={`/manufacturing?section=equipment&equipment=${id}`}>{id} / {equipmentName(id)}</Link>)}{!selected.process_ids.length && !selected.equipment_ids.length && <span>基础参考，尚未绑定具体产品或设备</span>}</div>
        <h3>原件定位</h3><p className="mf-engineering-filename">{selected.filename}</p><ul>{selected.anchors.map(anchor => <li key={anchor}>{anchor}</li>)}</ul><details><summary>文件指纹</summary><p className="mf-engineering-hash">SHA-256 {selected.sha256}</p></details>
        <button className="mf-primary" disabled={busy || selected.source_state !== 'available'} onClick={() => void download(selected)}>{busy ? '正在获取原件…' : '下载工程原件'}</button><p className="mf-muted">原件按登记指纹核对后提供。资料冲突保留在登记册中，不自动改变工序或检验规则。</p>
      </div></> : <p className="mf-empty">当前选择未出现在筛选结果中，请选择资料。</p>}</section></div>
    </>}
    {data && view === 'tour' && <section className="mf-panel"><header><div><h2>导览节点与工序对应</h2><p>沿用三维基地设备编号，保留不同粒度的对应关系。</p></div></header><div className="mf-engineering-content">
      {data.factory_source_state !== 'available' && <div className="mf-error" role="alert">三维导览源文件已变化或不可用，下列为已登记快照，需重新比对。</div>}
      <ol className="mf-engineering-tour">{data.tour_nodes.map(node => <li key={node.id}><span className="mf-engineering-order">{node.order}</span><div><h3>{node.name} <small>{node.id}</small></h3><Link to={`/manufacturing?section=equipment&equipment=${node.equipment_id}`}>{node.equipment_id} / {equipmentName(node.equipment_id)}</Link><div className="mf-engineering-links">{node.process_ids.map(id => <Link key={id} to={`/manufacturing?section=processes&process=${id}`}>{id} / {processName(id)}</Link>)}</div><p className={node.state === 'review' ? 'mf-source-warning' : ''}>{node.note}</p><span className={`mf-badge ${node.state === 'review' ? 'warning' : 'neutral'}`}>{node.state === 'review' ? '适用关系待核验' : '目录对应一致'}</span></div></li>)}</ol>
      {!equipmentId && !processId && <div className="mf-reference-note"><strong>尚无独立导览节点的工序</strong><div className="mf-engineering-links">{data.processes_without_tour.map(id => <Link key={id} to={`/manufacturing?section=processes&process=${id}`}>{id} / {processName(id)}</Link>)}</div><p>这些工序仍保留在生产目录中，不能因参观节点未单列而省略。</p></div>}
    </div></section>}
  </div>
}
