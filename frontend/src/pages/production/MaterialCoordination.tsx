import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Empty, Input, Modal, Segmented, Select, Spin, Tag } from 'antd'
import { ArrowDownOutlined, ArrowUpOutlined, ReloadOutlined, SearchOutlined } from '@ant-design/icons'
import { Link } from 'react-router-dom'
import client from '../../api/client'
import './MaterialCoordination.css'

type Quantity = string | null
type Check = 'sufficient' | 'shortage' | 'unknown'
type Scope = 'active' | 'waiting' | 'running'
type Position = { id: number; warehouse: string; bin: string; unit: string; available: Quantity }
type Material = { key: string; code: string; name: string; unit: string; required: Quantity; available: Quantity; shortfall: Quantity; scenario_remaining: Quantity; shared: boolean; check: Check; erp_positions: Position[]; demands: { order_id: number; order_no: string; required: Quantity }[]; wms: { match: string; products: { id: number; sku: string; name: string; unit: string; positions: { id: number; warehouse: string | null; active: boolean | null; quantity: number | null }[] }[] } }
type Order = { rank: number; scenario: 'kit' | 'shortage' | 'unknown'; warnings: string[]; order: { id: number; order_no: string; product_name: string; quantity: Quantity; status: string; planned_finish: string | null; planned_start: string | null }; demands: { key: string; code: string; unit: string; required: Quantity; before: Quantity; allocated: Quantity; scenario_shortfall: Quantity; warnings: string[] }[] }
type Report = { warnings: string[]; observed_at: string; as_of: string; basis: string; scenario_basis: string; order_count: number; excluded_count: number; priority: string; orders: Order[]; materials: Material[]; counts: Record<Check | 'shared' | 'kit', number> }
const names = { sufficient: '整单需求满足', shortage: '合并需求有缺口', unknown: '资料待核实' }
const colors = { sufficient: 'success', shortage: 'error', unknown: 'warning' }
const quantity = (value: Quantity) => value === null ? '待核实' : value.includes('.') ? value.replace(/0+$/, '').replace(/\.$/, '') : value

export default function MaterialCoordination({ onClose, onBom }: { onClose: () => void; onBom: (id: number, name: string) => void }) {
  const section = useRef<HTMLElement | null>(null)
  const orderNodes = useRef<Record<number, HTMLLIElement | null>>({})
  const restoreFocus = useRef<{ id: number; top: number } | null>(null)
  const [scope, setScope] = useState<Scope>('active')
  const [priority, setPriority] = useState<number[] | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [view, setView] = useState('materials')
  const [filter, setFilter] = useState('shared')
  const [search, setSearch] = useState('')
  const [visible, setVisible] = useState(!document.hidden)
  const [read, setRead] = useState<{ key: string; report?: Report; error?: string }>({ key: '' })
  const params = new URLSearchParams({ scope })
  priority?.forEach(id => params.append('order_id', String(id)))
  const destination = `/api/production-orders/material-coordination?${params}`
  const readKey = `${destination}:${attempt}`
  const report = visible && read.key === readKey ? read.report : undefined
  const error = visible && read.key === readKey ? read.error : undefined
  useEffect(() => {
    const visibility = () => { setVisible(!document.hidden); if (!document.hidden) setAttempt(value => value + 1) }
    document.addEventListener('visibilitychange', visibility)
    return () => document.removeEventListener('visibilitychange', visibility)
  }, [])
  useEffect(() => {
    if (!visible) return
    const controller = new AbortController()
    client.get<Report>(destination, { signal: controller.signal, timeout: 15000, quietConnectionErrors: true })
      .then(response => { if (!controller.signal.aborted) setRead({ key: readKey, report: response.data }) })
      .catch(error => {
        if (!controller.signal.aborted) {
          const detail = error.response?.data?.detail
          setRead({ key: readKey, error: typeof detail === 'string' ? detail : '当前无法读取订单与库存，核算结果已隐藏，请重新读取。' })
        }
      })
    return () => controller.abort()
  }, [destination, readKey, visible])
  useEffect(() => {
    const pending = restoreFocus.current
    if (report && pending) {
      if (section.current?.parentElement) section.current.parentElement.scrollTop = pending.top
      orderNodes.current[pending.id]?.focus({ preventScroll: true })
      restoreFocus.current = null
    }
  }, [report])
  const refresh = () => setAttempt(value => value + 1)
  const resetPriority = () => { setPriority(null); refresh() }
  const move = (index: number, step: number) => {
    if (!report) return
    const ids = report.orders.map(item => item.order.id)
    const target = index + step
    if (target < 0 || target >= ids.length) return
    restoreFocus.current = { id: ids[index], top: section.current?.parentElement?.scrollTop ?? 0 }
    ;[ids[index], ids[target]] = [ids[target], ids[index]]
    setPriority(ids)
  }
  const materials = report?.materials.filter(item => (filter === 'all' || filter === 'shared' && item.shared || filter === item.check) && `${item.code} ${item.name}`.toLowerCase().includes(search.trim().toLowerCase())) ?? []
  return <Modal open onCancel={onClose} footer={null} width={1120} title="订单物料协同" className="material-coordination-modal">
    <section ref={section} className="material-coordination" aria-label="订单物料协同">
      <header className="coordination-heading"><div><h2>让共享库存只计算一次</h2><p>整单需求汇总与优先顺序试算</p></div><Button icon={<ReloadOutlined />} onClick={refresh}>重新读取</Button></header>
      <div className="coordination-controls"><Select aria-label="订单范围" value={scope} onChange={value => { restoreFocus.current = null; setScope(value); setPriority(null) }} options={[{ value: 'active', label: '待生产与生产中' }, { value: 'waiting', label: '仅待生产' }, { value: 'running', label: '仅生产中' }]} /><Segmented aria-label="协同分析视图" value={view} onChange={setView} options={[{ value: 'materials', label: '共享物料' }, { value: 'priority', label: '优先顺序试算' }]} /></div>
      {!visible ? <Alert title="页面已隐藏，读取暂停" type="info" /> : error ? <Alert type="error" title="核算未完成" description={error} action={<Button onClick={resetPriority}>恢复计划顺序并重读</Button>} /> : !report ? <div className="coordination-loading" aria-live="polite"><Spin /><p>正在读取订单、BOM 与两系统库存…</p></div> : <>
        <div className="coordination-summary"><div><span>范围内订单</span><strong>{report.order_count}</strong><small>另有 {report.excluded_count} 张未进入范围</small></div><div><span>共享物料组合</span><strong>{report.counts.shared}</strong><small>同料号同单位，至少两张订单</small></div><div className="is-shortage"><span>合并需求缺口</span><strong>{report.counts.shortage}</strong><small>物料组合数，不合计不同单位</small></div><div className="is-unknown"><span>资料待核实</span><strong>{report.counts.unknown}</strong><small>物料组合数</small></div></div>
        <aside className="coordination-basis"><b>当前核算范围</b><p>{report.basis}</p><small>BOM 核算日期 {report.as_of} · 读取时间 {new Date(report.observed_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })}（北京时间）· 本页未核验 BOM 批准状态</small>{Boolean(report.warnings?.length) && <details className="coordination-source-notes"><summary>资料提示（{report.warnings.length}）</summary><ul>{report.warnings?.map(warning => <li key={warning}>{warning}</li>)}</ul></details>}</aside>
        {view === 'materials' ? <>
          <div className="coordination-tools"><Segmented aria-label="物料筛选" value={filter} onChange={setFilter} options={[{ label: '共享', value: 'shared' }, { label: '全部', value: 'all' }, { label: '缺口', value: 'shortage' }, { label: '待核实', value: 'unknown' }]} /><Input aria-label="查找协同物料" prefix={<SearchOutlined />} placeholder="料号或物料名称" value={search} onChange={e => setSearch(e.target.value)} allowClear /></div>
          <p className="coordination-result" aria-live="polite">显示 {materials.length} / {report.materials.length} 个物料组合</p>
          {!materials.length ? <Empty description={report.materials.length ? '当前筛选没有匹配物料，可查看全部或调整范围' : '当前范围没有可核算的有效 BOM，不能判定齐套'} /> : <div className="coordination-materials">{materials.map(item => <article key={item.key} className={`coordination-material is-${item.check}`}>
            <header><div><span>{item.code || '料号未登记'} · {item.demands.length} 张订单</span><h3>{item.name || '名称未登记'}</h3></div><Tag color={colors[item.check]}>{names[item.check]}</Tag></header>
            <div className="coordination-quantities">{[['合并整单需求', item.required], ['ERP 可用库存', item.available], ['合并缺口', item.shortfall]].map(([label, value]) => <div key={label}><span>{label}</span><strong>{quantity(value)} <small>{value !== null ? item.unit || '单位未登记' : ''}</small></strong></div>)}</div>
            <details><summary>查看订单贡献与库存依据</summary><div className="coordination-evidence"><div><h4>订单需求</h4>{item.demands.map(d => <p key={d.order_id}><span>{d.order_no || `订单 #${d.order_id}`}</span><b>{quantity(d.required)} {item.unit}</b></p>)}</div><div><h4>ERP 仓库与库位</h4>{item.erp_positions.length ? item.erp_positions.map(p => <p key={p.id}><span>{p.warehouse}{p.bin ? ` / ${p.bin}` : ''}</span><b>{quantity(p.available)} {p.unit}</b></p>) : <p>未找到库存来源</p>}</div></div>
              <div className="coordination-wms"><h4>WMS 独立对照</h4><p>{item.wms.match === 'missing' ? '尚未找到同料号候选。' : item.wms.match === 'ambiguous' ? '存在多个同料号候选，不能认定为同一物料。' : '同料号候选；正式物料映射仍需核对。'} WMS 数量不加入 ERP 库存。</p>{item.wms.products.map(p => <div key={p.id}><b>{p.sku} / {p.name}</b>{p.positions.length ? p.positions.map(s => <p key={s.id}>{s.warehouse || '仓库关联待核实'}{s.active === false ? '（已停用）' : ''}：{s.quantity === null ? '数量待核实' : `${s.quantity} ${p.unit || '单位未登记'}`}</p>) : <p>尚无库存位置记录</p>}</div>)}{item.code && <Link to={`/wms/inventory?search=${encodeURIComponent(item.code)}`} onClick={onClose}>到 WMS 核对库存</Link>}</div>
            </details>
          </article>)}</div>}
        </> : <>
          <div className="coordination-policy"><div><b>试算可满足 {report.counts.kit} / {report.order_count} 张订单</b><p>{report.scenario_basis}</p><small>默认按计划完成、计划开始、记录编号排序；缺失日期排后。</small></div><Button onClick={resetPriority} disabled={priority === null}>恢复计划顺序</Button></div>
          {!report.orders.length ? <Empty description="当前范围没有订单，可切换订单范围" /> : <ol className="coordination-orders">{report.orders.map((item, index) => <li key={item.order.id} tabIndex={-1} ref={node => { orderNodes.current[item.order.id] = node }} aria-label={item.order.order_no || `订单 #${item.order.id}`}><header><span className="coordination-rank">{item.rank}</span><div><h3>{item.order.order_no || `订单 #${item.order.id}`}</h3><p>{item.order.product_name || '产品名称未登记'} · {item.order.status} · {quantity(item.order.quantity)}</p><small>计划完成 {item.order.planned_finish || '未登记'} / 开始 {item.order.planned_start || '未登记'}</small></div><Tag color={item.scenario === 'kit' ? 'success' : item.scenario === 'shortage' ? 'error' : 'warning'}>{item.scenario === 'kit' ? '试算满足' : item.scenario === 'shortage' ? '试算缺料' : '资料待核实'}</Tag></header><div className="coordination-order-actions"><Button icon={<ArrowUpOutlined />} aria-label={`上移 ${item.order.order_no || `订单 #${item.order.id}`}`} disabled={index === 0} onClick={() => move(index, -1)}>上移</Button><Button icon={<ArrowDownOutlined />} aria-label={`下移 ${item.order.order_no || `订单 #${item.order.id}`}`} disabled={index === report.orders.length - 1} onClick={() => move(index, 1)}>下移</Button><Button onClick={() => onBom(item.order.id, item.order.product_name)}>单订单 BOM</Button></div><details><summary>查看 {item.demands.length} 项试算依据</summary>{item.warnings.length > 0 && <p className="coordination-note">{item.warnings.join('；')}</p>}{!item.demands.length ? <p>没有有效 BOM，不能判定满足。</p> : item.demands.map(d => <div className="coordination-allocation" key={d.key}><b>{d.code || '料号未登记'}</b><p>整单需求 {quantity(d.required)} {d.unit} · 试算前可用 {quantity(d.before)} {d.unit}</p><p>本单试算扣占 {quantity(d.allocated)} {d.unit} · 当前物料缺口 {quantity(d.scenario_shortfall)} {d.unit}</p>{d.warnings.length > 0 && <small>{d.warnings.join('；')}</small>}</div>)}</details></li>)}</ol>}
        </>}
      </>}
    </section>
  </Modal>
}
