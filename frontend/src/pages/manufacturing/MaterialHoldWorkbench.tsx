import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { MaterialHold, MaterialHoldDetail, NodeKind } from '../../api/manufacturing'
import { getUser } from '../../api/wmsAuthStorage'
import RecordDialog from './RecordDialog'
import LotSelector from './LotSelector'
import { submissionError, useSubmission } from './recordUtils'

const labels = { open: '待调查', investigating: '调查中', submitted: '待核验', closed: '已解除平台隔离' }
const actions = { start: '开始或补充调查', submit: '提交处置报告', approve: '核验并解除平台隔离', reject: '退回调查' }
const kinds: Record<NodeKind,string> = { board: '板件', unit: '整机', package: '包装' }
const localMinute = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}T${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}` }
const time = (value: string) => new Date(value).toLocaleString('zh-CN',{ hour12: false })

const ResponsibilityPanel=lazy(()=>import('./ResponsibilityPanel'))

export default function MaterialHoldWorkbench() {
  const [params,setParams] = useSearchParams()
  const selected = Number(params.get('hold')) || 0
  const [records,setRecords] = useState<MaterialHold[]>([])
  const [detail,setDetail] = useState<MaterialHoldDetail | null>(null)
  const [query,setQuery] = useState('')
  const [create,setCreate] = useState(params.get('new') === '1')
  const [action,setAction] = useState<keyof typeof actions | null>(null)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const generation = useRef(0)
  const listGeneration = useRef(0)
  const cancelDetail = useCallback(() => { ++generation.current }, [])
  const submit = useSubmission()
  const admin = getUser()?.isAdmin
  const canApprove=admin&&detail&&![detail.actor,...detail.events.filter(e=>['start','submit'].includes(e.action)).map(e=>e.actor)].includes(getUser()?.username||'')
  const loadList = useCallback(async (search = '') => {
    const current = ++listGeneration.current
    setRecords([])
    try { const response = await manufacturingApi.materialHolds(search); if (current === listGeneration.current) setRecords(response.data) } catch (cause) { if (current === listGeneration.current) setError(submissionError(cause,'隔离单读取失败，请重试。')) }
  }, [])
  const loadDetail = useCallback(async () => {
    const current = ++generation.current
    setDetail(null)
    if (!selected) { setDetail(null); return }
    try { const response = await manufacturingApi.materialHold(selected); if (current === generation.current) { setDetail(response.data); setError('') } }
    catch (cause) { if (current === generation.current) { setDetail(null); setError(submissionError(cause,'隔离单读取失败，请重试。')) } }
  },[selected])
  useEffect(() => { void loadList() },[loadList])
  useEffect(() => { setDetail(null); setAction(null); void loadDetail(); return cancelDetail },[loadDetail,cancelDetail])
  const save = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy(true); setError('')
    const fields = new FormData(event.currentTarget)
    try {
      if (create) {
        const response = await manufacturingApi.createMaterialHold(submit({ lot_id: Number(fields.get('lot_id')),title: String(fields.get('title')),owner: String(fields.get('owner')),detected_at: new Date(String(fields.get('detected_at'))).toISOString(),evidence: String(fields.get('evidence')) }))
        setCreate(false); setParams({ section: 'holds',hold: String(response.data.id) }); setDetail(response.data)
      } else if (detail && action) {
        const response = await manufacturingApi.actMaterialHold(detail.id,submit({ revision: detail.revision,action,owner: String(fields.get('owner')),report_number: String(fields.get('report_number') || ''),evidence: String(fields.get('evidence')) }))
        setDetail(response.data); setAction(null)
      }
      await loadList(query)
    } catch (cause) { setError(submissionError(cause,'隔离处置保存失败，请检查记录后重试。')) }
    finally { setBusy(false) }
  }
  return <>
    <div className="mf-reference-note"><strong>从异常批次定位潜在影响</strong><p>保留现装与历史去向，调查、报告和核验分别留痕。ERP领料按原库存来源联查；库存页支持关联隔离单的冻结、解冻和报废，逐笔核对后保存数量回执。</p></div>
    {error && !create && !action && <div role="alert" className="mf-error">{error}<button onClick={() => { void loadList(query); void loadDetail() }}>重新读取</button></div>}
    <form className="mf-toolbar mf-hold-search" onSubmit={event => { event.preventDefault(); void loadList(query) }}><label><input aria-label="查询物料隔离单" placeholder="供应商、批次、异常或负责人" value={query} onChange={event => setQuery(event.target.value)} /></label><button className="mf-text">查询</button><span className="mf-muted">最多200单，未关闭优先</span><button className="mf-primary" type="button" onClick={() => { setError(''); setCreate(true) }}>登记物料隔离</button></form>
    <div className="mf-hold-layout">
      <section className="mf-panel mf-unit-list"><header><h2>物料隔离单</h2></header>{records.map(item => <button key={item.id} className={selected === item.id ? 'selected' : ''} onClick={() => setParams({ section: 'holds',hold: String(item.id) })}><strong>#{item.id} {item.title}</strong><small>{item.supplier_lot} / {item.supplier}</small><span className={`mf-badge ${item.status === 'closed' ? 'neutral' : 'warning'}`}>{labels[item.status]}</span><small>原登记负责人 {item.owner}</small></button>)}{!records.length && <div className="mf-empty"><h3>尚无匹配隔离单</h3><p>发现实际批次异常后登记，系统沿装配历史列出核查对象。</p></div>}</section>
      <section className="mf-panel mf-hold-detail">{detail ? <>
        <header><div><span className="mf-muted">物料隔离单 #{detail.id}</span><h2>{detail.title}</h2><Link to={`/manufacturing?section=materials&lot=${detail.lot_id}`}>{detail.source_snapshot.code} / {detail.supplier_lot}</Link></div><div><span className={`mf-badge ${detail.status === 'closed' ? 'neutral' : 'warning'}`}>{labels[detail.status]}</span><button className="mf-text" onClick={() => { void loadDetail(); void loadList(query) }}>刷新隔离单</button></div></header>
        <div className="mf-hold-body">
          <div className="mf-hold-progress" aria-label="处置流程">{(['open','investigating','submitted','closed'] as const).map(status => <span key={status} className={detail.status === status ? `current ${status === 'closed' ? 'complete' : ''}` : ''}>{labels[status]}</span>)}</div>
          <Suspense fallback={<p>正在读取当前责任…</p>}><ResponsibilityPanel key={detail.id} kind="hold" id={String(detail.id)} refreshKey={detail.revision} /></Suspense><div className="mf-unit-meta"><span>原登记负责人 <strong>{detail.owner}</strong></span><span>发现时间 <strong>{time(detail.detected_at)}</strong></span></div>
          <p className="mf-mapping-evidence">{detail.evidence}</p><p className="mf-muted">登记 {detail.actor} / {time(detail.created_at)}</p>
          {detail.status !== 'closed' ? <div className="mf-hold-actions">
            {['open','investigating'].includes(detail.status) && <button className="mf-primary" onClick={() => { setError(''); setAction('start') }}>{actions.start}</button>}
            {detail.status === 'investigating' && <button className="mf-primary" onClick={() => { setError(''); setAction('submit') }}>{actions.submit}</button>}
            {detail.status === 'submitted' && <><button className="mf-primary" disabled={!canApprove} onClick={() => { setError(''); setAction('approve') }}>{actions.approve}</button><button className="mf-text" disabled={!admin} onClick={() => { setError(''); setAction('reject') }}>{actions.reject}</button>{!admin && <p className="mf-muted">等待管理员核验。</p>}</>}
          </div> : <p className="mf-reference-note">本单已核验关闭。其他隔离单、检验异常与最终放行仍按各自依据处理。</p>}
          <div className="mf-reference-note"><strong>库存处置独立留痕</strong><p>隔离核验关闭后，仍需核对原冻结申请及剩余数量。登记或调查账号不能核验自己的报告。</p><Link to={`/inventory/current?keyword=${encodeURIComponent(detail.source_snapshot.code)}`}>查看原物料库存与冻结处置</Link></div><h3>潜在影响与核查去向</h3><p className="mf-muted">{detail.basis}</p>{detail.impact_captured_at && <p className="mf-muted">范围快照保存于 {time(detail.impact_captured_at)}</p>}
          <div className="mf-hold-impact">{(['board','unit','package'] as NodeKind[]).map(kind => <section key={kind}><h4>{kinds[kind]} <span>{detail.objects.filter(item => item.kind === kind).length}</span></h4>{detail.objects.filter(item => item.kind === kind).map(item => <Link key={item.id} to={`/manufacturing?section=genealogy&node_kind=${item.kind}&node=${encodeURIComponent(item.id)}`}><strong>{item.id}</strong><small>{item.association === 'current' ? detail.status === 'closed' ? '核验时关联' : '当前关联' : '曾经装配，保留核查'}</small><small>{item.part_no || item.name}</small></Link>)}{!detail.objects.some(item => item.kind === kind) && <p>暂无登记关联</p>}</section>)}</div>
          <p className="mf-muted">{detail.operational_scope}</p>
          <h3>处置与核验历史</h3><div className="mf-hold-history">{detail.events.map(item => <article key={item.id}><strong>{actions[item.action as keyof typeof actions]}</strong><small>{time(item.created_at)} / {item.actor} / 负责人 {item.owner}</small>{item.report_number && <p>报告 {item.report_number}</p>}<p>{item.evidence}</p></article>)}</div>{!detail.events.length && <p className="mf-muted">等待调查记录与实际处置依据。</p>}
        </div>
      </> : <div className="mf-empty"><h3>选择物料隔离单</h3><p>查看批次去向、负责人和处置报告。</p></div>}</section>
    </div>
    {(create || action) && <RecordDialog title={create ? '登记物料隔离' : actions[action!]} busy={busy} onClose={() => { setCreate(false); setAction(null) }}><form onSubmit={save}>
      {error && <p role="alert" className="mf-source-warning">{error}</p>}
      {create ? <><LotSelector busy={busy} initialId={params.get('lot') || ''} /><label>异常名称<input name="title" minLength={2} maxLength={160} required /></label><label>实际发现时间<input type="datetime-local" name="detected_at" required defaultValue={localMinute()} max={localMinute()} /></label></> : <p>隔离单 #{detail?.id} / {detail?.supplier_lot}</p>}
      <label>调查负责人<input name="owner" required maxLength={80} defaultValue={create ? '' : detail?.owner} /></label>
      {action === 'submit' && <label>实际处置或复核报告编号<input name="report_number" required minLength={2} maxLength={160} /></label>}
      <label>{action === 'approve' ? '核验依据' : action === 'reject' ? '退回原因' : '现场隔离、调查与检查依据'}<textarea name="evidence" rows={4} required minLength={4} maxLength={4000} placeholder="实际批次标签、隔离位置、检查结果或报告依据" /></label>
      {action === 'approve' && <p className="mf-source-warning">核验后解除本单的装配登记拦截，保留全部历史；不替代库存处置或出厂放行。</p>}
      <button className="mf-primary" disabled={busy}>{busy ? '保存中…' : create ? '保存隔离单' : actions[action!]}</button>
    </form></RecordDialog>}
  </>
}
