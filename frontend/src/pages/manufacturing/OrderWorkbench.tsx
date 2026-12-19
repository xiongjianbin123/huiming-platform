import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { Catalog, OrderDetail } from '../../api/manufacturing'
import { getUser } from '../../api/wmsAuthStorage'
import RecordDialog from './RecordDialog'
import {useOrderDirectory} from './useOrderDirectory'
import OrderDirectoryPager from './OrderDirectoryPager'
import {createLatestReader} from './latestReader'
import type {ReadState} from './latestReader'
import { quantityText, submissionError, useSubmission } from './recordUtils'

const OrderExecution = lazy(() => import('./OrderExecution'))

export default function OrderWorkbench({ catalog, onOpenUnit }: { catalog: Catalog; onOpenUnit: (serial: string) => void }) {
  const [params, setParams] = useSearchParams()
  const selected = params.get('order')
  const query = params.get('orders_q') || ''
  const rawOffset = params.get('orders_offset') || '0'
  const offset = /^\d+$/.test(rawOffset) ? Number(rawOffset) : -1
  const [listRefresh, setListRefresh] = useState(0)
  const directory = useOrderDirectory(query, offset, listRefresh)
  const orders = directory?.data?.items || []
  const updateDirectory = (q: string, page: number) => setParams(previous => {
    const next = new URLSearchParams(previous)
    if (q) next.set('orders_q', q); else next.delete('orders_q')
    if (page) next.set('orders_offset', String(page)); else next.delete('orders_offset')
    return next
  })
  const [detailState, setDetailState] = useState<{id: string; state: ReadState<OrderDetail>} | null>(null)
  const currentState = detailState?.id === selected ? detailState.state : null
  const detail = currentState?.status === 'ready' ? currentState.value : null
  const detailError = currentState?.status === 'error' ? '该 ERP 订单无法读取，请重新读取。' : ''
  const [detailReader] = useState(() => createLatestReader<OrderDetail>())
  const [error, setError] = useState('')
  const [mapping, setMapping] = useState(false)
  const [busy, setBusy] = useState(false)
  const submit = useSubmission()
  useEffect(() => {
    setMapping(false)
    if (!selected || !/^\d+$/.test(selected)) return
    void detailReader.read(() => manufacturingApi.order(Number(selected)).then(r => r.data), state => setDetailState({id: selected, state}))
    return () => detailReader.cancel()
  }, [selected, detailReader])
  const reload = async () => {
    setListRefresh(value => value + 1)
    if (selected && /^\d+$/.test(selected)) await detailReader.read(
      () => manufacturingApi.order(Number(selected)).then(r => r.data),
      state => setDetailState({id: selected, state}),
    )
  }
  const confirm = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); if (!detail) return; setError(''); setBusy(true)
    const fields = new FormData(event.currentTarget)
    try {
      await manufacturingApi.confirmMapping(submit({ order_id: detail.id, source_fingerprint: detail.fingerprint, product_id: String(fields.get('product_id')), previous_id: detail.mapping?.id || 0, evidence: String(fields.get('evidence')) }))
      setMapping(false); await reload()
    } catch (cause) { setError(submissionError(cause, '对应关系保存失败，请重试。')) } finally { setBusy(false) }
  }
  const groups = detail?.bom.items.filter((item, index, items) => items.findIndex(other => other.code === item.code && other.unit === item.unit) === index) || []
  return <>
    <div className="mf-reference-note"><strong>ERP 订单与物料参考</strong><p>查看原始订单、BOM 与库存记录，关联实际产品档案。档案登记数量不代表完工数量；ERP 与 WMS 库存分别保留。</p></div>
    {detailError && <div role="alert" className="mf-error">{detailError} <button onClick={() => void reload()}>重新读取订单详情</button></div>}
    {error && <div role="alert" className="mf-error">{error} <button onClick={() => void reload()}>重新读取</button></div>}
    <form className="mf-toolbar" onSubmit={event => { event.preventDefault(); updateDirectory(String(new FormData(event.currentTarget).get('orders_q') || '').trim(), 0) }}><label><input key={query} name="orders_q" aria-label="查询ERP订单" defaultValue={query} maxLength={100} placeholder="搜索订单号、产品编码或名称" /></label><button className="mf-primary">查询订单</button><span className="mf-muted">{directory?.data ? `匹配 ${directory.data.total} 条 / 每页 25 条` : directory?.error ? '目录读取失败' : '正在读取订单目录…'}</span></form>
    {directory?.error && <p role="alert" className="mf-error">{directory.error} <button onClick={() => setListRefresh(value => value + 1)}>重新读取订单目录</button></p>}

    <div className="mf-order-layout"><section className="mf-panel mf-unit-list"><header><h2>生产订单</h2><button onClick={() => void reload()}>刷新</button></header>{orders.map(order => <button key={order.id} className={selected === String(order.id) ? 'selected' : ''} onClick={() => setParams(previous => { const next = new URLSearchParams(previous); next.set('order', String(order.id)); for (const key of ['execution_stage', 'execution_q', 'execution_offset']) next.delete(key); return next })}><strong>{order.order_no || `订单记录 #${order.id}`}</strong><small>{order.product_code || '编码未提供'} / {order.product_name || '名称未提供'}</small><span className="mf-badge neutral">{order.status || '状态未提供'}</span><small>计划 {quantityText(order.quantity)} / 已关联 {order.registered_units} 份档案</small></button>)}{directory?.data && !orders.length && <div className="mf-empty"><h3>没有匹配的订单记录</h3><p>可调整关键词或返回首页核对原始数据。</p><button onClick={() => updateDirectory('', 0)}>返回订单首页</button></div>}{directory?.data && <OrderDirectoryPager offset={offset} total={directory.data.total} count={orders.length} hasMore={directory.data.has_more} busy={false} onPage={page => updateDirectory(query, page)} />}</section>
    <section className="mf-panel mf-order-detail">{detail ? <><header><div><h2>{detail.order_no || `ERP 订单记录 #${detail.id}`}</h2><p>{detail.product_code} / {detail.product_name}</p></div><Link to="/production/orders" className="mf-text">打开 ERP 订单页面</Link></header><div className="mf-unit-meta"><span>记录状态 <strong>{detail.status || '未提供'}</strong></span><span>订单数量 <strong>{quantityText(detail.quantity)}</strong></span><span>已关联档案 <strong>{detail.units.length}</strong></span></div><div className="mf-order-content"><dl className="mf-source-fields"><div><dt>原始型号</dt><dd>{detail.model || '未提供'}</dd></div><div><dt>计划开始 / 完成</dt><dd>{detail.planned_start || '未提供'} / {detail.planned_finish || '未提供'}</dd></div><div><dt>平台对应产品</dt><dd>{detail.mapping ? catalog.products.find(product => product.id === detail.mapping?.product_id)?.name : '对应关系待确认'}</dd></div></dl>
    <div className="mf-mapping-evidence">{detail.mapping ? <><strong>{detail.mapping.product_id} / 对应修订 #{detail.mapping.id}</strong><p>{detail.mapping.evidence}</p><small>{detail.mapping.actor} / {new Date(detail.mapping.created_at).toLocaleString('zh-CN')}</small></> : <p>原始编码不会自动映射到官网产品型号。管理员需核对实际产品资料后确认对应关系。</p>}{getUser()?.isAdmin && <button className="mf-text" onClick={() => setMapping(true)}>{detail.mapping ? '修订产品对应' : '确认产品对应'}</button>}</div>
    <Suspense fallback={<p role="status">正在打开订单执行视图…</p>}><OrderExecution key={detail.id} orderId={detail.id} orderFingerprint={detail.fingerprint} /></Suspense>
    <h3>物料需求参考</h3><p className="mf-muted">核对日期 {detail.bom.as_of}；库存时效待核实。同一物料的 BOM 用量合计后比较参考库存。</p>{detail.bom.warnings.map(warning => <p className="mf-source-warning" key={warning}>{warning}</p>)}<div className="mf-table-wrap"><table className="mf-table"><thead><tr><th>物料 / 单位</th><th>合计需求</th><th>ERP 参考可用</th><th>参考缺口</th><th>核对结果</th></tr></thead><tbody>{groups.map(item => <tr key={item.id}><td>{item.name}<small>{item.code} / {item.unit || '单位缺失'}</small></td><td>{quantityText(item.group_required)}</td><td>{quantityText(item.available)}</td><td>{quantityText(item.shortfall)}</td><td><span className={`mf-badge ${item.check === 'shortage' ? 'warning' : 'neutral'}`}>{{ unknown: '数据待核实', shortage: '参考不足', sufficient: '参考满足' }[item.check]}</span>{[...new Set(detail.bom.items.filter(row => row.code === item.code && row.unit === item.unit).flatMap(row => row.warnings))].map(warning => <small key={warning}>{warning}</small>)}</td></tr>)}</tbody></table></div>{!groups.length && <p className="mf-muted">当前无可计算 BOM 行。</p>}<p className="mf-muted">{detail.bom.basis}</p>
    <details className="oe-original-units"><summary>原关联档案快捷入口</summary><div className="mf-equipment-chips">{detail.units.map(unit => <button key={unit.id} onClick={() => onOpenUnit(unit.id)}>{unit.id} / {unit.status === 'held' ? '待处置' : '查看过程'}</button>)}</div>{!detail.units.length && <p className="mf-muted">尚无关联档案。进入产品追溯，登记实际序列号并关联订单。</p>}</details></div></> : <div className="mf-empty"><h3>{detailError ? '订单详情暂不可用' : selected ? '正在读取订单详情' : '选择一份 ERP 订单'}</h3><p>查看原始记录、物料需求与制造档案。</p></div>}</section></div>
    {mapping && detail && <RecordDialog title={detail.mapping ? '修订产品对应' : '确认产品对应'} busy={busy} onClose={() => setMapping(false)}><form onSubmit={confirm}>{error && <p role="alert" className="mf-source-warning">{error}</p>}<p>ERP 产品编码 {detail.product_code} / {detail.product_name}<br />原始型号：{detail.model || '未提供'}</p><label>平台产品型号<select name="product_id" required defaultValue={detail.mapping?.product_id || ''}><option value="" disabled>按实际资料选择对应产品</option>{catalog.products.map(product => <option key={product.id} value={product.id}>{product.name} / {product.id}</option>)}</select></label><label>对应关系核对依据<textarea name="evidence" minLength={4} maxLength={4000} required rows={4} placeholder="实际型号、编码对应表或技术资料编号" /></label><p className="mf-muted">保存对应修订与原始订单快照。已有产品档案保留其关联时使用的修订。</p><button className="mf-primary" disabled={busy}>{busy ? '保存中…' : '保存产品对应'}</button></form></RecordDialog>}
  </>
}
