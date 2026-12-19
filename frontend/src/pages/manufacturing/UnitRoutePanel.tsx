import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { RouteVersion, UnitDetail } from '../../api/manufacturing'
import { submissionError } from './recordUtils'
import './RouteVersionWorkbench.css'
export default function UnitRoutePanel({ detail, onChange }: { detail: UnitDetail; onChange: (detail: UnitDetail) => void }) {
  const [versions, setVersions] = useState<RouteVersion[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const attempt = useRef<{ hash: string; id: string } | null>(null)
  useEffect(() => {
    if (detail.route) return
    let current = true
    manufacturingApi.routeVersions(detail.product_id).then(r => { if (current) setVersions(r.data.filter(v => v.status === 'reviewed')) }).catch(() => { if (current) setError('适用工艺版本无法加载，请重新打开产品档案。') })
    return () => { current = false }
  }, [detail.product_id, detail.route])
  const bind = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy(true); setError('')
    const form = new FormData(event.currentTarget)
    const payload = { revision: detail.revision, version_id: Number(form.get('version_id')), evidence: String(form.get('evidence')) }
    const hash = JSON.stringify(payload); if (attempt.current?.hash !== hash) attempt.current = { hash, id: crypto.randomUUID() }
    try { onChange((await manufacturingApi.bindRoute(detail.id, { ...payload, request_id: attempt.current!.id })).data); attempt.current = null } catch (cause) { setError(submissionError(cause, '工艺版本未关联，请核对后重试。')) } finally { setBusy(false) }
  }
  const route = detail.route
  const hasProcess = detail.events.some(e => ['process', 'inspection', 'rework'].includes(e.payload.kind))
  return <section className="mf-unit-route"><header><h3>执行工艺版本</h3><Link to={'/manufacturing?section=routes&product=' + detail.product_id}>查看适用版本</Link></header>{route ? <>
    <p><Link to={'/manufacturing?section=routes&version=' + route.version_id}>{route.snapshot.version_label}</Link> / BOM {route.snapshot.content.bom_version} / PCB {route.snapshot.content.pcb_version} / 固件 {route.snapshot.content.firmware_version}</p>
    <p>{route.evidence} / {route.actor} / {new Date(route.created_at).toLocaleString('zh-CN')}</p>
    {route.version_status === 'retired' && <p className="mf-source-warning">该版本已停用。本单件保留原版本记录，请按变更通知核查后续作业。</p>}
    {!!detail.first_article_gates?.length && <div><h3>关联首件范围</h3><ul>{detail.first_article_gates.map(g => <li key={g.id}><Link to={'/manufacturing?section=firstArticles&first_article=' + g.id}>{g.title} / #{g.id}</Link><span>{({planned:'首件执行中',pending_review:'等待核验',released:'首件已核验',revoked:'已撤回核验',superseded:'已有替换计划'} as Record<string,string>)[g.status]}</span></li>)}</ul><p className="mf-source-warning">首件核验仅适用于明确登记范围；未核验或撤回时，关口及后续工序暂停。</p></div>}
    <ol>{route.snapshot.content.steps.map((step, i) => { const state = route.progress.find(p => p.step_id === step.id); return <li key={step.id}><strong>{i + 1}. {step.name}</strong><span>{state?.unresolved_failure ? '异常待核验' : state?.completed ? '已记录' : '待记录'}</span></li> })}</ol>
    <p>{route.completed ? detail.release?.effective_status === 'released' ? '路线节点已记录完成，当前放行决定见放行档案。' : detail.release?.effective_status === 'evidence_changed' ? '路线节点已记录完成，放行证据变化需重新核验。' : '路线节点已记录完成，尚需出厂放行核验。' : '下一节点：' + route.next_step?.name}</p>
  </> : <><p>{hasProcess ? '已有过程记录，不能追溯补填为按某版本执行；原始历史保留。' : '生产开始前关联同产品已核验版本，冻结该单件的配置与路线。'}</p>{!hasProcess && !!versions.length && <form onSubmit={bind}><label>已核验工艺版本<select name="version_id" required><option value="">选择适用版本</option>{versions.map(v => <option key={v.id} value={v.id}>{v.version_label}</option>)}</select></label><label>适用性与关联依据<textarea name="evidence" required minLength={4} maxLength={4000} /></label><button className="mf-primary" disabled={busy}>{busy ? '正在关联…' : '关联执行版本'}</button></form>}{!hasProcess && !versions.length && <p>尚无已核验适用版本。当前记录保留为人工登记，不能声称符合已批准路线。</p>}</>}{error && <p role="alert" className="mf-source-warning">{error}</p>}</section>
}
