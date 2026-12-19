import './WmsDashboard.css'
import OperationsBrief from '../../components/experience/OperationsBrief'
import { wmsInsights } from '../../components/experience/insightRules'
import { lazy, Suspense, useId } from 'react'
import SuiteHeader from '../../components/experience/SuiteHeader'
const OperationsExperience = lazy(() => import('../../components/experience/OperationsExperience'))
import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { Card, Typography, Spin, Empty, Segmented, Alert, Button } from 'antd'
import { wmsDashboardApi } from '../../api/modules'

const { Text } = Typography

interface WarehouseStat { id: number; name: string; value: number; quantity: number }
interface CategoryStat { unit: string; category: string; value: number; quantity: number }
interface Overview {
  quantityByUnit: { unit: string; quantity: number }[]; unpricedPositions: number; outsideWarehousePositions: number; orphanProductPositions: number; basis: string;
  totalValue: number; totalQuantity: number; warehouseCount: number; productCount: number
  warehouses: WarehouseStat[]
  categories: CategoryStat[]
  lowStockCount: number; highStockCount: number
  monthlyScrapValue: number; monthlyLossValue: number
}
interface WarehouseSeries { warehouseId: number; data: number[] }
interface MonthlyData {
  months: string[]
  warehouses: { id: number; name: string }[]
  inboundTotal: number[]
  outboundTotal: number[]
  inboundByWarehouse: WarehouseSeries[]
  outboundByWarehouse: WarehouseSeries[]
}

// Refined CVD-safe industrial palette harmonized with Huiming forest green
const CAT_COLORS = ['#0B8573', '#D97236', '#2B6CB0', '#C68B1B', '#7B5EA7', '#1E7A50', '#C84B58', '#4F6D7A']

const fmtMoney = (v: number) =>
  v >= 10000 ? `¥${(v / 10000).toFixed(1)}万` : `¥${v.toFixed(0)}`
const fmtMonth = (m: string) => `${Number(m.slice(5, 7))}月`

function StatTile({ label, value, sub, onClick }: { label: string; value: string; sub?: string; onClick?: () => void }) {
  const Surface = onClick ? 'button' : 'div'
  return (
    <Surface
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={`hm-wms-tile${onClick ? ' hm-wms-tile--interactive' : ''}`}
    >
      <div className="hm-wms-tile-label">
        <span>{label}</span>
        {onClick && <span className="hm-wms-tile-arrow" aria-hidden="true">↗</span>}
      </div>
      <div className="hm-wms-tile-value">{value}</div>
      {sub && <div className="hm-wms-tile-sub">{sub}</div>}
    </Surface>
  )
}

function WarehouseBarChart({ data, colorFor, onOpen }: { data: WarehouseStat[]; colorFor: (id: number) => string; onOpen: (id: number) => void }) {
  const [hover, setHover] = useState<number | null>(null)
  const max = Math.max(1, ...data.map(d => d.value))
  return (
    <div>
      {data.map((w, i) => {
        const pct = (w.value / max) * 100
        const color = colorFor(w.id)
        return (
          <button
            type="button"
            aria-label={`查看仓库：${w.name}`}
            onClick={() => onOpen(w.id)}
            key={w.id}
            className="hm-wh-bar-row"
            onMouseEnter={() => setHover(i)}
            onMouseLeave={() => setHover(null)}
          >
            <div style={{ width: 88, fontSize: 12, color: '#475c51', textAlign: 'right', flexShrink: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontWeight: hover === i ? 600 : 400 }}>
              {w.name}
            </div>
            <div style={{ flex: 1, position: 'relative', height: 20, background: '#edf3ef', borderRadius: 6, overflow: 'hidden' }}>
              <div style={{
                position: 'absolute', left: 0, top: 0, bottom: 0,
                width: `${Math.max(pct, w.value > 0 ? 1.8 : 0)}%`,
                background: color, borderRadius: 6,
                transition: 'width 0.35s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.18s ease',
                opacity: hover === null || hover === i ? 1 : 0.45,
              }} />
            </div>
            <div style={{ width: 86, fontSize: 12, fontWeight: 600, color: '#14362c', fontVariantNumeric: 'tabular-nums', textAlign: 'right', flexShrink: 0 }}>
              {fmtMoney(w.value)}
            </div>
          </button>
        )
      })}
    </div>
  )
}

function CategoryDonut({ data, unit }: { data: CategoryStat[]; unit: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const total = data.reduce((a, c) => a + c.quantity, 0)
  if (total === 0) return <Empty description="暂无库存数据" image={Empty.PRESENTED_IMAGE_SIMPLE} />

  const size = 168, cx = size / 2, cy = size / 2, rOuter = 78, rInner = 48
  const gapDeg = 1.6
  const arcs = data.map((c, i) => {
    const frac = c.quantity / total
    const sweep = frac * 360 - (frac > 0 ? gapDeg : 0)
    const start = -90 + data.slice(0, i).reduce((sum, item) => sum + item.quantity / total * 360, 0)
    const end = start + Math.max(sweep, 0)
    const toXY = (deg: number, r: number) => {
      const rad = (deg * Math.PI) / 180
      return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)]
    }
    const [x1o, y1o] = toXY(start, rOuter)
    const [x2o, y2o] = toXY(end, rOuter)
    const [x1i, y1i] = toXY(end, rInner)
    const [x2i, y2i] = toXY(start, rInner)
    const large = end - start > 180 ? 1 : 0
    const path = [
      `M ${x1o} ${y1o}`,
      `A ${rOuter} ${rOuter} 0 ${large} 1 ${x2o} ${y2o}`,
      `L ${x1i} ${y1i}`,
      `A ${rInner} ${rInner} 0 ${large} 0 ${x2i} ${y2i}`,
      'Z',
    ].join(' ')
    return { path, color: CAT_COLORS[i % CAT_COLORS.length], frac }
  })

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 20, flexWrap: 'wrap' }}>
      <div style={{ position: 'relative', flexShrink: 0 }}>
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
          {arcs.map((a, i) => (
            <path key={i} d={a.path} fill={a.color}
              opacity={hover === null || hover === i ? 1 : 0.38}
              onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}
              style={{ transition: 'opacity 0.16s ease', cursor: 'default' }} />
          ))}
          <text x={cx} y={cy - 3} textAnchor="middle" fontSize={18} fontWeight={700} fill="#14362c">
            {hover !== null ? `${(arcs[hover].frac * 100).toFixed(0)}%` : total}
          </text>
          <text x={cx} y={cy + 14} textAnchor="middle" fontSize={10.5} fill="#72857a">
            {hover !== null ? data[hover].category : unit + '合计'}
          </text>
        </svg>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 7, minWidth: 140, flex: 1 }}>
        {data.map((c, i) => (
          <div key={c.category} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, opacity: hover === null || hover === i ? 1 : 0.48, transition: 'opacity 0.15s ease' }}
            onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <span style={{ width: 9, height: 9, borderRadius: 3, background: CAT_COLORS[i % CAT_COLORS.length], flexShrink: 0 }} />
            <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: '#294439' }}>{c.category}</span>
            <span style={{ fontVariantNumeric: 'tabular-nums', fontWeight: 600, color: '#14362c' }}>{c.quantity}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

function TrendLine({ months, values, color, label }: { months: string[]; values: number[]; color: string; label: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const gradientId = useId()
  if (!months.length || !values.length) return <Empty description="所选范围暂无记录" image={Empty.PRESENTED_IMAGE_SIMPLE} />
  const w = 560, h = 140, padL = 8, padR = 8, padT = 16, padB = 22
  const innerW = w - padL - padR
  const max = Math.max(1, ...values)
  const stepX = innerW / Math.max(1, values.length - 1)
  const y = (v: number) => padT + (1 - v / max) * (h - padT - padB)
  const points = values.map((v, i) => [padL + i * stepX, y(v)] as const)
  const linePath = points.map((p, i) => `${i === 0 ? 'M' : 'L'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ')
  const areaPath = `${linePath} L${points[points.length - 1][0].toFixed(1)},${h - padB} L${points[0][0].toFixed(1)},${h - padB} Z`

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 8, marginBottom: 4, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
          <span style={{ width: 8, height: 8, borderRadius: '50%', background: color, display: 'inline-block' }} />
          <Text style={{ fontSize: 13, fontWeight: 600, color: '#16362c' }}>{label}</Text>
        </div>
        <Text style={{ fontSize: 11, color: '#788a80', fontVariantNumeric: 'tabular-nums' }}>近 {months.length} 个月合计 {values.reduce((a, b) => a + b, 0)} 原数量（跨单位）</Text>
      </div>
      <svg viewBox={`0 0 ${w} ${h}`} style={{ width: '100%', height: 150, overflow: 'visible' }}>
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity={0.24} />
            <stop offset="100%" stopColor={color} stopOpacity={0.01} />
          </linearGradient>
        </defs>
        {[0.25, 0.5, 0.75, 1].map(f => (
          <line key={f} x1={padL} x2={w - padR} y1={padT + f * (h - padT - padB)} y2={padT + f * (h - padT - padB)}
            stroke="#e4ebe6" strokeWidth={1} strokeDasharray={f === 1 ? undefined : '3,3'} />
        ))}
        <path d={areaPath} fill={`url(#${gradientId})`} />
        <path d={linePath} fill="none" stroke={color} strokeWidth={2.2} strokeLinejoin="round" strokeLinecap="round" />
        {points.map((p, i) => (
          <g key={i}>
            <rect x={p[0] - stepX / 2} y={padT} width={stepX} height={h - padT - padB}
              fill="transparent"
              onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} />
            {(hover === i || i === points.length - 1) && (
              <>
                <circle cx={p[0]} cy={p[1]} r={6} fill={color} opacity={0.18} />
                <circle cx={p[0]} cy={p[1]} r={3.5} fill="#ffffff" stroke={color} strokeWidth={2} />
              </>
            )}
            <text x={p[0]} y={h - 6} fontSize={10} fill={hover === i ? '#14362c' : '#7b8c82'} fontWeight={hover === i ? 600 : 400} textAnchor="middle">{fmtMonth(months[i])}</text>
          </g>
        ))}
        {hover !== null && (
          <g>
            <line x1={points[hover][0]} x2={points[hover][0]} y1={padT} y2={h - padB} stroke={color} strokeWidth={1} strokeDasharray="3,3" opacity={0.7} />
          </g>
        )}
      </svg>
      {hover !== null && (
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '3px 10px', borderRadius: 6, background: '#f2f7f4', fontSize: 12, color: '#475c51', marginTop: -2 }}>
          <span>{months[hover]}</span>
          <strong style={{ color: '#14362c', fontVariantNumeric: 'tabular-nums' }}>{values[hover]}</strong>
          <span style={{ fontSize: 11, color: '#788a80' }}>原数量（跨单位）</span>
        </div>
      )}
    </div>
  )
}

function BreakdownTable({ title, months, warehouses, series, colorFor }: {
  title: string; months: string[]; warehouses: { id: number; name: string }[]; series: WarehouseSeries[]
  colorFor: (id: number) => string
}) {
  const seriesMap = Object.fromEntries(series.map(s => [s.warehouseId, s.data]))
  return (
    <div>
      {title && <Text style={{ fontSize: 13, fontWeight: 600, display: 'block', marginBottom: 8 }}>{title}</Text>}
      <div style={{ overflowX: 'auto' }}>
        <table className="hm-breakdown-table">
          <thead>
            <tr>
              <th style={{ textAlign: 'left' }}>仓库</th>
              {months.map(m => (
                <th key={m} style={{ textAlign: 'right' }}>
                  {fmtMonth(m)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {warehouses.map((w) => (
              <tr key={w.id}>
                <td style={{ whiteSpace: 'nowrap', color: '#244136', fontWeight: 500 }}>
                  <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 2.5, background: colorFor(w.id), marginRight: 7 }} />
                  {w.name}
                </td>
                {(seriesMap[w.id] || months.map(() => 0)).map((v, mi) => (
                  <td key={mi} style={{ textAlign: 'right', color: v > 0 ? '#14362c' : '#b7c3bc', fontWeight: v > 0 ? 500 : 400 }}>
                    {v}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default function WmsDashboard() {
  const navigate = useNavigate()
  const [overview, setOverview] = useState<Overview | null>(null)
  const [monthly, setMonthly] = useState<MonthlyData | null>(null)
  const [loading, setLoading] = useState(true)
  const [monthsLoading, setMonthsLoading] = useState(false)
  const [rangeMonths, setRangeMonths] = useState(6)
  const [selectedUnit, setSelectedUnit] = useState('')

  const [failed, setFailed] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [readAt, setReadAt] = useState<string>()
  const request = useRef({ revision: 0 })
  useEffect(() => {
    let active = true
    const pending = request.current
    Promise.all([wmsDashboardApi.overview(), wmsDashboardApi.monthly(6)])
      .then(([oRes, mRes]) => { if (active) { setOverview(oRes.data); setMonthly(mRes.data); setReadAt(new Date().toISOString()) } })
      .catch(() => { if (active) setFailed(true) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false; pending.revision++ }
  }, [refresh])

  const onRangeChange = (v: number) => {
    const revision = ++request.current.revision
    setRangeMonths(v)
    setMonthsLoading(true)
    wmsDashboardApi.monthly(v).then(res => { if (request.current.revision === revision) setMonthly(res.data) })
      .catch(() => { if (request.current.revision === revision) { setMonthly(null); setFailed(true) } })
      .finally(() => { if (request.current.revision === revision) setMonthsLoading(false) })
  }

  if (loading || failed || !overview || !monthly) {
    return <div className="hm-wms-dashboard"><SuiteHeader system="WMS" />{loading ? <Spin><div style={{ height: 160 }} /></Spin> : <Alert type="error" title="仓储数据暂时无法读取" description="重新读取后再查看业务指标，场景与资料仍可浏览。" action={<Button onClick={() => { request.current.revision++; setOverview(null); setMonthly(null); setFailed(false); setLoading(true); setRangeMonths(6); setRefresh(v => v + 1) }}>重新读取</Button>} />}<Suspense fallback={<p>正在加载场景与资料…</p>}><OperationsExperience system="WMS" /></Suspense></div>
  }

  const thisMonthIn = monthly.inboundTotal[monthly.inboundTotal.length - 1] || 0
  const thisMonthOut = monthly.outboundTotal[monthly.outboundTotal.length - 1] || 0
  const units = overview.quantityByUnit || []
  const currentUnit = units.some(u => u.unit === selectedUnit) ? selectedUnit : units.find(u => u.quantity > 0)?.unit || units[0]?.unit || '未登记单位'
  const rankedWarehouses = [...overview.warehouses].sort((a, b) => b.value - a.value)

  // stable id -> color mapping (fixed by backend sort_order), so the same warehouse
  // keeps the same color across the ranked bar chart and both breakdown tables
  const colorIndex = Object.fromEntries(monthly.warehouses.map((w, i) => [w.id, i]))
  const colorFor = (id: number) => CAT_COLORS[(colorIndex[id] ?? 0) % CAT_COLORS.length]

  return (
    <div className="hm-wms-dashboard">
      <SuiteHeader system="WMS" />
      <div className="hm-live-section-label">业务数据 · 当前仓储记录</div>

      <OperationsBrief items={wmsInsights({ ...overview })} readAt={readAt} onRefresh={() => { request.current.revision++; setLoading(true); setMonthsLoading(false); setRangeMonths(6); setRefresh(v => v + 1) }} />
      <div className="hm-wms-kpis">
        <StatTile label="已知单价库存估值" value={fmtMoney(overview.totalValue)} sub={`启用仓库 · 缺价 ${overview.unpricedPositions} 条库存记录`} />
        <StatTile label="物料种类" value={String(overview.productCount)} />
        <StatTile label="仓库数量" value={String(overview.warehouseCount)} />
        <StatTile label="本月入库量" value={String(thisMonthIn)} sub="原数量合计 · 跨单位" />
        <StatTile label="本月出库量" value={String(thisMonthOut)} sub="原数量合计 · 跨单位" />
        <StatTile
          label="本月报废/损耗已知金额"
          value={fmtMoney(overview.monthlyScrapValue + overview.monthlyLossValue)}
          sub={`报废 ${fmtMoney(overview.monthlyScrapValue)} · 损耗 ${fmtMoney(overview.monthlyLossValue)}`}
          onClick={() => navigate('/wms/writeoff')}
        />
      </div>

      <section className="hm-stock-basis" aria-label="库存统计口径"><div><strong>库存账，按原单位查看</strong><p>{overview.basis}</p></div><div>{units.filter(u => u.quantity !== 0).map(u => <span key={u.unit}><b>{u.quantity.toLocaleString()}</b> {u.unit}</span>)}</div><small>未计入启用仓库范围 {overview.outsideWarehousePositions} 条库存记录；物料关联待核查 {overview.orphanProductPositions} 条。月度流水按北京时间自然月统计，报废/损耗按全部已确认单据单独统计。</small></section>
      <div style={{ display: 'flex', gap: 16, marginBottom: 16, flexWrap: 'wrap' }}>
        <Card size="small" title="各仓库已知单价估值" style={{ flex: '1 1 380px' }}>
          {rankedWarehouses.every(w => w.value === 0) && rankedWarehouses.every(w => w.quantity === 0) ? (
            <Empty description="暂无库存数据" image={Empty.PRESENTED_IMAGE_SIMPLE} />
          ) : (
            <WarehouseBarChart data={rankedWarehouses} colorFor={colorFor} onOpen={id => navigate(`/wms/inventory?warehouse_id=${id}`)} />
          )}
        </Card>

        <Card size="small" title="物料类别构成" style={{ flex: '1 1 320px' }}>
          <label className="hm-stock-unit">数量单位<select aria-label="类别统计单位" value={currentUnit} onChange={e => setSelectedUnit(e.target.value)}>{units.map(u => <option key={u.unit}>{u.unit}</option>)}</select></label>
          {currentUnit === '未登记单位' ? <Empty description="未登记单位，暂不计算类别占比" image={Empty.PRESENTED_IMAGE_SIMPLE} /> : <CategoryDonut key={currentUnit} unit={currentUnit} data={overview.categories.filter(c => c.quantity > 0 && c.unit === currentUnit)} />}
          <p style={{ fontSize: 11, color: '#78897e', marginBottom: 0, marginTop: 12 }}>按所选原单位展示启用仓库中数量大于 0 的类别</p>
        </Card>

        <Card
          size="small"
          title="入库 / 出库趋势"
          extra={
            <Segmented
              size="small"
              value={rangeMonths}
              onChange={v => onRangeChange(v as number)}
              options={[
                { label: '近3月', value: 3 },
                { label: '近6月', value: 6 },
                { label: '近12月', value: 12 },
              ]}
            />
          }
          style={{ flex: '1 1 420px' }}
        >
          <Spin spinning={monthsLoading}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
              {monthsLoading ? <div style={{ height: 280 }} /> : <>
              <TrendLine months={monthly.months} values={monthly.inboundTotal} color={CAT_COLORS[0]} label="入库总量" />
              <TrendLine months={monthly.months} values={monthly.outboundTotal} color={CAT_COLORS[1]} label="出库总量" />
              </>}
            </div>
          </Spin>
        </Card>
      </div>

      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', visibility: monthsLoading ? 'hidden' : 'visible' }}>
        <Card size="small" title="各仓库每月入库量明细" style={{ flex: '1 1 420px' }}>
          <BreakdownTable title="" months={monthly.months} warehouses={monthly.warehouses} series={monthly.inboundByWarehouse} colorFor={colorFor} />
        </Card>
        <Card size="small" title="各仓库每月出库量明细" style={{ flex: '1 1 420px' }}>
          <BreakdownTable title="" months={monthly.months} warehouses={monthly.warehouses} series={monthly.outboundByWarehouse} colorFor={colorFor} />
        </Card>
      </div>
      <Suspense fallback={<p>正在加载场景与资料…</p>}><OperationsExperience system="WMS" /></Suspense>
    </div>
  )
}
