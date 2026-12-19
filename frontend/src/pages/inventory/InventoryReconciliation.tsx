import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Alert, Button, Empty, Input, Modal, Pagination, Select, Spin, Tag } from 'antd'
import { Link } from 'react-router-dom'
import client from '../../api/client'
import { issueError } from '../production/issueAmounts'
import { ledgerQuantity, candidateDifference as difference } from './ledgerDisplay'
import './InventoryReconciliation.css'

const StockBridge=lazy(()=>import('./StockBridge'))

type ErpPosition = { id: number; name: string | null; model: string | null; unit: string | null; warehouse: string | null; warehouse_code: string | null; bin: string | null; on_hand: string | null; available: string | null; frozen: string | null; incoming: string | null; outgoing: string | null; modified_on: string | null }
type WmsPosition = { id: number; product_id: number; warehouse_id: number; warehouse: string | null; warehouse_active: boolean | null; quantity: string | null; updated_at: string | null }
type Row = { key: string; code: string | null; name: string | null; state: string; unit: string | null; erp_unit: string | null; wms_unit: string | null; erp_on_hand: string | null; wms_quantity: string | null; candidate_difference: string | null; fingerprint: string; problems: string[]; notes: string[]; erp: ErpPosition[]; wms_products: { id: number; sku: string; name: string; unit: string | null }[]; wms: WmsPosition[] }
type Report = { items: Row[]; total: number; page: number; page_size: number; counts: Record<string, number>; matched_code_groups: number; source_totals: { erp_positions: number; wms_products: number; wms_positions: number }; scope_records: Report['source_totals']; source_fingerprint: string; basis: string; keyword_scope: string; read_started_at: string; read_finished_at: string }
const labels: Record<string, string> = { all: '全部', unknown: '依据待核', erp_only: '仅ERP登记', wms_only: '仅WMS登记', candidate_difference: '候选数量不同', candidate_equal: '候选数量相同' }
const time = (value: string) => new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })

export default function InventoryReconciliation() {
  const [open, setOpen] = useState(false)
  const [bridge,setBridge]=useState(false)
  return <>
    <div className="reconciliation-entry"><div><span>ERP / WMS</span><strong>库存联动与对账</strong><p>集中处理待接收与差异，再核对物料、仓库和数量依据。</p></div><div className="bridge-actions"><Button type="primary" onClick={()=>setBridge(true)}>库存联动</Button><Button onClick={() => setOpen(true)}>打开对照工作台</Button></div></div>
    {bridge&&<Suspense fallback={null}><StockBridge onClose={()=>setBridge(false)}/></Suspense>}
    {open && <ReconciliationModal onClose={() => setOpen(false)} />}
  </>
}

function ReconciliationModal({ onClose }: { onClose: () => void }) {
  const [read, setRead] = useState<{ key: string; report: Report | null; error: string }>({ key: '', report: null, error: '' })
  const [input, setInput] = useState('')
  const [keyword, setKeyword] = useState('')
  const [category, setCategory] = useState('all')
  const [page, setPage] = useState(1)
  const [attempt, setAttempt] = useState(0)
  const [selected, setSelected] = useState<{ key: string; version: string } | null>(null)
  const generation = useRef(0)
  const readKey = JSON.stringify([keyword, category, page, attempt])
  const report = read.key === readKey ? read.report : null
  const error = read.key === readKey ? read.error : ''
  useEffect(() => {
    const requests = generation
    const current = ++requests.current
    const controller = new AbortController()
    client.get<Report>('/api/inventory/reconciliation', { params: { keyword, category, page, page_size: 25 }, signal: controller.signal, timeout: 15000, quietConnectionErrors: true })
      .then(r => { if (!controller.signal.aborted && requests.current === current) setRead({ key: readKey, report: r.data, error: '' }) })
      .catch(e => { if (!controller.signal.aborted && requests.current === current) setRead({ key: readKey, report: null, error: issueError(e.response?.data?.detail, '两账簿暂时无法读取，请重读；旧对照已隐藏') }) })
    return () => { controller.abort(); requests.current++ }
  }, [keyword, category, page, readKey])
  const detail = report && selected?.version === report.source_fingerprint ? report.items.find(r => r.key === selected.key) : undefined
  const search = () => { setKeyword(input.trim()); setPage(1); setAttempt(v => v + 1) }
  return <Modal open title="库存对账准备" width={1100} footer={null} onCancel={onClose} maskClosable={false} className="reconciliation-modal">
    <div className="reconciliation"><header><div><span>两账簿 · 原记录 · 候选对照</span><h2>先看清范围，再确认对应</h2></div><Button onClick={() => setAttempt(v => v + 1)}>重新读取</Button></header>
      <form className="reconciliation-search" onSubmit={e => { e.preventDefault(); search() }}><Input aria-label="对照料号或名称" maxLength={100} placeholder="料号、名称、型号或ERP仓库/库位" value={input} onChange={e => setInput(e.target.value)} allowClear /><Select aria-label="对照分类" value={category} options={Object.entries(labels).map(([value, label]) => ({ value, label }))} onChange={v => { setCategory(v); setPage(1) }} /><Button htmlType="submit" type="primary">查询</Button></form>
      {error ? <Alert type="error" title="当前对照未能读取" description={error} /> : !report ? <div className="reconciliation-loading"><Spin /><p>正在核对两账簿完整范围…</p></div> : <>
        <div className="reconciliation-stats"><div><span>原ERP库存位置</span><strong>{report.source_totals.erp_positions}</strong></div><div><span>原WMS品项 / 位置</span><strong>{report.source_totals.wms_products}<small> / {report.source_totals.wms_positions}</small></strong></div><div><span>当前查询同标识候选</span><strong>{report.matched_code_groups}</strong></div><div><span>单边登记 / 依据待核</span><strong>{(report.counts.unknown || 0) + (report.counts.erp_only || 0) + (report.counts.wms_only || 0)}</strong></div></div>
        <aside className="reconciliation-basis"><p>{report.basis}</p><small>{report.keyword_scope}</small><small>读取区间 {time(report.read_started_at)} ～ {time(report.read_finished_at)}（北京时间）</small></aside>
        <div className="reconciliation-scope">当前查询包含 ERP {report.scope_records.erp_positions} 位置 / WMS {report.scope_records.wms_products} 品项、{report.scope_records.wms_positions} 位置。单边登记表示尚未对应，不能据此判定缺货；数量相同也不等于已完成对账。</div>
        <div className="reconciliation-layout"><section className="reconciliation-list" aria-label="账簿对照记录">
          <Pagination current={report.page} total={report.total} pageSize={report.page_size} showSizeChanger={false} simple onChange={setPage} />
          <small className="reconciliation-count">当前分类共 {report.total} 条，逐页读取；不截掉末页原记录。</small>
          {report.items.map(row => <button key={row.key} className={detail?.key === row.key ? 'selected' : ''} onClick={() => setSelected({ key: row.key, version: report.source_fingerprint })}><div><b>{row.code || '原料号未登记'}</b><Tag color={row.state === 'unknown' || row.state === 'candidate_difference' ? 'warning' : 'default'}>{labels[row.state]}</Tag></div><p>{row.name || '原品项档案待核'}</p><small>ERP {row.erp.length} 位置 · WMS {row.wms_products.length} 品项 / {row.wms.length} 位置</small><div className="reconciliation-balances"><span>ERP现有合计 <strong>{row.erp.length ? ledgerQuantity(row.erp_on_hand) : '未对应'} <small>{row.erp_unit}</small></strong></span><span>WMS候选合计 <strong>{row.wms.length ? ledgerQuantity(row.wms_quantity) : row.wms_products.length ? '无位置记录' : '未对应'} <small>{row.wms_unit}</small></strong></span><span>候选差 <strong>{difference(row.candidate_difference)}</strong></span></div></button>)}
          {!report.items.length && <Empty description="当前条件没有对照记录，请调整查询范围" />}
        </section><section className="reconciliation-detail" aria-label="原库存依据">{detail ? <>
          <header><div><h3>{detail.code || '未登记料号'}</h3><p>{detail.name || '档案待核'} · ERP单位 {detail.erp_unit || '待核实'} / WMS单位 {detail.wms_unit || '待核实'}</p></div><Tag>对应关系待确认</Tag></header>
          {detail.problems.length > 0 && <Alert type="warning" title="依据待核" description={detail.problems.join('；')} />}
          {detail.notes.map(note => <p className="reconciliation-note" key={note}>{note}</p>)}
          <h4>ERP 原库存位置</h4>{detail.erp.map(position => <article key={position.id}><strong>库存 #{position.id} · {position.warehouse || position.warehouse_code || '仓库未登记'} / {position.bin || '库位未登记'}</strong><p>现有 {ledgerQuantity(position.on_hand)} · 可用 {ledgerQuantity(position.available)} · 冻结 {ledgerQuantity(position.frozen)} {position.unit || '单位待核'}</p><small>待入 {ledgerQuantity(position.incoming)} · 待出 {ledgerQuantity(position.outgoing)} · 原修改日期 {position.modified_on || '未登记'}</small></article>)}{!detail.erp.length && <p>该对照项没有对应的ERP库存记录，未补成零。</p>}
          <h4>WMS 原品项及库存</h4>{detail.wms_products.map(p => <p key={p.id}>品项 #{p.id} · {p.name} · {p.sku || '料号未登记'} · {p.unit || '单位待核'}</p>)}{detail.wms.map(position => <article key={position.id}><strong>库存 #{position.id} · {position.warehouse || `仓库关联待核 #${position.warehouse_id}`}</strong><p>原品项 #{position.product_id} · 数量 {ledgerQuantity(position.quantity)}{position.warehouse_active === false && ' · 原仓库已停用'}</p><small>原更新时间 {position.updated_at ? time(position.updated_at) : '未登记'}</small></article>)}{!detail.wms.length && <p>没有WMS库存位置记录，未补成零。</p>}
          {detail.code && <div className="reconciliation-links"><Link to={`/inventory/current?keyword=${encodeURIComponent(detail.code)}`} target="_blank" rel="noopener noreferrer">打开ERP原台账</Link><Link to={`/wms/inventory?search=${encodeURIComponent(detail.code)}`} target="_blank" rel="noopener noreferrer">打开WMS原台账</Link></div>}
        </> : <Empty description="选择一条对照记录，查看各位置的原数量与依据" />}</section></div>
      </>}
    </div>
  </Modal>
}
