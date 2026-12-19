import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { Catalog, EngineeringDocument, RouteContent, RouteStep, RouteVersion, RouteVersionDetail } from '../../api/manufacturing'
import { getUser } from '../../api/wmsAuthStorage'
import { submissionError } from './recordUtils'
import { routeReviewReason, routeActionChanged, routeActionNeedsReload } from './routeReview'
import type { RouteActionTarget } from './routeReview'
import './RouteVersionWorkbench.css'

const routeStatus: Record<string, string> = { draft: '草案', pending_review: '待核验', reviewed: '已核验', retired: '已停用' }
const actions: Record<string, string> = { submit: '提交核验', approve: '确认核验', reject: '退回草案', retire: '停用版本' }
const scopes: Record<string, string> = { individual: '逐件检验', sampling: '抽样检验', type: '型式试验', research: '研发试验' }
const blank = (): RouteContent => ({ bom_version: '', pcb_version: '', firmware_version: '', configuration: '', steps: [] })
const editable = (c: RouteContent): RouteContent => ({ bom_version: c.bom_version, pcb_version: c.pcb_version, firmware_version: c.firmware_version, configuration: c.configuration, steps: structuredClone(c.steps) })
const time = (s: string) => new Date(s).toLocaleString('zh-CN', { hour12: false })
const link = (section: string, key: string, id: string | number) => '/manufacturing?section=' + section + '&' + key + '=' + encodeURIComponent(id)

export default function RouteVersionWorkbench({ catalog }: { catalog: Catalog }) {
  const user = getUser(), admin = !!user?.isAdmin
  const [params, setParams] = useSearchParams()
  const productId = params.get('product') || ''
  const versionId = Number(params.get('version')) || 0
  const [versions, setVersions] = useState<RouteVersion[]>([])
  const [versionsLoading, setVersionsLoading] = useState(true)
  const [detail, setDetail] = useState<RouteVersionDetail | null>(null)
  const [error, setError] = useState('')
  const [detailError, setDetailError] = useState('')
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [editor, setEditor] = useState<'create' | 'edit' | null>(null)
  const [editorTarget, setEditorTarget] = useState<RouteActionTarget | null>(null)
  const [action, setAction] = useState('')
  const [actionTarget, setActionTarget] = useState<RouteActionTarget | null>(null)
  const [sourceNeedsReload, setSourceNeedsReload] = useState(false)
  const [content, setContent] = useState<RouteContent>(blank)
  const [product, setProduct] = useState(productId || catalog.products[0].id)
  const [label, setLabel] = useState('')
  const [previous, setPrevious] = useState<number | null>(null)
  const [documents, setDocuments] = useState<EngineeringDocument[]>([])
  const [formError, setFormError] = useState('')
  const editDialog = useRef<HTMLDialogElement>(null)
  const actionDialog = useRef<HTMLDialogElement>(null)
  const attempt = useRef<{ hash: string; id: string } | null>(null)
  useEffect(() => {
    let current = true
    setVersions([]); setError(''); setVersionsLoading(true)
    manufacturingApi.routeVersions(productId).then(r => { if (current) { setVersions(r.data); setError(''); setVersionsLoading(false) } }).catch(() => { if (current) { setVersions([]); setError('工艺版本加载失败，请刷新后重试。'); setVersionsLoading(false) } })
    return () => { current = false }
  }, [productId, refresh])
  useEffect(() => {
    let current = true
    setDetail(null); setDetailError('')
    if (versionId) manufacturingApi.routeVersion(versionId).then(r => { if (current) { setDetail(r.data); setDetailError(''); setSourceNeedsReload(false) } }).catch(() => { if (current) { setDetail(null); setDetailError('所选版本原记录暂不可读取，请核对并重试。') } })
    return () => { current = false }
  }, [versionId, refresh])
  useEffect(() => { if (editor && editDialog.current && !editDialog.current.open) editDialog.current.showModal() }, [editor])
  useEffect(() => { if (action && actionTarget && actionDialog.current && !actionDialog.current.open) actionDialog.current.showModal() }, [action, actionTarget])
  useEffect(() => {
    if (!editor) return
    let current = true
    manufacturingApi.engineering().then(r => { if (current) setDocuments(r.data.documents) }).catch(() => { if (current) setFormError('工程原件索引未加载，请关闭表单后重试。') })
    return () => { current = false }
  }, [editor])
  const rereadCurrent = () => { setAction(''); setActionTarget(null); setEditor(null); setEditorTarget(null); setFormError(''); setRefresh(v => v + 1) }
  const productName = (id: string) => catalog.products.find(p => p.id === id)?.name || id
  const equipmentName = (id: string) => catalog.equipment.find(e => e.id === id)?.name || id
  const changeParam = (key: string, value: string) => { const next = new URLSearchParams(params); if (value) next.set(key, value); else next.delete(key); if (key === 'product') next.delete('version'); setParams(next) }
  const openEditor = (mode: 'create' | 'edit', clone = false) => {
    if ((mode === 'edit' || clone) && (!detail || detail.id !== versionId || sourceNeedsReload)) return
    setEditorTarget(mode === 'edit' && detail ? {id: detail.id, revision: detail.revision, content_sha256: detail.content_sha256} : null)
    setFormError(''); attempt.current = null; setLabel(mode === 'edit' ? detail!.version_label : '')
    setProduct(clone || mode === 'edit' ? detail!.product_id : productId || catalog.products[0].id)
    setPrevious(clone ? detail!.id : null); setContent(mode === 'edit' || clone ? editable(detail!.content) : blank()); setEditor(mode)
  }
  const keyFor = (value: unknown) => { const hash = JSON.stringify(value); if (attempt.current?.hash !== hash) attempt.current = { hash, id: crypto.randomUUID() }; return attempt.current!.id }
  const saved = (value: RouteVersionDetail) => { setDetail(value); setRefresh(v => v + 1); changeParam('version', String(value.id)); attempt.current = null }
  const save = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (editor === 'edit' && (sourceNeedsReload || routeActionChanged(detail, editorTarget, versionId))) { setFormError('草案或修订已变化，请关闭编辑器，重新读取后再修订。'); return }
    setBusy(true); setFormError('')
    const form = new FormData(event.currentTarget)
    const payload = editor === 'edit' ? { revision: detail!.revision, content, evidence: String(form.get('evidence')) } : { product_id: product, version_label: label, previous_id: previous, content, evidence: String(form.get('evidence')) }
    try {
      const data = { ...payload, request_id: keyFor({ editor, versionId, payload }) }
      const response = editor === 'edit' ? await manufacturingApi.reviseRouteVersion(detail!.id, data) : await manufacturingApi.createRouteVersion(data)
      saved(response.data); setEditor(null)
    } catch (cause) { if (editor === 'edit' && routeActionNeedsReload(cause)) setSourceNeedsReload(true); setFormError(submissionError(cause, '工艺草案未保存，请核对后重试。')) } finally { setBusy(false) }
  }
  const perform = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (sourceNeedsReload || routeActionChanged(detail, actionTarget, versionId)) { setFormError('版本或修订已变化，请关闭本次操作，重新读取后再核对。'); return }
    if (action === 'approve' && routeReviewReason(detail, user?.username || '')) { setFormError(routeReviewReason(detail, user?.username || '')); return }
    if (!detail) return
    setBusy(true); setFormError('')
    const form = new FormData(event.currentTarget)
    const payload = { revision: detail.revision, action, evidence: String(form.get('evidence')), ...(action === 'approve' ? { approval_reference: String(form.get('approval_reference')), approved_on: String(form.get('approved_on')), content_sha256: detail.content_sha256 } : {}) }
    try { const r = await manufacturingApi.actRouteVersion(detail.id, { ...payload, request_id: keyFor({ versionId, payload }) }); saved(r.data); setAction('') } catch (cause) { if (routeActionNeedsReload(cause)) setSourceNeedsReload(true); setFormError(submissionError(cause, '操作未完成，请核对版本与依据后重试。')) } finally { setBusy(false) }
  }
  const act = (value: string) => {
    if (sourceNeedsReload || !detail || detail.id !== versionId || (value === 'approve' && routeReviewReason(detail, user?.username || ''))) return
    setFormError(''); attempt.current = null
    setActionTarget({id: detail.id, revision: detail.revision, content_sha256: detail.content_sha256}); setAction(value)
  }
  const update = (id: string, changes: Partial<RouteStep>) => setContent(c => ({ ...c, steps: c.steps.map(s => s.id === id ? { ...s, ...changes } : s) }))
  const move = (index: number, offset: number) => setContent(c => { const steps = [...c.steps]; [steps[index], steps[index + offset]] = [steps[index + offset], steps[index]]; return { ...c, steps } })
  const add = () => setContent(c => ({ ...c, steps: [...c.steps, { id: 'STEP-' + crypto.randomUUID().slice(0, 8), name: '', kind: 'process', process_id: '', equipment_ids: [], basis: '', document_ids: [], inspection_scope: null, calibration_required: false, measurement: null }] }))
  const visible = versions.filter(v => [v.version_label, v.product_id, productName(v.product_id)].join(' ').toLowerCase().includes(query.toLowerCase()))
  return <div className="mf-routes">
    <div className="mf-toolbar"><label><input aria-label="搜索工艺版本" placeholder="产品、版本号" value={query} onChange={e => setQuery(e.target.value)} /></label><select aria-label="适用产品筛选" value={productId} onChange={e => changeParam('product', e.target.value)}><option value="">全部产品</option>{catalog.products.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select>{admin && <button className="mf-primary" onClick={() => openEditor('create')}>建立工艺草案</button>}</div>
    {(error || detailError) && <div className="mf-error" role="alert">{[error, detailError].filter(Boolean).join("；")} <button onClick={rereadCurrent}>重新读取工艺版本</button></div>}
    <div className={"mf-route-layout" + (detail ? " mf-route-selected" : "")}> <section className="mf-panel mf-route-register"><header><h2>产品工艺版本</h2><small>{versionsLoading || error ? "—" : visible.length + " 份"}</small></header>{visible.map(v => <button key={v.id} className={detail?.id === v.id ? 'selected' : ''} onClick={() => changeParam('version', String(v.id))}><strong>{productName(v.product_id)}</strong><span>{v.version_label}</span><small className={'mf-badge ' + (v.status === 'pending_review' ? 'warning' : 'neutral')}>{routeStatus[v.status]}</small></button>)}{!visible.length && <div className="mf-empty"><h3>{versionsLoading ? "正在读取工艺目录" : error ? "工艺目录待核查" : "尚无适用工艺版本"}</h3><p>{admin ? '按实际产品版本与批准资料建立草案，逐个编排工序和检验节点。' : '工艺管理员核验后，适用版本将在这里显示。'}</p></div>}</section>
    <section className="mf-panel mf-route-detail">{detail ? <><header><div><h2>{productName(detail.product_id)} / {detail.version_label}</h2><p>{detail.product_id} / {routeStatus[detail.status]} / 修订 {detail.revision}</p></div>{admin && <div className="mf-route-actions">{detail.status === 'draft' && <><button className="mf-text" disabled={busy || sourceNeedsReload} onClick={() => openEditor('edit')}>修订草案</button><button className="mf-primary" disabled={busy || sourceNeedsReload} onClick={() => act('submit')}>提交核验</button></>}{detail.status === 'pending_review' && <><button className="mf-text" disabled={busy || sourceNeedsReload} onClick={() => act('reject')}>退回草案</button><button className="mf-primary" disabled={busy || sourceNeedsReload || !!routeReviewReason(detail, user?.username || "")} onClick={() => act('approve')}>确认核验</button></>}{['reviewed', 'retired'].includes(detail.status) && <button className="mf-text" disabled={busy || sourceNeedsReload} onClick={() => openEditor('create', true)}>从此版建立新版本</button>}{detail.status === 'reviewed' && <button className="mf-text" disabled={busy || sourceNeedsReload} onClick={() => act('retire')}>停用版本</button>}</div>}</header>
      <div className="mf-route-body">{["reviewed", "retired"].includes(detail.status) && detail.review_eligibility?.independent_approval === false && <p role="alert" className="mf-source-warning">该版本缺少独立核验依据，不能新关联单件。请建立新版本并由其他管理员核验；原内容与操作历史继续保留。</p>}{sourceNeedsReload && <p role="alert" className="mf-source-warning">原版本依据待重新读取。<button className="mf-text" disabled={busy} onClick={rereadCurrent}>重新读取当前版本</button></p>}{detail.status === "pending_review" && <div className="mf-route-review" role="status"><strong>独立核验</strong><p>{sourceNeedsReload ? "核验依据暂不可用或已变化，请重新读取当前版本后再核对。" : routeReviewReason(detail, user?.username || "") || "当前账号可以进行独立核验；请核对原批准资料与完整版本内容。"}</p><small>本版本建立、修订或提交账号：{detail.review_participants.join("、")}</small></div>}<dl className="mf-route-baseline">{[['BOM', detail.content.bom_version], ['PCB', detail.content.pcb_version], ['固件', detail.content.firmware_version]].map(([name, value]) => <div key={name}><dt>{name} 版本</dt><dd>{value || '待补齐'}</dd></div>)}</dl><p className="mf-route-configuration">{detail.content.configuration || '适用配置待补齐'}</p>{detail.previous_id && <Link to={link('routes', 'version', detail.previous_id)}>查看前版 #{detail.previous_id}</Link>}
      <ol className="mf-route-steps">{detail.content.steps.map((step, index) => <li key={step.id}><span className="mf-route-order">{index + 1}</span><div><small>{step.kind === 'inspection' ? scopes[step.inspection_scope!] : '生产工序'} / {step.id}</small><h3>{step.name}</h3>{step.process_id && <Link to={link('processes', 'process', step.process_id)}>{step.process_id} / {catalog.processes.find(p => p.id === step.process_id)?.name}</Link>}<div className="mf-route-links">{step.equipment_ids.map(id => <Link key={id} to={link('equipment', 'equipment', id)}>{id} / {equipmentName(id)}</Link>)}</div><p>{step.basis || '作业依据待补齐'}</p>{step.measurement && <p className="mf-route-limit">{step.measurement.lower}～{step.measurement.upper} {step.measurement.unit}<br />{step.measurement.basis}</p>}{step.calibration_required && <span className="mf-badge neutral">需关联校准证书</span>}{step.document_ids.map(id => <Link className="mf-route-document" key={id} to={link('engineering', 'document', id)}>{detail.content.document_snapshots?.[id]?.filename || id}</Link>)}</div></li>)}</ol>{!detail.content.steps.length && <p className="mf-muted">草案尚未编排路线节点。</p>}
      <details className="mf-route-history"><summary>修订与核验历史（{detail.history.length + detail.actions.length} 条）</summary>{detail.history.map((r, i) => <article key={'r' + r.id}><strong>内容修订 {i + 1}</strong><small>{r.actor} / {time(r.created_at)}</small><p>{r.evidence}</p><p className="mf-engineering-hash">{r.content_sha256}</p><details><summary>查阅该次版本内容</summary><p>BOM {r.content.bom_version} / PCB {r.content.pcb_version} / 固件 {r.content.firmware_version}</p><p>{r.content.configuration}</p><ol>{r.content.steps.map(s => <li key={s.id}>{s.name} / {s.equipment_ids.join('、')}<p>{s.basis}</p>{s.measurement && <p>{s.measurement.lower}～{s.measurement.upper} {s.measurement.unit} / {s.measurement.basis}</p>}</li>)}</ol></details></article>)}{detail.actions.map(a => <article key={'a' + a.id}><strong>{actions[a.action]}</strong><small>{a.actor} / {time(a.created_at)}</small><p>{a.payload.evidence}</p>{a.payload.approval_reference && <p>批准依据 {a.payload.approval_reference} / {a.payload.approved_on}</p>}</article>)}</details><details className="mf-route-history"><summary>当前版本文件指纹</summary><p className="mf-engineering-hash">{detail.content_sha256}</p></details><p className="mf-muted">核验通过后内容冻结保存。绑定后的单件记录沿用原版本；路线记录完成仍需质量、物料和交付放行核验。</p></div>
    </> : <div className="mf-empty"><h3>{detailError ? '工艺版本待核查' : versionId ? '正在读取工艺版本' : '选择一个产品工艺版本'}</h3><p>查看适用配置、工序、检验要求与修订依据。</p></div>}</section></div>
    {editor && <dialog ref={editDialog} className="mf-modal mf-route-editor" onCancel={e => { if (busy) e.preventDefault(); else setEditor(null) }}><header><h2>{editor === 'edit' ? '修订工艺草案' : '建立工艺草案'}</h2><button aria-label="关闭工艺编制" disabled={busy} onClick={() => setEditor(null)}>×</button></header><form onSubmit={save}><div className="mf-form-grid"><label>适用产品<select value={product} disabled={editor === 'edit' || !!previous} onChange={e => setProduct(e.target.value)}>{catalog.products.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label><label>工艺版本号<input required maxLength={100} disabled={editor === 'edit'} value={label} onChange={e => setLabel(e.target.value)} /></label>{(['bom_version', 'pcb_version', 'firmware_version'] as const).map(key => <label key={key}>{key === 'bom_version' ? 'BOM' : key === 'pcb_version' ? 'PCB' : '固件'} 版本<input maxLength={100} value={content[key]} onChange={e => setContent(c => ({ ...c, [key]: e.target.value }))} /></label>)}</div><label>适用配置与产品范围<textarea value={content.configuration} maxLength={2000} onChange={e => setContent(c => ({ ...c, configuration: e.target.value }))} /></label>
      <div className="mf-route-editor-heading"><h3>工序与检验顺序</h3><button type="button" className="mf-text" disabled={content.steps.length >= 64} onClick={add}>添加路线节点</button></div>{content.steps.map((step, index) => <fieldset key={step.id} className="mf-route-step-editor"><legend>节点 {index + 1}</legend><div className="mf-route-actions"><button type="button" className="mf-text" disabled={index === 0} onClick={() => move(index, -1)}>上移</button><button type="button" className="mf-text" disabled={index === content.steps.length - 1} onClick={() => move(index, 1)}>下移</button><button type="button" className="mf-text" onClick={() => setContent(c => ({ ...c, steps: c.steps.filter(s => s.id !== step.id) }))}>移除节点</button></div><div className="mf-form-grid"><label>节点类别<select value={step.kind} onChange={e => update(step.id, { kind: e.target.value as RouteStep['kind'], process_id: '', equipment_ids: [], inspection_scope: e.target.value === 'inspection' ? 'individual' : null, calibration_required: false, measurement: null, document_ids: [] })}><option value="process">生产工序</option><option value="inspection">检验节点</option></select></label><label>关联工序<select required={step.kind === 'process'} value={step.process_id} onChange={e => { const process = catalog.processes.find(p => p.id === e.target.value); update(step.id, { process_id: e.target.value, name: process?.name || step.name, equipment_ids: [], document_ids: [] }) }}><option value="">{step.kind === 'inspection' ? '独立检验项目' : '选择既有工序'}</option>{catalog.processes.map(p => <option key={p.id} value={p.id}>{p.id} / {p.name}</option>)}</select></label><label>项目名称<input required minLength={2} maxLength={120} value={step.name} onChange={e => update(step.id, { name: e.target.value })} /></label>{step.kind === 'inspection' && <label>检验类别<select value={step.inspection_scope!} onChange={e => update(step.id, { inspection_scope: e.target.value as RouteStep['inspection_scope'] })}>{Object.entries(scopes).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>}</div><label>允许设备（可多选）<select required multiple value={step.equipment_ids} onChange={e => update(step.id, { equipment_ids: [...e.target.selectedOptions].map(o => o.value) })}>{catalog.equipment.filter(e => step.kind === 'inspection' || e.sopId === step.process_id).map(e => <option key={e.id} value={e.id}>{e.id} / {e.name}</option>)}</select></label><label>作业或检验依据<textarea maxLength={2000} value={step.basis} onChange={e => update(step.id, { basis: e.target.value })} /></label><label>引用工程原件（可多选）<select multiple value={step.document_ids} onChange={e => update(step.id, { document_ids: [...e.target.selectedOptions].map(o => o.value) })}>{documents.filter(d => !d.process_ids.length || d.process_ids.includes(step.process_id)).map(d => <option key={d.id} value={d.id}>{d.title}{d.state === 'conflict' ? ' / 资料冲突' : d.source_state !== 'available' ? ' / 原件不可用' : ' / 待核验'}</option>)}</select></label>{step.kind === 'inspection' && <><label className="mf-route-check"><input type="checkbox" checked={step.calibration_required} onChange={e => update(step.id, { calibration_required: e.target.checked })} />必须关联校准证书</label><label className="mf-route-check"><input type="checkbox" checked={!!step.measurement} onChange={e => update(step.id, { measurement: e.target.checked ? { lower: 0, upper: 0, unit: '', basis: '' } : null })} />规定测量限值</label>{step.measurement && <><div className="mf-form-grid"><label>下限<input required type="number" step="any" value={step.measurement.lower} onChange={e => update(step.id, { measurement: { ...step.measurement!, lower: Number(e.target.value) } })} /></label><label>上限<input required type="number" step="any" value={step.measurement.upper} onChange={e => update(step.id, { measurement: { ...step.measurement!, upper: Number(e.target.value) } })} /></label><label>单位<input required maxLength={30} value={step.measurement.unit} onChange={e => update(step.id, { measurement: { ...step.measurement!, unit: e.target.value } })} /></label></div><label>限值依据<input required minLength={4} maxLength={1000} value={step.measurement.basis} onChange={e => update(step.id, { measurement: { ...step.measurement!, basis: e.target.value } })} /></label></>}</>}</fieldset>)}<label>本次编制或修订依据<textarea name="evidence" required minLength={4} maxLength={4000} /></label>{formError && <p role="alert" className="mf-error">{formError}</p>}{editor === "edit" && routeActionChanged(detail, editorTarget, versionId) && <p role="alert" className="mf-source-warning">草案或修订已变化，请关闭编辑器，重新读取后再修订。</p>}<p className="mf-muted">保存草案不产生批准事实。提交核验前需补齐版本、配置、各节点依据，并处理引用资料冲突。</p><button className="mf-primary" disabled={busy || (editor === 'edit' && (sourceNeedsReload || routeActionChanged(detail, editorTarget, versionId)))}>{busy ? '正在保存…' : '保存草案'}</button></form></dialog>}
    {action && detail && <dialog ref={actionDialog} className="mf-modal" onCancel={e => { if (busy) e.preventDefault(); else setAction('') }}><header><h2>{actions[action]}</h2><button aria-label="关闭工艺核验" disabled={busy} onClick={() => setAction('')}>×</button></header><form onSubmit={perform}><p>{productName(detail.product_id)} / {detail.version_label}</p>{action === 'approve' && <><label>正式批准依据编号<input name="approval_reference" required minLength={4} maxLength={300} /></label><label>实际批准日期<input name="approved_on" type="date" required max={new Date().toLocaleDateString('en-CA')} /></label><p className="mf-muted">核对实际批准资料、配置与路线后登记。平台保存核验人和版本指纹，核验不替代现场认证或出厂放行。</p></>}{action === 'retire' && <p className="mf-source-warning">停用后不能新关联单件，已有单件保留原版本及历史，需按实际变更通知核查。</p>}<label>{action === 'reject' ? '退回原因与需修订内容' : '本次操作依据'}<textarea name="evidence" required minLength={4} maxLength={4000} /></label>{routeActionChanged(detail, actionTarget, versionId) && <p role="alert" className="mf-source-warning">版本或修订已变化，请关闭本次操作，重新读取后再核对。</p>}{action === "approve" && routeReviewReason(detail, user?.username || "") && <p role="alert" className="mf-source-warning">{routeReviewReason(detail, user?.username || "")}</p>}{formError && <p role="alert" className="mf-error">{formError} <button type="button" disabled={busy} onClick={rereadCurrent}>重新读取当前版本</button></p>}<button className="mf-primary" disabled={busy || sourceNeedsReload || routeActionChanged(detail, actionTarget, versionId) || (action === "approve" && !!routeReviewReason(detail, user?.username || ""))}>{busy ? '正在提交…' : actions[action]}</button></form></dialog>}
  </div>
}
