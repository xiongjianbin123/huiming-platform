import { useEffect, useState } from 'react'
import { Alert, Button, Empty, Input, Modal, Segmented, Spin, Tag } from 'antd'
import { ReloadOutlined, SearchOutlined, ArrowRightOutlined } from '@ant-design/icons'
import client from '../../api/client'
import './BomCheckModal.css'
type Check = 'sufficient' | 'shortage' | 'unknown'
type Row = { id: number; usage: string | null; loss_percent: string | null; required: string | null; start_date: string | null; end_date: string | null }
type Item = { key: string; code: string; name: string; unit: string; required: string | null; available: string | null; shortfall: string | null; check: Check; rows: Row[]; warnings: string[] }
type Report = { as_of: string; observed_at: string; basis: string; warnings: string[]; items: Item[]; counts: Record<Check, number>; order: { order_no: string; quantity: string | null } }
const stateNames = { sufficient: '账面满足', shortage: '存在缺口', unknown: '待核实' }
const colors = { sufficient: 'success', shortage: 'error', unknown: 'warning' }
const quantity = (value: string | null) => value === null ? '待核实' : value.includes('.') ? value.replace(/0+$/, '').replace(/\.$/, '') : value
export default function BomCheckModal({ orderId, productName, onClose }: { orderId: number; productName: string; onClose: () => void }) {
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    client.get<Report>(`/api/production-orders/${orderId}/bom-readiness`, { signal: controller.signal })
      .then(response => { if (!controller.signal.aborted) setReport(response.data) })
      .catch(() => { if (!controller.signal.aborted) setError(true) })
    return () => controller.abort()
  }, [orderId, attempt])
  const refresh = () => { setReport(null); setError(false); setAttempt(value => value + 1) }
  const items = report?.items.filter(item => (filter === 'all' || item.check === filter) && `${item.code} ${item.name}`.toLowerCase().includes(search.trim().toLowerCase())) ?? []
  return <Modal open onCancel={onClose} footer={null} width={1040} title="物料齐套分析" className="bom-readiness-modal">
    <section className="bom-readiness" aria-label="物料齐套分析">
      <header className="bom-readiness-hero"><div><span className="bom-readiness-eyebrow">MATERIAL READINESS · ERP</span><h2>{productName || '未登记产品名称'}</h2><p>{report ? report.order.order_no || '订单号未登记' : '订单读取中'}<span>订单数量 {report ? quantity(report.order.quantity) : '—'}</span></p></div><Button icon={<ReloadOutlined />} onClick={refresh} disabled={!report && !error}>重新核算</Button></header>
      {error ? <Alert type="error" showIcon title="核算读取失败" description="当前没有可用的核算结果，请重试。" action={<Button onClick={refresh}>重试</Button>} /> : !report ? <div className="bom-readiness-loading"><Spin tip="正在读取 BOM 与库存…"><div /></Spin></div> : <>
        <div className="bom-readiness-metrics"><div><span>物料组合</span><strong>{report.items.length}<small>项</small></strong><p>按料号与单位合并</p></div>{(['sufficient', 'shortage', 'unknown'] as Check[]).map(state => <button key={state} className={`is-${state}`} aria-pressed={filter === state} onClick={() => setFilter(filter === state ? 'all' : state)}><span>{stateNames[state]}</span><strong>{report.counts[state]}<small>项</small></strong><p>查看明细 <ArrowRightOutlined /></p></button>)}</div>
        <div className="bom-readiness-basis"><b>核算边界</b><p>{report.basis}。按 {report.as_of} 的 BOM 生效范围，读取当前库存；不代表历史库存或已预留库存。</p><small>读取时间 {new Date(report.observed_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })}（北京时间）</small></div>
        {report.warnings.length > 0 && <Alert type="warning" showIcon title="资料提示" description={<ul>{report.warnings.map(text => <li key={text}>{text}</li>)}</ul>} />}
        <div className="bom-readiness-tools"><Segmented value={filter} onChange={setFilter} options={[{ label: '全部', value: 'all' }, ...(['shortage', 'unknown', 'sufficient'] as Check[]).map(value => ({ label: stateNames[value], value }))]} /><Input allowClear prefix={<SearchOutlined />} placeholder="查找料号或物料名称" value={search} onChange={event => setSearch(event.target.value)} aria-label="查找料号或物料名称" /></div>
        <div className="bom-readiness-result" aria-live="polite">显示 {items.length} / {report.items.length} 项 · 数量按各自单位展示</div>
        {!items.length ? <Empty description={report.items.length ? '当前条件没有匹配物料' : '暂无可核算 BOM，不能判定齐套'} /> : <div className="bom-readiness-items">{items.map(item => <article key={item.key} className={`bom-readiness-item is-${item.check}`}>
          <div className="bom-readiness-identity"><div><code>{item.code || '料号待补充'}</code><h3>{item.name || '物料名称待补充'}</h3></div><Tag color={colors[item.check]}>{stateNames[item.check]}</Tag></div>
          <div className="bom-readiness-quantities">{[['合并需求', item.required], ['ERP 可用库存', item.available], ['缺口', item.shortfall]].map(([label, value]) => <div key={label}><span>{label}</span><strong>{quantity(value)} <small>{value !== null ? item.unit || '单位待补充' : ''}</small></strong></div>)}</div>
          {item.warnings.length > 0 && <p className="bom-readiness-warning">{item.warnings.join('；')}</p>}
          <details><summary>查看 {item.rows.length} 行 BOM 计算依据</summary><div className="bom-readiness-formula">需求 = 订单数量 × 单位用量 ×（1 + 损耗率 ÷ 100）；同料号同单位需求先合并，再比较库存。</div>{item.rows.map(row => <div className="bom-readiness-source" key={row.id}><b>BOM #{row.id}</b><span>用量 {quantity(row.usage)} · 损耗 {quantity(row.loss_percent)}{row.loss_percent === null ? '' : '%'}</span><span>行需求 {quantity(row.required)} {item.unit}</span><small>生效 {row.start_date || '未登记'} → {row.end_date || '未登记'}</small></div>)}</details>
        </article>)}</div>}
      </>}
    </section>
  </Modal>
}
