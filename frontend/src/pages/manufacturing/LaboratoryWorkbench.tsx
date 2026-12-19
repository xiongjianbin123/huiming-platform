import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { Catalog } from '../../api/manufacturing'
import { manufacturingApi } from '../../api/manufacturing'
import { getUser } from '../../api/wmsAuthStorage'
import type { LabDetail, LabList, LabScope, LabSample, LabTest } from './laboratoryTypes'
import { CalibrationField } from './CalibrationEvidence'
import { submissionError } from './recordUtils'
import './LaboratoryWorkbench.css'

const scopes: Record<LabScope, string> = { individual: '逐件检验', sampling: '抽样检验', type: '型式试验', research: '研发试验' }
const states: Record<string, string> = { planned: '已预约', in_progress: '执行中', pending_review: '报告待核验', closed: '报告已核验', canceled: '预约已取消' }
const actions: Record<string, string> = { start: '开始执行', submit: '提交报告', approve: '核验报告', reject: '退回补充', cancel: '取消预约' }
const date = (value: string) => new Date(value).toLocaleString('zh-CN', { hour12: false })
const localTime = (offset = 0) => { const d = new Date(Date.now() + offset); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19) }
const newTest = (): LabTest & { quantitative: boolean } => ({ id: 'T-' + crypto.randomUUID().slice(0, 8), name: '', equipment_id: '', basis: '', calibration_required: false, lower: null, upper: null, unit: '', quantitative: true })

const ResponsibilityPanel=lazy(()=>import('./ResponsibilityPanel'))

export default function LaboratoryWorkbench({ catalog, onChange }: { catalog: Catalog; onChange?: () => void }) {
  const [params, setParams] = useSearchParams()
  const selected = Number(params.get('lab_task')) || null
  const view = params.get('lab_view') === 'instruments' ? 'instruments' : 'tasks'
  const user = getUser()
  const [list, setList] = useState<LabList | null>(null)
  const [detail, setDetail] = useState<LabDetail | null>(null)
  const [query, setQuery] = useState('')
  const [scopeFilter, setScopeFilter] = useState('all')
  const [error, setError] = useState('')
  const [formError, setFormError] = useState('')
  const [modal, setModal] = useState<'create' | 'result' | 'action' | null>(null)
  const [action, setAction] = useState('start')
  const [scope, setScope] = useState<LabScope>('research')
  const [product, setProduct] = useState('')
  const [samples, setSamples] = useState<LabSample[]>([{ id: '', description: '', unit_id: null }])
  const [tests, setTests] = useState<(LabTest & { quantitative: boolean })[]>([])
  const [sampleId, setSampleId] = useState('')
  const [testId, setTestId] = useState('')
  const [measured, setMeasured] = useState('')
  const [result, setResult] = useState('pass')
  const [busy, setBusy] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const attempt = useRef<{ hash: string; id: string } | null>(null)
  const load = useCallback(async () => { try { setList((await manufacturingApi.laboratory()).data); setError('') } catch { setError('实验室任务暂时无法加载，请重试。') } }, [])
  useEffect(() => { void load() }, [load])
  useEffect(() => {
    if (!selected) return
    let active = true
    manufacturingApi.labTask(selected).then(r => { if (active) setDetail(r.data) }).catch(() => { if (active) setError('任务详情无法读取，请重新选择任务。') })
    return () => { active = false }
  }, [selected])
  useEffect(() => { if (modal && dialog.current && !dialog.current.open) dialog.current.showModal() }, [modal])
  const current = detail?.id === selected ? detail : null
  const refreshTask = async () => { await load(); if (selected) { try { setDetail((await manufacturingApi.labTask(selected)).data) } catch { setError('任务状态读取失败，请重试。') } } }
  const choose = (id: number) => setParams({ section: 'laboratory', lab_task: String(id) })
  const equipment = (id: string) => catalog.equipment.find(e => e.id === id)?.name || id
  const changeView = (value: string) => setParams({ section: 'laboratory', lab_view: value })
  const openAction = (value: string) => { setAction(value); setFormError(''); setModal('action') }
  const openResult = () => {
    if (!current) return
    let nextSample = current.plan.samples[0].id; let nextTest = current.plan.tests[0].id
    const missing = current.plan.samples.flatMap(s => current.plan.tests.map(t => ({ sample: s.id, test: t.id }))).find(pair => !current.latest_results.some(r => r.sample_id === pair.sample && r.test_id === pair.test))
    if (missing) { nextSample = missing.sample; nextTest = missing.test }
    setSampleId(nextSample); setTestId(nextTest); setMeasured(''); setResult('pass'); setFormError(''); setModal('result')
  }
  const activeTest = current?.plan.tests.find(t => t.id === testId)
  const activeSample = current?.plan.samples.find(s => s.id === sampleId)
  const verdict = activeTest?.lower !== null && activeTest?.lower !== undefined && measured !== '' ? Number(measured) >= activeTest.lower && Number(measured) <= activeTest.upper! ? 'pass' : 'fail' : result
  const patchSample = (i: number, value: Partial<LabSample>) => setSamples(old => old.map((s, index) => index === i ? { ...s, ...value } : s))
  const patchTest = (i: number, value: Partial<LabTest & { quantitative: boolean }>) => setTests(old => old.map((t, index) => index === i ? { ...t, ...value } : t))
  const save = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy(true); setFormError('')
    const form = new FormData(event.currentTarget)
    try {
      let fields: object
      if (modal === 'create') fields = { title: String(form.get('title')), owner: String(form.get('owner')), scope, product_id: product || null, reservation_start: new Date(String(form.get('reservation_start'))).toISOString(), reservation_end: new Date(String(form.get('reservation_end'))).toISOString(), evidence: String(form.get('evidence')), samples: samples.map(s => ({ ...s, unit_id: s.unit_id || null })), tests: tests.map(t => ({ id: t.id, name: t.name, equipment_id: t.equipment_id, basis: t.basis, calibration_required: t.calibration_required, lower: t.quantitative ? t.lower : null, upper: t.quantitative ? t.upper : null, unit: t.quantitative ? t.unit : '' })) }
      else if (modal === 'result' && current) fields = { revision: current.revision, sample_id: sampleId, test_id: testId, measured: activeTest?.lower !== null ? Number(measured) : null, result: verdict, occurred_at: new Date(String(form.get('occurred_at'))).toISOString(), evidence: String(form.get('evidence')), calibration_approval_id: form.get('calibration_approval_id') ? Number(form.get('calibration_approval_id')) : null, unit_revision: ['individual', 'sampling'].includes(current.scope) && activeSample?.unit_id ? current.unit_states[activeSample.unit_id]?.revision : null }
      else if (current) fields = { revision: current.revision, action, occurred_at: ['start', 'submit'].includes(action) ? new Date(String(form.get('occurred_at'))).toISOString() : null, report_reference: action === 'submit' ? String(form.get('report_reference')) : '', report_sha256: action === 'approve' ? current.actions.filter(a => a.action === 'submit').at(-1)?.payload.report_sha256 : '', evidence: String(form.get('evidence')) }
      else throw new Error('请选择任务')
      const hash = JSON.stringify({ modal, task: modal === 'create' ? null : selected, fields })
      if (attempt.current?.hash !== hash) attempt.current = { hash, id: crypto.randomUUID() }
      const body = { ...fields, request_id: attempt.current!.id }
      const response = modal === 'create' ? await manufacturingApi.createLabTask(body) : modal === 'result' ? await manufacturingApi.recordLabResult(selected!, body) : await manufacturingApi.actLabTask(selected!, body)
      setDetail(response.data); choose(response.data.id); onChange?.(); setModal(null); attempt.current = null; await load()
    } catch (cause) { setFormError(submissionError(cause, "记录未保存，请核对提示后重试。")) } finally { setBusy(false) }
  }
  const tasks = list?.items.filter(t => (scopeFilter === 'all' || t.scope === scopeFilter) && [t.title, t.owner, t.product_id, ...t.equipment_ids.map(equipment)].join(' ').toLowerCase().includes(query.toLowerCase())) || []
  const active = list?.items.filter(t => !['closed', 'canceled'].includes(t.status)) || []
  const instruments = catalog.equipment.filter(e => e.category === 'inspection' || active.some(t => t.equipment_ids.includes(e.id)))
  const submitted = current?.actions.filter(a => a.action === 'submit').at(-1)
  return <div className="mf-lab">
    {error && <div className="mf-error" role="alert">{error} <button onClick={() => void load()}>重试</button></div>}
    <div className="mf-lab-summary"><div><span>未完成任务</span><strong>{active.length}</strong></div><div><span>报告待核验</span><strong>{active.filter(t => t.status === 'pending_review').length}</strong></div><div><span>计划结束已过</span><strong>{active.filter(t => Date.parse(t.reservation_end) < Date.parse(list?.as_of || '')).length}</strong></div><p>最近200项任务范围<br />任务状态来自登记，仪器实时状态待接入。</p></div>
    <div className="mf-lab-toolbar"><div className="mf-filter">{[['tasks', '试验任务'], ['instruments', '仪器预约']].map(([id, label]) => <button key={id} className={view === id ? 'active' : ''} aria-pressed={view === id} onClick={() => changeView(id)}>{label}</button>)}</div><button className="mf-text" onClick={() => void refreshTask()}>刷新任务</button><button className="mf-primary" onClick={() => { setSamples([{ id: '', description: '', unit_id: null }]); setTests([newTest()]); setScope('research'); setProduct(''); setFormError(''); setModal('create') }}>预约试验任务</button></div>
    {!list && !error && <p role="status">正在读取试验任务…</p>}
    {list && view === 'instruments' && <section className="mf-panel"><header><div><h2>仪器预约记录</h2><p>使用三维基地目录编号，预约不代表现场在线或可用。</p></div></header><div className="mf-lab-instruments">{instruments.map(e => { const bookings = active.filter(t => t.equipment_ids.includes(e.id)); return <article key={e.id}><div><Link to={'/manufacturing?section=equipment&equipment=' + e.id}>{e.name}</Link><small>{e.id} / {e.model}</small><Link to={'/manufacturing?section=engineering&equipment=' + e.id}>查看仪器资料</Link></div><ul>{bookings.map(t => <li key={t.id}><button className="mf-text" onClick={() => choose(t.id)}>#{t.id} {t.title}</button><small>{date(t.reservation_start)} 至 {date(t.reservation_end)}</small><span className="mf-badge neutral">{states[t.status]}</span></li>)}</ul>{!bookings.length && <span className="mf-muted">未登记未结预约</span>}</article> })}</div></section>}
    {list && view === 'tasks' && <>
      <div className="mf-toolbar"><label><input aria-label="搜索实验室任务" placeholder="搜索任务、负责人或仪器" value={query} onChange={e => setQuery(e.target.value)} /></label><select aria-label="试验类别筛选" value={scopeFilter} onChange={e => setScopeFilter(e.target.value)}><option value="all">全部试验类别</option>{Object.entries(scopes).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></div>
      <div className="mf-lab-layout"><section className="mf-panel mf-lab-register"><header><h2>试验任务</h2><small>{tasks.length} 项</small></header>{tasks.map(t => <button key={t.id} className={current?.id === t.id ? 'selected' : ''} aria-pressed={current?.id === t.id} onClick={() => choose(t.id)}><small>{scopes[t.scope]} / #{t.id}</small><strong>{t.title}</strong><span>{t.owner} / {date(t.reservation_start)}</span><b className="mf-badge neutral">{states[t.status]}</b></button>)}{!tasks.length && <div className="mf-empty"><h3>尚无匹配试验任务</h3><p>填写样品、项目和仪器预约，建立可追溯试验记录。</p></div>}</section>
      <section className="mf-panel mf-lab-detail">{current ? <><header><div><small>{scopes[current.scope]} / #{current.id}</small><h2>{current.title}</h2><p>原计划负责人 {current.owner} / {states[current.status]}</p></div><div className="mf-lab-actions">{current.status === 'planned' && <><button className="mf-primary" onClick={() => openAction('start')}>开始执行</button>{(user?.isAdmin || user?.username === current.created_by) && <button className="mf-text" onClick={() => openAction('cancel')}>取消预约</button>}</>}{current.status === 'in_progress' && <><button className="mf-primary" onClick={openResult}>登记测量</button><button className="mf-text" onClick={() => openAction('submit')}>提交报告</button></>}{current.status === 'pending_review' && user?.isAdmin && <button className="mf-primary" onClick={() => openAction('approve')}>核验报告</button>}</div></header><Suspense fallback={<p>正在读取当前责任…</p>}><ResponsibilityPanel key={current.id} kind="lab" id={String(current.id)} refreshKey={current.revision} /></Suspense><div className="mf-lab-body">
        <dl className="mf-lab-meta"><div><dt>适用产品</dt><dd>{catalog.products.find(p => p.id === current.product_id)?.name || '独立研发样品'}</dd></div><div><dt>计划时段</dt><dd>{date(current.reservation_start)}<br />至 {date(current.reservation_end)}</dd></div><div><dt>样品与项目</dt><dd>{current.plan.samples.length} 份样品 / {current.plan.tests.length} 个项目</dd></div><div><dt>已登记项目</dt><dd>{current.latest_results.length} / {current.expected_results}</dd></div></dl>
        <p className="mf-muted">{current.plan.evidence}</p><div className="mf-reference-note"><strong>{['individual', 'sampling'].includes(current.scope) ? '结果同步到实际受检单件' : '型式与研发结果独立保存'}</strong><p>{['individual', 'sampling'].includes(current.scope) ? '失败形成产品质量待处置；复测和报告核验不能自动解除异常。抽样结果不会推广为整批合格。' : '样品可关联产品身份；本任务结果不直接改变产品质量状态。'} 本工作台不替代规定过站或出厂放行。</p></div>
        <h3>样品与结果</h3><div className="mf-lab-samples">{current.plan.samples.map(s => <article key={s.id}><header><div><strong>{s.id}</strong><p>{s.description}</p>{s.unit_id && <Link to={'/manufacturing?section=trace&serial=' + encodeURIComponent(s.unit_id)}>产品档案 {s.unit_id}</Link>}</div></header><ul>{current.plan.tests.map(t => { const r = current.latest_results.find(v => v.sample_id === s.id && v.test_id === t.id); return <li key={t.id}><div><strong>{t.name}</strong><Link to={'/manufacturing?section=equipment&equipment=' + t.equipment_id}>{equipment(t.equipment_id)}</Link><small>{t.lower !== null ? t.lower + ' ～ ' + t.upper + ' ' + t.unit : '按登记依据判定'}{t.calibration_required ? ' / 要求校准' : ''}</small></div><div className={'mf-lab-value ' + (r?.payload.result === 'fail' ? 'failed' : '')}>{r ? <><strong>{r.payload.measured !== null ? r.payload.measured + ' ' + t.unit : r.payload.result === 'pass' ? '满足条件' : '未满足条件'}</strong><span>{r.payload.result === 'pass' ? '满足本项目条件' : '未满足本项目条件'}</span><time>{date(r.payload.occurred_at)}</time></> : <span>待登记</span>}</div></li> })}</ul></article>)}</div>
        {!!current.failure_history && <p className="mf-source-warning">保留 {current.failure_history} 次未满足条件的原记录；最新结果不覆盖历史。</p>}
        <details className="mf-lab-history"><summary>全部测量记录（{current.results.length} 条）</summary>{current.results.map(r => <article key={r.id}><strong>{r.sample_id} / {r.payload.test_snapshot.name} · {r.payload.result === 'pass' ? '满足条件' : '未满足条件'}</strong><p>{r.payload.measured !== null ? r.payload.measured + ' ' + r.payload.test_snapshot.unit + ' / 限值 ' + r.payload.test_snapshot.lower + '～' + r.payload.test_snapshot.upper : '按人工登记依据判定'}</p><p>{r.payload.evidence}</p>{r.payload.calibration_reference ? <><Link to={'/manufacturing?section=care&task=' + r.payload.calibration_reference.task_id}>校准证书 {r.payload.calibration_reference.certificate}</Link>{r.payload.calibration_reference.review_after_inspection && <p className="mf-source-warning">证书核验晚于测量发生时间，需核对历史使用依据。</p>}</> : <p className="mf-muted">未关联校准证书，适用要求见任务计划。</p>}{r.unit_event_id && <p>已同步产品过程记录 #{r.unit_event_id}</p>}<small>{date(r.payload.occurred_at)} / {r.actor} · 登记于 {date(r.created_at)}</small></article>)}</details>
        <details className="mf-lab-history"><summary>冻结试验依据与计划指纹</summary>{current.plan.tests.map(t => <article key={t.id}><strong>{t.id} / {t.name}</strong><p>{t.basis}</p><Link to={'/manufacturing?section=engineering&equipment=' + t.equipment_id}>仪器工程资料 {t.equipment_id}</Link></article>)}<p className="mf-lab-hash">{current.plan_sha256}</p><p>依据为人工登记，正式适用性需按公司批准资料核查。</p></details>
        <h3>执行与报告历史</h3><ol className="mf-lab-history-list">{current.actions.map(a => <li key={a.id}><strong>{actions[a.action]}</strong><p>{a.payload.evidence}</p>{a.payload.report && <><p>报告 {a.payload.report.report_reference} / 保留 {a.payload.report.results.length} 条测量 / {a.payload.report.failure_history} 次失败历史</p><details><summary>本次报告指纹</summary><p className="mf-lab-hash">{a.payload.report_sha256}</p></details></>}<small>{a.actor} / {date(a.created_at)}</small></li>)}</ol>{current.status === 'pending_review' && !user?.isAdmin && <p className="mf-muted">等待管理员核验本次报告。</p>}{current.status === 'closed' && <p className="mf-muted">报告已核验存档，产品质量异常与最终放行仍独立核查。</p>}
      </div></> : <div className="mf-empty"><h3>选择试验任务</h3><p>查看样品、仪器预约、测量与报告历史。</p></div>}</section></div>
    </>}
    {modal && <dialog className="mf-modal mf-lab-editor" ref={dialog} aria-labelledby="mf-lab-dialog-title" onCancel={e => { if (busy) e.preventDefault(); else setModal(null) }}><header><h2 id="mf-lab-dialog-title">{modal === 'create' ? '预约试验任务' : modal === 'result' ? '登记测量' : actions[action]}</h2><button aria-label="关闭实验室表单" disabled={busy} onClick={() => setModal(null)}>×</button></header><form onSubmit={save}>
      {modal === 'create' ? <>
        <div className="mf-form-grid"><label>任务名称<input name="title" required minLength={2} maxLength={120} /></label><label>负责人<input name="owner" required maxLength={80} defaultValue={user?.displayName || user?.username} /></label><label>试验类别<select value={scope} onChange={e => setScope(e.target.value as LabScope)}>{Object.entries(scopes).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label><label>适用产品<select required={['individual', 'sampling'].includes(scope) || samples.some(s => !!s.unit_id)} value={product} onChange={e => setProduct(e.target.value)}><option value="">独立研发样品 / 未关联型号</option>{catalog.products.map(p => <option key={p.id} value={p.id}>{p.name} / {p.id}</option>)}</select></label><label>预约开始<input type="datetime-local" step="1" name="reservation_start" required defaultValue={localTime()} /></label><label>预约结束<input type="datetime-local" step="1" name="reservation_end" required defaultValue={localTime(3600000)} /></label></div>
        <div className="mf-lab-editor-section"><h3>试验样品</h3><button type="button" className="mf-text" disabled={samples.length >= 100} onClick={() => setSamples(old => [...old, { id: '', description: '', unit_id: null }])}>添加样品</button></div>{samples.map((s, i) => <fieldset key={i}><legend>样品 {i + 1}</legend><div className="mf-form-grid"><label>样品编号<input required minLength={2} maxLength={100} pattern="[\w.\-]+" value={s.id} onChange={e => patchSample(i, { id: e.target.value })} /></label><label>样品说明<input required minLength={2} maxLength={200} value={s.description} onChange={e => patchSample(i, { description: e.target.value })} /></label></div><label>关联产品序列号<input required={['individual', 'sampling'].includes(scope)} maxLength={100} placeholder="输入已登记的产品档案编号" value={s.unit_id || ''} onChange={e => patchSample(i, { unit_id: e.target.value || null })} /></label>{samples.length > 1 && <button type="button" className="mf-text" onClick={() => setSamples(old => old.filter((_, index) => index !== i))}>移除此样品</button>}</fieldset>)}
        <div className="mf-lab-editor-section"><h3>试验项目</h3><button type="button" className="mf-text" disabled={tests.length >= 32} onClick={() => setTests(old => [...old, newTest()])}>添加项目</button></div>{tests.map((t, i) => <fieldset key={t.id}><legend>项目 {i + 1}</legend><label>试验项目名称<input required minLength={2} maxLength={120} value={t.name} onChange={e => patchTest(i, { name: e.target.value })} /></label><label>仪器或设备<select required value={t.equipment_id} onChange={e => patchTest(i, { equipment_id: e.target.value })}><option value="">选择三维基地目录设备</option><optgroup label="检验仪器">{catalog.equipment.filter(e => e.category === 'inspection').map(e => <option key={e.id} value={e.id}>{e.name} / {e.id}</option>)}</optgroup><optgroup label="生产设备">{catalog.equipment.filter(e => e.category === 'production').map(e => <option key={e.id} value={e.id}>{e.name} / {e.id}</option>)}</optgroup></select></label><label>项目作业与判定依据<textarea required minLength={4} maxLength={2000} rows={3} value={t.basis} onChange={e => patchTest(i, { basis: e.target.value })} /></label><label className="mf-lab-check"><input type="checkbox" checked={t.quantitative} onChange={e => patchTest(i, { quantitative: e.target.checked })} />记录数值及固定限值</label>{t.quantitative && <div className="mf-form-grid"><label>下限<input type="number" step="any" required value={t.lower ?? ''} onChange={e => patchTest(i, { lower: e.target.value === '' ? null : Number(e.target.value) })} /></label><label>上限<input type="number" step="any" required value={t.upper ?? ''} onChange={e => patchTest(i, { upper: e.target.value === '' ? null : Number(e.target.value) })} /></label><label>测量单位<input required maxLength={30} value={t.unit} onChange={e => patchTest(i, { unit: e.target.value })} /></label></div>}<label className="mf-lab-check"><input type="checkbox" checked={t.calibration_required} onChange={e => patchTest(i, { calibration_required: e.target.checked })} />本项目要求已核验校准证书</label>{tests.length > 1 && <button type="button" className="mf-text" onClick={() => setTests(old => old.filter((_, index) => index !== i))}>移除此项目</button>}</fieldset>)}
        <label>任务依据与样品范围<textarea name="evidence" required rows={4} minLength={4} maxLength={4000} /></label><p className="mf-muted">保存后计划冻结。开始前可取消并重新预约；判定条件与样品身份不会随测量修改。</p>
      </> : modal === 'result' && current ? <>
        <div className="mf-form-grid"><label>受检样品<select value={sampleId} onChange={e => setSampleId(e.target.value)}>{current.plan.samples.map(s => <option key={s.id} value={s.id}>{s.id} / {s.description}</option>)}</select></label><label>试验项目<select value={testId} onChange={e => { setTestId(e.target.value); setMeasured('') }}>{current.plan.tests.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label></div><p>{activeTest && equipment(activeTest.equipment_id)} / {scopes[current.scope]}</p><p className="mf-muted">{activeTest?.basis}</p>
        {activeTest?.lower !== null && activeTest?.lower !== undefined && <><p className="mf-lab-limit">冻结限值 {activeTest.lower} ～ {activeTest.upper} {activeTest.unit}</p><label>实际测量值<input type="number" step="any" required value={measured} onChange={e => setMeasured(e.target.value)} /></label></>}
        <label>本项目结果<select value={verdict} disabled={activeTest?.lower !== null} onChange={e => setResult(e.target.value)}><option value="pass">满足本项目条件</option><option value="fail">未满足本项目条件</option></select></label><label>实际测量时间<input name="occurred_at" type="datetime-local" step="1" required defaultValue={localTime()} /></label><CalibrationField key={activeTest?.id} equipmentId={activeTest?.equipment_id || ''} required={activeTest?.calibration_required} /><label>测量记录与证据<textarea name="evidence" required minLength={4} maxLength={4000} rows={4} /></label><p className="mf-muted">复测追加记录，原失败保留。{['individual', 'sampling'].includes(current.scope) ? '本次结果同时写入实际受检产品档案。' : '本次结果独立保存，不直接改变产品质量状态。'}</p>
      </> : current && <><p>{current.title} / {states[current.status]}</p>{current.status === 'pending_review' && <><label>报告核验动作<select value={action} onChange={e => setAction(e.target.value)}><option value="approve">核验报告</option><option value="reject">退回补充</option></select></label><div className="mf-reference-note"><strong>{submitted?.payload.report_reference}</strong><p>本次报告保留 {submitted?.payload.report?.results.length} 条测量及 {submitted?.payload.report?.failure_history} 次失败历史。</p></div></>}{['start', 'submit'].includes(action) && <label>{action === 'start' ? '实际开始时间' : '报告完成时间'}<input name="occurred_at" type="datetime-local" step="1" required defaultValue={localTime()} /></label>}{action === 'submit' && <label>报告编号或记录定位<input name="report_reference" required minLength={4} maxLength={160} /></label>}<label>执行或核验证据<textarea name="evidence" required minLength={4} maxLength={4000} rows={4} /></label><p className="mf-muted">报告核验保存本次提交指纹，不解除产品异常，不代替出厂放行。</p></>}
      {formError && <div className="mf-error" role="alert">{formError}{modal !== 'create' && <button type="button" onClick={() => void refreshTask()}>重新读取任务状态</button>}</div>}<button className="mf-primary" disabled={busy}>{busy ? '保存中…' : modal === 'create' ? '保存试验预约' : modal === 'result' ? '保存测量记录' : actions[action]}</button>
    </form></dialog>}
  </div>
}
