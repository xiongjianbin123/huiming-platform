import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { AssemblyEdge, GenealogyGraph, GenealogyNode, NodeKind } from '../../api/manufacturing'
import RecordDialog from './RecordDialog'
import LotSelector from './LotSelector'
import ObjectSelector from './ObjectSelector'
import ObjectDirectoryPager from './ObjectDirectoryPager'
import {useObjectDirectory} from './useObjectDirectory'
import MaterialHoldBanner from './MaterialHoldBanner'
import { quantityText, submissionError, todayLocal, useSubmission } from './recordUtils'

const names: Record<NodeKind, string> = { board: '板件', unit: '整机', package: '包装' }
const stamp = (value: string) => new Date(value).toLocaleString('zh-CN', { hour12: false })
const nodeKey = (item: { kind: NodeKind; id: string }) => `${item.kind}:${item.id}`
const localMinute = () => { const d = new Date(); return `${todayLocal()}T${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}` }

export default function GenealogyWorkbench() {
  const [params, setParams] = useSearchParams()
  const kind = params.get('node_kind') as NodeKind
  const ident = params.get('node')
  const at = params.get('at') || ''
  const query=params.get('object_q')||''
  const filter=(params.get('object_kind')||'') as NodeKind|''
  const rawOffset=params.get('object_offset')||'0'
  const offset=/^\d+$/.test(rawOffset)?Number(rawOffset):-1
  const [directoryRefresh,setDirectoryRefresh]=useState(0)
  const directory=useObjectDirectory({q:query,kind:filter,offset,refresh:directoryRefresh})
  const objects=directory?.data?.items||[]
  const updateDirectory=(q:string,k:string,page:number)=>{setParams(previous=>{const next=new URLSearchParams(previous);if(q)next.set('object_q',q);else next.delete('object_q');if(k)next.set('object_kind',k);else next.delete('object_kind');if(page)next.set('object_offset',String(page));else next.delete('object_offset');return next});if(q===query&&k===filter&&page===offset)setDirectoryRefresh(v=>v+1)}
  const [graph, setGraph] = useState<GenealogyGraph | null>(null)
  const [error, setError] = useState('')
  const [modal, setModal] = useState<'create' | 'attach' | 'material' | 'remove' | null>(null)
  const [busy, setBusy] = useState(false)
  const [selectedChild,setSelectedChild]=useState<GenealogyNode|null>(null)
  const [removal, setRemoval] = useState<AssemblyEdge | null>(null)
  const request = useRef(0)
  const cancelGraph = useCallback(() => { ++request.current }, [])
  const submit = useSubmission()
  const select=(item:GenealogyNode)=>setParams(previous=>{const next=new URLSearchParams(previous);next.set('node_kind',item.kind);next.set('node',item.id);return next})
  const loadGraph = useCallback(async () => {
    const current = ++request.current
    if (!ident || !['board','unit','package'].includes(kind)) { setGraph(null); return }
    try { const response = await manufacturingApi.genealogy(kind, ident, at || undefined); if (current === request.current) { setGraph(response.data); setError('') } } catch (cause) { if (current === request.current) { setGraph(null); setError(submissionError(cause,'谱系读取失败，请刷新。')) } }
  }, [at, ident, kind])
  useEffect(() => { setGraph(null); setModal(null); void loadGraph(); return cancelGraph }, [loadGraph, cancelGraph])
  const refresh=async()=>{await loadGraph();setDirectoryRefresh(v=>v+1)}
  const open=(mode:'create'|'attach'|'material')=>{setError('');setSelectedChild(null);setModal(mode)}
  const save = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setError(''); setBusy(true)
    const fields = new FormData(event.currentTarget)
    const evidence = String(fields.get('evidence'))
    try {
      if (modal === 'create') {
        const response = await manufacturingApi.createTraceObject(submit({ id: String(fields.get('id')), kind: String(fields.get('kind')), name: String(fields.get('name')), part_no: String(fields.get('part_no')), version_label: String(fields.get('version_label')), lot: String(fields.get('lot')), evidence }))
        setParams({ section: 'genealogy', node_kind: response.data.kind, node: response.data.id })
      } else if (graph) {
        if (modal === 'material') await manufacturingApi.boardMaterial(graph.root.id,submit({ revision: graph.root.revision, lot_id: Number(fields.get('lot_id')), quantity: String(fields.get('quantity')), occurred_on: String(fields.get('occurred_on')), evidence }))
        else {
          const occurred_at = new Date(String(fields.get('occurred_at'))).toISOString()
          if (modal === 'attach') {
            const child = selectedChild && nodeKey(selectedChild) === fields.get('child') ? selectedChild : null
            if (!child) throw new Error('请先查询并选择实际对象')
            await manufacturingApi.attachComponent(submit({ parent_kind: graph.root.kind, parent_id: graph.root.id, parent_revision: graph.root.revision, child_kind: child.kind, child_id: child.id, child_revision: child.revision, occurred_at, evidence }))
          } else if (modal === 'remove' && removal) {
            const parent = graph.nodes.find(item => item.kind === removal.parent_kind && item.id === removal.parent_id)
            const child = graph.nodes.find(item => item.kind === removal.child_kind && item.id === removal.child_id)
            if (!parent || !child) throw new Error('装配关系已变更，请刷新')
            await manufacturingApi.removeComponent(removal.id,submit({ parent_revision: parent.revision, child_revision: child.revision, occurred_at, evidence }))
          }
        }
      }
      setModal(null); await refresh()
    } catch (cause) { setError(submissionError(cause,'记录保存失败，请检查对象与实际时间后重试。')) } finally { setBusy(false) }
  }
  return <>
    <div className="mf-reference-note"><strong>从来料批次到包装编号</strong><p>查看板件、整机与包装的装配关系，沿上下游追查去向。装配和拆出分别保留发生时间、操作人员与依据。</p></div>
    {error && !modal && <div className="mf-error" role="alert">{error} <button onClick={() => void refresh()}>重新读取</button></div>}
    <form className="mf-toolbar mf-genealogy-search" onSubmit={event=>{event.preventDefault();updateDirectory(String(new FormData(event.currentTarget).get('object_q')||'').trim(),filter,0)}}><label><input key={query} name="object_q" aria-label="搜索谱系对象" placeholder="板号、序列号、包装号、版本或批次" defaultValue={query} maxLength={100}/></label><select aria-label="谱系对象类别" value={filter} onChange={event=>updateDirectory(String(new FormData(event.currentTarget.form!).get('object_q')||'').trim(),event.target.value,0)}><option value="">全部对象</option>{Object.entries(names).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select><button className="mf-text">查询谱系对象</button><button type="button" className="mf-text" onClick={()=>setDirectoryRefresh(v=>v+1)}>重读对象目录</button><button type="button" className="mf-primary" onClick={()=>open('create')}>登记板件或包装</button></form>
    <div className={'mf-genealogy-layout'+(graph?' has-selection':'')}><section className="mf-panel mf-unit-list"><header><h2>谱系对象</h2><small>{directory?.data?`匹配 ${directory.data.total} 项 / 每页25项`:'正在核对目录'}</small></header>{!directory&&<p role="status">正在读取对象目录…</p>}{directory?.error&&<p role="alert">{directory.error}</p>}{directory?.data&&<ObjectDirectoryPager offset={offset} total={directory.data.total} count={objects.length} hasMore={directory.data.has_more} onPage={page=>updateDirectory(query,filter,page)}/> }{objects.map(item => <button key={nodeKey(item)} className={item.kind === kind && item.id === ident ? 'selected' : ''} onClick={() => select(item)}><strong>{item.id}</strong><small>{names[item.kind]} / {item.part_no || item.name}</small><small>批次 {item.lot}</small></button>)}{directory?.data&&!objects.length && <div className="mf-empty"><h3>尚无匹配对象</h3><p>登记实际板号或包装号；整机沿用产品追溯中的序列号。</p></div>}</section>
    <section className="mf-panel mf-genealogy-detail">{graph ? <><header><div><span className="mf-muted">{names[graph.root.kind]} / {at ? '装配时间回看' : '当前关联'}</span><h2>{graph.root.id}</h2><p>{graph.root.name} / {graph.root.part_no || '物料编码未提供'} {graph.root.version_label && `/ 版本 ${graph.root.version_label}`}</p></div><button className="mf-text" onClick={() => void refresh()}>刷新谱系</button></header>
    <div className="mf-genealogy-body"><form className="mf-replay-control" onSubmit={event => { event.preventDefault(); const date = new FormData(event.currentTarget).get('at'); if (date) setParams({ section: 'genealogy', node_kind: kind, node: ident!, at: new Date(String(date)).toISOString() }) }}><label>装配关系回看<input key={at} name="at" type="datetime-local" max={localMinute()} defaultValue={at ? (() => { const d = new Date(at); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}T${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}` })() : ''} required /></label><button className="mf-text">查看该时点</button>{at && <button type="button" className="mf-text" onClick={() => setParams({ section: 'genealogy', node_kind: kind, node: ident! })}>返回当前关联</button>}</form>
    <MaterialHoldBanner holds={graph.root.material_holds} /><p className="mf-muted">{graph.quality_basis}。</p>
    <div className="mf-lineage-flow" aria-label="物料板件整机包装谱系"><section><h3>来料批次</h3>{graph.materials.map(item => <Link key={`${item.node_kind}:${item.id}`} to={`/manufacturing?section=materials&lot=${item.lot_id}`}><strong>{item.source_snapshot.code}</strong><small>{item.supplier_lot} / {quantityText(item.quantity)} {item.unit}</small><small>关联 {item.node_id} / 按日记录 {item.occurred_on}</small></Link>)}{!graph.materials.length && <p>尚无关联批次</p>}</section>{(['board','unit','package'] as NodeKind[]).map(type => <section key={type}><h3>{names[type]}</h3>{graph.nodes.filter(item => item.kind === type).map(item => <button key={nodeKey(item)} className={`${nodeKey(item) === nodeKey(graph.root) ? 'focused' : ''} ${item.status === 'held' || item.material_holds?.length ? 'warning' : ''}`} onClick={() => select(item)}><strong>{item.id}</strong><small>{item.name} / {item.part_no || '编码待补'}</small>{item.status === 'held' && <span>当前质量待处置</span>}{!!item.material_holds?.length && <span>物料隔离待核查</span>}</button>)}{!graph.nodes.some(item => item.kind === type) && <p>尚无关联{names[type]}</p>}</section>)}</div>
    <p className="mf-muted">{graph.material_basis}。</p>
    {graph.root.evidence && <p className="mf-mapping-evidence">{graph.root.evidence}</p>}
    {!at && <div className="mf-genealogy-actions">{graph.root.kind !== 'board' ? <button className="mf-primary" onClick={() => void open('attach')}>{graph.root.kind === 'unit' ? '登记装入板件' : '登记装入整机或包装'}</button> : <button className="mf-primary" onClick={() => void open('material')}>关联板件物料批次</button>}{graph.root.kind === 'unit' && <Link to={`/manufacturing?section=trace&serial=${encodeURIComponent(graph.root.id)}`}>打开产品过程档案</Link>}{graph.root.kind === 'board' && <p className="mf-muted">装入整机时，选择对应整机登记装配。</p>}</div>}
    <h3>该时点的装配关系</h3><div className="mf-table-wrap"><table className="mf-table"><thead><tr><th>上级 / 下级</th><th>实际装入时间</th><th>依据</th><th>操作</th></tr></thead><tbody>{graph.edges.map(edge => <tr key={edge.id}><td>{edge.parent_id}<small>{names[edge.parent_kind]} ← {names[edge.child_kind]} {edge.child_id}</small></td><td>{stamp(edge.occurred_at)}</td><td>{edge.evidence}<small>{edge.actor}</small></td><td>{!at && edge.parent_kind === graph.root.kind && edge.parent_id === graph.root.id ? <button className="mf-text" onClick={() => { setError(''); setRemoval(edge); setModal('remove') }}>登记拆出</button> : '查看关联'}</td></tr>)}</tbody></table></div>{!graph.edges.length && <p className="mf-muted">该时点尚无装配关系。</p>}
    <h3>本对象全部装拆历史</h3><div className="mf-assembly-history">{graph.history.map(edge => <article key={edge.id}><strong>{edge.parent_id} ← {edge.child_id}</strong><p>装入 {stamp(edge.occurred_at)} / {edge.actor}<br />{edge.evidence}</p>{edge.removed_at && <p className="mf-source-warning">拆出 {stamp(edge.removed_at)} / {edge.removed_by}<br />{edge.removal_evidence}</p>}</article>)}</div>{!graph.history.length && <p className="mf-muted">尚无装拆历史。登记仅反映实际关联，包装记录不代表最终放行或已发货。</p>}
    </div></> : <div className="mf-empty"><h3>{ident ? '正在读取谱系对象' : '选择板件、整机或包装'}</h3><p>沿关联查看来料批次、装拆历史与产品过程。</p></div>}</section></div>
    {modal && <RecordDialog title={{ create:'登记板件或包装',attach:'登记装入对象',material:'关联板件物料批次',remove:'登记拆出对象' }[modal]} busy={busy} onClose={() => setModal(null)}><form onSubmit={save}>{error && <p role="alert" className="mf-source-warning">{error}</p>}{modal === 'create' ? <><label>对象类别<select name="kind"><option value="board">板件</option><option value="package">包装</option></select></label><label>实际对象编号<input name="id" required minLength={2} maxLength={100} pattern="[\w.\-]+" placeholder="实际板件序列号或包装号" /></label><label>名称<input name="name" required minLength={2} maxLength={120} /></label><div className="mf-form-grid"><label>物料或包装编码<input name="part_no" maxLength={100} /></label><label>实际版本标识<input name="version_label" maxLength={100} /></label></div><label>实际批次<input name="lot" required maxLength={100} /></label><p className="mf-muted">版本标识保留标签原文，正式 BOM 与工艺批准另行管理。</p></> : <><p>当前对象 {graph?.root.id}</p>{modal === 'attach' && <ObjectSelector parent={graph!.root} busy={busy} onSelect={setSelectedChild}/>}{modal === 'material' ? <><LotSelector busy={busy} /><div className="mf-form-grid"><label>实际用量<input name="quantity" type="number" min="0.000001" step="any" required /></label><label>装配发生日期<input name="occurred_on" type="date" required defaultValue={todayLocal()} max={todayLocal()} /></label></div></> : <><p>{modal === 'remove' && removal && `${removal.parent_id} ← ${removal.child_id}`}</p><label>实际发生时间<input name="occurred_at" type="datetime-local" required defaultValue={localMinute()} max={localMinute()} /></label><p className="mf-muted">已装入上级的对象需先拆出，再变更内部装配。历史记录不会覆盖或删除。</p></>}</>}<label>标签核对与记录依据<textarea name="evidence" rows={3} minLength={4} maxLength={4000} required placeholder="实际标签、装配/拆出原因和报告编号" /></label><button className="mf-primary" disabled={busy}>{busy ? '保存中…' : '保存谱系记录'}</button></form></RecordDialog>}
  </>
}
