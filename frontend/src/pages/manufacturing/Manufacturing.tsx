import BrandLogo from '../../components/common/BrandLogo'
import OperationsBrief from '../../components/experience/OperationsBrief'
import { manufacturingInsights } from '../../components/experience/insightRules'
import ManufacturingNavigation from './ManufacturingNavigation'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import { AppstoreOutlined, ApartmentOutlined, ToolOutlined, ScanOutlined, SafetyCertificateOutlined, ExperimentOutlined, FileSearchOutlined, ArrowRightOutlined, ReloadOutlined } from '@ant-design/icons'
import PlatformSwitcher from '../../components/layout/PlatformSwitcher'
import { getToken, getUser } from '../../api/wmsAuthStorage'
import { manufacturingApi } from '../../api/manufacturing'
import { useManufacturingBootstrap } from './useManufacturingBootstrap'
import type { Issue, UnitDetail } from '../../api/manufacturing'
import { assetUrl, platformApps } from '../../config/platform'
import EngineeringWorkbench from './EngineeringWorkbench'
import RouteVersionWorkbench from './RouteVersionWorkbench'
import UnitRoutePanel from './UnitRoutePanel'
const RecoveryWorkbench = lazy(() => import('./RecoveryWorkbench'))
const ProductCatalogWorkbench = lazy(() => import('./ProductCatalogWorkbench'))
const LaboratoryWorkbench = lazy(() => import('./LaboratoryWorkbench'))
import ReworkWorkbench from './ReworkWorkbench'
import FirstArticleWorkbench from './FirstArticleWorkbench'
import ReleaseWorkbench from './ReleaseWorkbench'
import SearchWorkbench from './SearchWorkbench'
import OrderWorkbench from './OrderWorkbench'
const MaterialWorkbench = lazy(() => import('./MaterialWorkbench'))
const HandlingWorkbench = lazy(() => import('./HandlingWorkbench'))
import TraceConnections from './TraceConnections'
const GenealogyWorkbench = lazy(() => import('./GenealogyWorkbench'))
import {useObjectDirectory} from './useObjectDirectory'
import ObjectDirectoryPager from './ObjectDirectoryPager'
import './TraceDirectory.css'
import MaterialHoldWorkbench from './MaterialHoldWorkbench'
import MaterialHoldBanner from './MaterialHoldBanner'
import { CalibrationField, CalibrationEvidence } from './CalibrationEvidence'
import { submissionError } from './recordUtils'
import './Manufacturing.css'

const OperationsExperience = lazy(() => import('../../components/experience/OperationsExperience'))
const ProcessAtlas = lazy(() => import('./ProcessAtlas.tsx'))
const ProcessWorkbench = lazy(() => import('./ProcessWorkbench'))
const CustomerAccessWorkbench = lazy(() => import('./CustomerAccessWorkbench'))
const SpareWorkbench = lazy(() => import('./SpareWorkbench'))
const EnvironmentWorkbench = lazy(() => import('./EnvironmentWorkbench'))
const DeliveryWorkbench = lazy(() => import('./DeliveryWorkbench'))
const SignalWorkbench = lazy(() => import('./SignalWorkbench'))
const InteropWorkbench = lazy(() => import('./InteropWorkbench'))
const ToolingWorkbench = lazy(() => import('./ToolingWorkbench'))
const EquipmentCare = lazy(() => import('./EquipmentCare'))
const TimelineWorkbench = lazy(() => import('./TimelineWorkbench'))
const EnergyWorkbench = lazy(() => import('./EnergyWorkbench'))
const TaskWorkbench = lazy(() => import('./TaskWorkbench'))
const ResponsibilityWorkbench = lazy(() => import('./ResponsibilityWorkbench'))
const ResponsibilityPanel = lazy(() => import('./ResponsibilityPanel'))
const AttentionWorkbench = lazy(() => import('./AttentionWorkbench'))
const MonitoringWorkbench = lazy(() => import('./MonitoringWorkbench'))
const EquipmentWorkbench = lazy(() => import('./EquipmentWorkbench'))
const QualityWorkbench = lazy(() => import('./QualityWorkbench'))

type Section = 'overview' | 'equipment' | 'products' | 'processes' | 'trace' | 'issues' | 'audit' | 'care' | 'orders' | 'materials' | 'handling' | 'genealogy' | 'holds' | 'engineering' | 'routes' | 'recovery' | 'laboratory' | 'reworks' | 'firstArticles' | 'releases' | 'search' | 'quality' | 'tasks' | 'energy' | 'timeline' | 'interop' | 'tooling' | 'signals' | 'delivery' | 'customerAccess' | 'spares' | 'environment' | 'attention' | 'responsibility' | 'monitoring'
const sections: { id: Section; label: string; icon: React.ReactNode }[] = [
  { id: 'overview', label: '工厂总览', icon: <ApartmentOutlined /> },
  { id: 'tasks', label: '运营待办', icon: <ApartmentOutlined /> },
  { id: 'responsibility', label: '责任分派', icon: <ApartmentOutlined /> },
  { id: 'attention', label: '个人关注', icon: <SafetyCertificateOutlined /> },
  { id: 'search', label: '全局查找', icon: <FileSearchOutlined /> },
  { id: 'signals', label: '设备状态', icon: <ToolOutlined /> },
  { id: 'monitoring', label: '现场监控', icon: <SafetyCertificateOutlined /> },
  { id: 'equipment', label: '设备档案', icon: <ToolOutlined /> },
  { id: 'products', label: '产品档案', icon: <AppstoreOutlined /> },
  { id: 'routes', label: '工艺版本', icon: <ExperimentOutlined /> },
  { id: 'processes', label: '工序目录', icon: <ExperimentOutlined /> },
  { id: 'orders', label: '订单与齐套', icon: <ApartmentOutlined /> },
  { id: 'materials', label: '物料谱系', icon: <ScanOutlined /> },
  { id: 'handling', label: '物料处理', icon: <ExperimentOutlined /> },
  { id: 'genealogy', label: '装配谱系', icon: <ApartmentOutlined /> },
  { id: 'trace', label: '产品追溯', icon: <ScanOutlined /> },
  { id: 'timeline', label: '全过程回放', icon: <ScanOutlined /> },
  { id: 'holds', label: '物料隔离', icon: <SafetyCertificateOutlined /> },
  { id: 'quality', label: '质量研判', icon: <ExperimentOutlined /> },
  { id: 'issues', label: '质量异常', icon: <SafetyCertificateOutlined /> },
  { id: 'firstArticles', label: '首件关口', icon: <ExperimentOutlined /> },
  { id: 'releases', label: '最终放行', icon: <SafetyCertificateOutlined /> },
  { id: 'delivery', label: '交付准备', icon: <SafetyCertificateOutlined /> },
  { id: 'customerAccess', label: '客户授权', icon: <SafetyCertificateOutlined /> },
  { id: 'reworks', label: '返工作台', icon: <ToolOutlined /> },
  { id: 'tooling', label: '治具与工装', icon: <ToolOutlined /> },
  { id: 'care', label: '设备维护', icon: <ToolOutlined /> },
  { id: 'spares', label: '设备备件', icon: <ToolOutlined /> },
  { id: 'laboratory', label: '实验室', icon: <ExperimentOutlined /> },
  { id: 'energy', label: '能源计量', icon: <ExperimentOutlined /> },
  { id: 'environment', label: '环境与ESD', icon: <ExperimentOutlined /> },
  { id: 'interop', label: '接口预检', icon: <FileSearchOutlined /> },
  { id: 'engineering', label: '工程资料', icon: <FileSearchOutlined /> },
  { id: 'audit', label: '操作记录', icon: <FileSearchOutlined /> },
  { id: 'recovery', label: '运行保障', icon: <SafetyCertificateOutlined /> },
]
const statusLabel: Record<string, string> = { recording: '记录中', held: '待处置', reviewed: '复核完成', open: '待调查', investigating: '调查中', resolved: '已核验' }
const scopeLabel: Record<string, string> = { individual: '逐件检验', sampling: '抽样检验', type: '型式试验', research: '研发试验' }
const kindLabel: Record<string, string> = { material: '物料记录', process: '工序记录', inspection: '检验记录', rework: '返工记录', note: '补充记录' }
const date = (value: string) => new Date(value).toLocaleString('zh-CN', { hour12: false })
const factory = platformApps.find(app => app.id === 'factory')!.href

function Empty({ title, children }: { title: string; children?: React.ReactNode }) { return <div className="mf-empty"><FileSearchOutlined /><h3>{title}</h3>{children}</div> }

export default function Manufacturing() {
  useEffect(() => {
    document.body.classList.add('hm-manufacturing-body')
    return () => document.body.classList.remove('hm-manufacturing-body')
  }, [])
  const [params, setParams] = useSearchParams()
  const initial = params.get('section') as Section
  const [section, setSection] = useState<Section>(sections.some(s => s.id === initial) ? initial : 'overview')
  useEffect(() => { setSection(sections.some(s => s.id === initial) ? initial : 'overview') }, [initial])
  const navigation = useRef<HTMLElement>(null)
  const [taskRefresh, setTaskRefresh] = useState(0)
  const [targetIssue, setTargetIssue] = useState<Issue | null>(null)
  const [targetIssueError, setTargetIssueError] = useState('')
  const [issueRefresh, setIssueRefresh] = useState(0)
  const issueParam = params.get('issue')
  useEffect(() => {
    setTargetIssue(null); setTargetIssueError('')
    if (!getToken() || section !== 'issues' || !issueParam) return
    if (!/^\d+$/.test(issueParam)) { setTargetIssueError('异常编号格式不正确。'); return }
    let current = true
    manufacturingApi.issue(Number(issueParam)).then(r => { if (current) setTargetIssue(r.data) }).catch(cause => { if (current) setTargetIssueError(submissionError(cause,'检验异常暂不可读取，请重试。')) })
    return () => { current = false }
  }, [issueParam, section, issueRefresh])
  const [query, setQuery] = useState('')
  const [detail, setDetail] = useState<UnitDetail | null>(null)
  const [unitError, setUnitError] = useState('')
  const [unitRefresh, setUnitRefresh] = useState(0)
  const [modal, setModal] = useState<'unit' | 'event' | 'issue' | null>(null)
  const [issueDetail, setIssueDetail] = useState<UnitDetail | null>(null)
  const [activeIssue, setActiveIssue] = useState<Issue | null>(null)
  const [eventKind, setEventKind] = useState('process')
  const [eventEquipment, setEventEquipment] = useState('')
  const [eventError, setEventError] = useState('')
  const [busy, setBusy] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { if (modal && dialog.current && !dialog.current.open) dialog.current.showModal() }, [modal])
  const eventAttempt = useRef<{ hash: string; id: string } | null>(null)
  const user = getUser()
  const loggedIn = !!getToken()
  const serialParam = params.get('serial')
  const traceQuery=params.get('trace_q')||''
  const traceRawOffset=params.get('trace_offset')||'0'
  const traceOffset=/^\d+$/.test(traceRawOffset)?Number(traceRawOffset):-1
  const [traceRefresh,setTraceRefresh]=useState(0)
  const traceDirectory=useObjectDirectory({q:traceQuery,kind:'unit',offset:traceOffset,refresh:traceRefresh,enabled:loggedIn&&section==='trace'})
  const updateTraceDirectory=(q:string,offset:number)=>{setParams(previous=>{const next=new URLSearchParams(previous);if(q)next.set('trace_q',q);else next.delete('trace_q');if(offset)next.set('trace_offset',String(offset));else next.delete('trace_offset');return next});if(q===traceQuery&&offset===traceOffset)setTraceRefresh(v=>v+1)}

  const {state: bootstrap, load: readBootstrap} = useManufacturingBootstrap(loggedIn, section)
  const catalog = bootstrap.status === 'ready' ? bootstrap.value.catalog : null
  const overview = bootstrap.status === 'ready' ? bootstrap.value.overview : null
  const issues = bootstrap.status === 'ready' ? bootstrap.value.issues : []
  const audits = bootstrap.status === 'ready' ? bootstrap.value.audits : []
  const load = async () => { setTraceRefresh(v=>v+1); await readBootstrap() }
  const changeSection = (id: Section) => { setSection(id); setQuery(''); setParams({ section: id }) }
  const openUnit = (serial: string) => { setQuery(''); setSection('trace'); setParams(previous=>{const next=previous.get('section')==='trace'?new URLSearchParams(previous):new URLSearchParams({section:'trace'});next.set('serial',serial);return next}) }
  useEffect(() => {
    if (!loggedIn || !serialParam) return
    let current = true
    setBusy(true); setDetail(null); setUnitError('')
    manufacturingApi.unit(serialParam).then(response => { if (current) { setDetail(response.data); setUnitError('') } }).catch(() => { if (current) { setDetail(null); setUnitError('该产品档案暂不可读取，请核对实际序列号并重试。') } }).finally(() => { if (current) setBusy(false) })
    return () => { current = false; setBusy(false) }
  }, [loggedIn, serialParam, unitRefresh])
  const selectedEvent = params.get('event')
  useEffect(() => {
    if (section === 'trace' && detail?.id === serialParam && selectedEvent) document.getElementById('mf-event-' + selectedEvent)?.scrollIntoView({ block: 'center' })
  }, [detail, selectedEvent, serialParam, section])
  const isInspection = eventKind === 'inspection' || eventKind === 'supplemental_inspection'
  const plannedEvent = detail?.route && ['process', 'inspection'].includes(eventKind) ? detail.route.next_step : null
  const saveUnit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setBusy(true)
    const data = new FormData(event.currentTarget)
    try {
      const created = await manufacturingApi.createUnit({ serial: String(data.get('serial')), product_id: String(data.get('product_id')), lot: String(data.get('lot')), order_ref: String(data.get('order_ref') || '') })
      setDetail(created.data); setModal(null); setSection('trace'); setParams({ section: 'trace', serial: created.data.id }); await load()
    } catch { /* keep editable form */ } finally { setBusy(false) }
  }
  const saveEvent = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); if (!detail) return; setEventError(''); setBusy(true)
    const data = new FormData(event.currentTarget)
    const number = (name: string) => data.get(name) === '' || data.get(name) === null ? null : Number(data.get(name))
    const payload = { route_step_id: plannedEvent?.id || null, route_mode: eventKind === 'supplemental_inspection' ? 'supplemental' : null, calibration_approval_id: isInspection ? number('calibration_approval_id') : null, revision: detail.revision, kind: isInspection ? 'inspection' : eventKind, title: String(data.get('title')), equipment_id: String(data.get('equipment_id') || ''), process_id: String(data.get('process_id') || ''), evidence: String(data.get('evidence')), result: isInspection ? String(data.get('result')) : null, inspection_scope: isInspection ? String(data.get('inspection_scope')) : null, measured: number('measured'), lower: number('lower'), upper: number('upper'), unit: String(data.get('unit') || ''), occurred_at: data.get('occurred_at') ? new Date(String(data.get('occurred_at'))).toISOString() : null }
    const hash = JSON.stringify(payload)
    if (eventAttempt.current?.hash !== hash) eventAttempt.current = { hash, id: crypto.randomUUID() }
    try { setDetail((await manufacturingApi.appendEvent(detail.id, { ...payload, request_id: eventAttempt.current!.id })).data); setModal(null); eventAttempt.current = null; await load() } catch (cause) { setEventError(submissionError(cause, '过程记录保存失败，请重试。')) } finally { setBusy(false) }
  }
  const inspectIssue = async (issue: Issue) => {
    setBusy(true)
    try { setIssueDetail((await manufacturingApi.unit(issue.unit_id)).data); setActiveIssue(issue); setModal('issue') } catch { /* API reports failure */ } finally { setBusy(false) }
  }
  const saveIssue = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); if (!activeIssue) return; setBusy(true)
    const data = new FormData(event.currentTarget)
    try { await manufacturingApi.actIssue(activeIssue.id, { revision: activeIssue.revision, action: activeIssue.status === 'open' ? 'start' : 'resolve', owner: String(data.get('owner')), evidence: String(data.get('evidence')) }); setModal(null); setIssueRefresh(v=>v+1); await load(); if (detail?.id === activeIssue.unit_id) setDetail((await manufacturingApi.unit(detail.id)).data) } catch { /* retain form */ } finally { setBusy(false) }
  }
  if (!loggedIn) return <Navigate to={'/wms/login?return=' + encodeURIComponent('/manufacturing' + window.location.search)} replace />
  const matches = (values: string[]) => values.join(' ').toLowerCase().includes(query.toLowerCase())
  const visibleUnits = traceDirectory?.data?.items||[]

  return <div className="mf-app">
    <aside className="mf-sidebar"><Link className="mf-brand" to="/"><BrandLogo /><div><strong>汇铭智造平台</strong><small>制造运营中心</small></div></Link><ManufacturingNavigation sections={sections} current={section} onSelect={id => changeSection(id as Section)} issueCount={overview?.open_issues || 0} navigationRef={navigation} /><div className="mf-sidebar-foot"><a href={factory} target="_blank" rel="noopener noreferrer">打开三维基地 <ArrowRightOutlined /></a><Link to="/">返回应用中心</Link><small>本地工作空间</small></div></aside>
    <div className="mf-workspace"><header className="mf-top"><span>{import.meta.env.VITE_ACCEPTANCE === '1' ? '验收环境 / ' : '生产基地 / '}{sections.find(s => s.id === section)?.label}</span><div><span className="mf-user">{user?.displayName || '已登录用户'}</span><PlatformSwitcher /><button className="mf-icon" aria-label="刷新工作台" onClick={() => { setTaskRefresh(v=>v+1); setIssueRefresh(v=>v+1); void load() }}><ReloadOutlined /></button></div></header>
      <main className="mf-main"><div className="mf-page-heading"><div><h1>{sections.find(s => s.id === section)?.label}</h1><p>{section === 'equipment' ? '从一台设备查看当前状态来源、关联工作与原始依据。' : section === 'handling' ? '从来料到使用，逐包装保留锡膏与湿敏物料的处理依据。' : section === 'monitoring' ? '沿实际网页入口关联基地对象，在原监控系统完成登录。' : section === 'responsibility' ? '沿员工账号查看当前管理责任，保留原计划和每次分派履历。' : section === 'attention' ? '沿当前原版本确认已查看、登记稍后提醒与个人关注。' : section === 'environment' ? '沿实际点位、仪表与登记限值，核查原始测量和独立核对履历。' : section === 'spares' ? '沿设备适用关系、WMS原库存与出库凭据核查维护备件。' : section === 'customerAccess' ? '明确客户身份、资料范围与期限，独立核对每一次开通和发布。' : section === 'delivery' ? '明确交付对象、客户预览与原放行依据，保留内容核对履历。' : section === 'signals' ? '按实际采集、来源质量与原声明核对设备状态。' : section === 'tooling' ? '沿实物身份、原始计数与寿命依据，查看使用和更换履历。' : section === 'interop' ? '沿原件核对字段契约、业务缺项与候选设备关联。' : section === 'timeline' ? '沿单件原始记录回放作业、测量、装配与核验。' : section === 'energy' ? '按计量范围查看原读数、连续区间与能源依据。' : section === 'tasks' ? '把原任务的负责人、期限、证据和下一步集中到一个入口。' : section === 'quality' ? '从首次检验到复测，沿原始证据研判质量问题。' : section === 'search' ? '跨设备、订单与单件查找，沿原始记录进入全过程。' : section === 'overview' ? '从设备到产品，从过程记录到质量闭环。' : section === 'trace' ? '按序列号查阅物料、工序、检验与返工记录。' : section === 'issues' ? '调查原因、登记处置、完成复检与核验。' : section === 'engineering' ? '沿设备与工序查找原件，核对版本和适用关系。' : section === 'routes' ? '明确产品配置、工序顺序和检验依据，保留每次修订。' : section === 'recovery' ? '核对数据备份和恢复演练，保留真实检查结果。' : section === 'releases' ? '汇总全过程证据，独立核验并保留每次放行决定。' : section === 'firstArticles' ? '核对首件样品、版本和设备，限定生产范围后继续原路线。' : section === 'reworks' ? '保留原失败，按冻结计划修复、复检并核验后继续原路线。' : section === 'laboratory' ? '安排样品与仪器，保存测量和报告的每次记录。' : '定位对象，查看关联信息与历史记录。'}</p></div>{section === 'trace' && <button className="mf-primary" onClick={() => setModal('unit')}>登记产品档案</button>}</div>
      {bootstrap.status === 'error' && <div role="alert" className="mf-error">{bootstrap.transient ? `本地服务暂时连接不上，已尝试 ${bootstrap.attempts} 次。请确认平台服务已启动，再重新连接。` : '工作台资料暂不可读取，请重试；持续失败时请核查原始资料。'} <button onClick={() => void load()}>重新连接工作台</button></div>}
      {!catalog || !overview ? <div role="status" aria-live="polite"><Empty title={bootstrap.status === 'error' ? '连接待恢复' : bootstrap.status === 'retrying' ? '正在恢复连接' : '正在加载工作台'}>{bootstrap.status === 'retrying' && <p>将在 {bootstrap.delay / 1000} 秒后重试，第 {bootstrap.attempt + 1} / {bootstrap.total} 次尝试。</p>}{bootstrap.status === 'loading' && bootstrap.attempt > 1 && <p>正在进行第 {bootstrap.attempt} / {bootstrap.total} 次连接。</p>}</Empty></div> : <>
      {section === 'overview' && <>
        <section className="mf-factory-hero"><div><span>汇铭生产基地</span><h2>让每一道工序<br />都有迹可循。</h2><p>设备档案、产品过程、质量异常，在同一处连接。</p><button onClick={() => changeSection('equipment')}>查看设备档案 <ArrowRightOutlined /></button></div><a href={factory} target="_blank" rel="noopener noreferrer"><img src={assetUrl('/portal/factory-smt.png')} alt="生产基地 SMT 通道三维预览" /><span>进入三维基地</span></a></section>
        <OperationsBrief items={manufacturingInsights({...overview})} readAt={bootstrap.status === 'ready' ? bootstrap.value.readAt : undefined} onRefresh={() => void load()} />
        <div className="mf-stats"><div><span>台账设备</span><strong>{catalog.equipment.length}<small>项</small></strong><p>生产 {catalog.equipment.filter(e => e.category === 'production').length} / 检验 {catalog.equipment.filter(e => e.category === 'inspection').length}</p></div><div><span>产品过程档案</span><strong>{overview.units}<small>份</small></strong><p>{overview.events} 条过程与检验记录</p></div><div><span>待处理质量异常</span><strong className={overview.open_issues ? 'warning' : ''}>{overview.open_issues}<small>项</small></strong><p>{overview.held} 份检验档案待处置</p><button className="mf-text" onClick={() => changeSection('holds')}>物料隔离 {overview.material_hold_cases || 0} 单 / 涉及 {overview.material_affected_units || 0} 台整机</button></div><div><span>设备数据接入</span><strong>{overview.connected_equipment}<small>项</small></strong><p>现场状态待接入</p><button className="mf-text" onClick={()=>changeSection('signals')}>核对状态来源记录</button></div></div>
        <Suspense fallback={<p role="status">正在展开基地工序与设备…</p>}><ProcessAtlas catalog={catalog}/></Suspense>
        <Suspense fallback={<p>正在加载场景与资料…</p>}><OperationsExperience system="制造" /></Suspense>
        <div className="mf-overview-records"><section className="mf-panel"><header><h2>最新过程记录</h2><button onClick={() => changeSection('trace')}>产品追溯</button></header>{overview.recent_events.length ? <div className="mf-recent">{overview.recent_events.slice(0, 4).map(e => <button key={e.id} onClick={() => void openUnit(e.unit_id)}><span>{e.payload.title}<small>{e.unit_id} / {e.actor}</small></span><time>{date(e.created_at)}</time></button>)}</div> : <Empty title="尚无过程记录"><p>登记产品档案，开始积累制造与检验历史。</p><button className="mf-primary" onClick={() => { changeSection('trace'); setModal('unit') }}>登记产品档案</button></Empty>}</section></div>
      </>}
      {['products', 'processes', 'issues'].includes(section) && !(section === 'issues' && issueParam) && !(section === 'products' && params.get('product')) && <div className="mf-toolbar"><label><FileSearchOutlined /><input aria-label="搜索对象" placeholder={section === 'trace' ? '搜索序列号、批次、型号或订单' : '搜索名称、型号或编号'} value={query} onChange={e => setQuery(e.target.value)} /></label></div>}

      {section === 'equipment' && <Suspense fallback={<p role="status">正在打开设备档案…</p>}><EquipmentWorkbench catalog={catalog} factory={factory} refreshKey={taskRefresh} /></Suspense>}
      {section === 'products' && <Suspense fallback={<p role="status">正在打开产品档案…</p>}><ProductCatalogWorkbench products={catalog.products} factory={factory} query={query} /></Suspense>}
      {section === 'processes' && <Suspense fallback={<p role="status">正在打开工序工作台…</p>}><ProcessWorkbench catalog={catalog} directoryQuery={query} /></Suspense>}
      {section === 'trace' && <form className="mf-toolbar" onSubmit={event=>{event.preventDefault();updateTraceDirectory(String(new FormData(event.currentTarget).get('trace_q')||'').trim(),0)}}><label><FileSearchOutlined/><input key={traceQuery} name="trace_q" aria-label="查询产品档案" defaultValue={traceQuery} maxLength={100} placeholder="序列号、批次、型号或订单"/></label><button type="submit" className="mf-text">查询产品档案</button><button type="button" className="mf-text" onClick={()=>setTraceRefresh(v=>v+1)}>重读产品目录</button></form>}
      {section === 'trace' && <div className={'mf-trace-layout'+(detail?' has-selection':'')}><section className="mf-panel mf-unit-list"><header><h2>产品档案</h2><small>{traceDirectory?.data?`匹配 ${traceDirectory.data.total} 份 / 每页25份`:'正在核对目录'}</small></header>{!traceDirectory&&<p role="status">正在读取产品目录…</p>}{traceDirectory?.error&&<p role="alert">{traceDirectory.error}</p>}{traceDirectory?.data&&<ObjectDirectoryPager offset={traceOffset} total={traceDirectory.data.total} count={visibleUnits.length} hasMore={traceDirectory.data.has_more} onPage={offset=>updateTraceDirectory(traceQuery,offset)}/>} {visibleUnits.map(u => <button key={u.id} className={detail?.id === u.id ? 'selected' : ''} onClick={() => void openUnit(u.id)}><strong>{u.id}</strong><small>{u.part_no} / {u.lot}</small><span className={`mf-badge ${u.status === 'held' ? 'warning' : 'neutral'}`}>{statusLabel[u.status]}</span>{!!u.material_holds?.length && <small className="mf-source-warning">物料隔离待核查</small>}</button>)}{traceDirectory?.data&&!visibleUnits.length && <Empty title={traceQuery ? '没有匹配档案' : '尚未登记产品档案'}><p>录入实际序列号与批次，建立过程记录。</p></Empty>}</section><section className="mf-panel mf-trace-detail">{unitError && <p className="mf-source-warning" role="alert">{unitError} <button onClick={()=>setUnitRefresh(v=>v+1)}>重新读取档案</button></p>}{detail ? <><header><div><h2>{detail.id}</h2><p>{catalog.products.find(p => p.id === detail.product_id)?.name} / {detail.product_id}</p></div><button className="mf-primary" onClick={() => { setEventKind(detail.route?.next_step?.kind || (detail.route ? 'note' : 'process')); setEventEquipment(detail.route?.next_step?.equipment_ids[0] || ''); setEventError(''); setModal('event') }}>添加过程记录</button></header><div className="mf-unit-meta"><span>批次 <strong>{detail.lot}</strong></span><span>人工订单备注 <strong>{detail.order_ref || '未填写'}</strong></span><span className={`mf-badge ${detail.status === 'held' ? 'warning' : 'neutral'}`}>{statusLabel[detail.status]}</span></div>{detail.status === 'held' && <div className="mf-quality-hold">存在待处置检验异常。通过复检后仍需完成异常核验。</div>}<MaterialHoldBanner holds={detail.material_holds} /><p className="mf-muted">过程档案保留全部历史；复核完成不代表最终出厂放行。</p><Link className="mf-text" to={'/manufacturing?section=timeline&timeline_serial='+encodeURIComponent(detail.id)}>打开全过程回放</Link><div className="mf-unit-route"><h3>最终放行档案</h3>{detail.release?<p><Link to={'/manufacturing?section=releases&release='+detail.release.id}>放行 #{detail.release.id}</Link> / {({pending_review:'等待独立核验',released:'当前放行有效',evidence_changed:'证据变化，需重新核验',rejected:'已退回',revoked:'已撤回'} as Record<string,string>)[detail.release.effective_status]}</p>:<p>尚未登记放行核验。</p>}<Link to={'/manufacturing?section=releases&release_unit='+encodeURIComponent(detail.id)}>读取当前单件放行检查</Link></div>{!!detail.laboratory_tasks?.length && <div className="mf-unit-route"><h3>关联实验室任务</h3><ul>{detail.laboratory_tasks.map(t => <li key={t.id + t.sample_id}><Link to={'/manufacturing?section=laboratory&lab_task=' + t.id}>{t.title} / 样品 {t.sample_id}</Link></li>)}</ul></div>}{!!detail.rework_cases?.length && <div className="mf-unit-route"><h3>关联返工计划</h3><ul>{detail.rework_cases.map(c => <li key={c.id}><Link to={'/manufacturing?section=reworks&rework=' + c.id}>返工 #{c.id} / {c.owner}</Link></li>)}</ul></div>}<UnitRoutePanel key={detail.id + '-route'} detail={detail} onChange={updated => { setDetail(updated); void load() }} /><TraceConnections key={detail.id} detail={detail} onChange={updated => { setDetail(updated); void load() }} />{selectedEvent && !detail.events.some(e=>String(e.id)===selectedEvent) && <p className="mf-source-warning">该记录编号不属于当前产品档案，请重新查找。</p>}<ol className="mf-timeline">{detail.events.map(e => <li key={e.id} id={'mf-event-'+e.id} aria-current={selectedEvent===String(e.id) ? true : undefined} data-result={e.payload.result}><div><span>{e.payload.inspection_scope ? scopeLabel[e.payload.inspection_scope] : kindLabel[e.payload.kind]}</span><time>{date(e.payload.occurred_at || e.created_at)}</time></div><h3>{e.payload.title} {e.payload.result && <b>{e.payload.result === 'pass' ? '通过' : '不合格'}</b>}</h3><p>{e.payload.evidence}</p>{e.payload.route_reference && <><p className="mf-muted">工艺版本 <Link to={'/manufacturing?section=routes&version=' + e.payload.route_reference.version_id}>{e.payload.route_reference.version_label}</Link> / {e.payload.route_reference.mode === 'supplemental' ? '补充检验，不计过站' : e.payload.route_reference.mode === 'rework' ? '返工修复与原项目复检' : '节点 ' + e.payload.route_reference.step_id}</p>{e.payload.route_reference.review_after_event && <p className="mf-source-warning">平台工艺核验晚于发生时间，需核对历史执行依据。</p>}</>}{e.payload.rework_reference && <p className="mf-muted"><Link to={'/manufacturing?section=reworks&rework=' + e.payload.rework_reference.case_id}>返工计划 #{e.payload.rework_reference.case_id} / {e.payload.rework_reference.step_id}</Link>{e.payload.rework_reference.review_after_event && <span> / 平台计划核验晚于实际作业时间，需核对历史授权依据。</span>}</p>}{e.payload.lab_reference && <p className="mf-muted"><Link to={'/manufacturing?section=laboratory&lab_task=' + e.payload.lab_reference.task_id}>实验室任务 #{e.payload.lab_reference.task_id} / 样品 {e.payload.lab_reference.sample_id}</Link></p>}{e.payload.route_reference?.first_article_references?.map(g => <p className="mf-muted" key={g.gate_id}><Link to={'/manufacturing?section=firstArticles&first_article=' + g.gate_id}>首件范围核验 #{g.gate_id}</Link>{g.review_after_event && <span> / 平台核验晚于作业，需核对历史执行依据。</span>}</p>)}<CalibrationEvidence event={e} />{e.payload.measured !== null && <p className="mf-measure">测量 {e.payload.measured} {e.payload.unit} · 范围 {e.payload.lower}～{e.payload.upper}</p>}<small>{e.payload.equipment_id || '未指定设备'} {e.payload.process_id} / {e.actor} · {e.payload.source === 'rework' ? '返工计划登记' : e.payload.source === 'laboratory' ? '实验室登记' : '人工登记'}</small></li>)}</ol>{!detail.events.length && <Empty title="开始记录这台产品的制造过程"><p>添加物料、工序、检验与返工记录。</p></Empty>}</> : <Empty title="选择一个产品档案"><p>沿时间线查看全过程与异常记录。</p></Empty>}</section></div>}
      {section === 'issues' && issueParam && <p className="mf-search-scope-note">当前异常：#{issueParam} <Link to="/manufacturing?section=issues">查看最近异常</Link></p>}
      {section === 'issues' && issueParam && !targetIssue && !targetIssueError && <p role="status">正在读取异常 #{issueParam}</p>}
      {section === 'issues' && targetIssueError && <p className="mf-source-warning" role="alert">{targetIssueError} <button onClick={()=>setIssueRefresh(v=>v+1)}>重新读取异常</button></p>}
      {section === 'issues' && <section className="mf-panel mf-table-wrap"><table className="mf-table"><thead><tr><th>检验异常</th><th>产品序列号</th><th>原登记负责人</th><th>状态</th><th>处理</th></tr></thead><tbody>{(issueParam ? (targetIssue ? [targetIssue] : []) : issues.filter(i => matches([i.title, i.unit_id, i.owner]))).map(i => <tr key={i.id} id={'mf-issue-'+i.id} className={issueParam===String(i.id)?'selected':''}><td>{i.title}<small>异常 #{i.id}</small></td><td><button className="mf-text" onClick={() => void openUnit(i.unit_id)}>{i.unit_id}</button></td><td>{i.owner || '未登记'}<small><Link to={`/manufacturing?section=responsibility&responsibility_kind=issue&responsibility_id=${i.id}`}>当前管理责任</Link></small></td><td><span className={`mf-badge ${i.status === 'resolved' ? 'neutral' : 'warning'}`}>{statusLabel[i.status]}</span></td><td>{i.status !== 'resolved' ? <button className="mf-text" disabled={i.status === 'investigating' && !user?.isAdmin} onClick={() => void inspectIssue(i)}>{i.status === 'open' ? '开始调查' : '复检核验'}</button> : <span>{i.evidence}</span>}</td></tr>)}</tbody></table>{!issues.length && !issueParam && <Empty title="暂无检验异常"><p>不合格记录会在此形成待处理任务。</p></Empty>}</section>}
      {section === 'orders' && <OrderWorkbench catalog={catalog} onOpenUnit={openUnit} />}
      {section === 'materials' && <Suspense fallback={<p role="status">正在打开物料工作台…</p>}><MaterialWorkbench onOpenUnit={openUnit} /></Suspense>}
      {section === 'handling' && <Suspense fallback={<p role="status">正在打开逐包装处理履历…</p>}><HandlingWorkbench catalog={catalog} /></Suspense>}
      {section === 'genealogy' && <Suspense fallback={<p role="status">正在打开装配谱系…</p>}><GenealogyWorkbench /></Suspense>}
      {section === 'holds' && <MaterialHoldWorkbench />}
      {section === 'engineering' && <EngineeringWorkbench catalog={catalog} />}
      {section === 'routes' && <RouteVersionWorkbench catalog={catalog} />}
      {section === 'recovery' && <Suspense fallback={<p role="status">正在打开运行保障…</p>}><RecoveryWorkbench /></Suspense>}
      {section === 'laboratory' && <Suspense fallback={<p role="status">正在打开实验室…</p>}><LaboratoryWorkbench catalog={catalog} onChange={() => void load()} /></Suspense>}
      {section === 'search' && <SearchWorkbench />}
      {section === 'interop' && <Suspense fallback={<p role="status">正在打开接口预检…</p>}><InteropWorkbench refreshKey={taskRefresh} /></Suspense>}
      {section === 'timeline' && <Suspense fallback={<p role="status">正在打开全过程回放…</p>}><TimelineWorkbench catalog={catalog} refreshKey={taskRefresh} /></Suspense>}
      {section === 'energy' && <Suspense fallback={<Empty title="正在加载能源计量" />}><EnergyWorkbench catalog={catalog} refreshKey={taskRefresh} /></Suspense>}
      {section === 'responsibility' && <Suspense fallback={<Empty title="正在加载责任分派" />}><ResponsibilityWorkbench refreshKey={taskRefresh} /></Suspense>}
      {section === 'issues' && issueParam && targetIssue && <Suspense fallback={<p>正在读取当前责任…</p>}><ResponsibilityPanel key={issueParam} kind="issue" id={issueParam} refreshKey={targetIssue.revision} /></Suspense>}
      {section === 'attention' && <Suspense fallback={<Empty title="正在加载个人关注" />}><AttentionWorkbench refreshKey={taskRefresh} /></Suspense>}
      {section === 'tasks' && <Suspense fallback={<Empty title="正在加载运营待办" />}><TaskWorkbench refreshKey={taskRefresh} /></Suspense>}
      {section === 'quality' && <Suspense fallback={<Empty title="正在加载质量研判" />}><QualityWorkbench catalog={catalog} /></Suspense>}
      {section === 'releases' && <ReleaseWorkbench onChange={() => void load()} />}
      {section === 'firstArticles' && <FirstArticleWorkbench catalog={catalog} onChange={() => void load()} />}
      {section === 'reworks' && <ReworkWorkbench catalog={catalog} onChange={() => void load()} />}
      {section === 'customerAccess' && <Suspense fallback={<p role="status">正在打开客户授权…</p>}><CustomerAccessWorkbench /></Suspense>}
      {section === 'delivery' && <Suspense fallback={<p role="status">正在打开交付准备…</p>}><DeliveryWorkbench refreshKey={taskRefresh} /></Suspense>}
      {section === 'signals' && <Suspense fallback={<p role="status">正在打开设备状态…</p>}><SignalWorkbench catalog={catalog} refreshKey={taskRefresh} /></Suspense>}
      {section === 'monitoring' && <Suspense fallback={<p role="status">正在打开监控入口…</p>}><MonitoringWorkbench refreshKey={taskRefresh} /></Suspense>}
      {section === 'tooling' && <Suspense fallback={<p role="status">正在打开治具与工装…</p>}><ToolingWorkbench catalog={catalog} refreshKey={taskRefresh} /></Suspense>}
      {section === 'care' && <Suspense fallback={<p role="status">正在打开设备维护…</p>}><EquipmentCare catalog={catalog} refreshKey={taskRefresh} /></Suspense>}
      {section === 'spares' && <Suspense fallback={<p role="status">正在打开设备备件…</p>}><SpareWorkbench catalog={catalog} refreshKey={taskRefresh} /></Suspense>}
      {section === 'environment' && <Suspense fallback={<p role="status">正在打开环境与ESD…</p>}><EnvironmentWorkbench catalog={catalog} refreshKey={taskRefresh} /></Suspense>}
      {section === 'audit' && <section className="mf-panel mf-table-wrap"><table className="mf-table"><thead><tr><th>时间</th><th>对象</th><th>操作</th><th>操作人</th></tr></thead><tbody>{audits.map(a => <tr key={a.id}><td>{date(a.created_at)}</td><td>{a.object_id}</td><td>{{ release_submit: '提交放行核验', release_approve: '独立核验放行', release_reject: '退回放行申请', release_revoke: '撤回放行', first_article_create: '建立首件关口', first_article_submit: '提交首件核验', first_article_approve: '核验首件范围', first_article_reject: '退回首件核验', first_article_revoke: '撤回首件核验', rework_create: '编制返工计划', rework_submit_plan: '提交返工计划', rework_approve: '核验返工计划', rework_reject: '退回返工计划', rework_cancel: '取消返工计划', rework_start: '开始返工', rework_record: '记录返工节点', rework_submit_result: '提交返工结果', rework_close: '核验返工结果', rework_return_result: '退回返工结果', lab_create: '预约试验任务', lab_start: '开始试验', lab_result: '登记测量', lab_submit: '提交试验报告', lab_approve: '核验试验报告', lab_reject: '退回试验报告', lab_cancel: '取消试验预约', route_create: '建立工艺草案', route_edit: '修订工艺草案', route_submit: '提交工艺核验', route_approve: '核验工艺版本', route_reject: '退回工艺草案', route_retire: '停用工艺版本', route_bind: '关联单件工艺版本', create: '登记产品档案', append_event: '添加过程记录', start: '开始异常调查', resolve: '完成复检核验', care_create: '登记设备任务', care_start: '开始设备任务', care_submit: '提交设备记录', care_approve: '核验设备记录', care_reject: '退回设备任务', confirm_mapping: '确认产品对应', link_order: '关联ERP订单', register_material_lot: '登记物料批次', link_material: '登记物料装配关联', create_trace_object: '登记板件或包装', attach_component: '登记装入对象', remove_component: '登记拆出对象', link_board_material: '关联板件物料', open_material_hold: '登记物料隔离', material_hold_start: '开始或补充隔离调查', material_hold_submit: '提交隔离处置报告', material_hold_approve: '核验并解除平台隔离', material_hold_reject: '退回隔离调查' }[a.action] || a.action}</td><td>{a.actor}</td></tr>)}</tbody></table>{!audits.length && <Empty title="暂无操作记录" />}</section>}
      </>}
      </main>
    </div>
    {modal && catalog && <dialog ref={dialog} className="mf-modal" onCancel={e => { if (busy) e.preventDefault(); else setModal(null) }} aria-labelledby="mf-dialog-title"><header><h2 id="mf-dialog-title">{modal === 'unit' ? '登记产品档案' : modal === 'event' ? '添加过程记录' : activeIssue?.status === 'open' ? '开始异常调查' : '复检核验'}</h2><button aria-label="关闭表单" disabled={busy} onClick={() => setModal(null)}>×</button></header>
      {modal === 'unit' && <form onSubmit={saveUnit}><label>产品型号<select name="product_id" required defaultValue={catalog.products.some(p=>p.id===params.get('product'))?params.get('product')!: ""}><option value="">请选择实际产品</option>{catalog.products.map(p => <option key={p.id} value={p.id}>{p.name} / {p.id}</option>)}</select></label><label>序列号<input name="serial" required minLength={2} maxLength={100} pattern="[\w.\-]+" placeholder="输入实际产品序列号" autoFocus /></label><div className="mf-form-grid"><label>生产批次<input name="lot" required maxLength={100} /></label><label>订单编号（人工备注）<input name="order_ref" maxLength={100} /></label></div><p className="mf-muted">登记实际产品信息。工艺路线与出厂放行另行管理。</p><button className="mf-primary" disabled={busy}>{busy ? '保存中…' : '创建档案'}</button></form>}
      {modal === 'event' && <form key={eventKind} onSubmit={saveEvent}>{eventError && <p role="alert" className="mf-source-warning">{eventError}</p>}<div className="mf-form-grid"><label>记录类型<select value={eventKind} onChange={e => setEventKind(e.target.value)}>{Object.entries({ ...kindLabel, ...(detail?.route ? { supplemental_inspection: '补充检验（不计过站）' } : {}) }).filter(([id]) => !detail?.route || !['process', 'inspection'].includes(id) || id === detail.route.next_step?.kind).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label><label>发生时间<input type="datetime-local" name="occurred_at" required={!!plannedEvent} /></label></div><label>项目名称<input name="title" defaultValue={plannedEvent?.name || ''} readOnly={!!plannedEvent} required minLength={2} maxLength={120} placeholder="例如：耐压检验（复检保持同一项目名称）" /></label><div className="mf-form-grid"><label>设备<select name="equipment_id" value={eventEquipment} onChange={event => setEventEquipment(event.target.value)} required={isInspection}><option value="">选择关联设备</option>{catalog.equipment.filter(e => !plannedEvent || plannedEvent.equipment_ids.includes(e.id)).map(e => <option key={e.id} value={e.id}>{e.name} / {e.id}</option>)}</select></label><label>工序<select name="process_id" disabled={!!plannedEvent} defaultValue={plannedEvent?.process_id || ''}><option value="">未关联工序</option>{catalog.processes.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label></div>{plannedEvent && <><input type="hidden" name="process_id" value={plannedEvent.process_id} /><p className="mf-reference-note">执行版本 {detail?.route?.snapshot.version_label} / {plannedEvent.name}<br />{plannedEvent.basis}</p></>}{isInspection && <><CalibrationField key={eventEquipment} equipmentId={eventEquipment} required={!!plannedEvent?.calibration_required} /><label>检验类别<select name="inspection_scope" required disabled={!!plannedEvent} defaultValue={plannedEvent?.inspection_scope || ''}><option value="" disabled>选择本次检验适用范围</option>{Object.entries(scopeLabel).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label>{plannedEvent && <input type="hidden" name="inspection_scope" value={plannedEvent.inspection_scope || ''} />}<p className="mf-muted">抽样、型式和研发试验仅记录本次样品结果，不代表整批产品逐件合格。</p><label>检验结论<select name="result"><option value="pass">通过</option><option value="fail">不合格</option></select></label><fieldset><legend>测量记录（填写时需提供完整数值与单位）</legend><div className="mf-form-grid"><label>测量值<input type="number" step="any" name="measured" required={!!plannedEvent?.measurement} /></label><label>单位<input name="unit" maxLength={30} readOnly={!!plannedEvent} defaultValue={plannedEvent?.measurement?.unit || ''} /></label><label>下限<input type="number" step="any" name="lower" readOnly={!!plannedEvent} defaultValue={plannedEvent?.measurement?.lower} /></label><label>上限<input type="number" step="any" name="upper" readOnly={!!plannedEvent} defaultValue={plannedEvent?.measurement?.upper} /></label></div></fieldset></>}<label>记录与证据<textarea name="evidence" required minLength={4} maxLength={4000} rows={3} placeholder="记录操作、测试条件、结果及报告编号" /></label><button className="mf-primary" disabled={busy}>{busy ? '保存中…' : '保存过程记录'}</button></form>}
      {modal === 'issue' && activeIssue && <form onSubmit={saveIssue}><p>{activeIssue.title} / {activeIssue.unit_id}</p><div className="mf-care-review"><strong>检验历史与原始证据</strong>{issueDetail?.events.filter(e => { const failed = issueDetail.events.find(f => f.id === activeIssue.event_id); return e.id >= activeIssue.event_id && e.payload.kind === 'inspection' && e.payload.title === failed?.payload.title && e.payload.equipment_id === failed?.payload.equipment_id && e.payload.process_id === failed?.payload.process_id && e.payload.inspection_scope === failed?.payload.inspection_scope }).map(e => <div key={e.id}><p>{e.id === activeIssue.event_id ? '原始不合格' : '后续检验'} / {date(e.payload.occurred_at || e.created_at)}<br />{e.payload.result === 'pass' ? '通过' : '不合格'} · {e.payload.equipment_id}</p><p>{e.payload.evidence}</p>{e.payload.rework_reference && <p className="mf-muted"><Link to={'/manufacturing?section=reworks&rework=' + e.payload.rework_reference.case_id}>返工计划 #{e.payload.rework_reference.case_id} / {e.payload.rework_reference.step_id}</Link>{e.payload.rework_reference.review_after_event && <span> / 平台计划核验晚于实际作业时间，需核对历史授权依据。</span>}</p>}{e.payload.lab_reference && <p className="mf-muted"><Link to={'/manufacturing?section=laboratory&lab_task=' + e.payload.lab_reference.task_id}>实验室任务 #{e.payload.lab_reference.task_id} / 样品 {e.payload.lab_reference.sample_id}</Link></p>}{e.payload.route_reference?.first_article_references?.map(g => <p className="mf-muted" key={g.gate_id}><Link to={'/manufacturing?section=firstArticles&first_article=' + g.gate_id}>首件范围核验 #{g.gate_id}</Link>{g.review_after_event && <span> / 平台核验晚于作业，需核对历史执行依据。</span>}</p>)}<CalibrationEvidence event={e} />{e.payload.measured !== null && <small>{e.payload.measured} {e.payload.unit} / 范围 {e.payload.lower}～{e.payload.upper}</small>}</div>)}</div><label>负责人<input name="owner" required defaultValue={activeIssue.owner || user?.displayName} maxLength={80} /></label><label>{activeIssue.status === 'open' ? '调查计划与处置' : '核验证据'}<textarea name="evidence" required minLength={4} maxLength={4000} rows={4} /></label>{activeIssue.status !== 'open' && <p className="mf-muted">需已有同一项目、设备与工序的通过复检；全部异常核验后档案进入复核完成状态。</p>}<button className="mf-primary" disabled={busy}>{busy ? '保存中…' : activeIssue.status === 'open' ? '开始调查' : '完成复检核验'}</button></form>}
    </dialog>}
  </div>
}
